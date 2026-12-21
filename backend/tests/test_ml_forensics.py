import io
import math
import struct
import wave
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.config import Settings, get_settings
from app.db.database import Base, engine
from app.main import app
from app.models.schemas import C2PAInfo, VerdictEnum
from app.services.crypto_vault import _detect_c2pa_ai_declaration, _is_hard_tamper_code
from app.services.verdict_engine import compute_confidence, compute_verdict
from app.services.visual_forensics import extract_spoof_probability


def _make_sine_wav(duration_sec: float = 3.0, sample_rate: int = 16000, freq_hz: float = 440.0) -> bytes:
    buf = io.BytesIO()
    n_frames = int(duration_sec * sample_rate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_frames):
            val = int(16000 * math.sin(2.0 * math.pi * freq_hz * (i / sample_rate)))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


def _make_image_bytes(fmt: str = "PNG") -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (64, 64), color=(156, 82, 54))
    img.save(buf, format=fmt)
    return buf.getvalue()


@pytest.fixture()
def client(tmp_path: Path):
    test_settings = Settings(
        signet_env="dev",
        signet_aes_key_hex="22" * 32,
        signet_ml_mode="light",
        signet_vault_dir=tmp_path / "vault",
    )
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    app.dependency_overrides[get_settings] = lambda: test_settings
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def test_audio_analysis_multisecond_wav(client: TestClient):
    wav_bytes = _make_sine_wav(duration_sec=3.0)
    res = client.post(
        "/api/v1/analyze",
        files={"file": ("voice_3s.wav", wav_bytes, "audio/wav")},
    )
    assert res.status_code == 200
    ai = res.json()["ai_forensics"]
    assert ai["ml_mode"] == "light"
    assert 0 <= ai["ai_spoof_score_bps"] <= 10000
    assert len(ai["timeline_segments"]) >= 3
    for seg in ai["timeline_segments"]:
        assert 0.0 <= seg["risk_score"] <= 1.0
        assert seg["label"] in ("authentic", "suspicious", "synthetic")
        assert seg["end_sec"] > seg["start_sec"]
    assert "spectral_centroid_hz" in ai["spectral_features"]
    assert "spectral_flatness" in ai["spectral_features"]


def test_short_clip_audio_edge_case(client: TestClient):
    wav_bytes = _make_sine_wav(duration_sec=0.4)
    res = client.post(
        "/api/v1/analyze",
        files={"file": ("short_clip.wav", wav_bytes, "audio/wav")},
    )
    assert res.status_code == 200
    ai = res.json()["ai_forensics"]
    assert len(ai["timeline_segments"]) == 1
    assert 0.0 <= ai["timeline_segments"][0]["risk_score"] <= 1.0


def test_image_analysis_ela_and_frame_scores(client: TestClient):
    jpg_bytes = _make_image_bytes(fmt="JPEG")
    res = client.post(
        "/api/v1/analyze",
        files={"file": ("frame.jpg", jpg_bytes, "image/jpeg")},
    )
    assert res.status_code == 200
    ai = res.json()["ai_forensics"]
    assert ai["visual_score_bps"] is not None
    assert len(ai["frame_scores"]) == 1
    frame = ai["frame_scores"][0]
    assert 0.0 <= frame["risk_score"] <= 1.0
    assert 0.0 <= frame["ela_score"] <= 1.0
    assert 0.0 <= frame["hf_artifact_score"] <= 1.0
    assert ai["visual_features"]["frames_analyzed"] == 1


def test_corrupt_media_returns_422_without_500(client: TestClient):
    res_corrupt_img = client.post(
        "/api/v1/analyze",
        files={"file": ("broken.png", b"\x89PNG\r\n\x1a\ncorrupt-payload", "image/png")},
    )
    assert res_corrupt_img.status_code == 422

    res_corrupt_aud = client.post(
        "/api/v1/analyze",
        files={"file": ("broken.mp3", b"not-a-valid-mp3-stream-1234", "audio/mpeg")},
    )
    assert res_corrupt_aud.status_code == 422


def test_inverted_id2label_and_real_fallback():
    probs = np.array([0.88, 0.12], dtype=np.float32)

    # Inverted: index 0 is fake/artificial
    assert extract_spoof_probability(probs, {0: "artificial", 1: "human"}) == pytest.approx(0.88, abs=1e-4)
    assert extract_spoof_probability(probs, {0: "ai", 1: "hum"}) == pytest.approx(0.88, abs=1e-4)

    # Standard: index 1 is fake
    assert extract_spoof_probability(probs, {0: "Real", 1: "Fake"}) == pytest.approx(0.12, abs=1e-4)

    # Real-only label: 1.0 - p(real/realism)
    assert extract_spoof_probability(probs, {0: "realism", 1: "unknown"}) == pytest.approx(0.12, abs=1e-4)


def test_c2pa_trained_algorithmic_media_verdict_routing():
    manifest = {
        "claim_generator": "ChatGPT",
        "assertions": [
            {
                "label": "c2pa.actions",
                "data": {
                    "actions": [
                        {
                            "action": "c2pa.created",
                            "digitalSourceType": "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia",
                        }
                    ]
                },
            }
        ],
    }
    assert _detect_c2pa_ai_declaration(manifest, "ChatGPT") is True

    c2pa_info = C2PAInfo(
        has_c2pa=True,
        valid=True,
        c2pa_declares_ai=True,
        signer="OpenAI",
        claim_generator="ChatGPT",
        status_code="c2pa.manifest.valid",
    )
    verdict, rationale = compute_verdict(c2pa_info, ai_spoof_score_bps=500)
    assert verdict == VerdictEnum.SYNTHETIC_DEEPFAKE
    assert "C2PA manifest explicitly declares AI-generated media" in rationale


def test_confidence_scales_monotonically_away_from_half():
    no_c2pa = C2PAInfo(
        has_c2pa=False,
        valid=False,
        status_code="c2pa.manifest.missing_or_stripped",
    )
    v_high, _ = compute_verdict(no_c2pa, 9999)
    assert v_high == VerdictEnum.SYNTHETIC_DEEPFAKE
    assert compute_confidence(v_high, no_c2pa, 9999) >= 0.95

    v_mid, _ = compute_verdict(no_c2pa, 5000)
    assert compute_confidence(v_mid, no_c2pa, 5000) == pytest.approx(0.5, abs=1e-4)

    v_low, _ = compute_verdict(no_c2pa, 988)
    assert v_low == VerdictEnum.UNVERIFIED_LIKELY_GENUINE
    assert compute_confidence(v_low, no_c2pa, 988) >= 0.85


def test_c2pa_untrusted_root_not_treated_as_tamper():
    assert _is_hard_tamper_code("signingCredential.untrusted") is False
    assert _is_hard_tamper_code("signingCredential.ocsp.skipped") is False
    assert _is_hard_tamper_code("assertion.dataHash.mismatch") is True
    assert _is_hard_tamper_code("claimSignature.mismatch") is True

    gemini_c2pa = C2PAInfo(
        has_c2pa=True,
        valid=True,
        c2pa_tampered=False,
        c2pa_declares_ai=True,
        signer="Google LLC",
        claim_generator="Gemini",
        status_code="c2pa.manifest.valid_untrusted_root",
    )
    verdict, _ = compute_verdict(gemini_c2pa, 9999)
    assert verdict == VerdictEnum.SYNTHETIC_DEEPFAKE
    assert compute_confidence(verdict, gemini_c2pa, 9999) >= 0.999
