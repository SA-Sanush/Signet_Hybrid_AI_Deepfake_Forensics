import io
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.config import Settings, get_settings
from app.main import app
from app.models.schemas import C2PAInfo, VerdictEnum
from app.services.rag_engine import _STATIC_KNOWLEDGE, _call_gemini_rag
from app.services.verdict_engine import compute_confidence, compute_verdict, compute_verdict_details
from app.services.visual_forensics import _apply_temperature, _real_score_image


def _make_png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=(120, 140, 160)).save(buf, format="PNG")
    return buf.getvalue()


def test_gemini_model_env_override_and_c2pa_v22_knowledge():
    s = Settings(gemini_model="gemini-3.5-flash-lite")
    assert s.gemini_model == "gemini-3.5-flash-lite"

    captured_urls: list[str] = []

    def _fake_urlopen(req, timeout=8):
        captured_urls.append(req.full_url)
        raise OSError("simulated network offline")

    with patch("app.services.rag_engine.urllib.request.urlopen", side_effect=_fake_urlopen):
        res = _call_gemini_rag("fake-key", "custom-gemini-model", "test", [])
    assert res is None
    assert any("custom-gemini-model:generateContent" in u for u in captured_urls)

    combined = " ".join(c["title"] + " " + c["snippet"] for c in _STATIC_KNOWLEDGE)
    assert "v2.2" in combined and "v2.5" in combined
    assert "ML-DSA" in combined and "SafeTensors" in combined
    assert "RFC 3161" in combined
    assert "soft-binding" in combined.lower()


def test_crypto_vault_standalone_production_key_guard(monkeypatch):
    from app.services.crypto_vault import load_vault_key_from_env

    monkeypatch.setenv("SIGNET_ENV", "prod")
    monkeypatch.delenv("SIGNET_VAULT_KEY", raising=False)
    monkeypatch.delenv("SIGNET_AES_KEY_HEX", raising=False)
    monkeypatch.delenv("SIGNET_ALLOW_EPHEMERAL_KEY", raising=False)
    with pytest.raises(RuntimeError, match="Persistent SIGNET_VAULT_KEY"):
        load_vault_key_from_env()

    monkeypatch.setenv("SIGNET_VAULT_KEY", "cd" * 32)
    assert load_vault_key_from_env() == bytes.fromhex("cd" * 32)


def test_benchmark_codec_label_formatting():
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent.parent
    sys.path.insert(0, str(root / "ml"))
    from benchmark_codecs import format_codec_label

    assert format_codec_label("wav", 256) == "WAV (Lossless)"
    assert format_codec_label("png", 0) == "PNG (Lossless)"
    assert format_codec_label("jpeg-q50", 50) == "JPEG Q50"
    assert format_codec_label("mp3", 128) == "MP3 128k"
    assert format_codec_label("opus", 24) == "Opus 24k"


def test_aes_key_refuses_ephemeral_in_prod():
    prod_settings = Settings(signet_env="prod", signet_aes_key_hex="", signet_vault_key="")
    with pytest.raises(RuntimeError, match="Persistent SIGNET_VAULT_KEY"):
        prod_settings.get_aes_key()

    key_hex = "ab" * 32
    vault_settings = Settings(signet_env="prod", signet_vault_key=key_hex)
    assert vault_settings.get_aes_key() == bytes.fromhex(key_hex)


def test_api_key_protection_on_sensitive_routes():
    auth_settings = Settings(
        signet_env="dev",
        signet_api_key="super-secret-key",
        signet_require_auth=True,
    )
    app.dependency_overrides[get_settings] = lambda: auth_settings
    try:
        with TestClient(app) as client:
            # Missing API key -> 401
            assert client.delete("/api/v1/history").status_code == 401
            assert client.get("/api/v1/vault/00000000-0000-0000-0000-000000000000/decrypt").status_code == 401
            assert (
                client.post(
                    "/api/v1/revoke/" + "0x" + "1" * 64,
                    json={"reason": "unauthorized attempt"},
                ).status_code
                == 401
            )
            # Valid API key passes auth check (404 because dummy ID doesn't exist)
            assert (
                client.get(
                    "/api/v1/vault/00000000-0000-0000-0000-000000000000/decrypt",
                    headers={"X-Signet-Api-Key": "super-secret-key"},
                ).status_code
                == 404
            )
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_require_auth_without_key_fails_closed():
    broken_settings = Settings(signet_env="dev", signet_api_key="", signet_require_auth=True)
    app.dependency_overrides[get_settings] = lambda: broken_settings
    try:
        with TestClient(app) as client:
            assert client.delete("/api/v1/history").status_code == 503
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_c2pa_disclosed_ai_verdict_subtype_and_confidence():
    c2pa_ai = C2PAInfo(
        has_c2pa=True,
        valid=True,
        c2pa_declares_ai=True,
        signer="OpenAI",
        status_code="c2pa.manifest.ai_declared",
    )
    verdict, rationale = compute_verdict(c2pa_ai, 1500)
    detail, reason = compute_verdict_details(c2pa_ai, 1500)
    conf = compute_confidence(verdict, c2pa_ai, 1500)

    assert verdict == VerdictEnum.SYNTHETIC_DEEPFAKE
    assert detail == "AI_GENERATED_DISCLOSED"
    assert reason == "c2pa_disclosed_ai"
    assert "AI_GENERATED_DISCLOSED" in rationale
    assert conf >= 0.999


def test_missing_local_checkpoint_fallback_and_ensemble_calibration():
    img = Image.open(io.BytesIO(_make_png()))

    with patch("app.services.visual_forensics._score_single_model", return_value=0.32):
        score, active, _pm, _dis, warning = _real_score_image(
            img,
            model_name="primary-model",
            general_ai_model_name="/nonexistent/path/signet_vit_modern",
            visual_backend="legacy_ensemble",
        )
    assert score == 0.32
    assert active == ["primary-model"]
    assert warning is not None and "not found" in warning

    # Temperature > 1.0 softens overconfident probabilities toward 0.5
    softened = _apply_temperature(0.95, 2.0)
    assert 0.5 < softened < 0.95

    # Weighted blend check
    def _mock_scores(_img, name):
        return 0.2 if name == "primary" else 0.8

    with patch("app.services.visual_forensics._score_single_model", side_effect=_mock_scores):
        weighted, active2, _pm2, _dis2, warn2 = _real_score_image(
            img,
            model_name="primary",
            general_ai_model_name="secondary",
            primary_weight=0.75,
            secondary_weight=0.25,
            modern_temp=1.0,
            visual_backend="legacy_ensemble",
        )
    assert warn2 is None
    assert active2 == ["primary", "secondary"]
    assert weighted == pytest.approx(0.35, abs=0.001)


def test_health_live_ready_and_security_headers():
    with TestClient(app) as client:
        live = client.get("/health/live")
        assert live.status_code == 200
        assert live.json() == {"status": "alive"}
        assert live.headers.get("x-content-type-options") == "nosniff"
        assert live.headers.get("referrer-policy") == "strict-origin-when-cross-origin"

        ready = client.get("/health/ready")
        assert ready.status_code == 200
        body = ready.json()
        assert body["database_ok"] is True
        assert body["status"] == "ready"
        assert "visual_backend" in body and "audio_backend" in body


def test_detector_disagreement_warning_and_plugin_fallbacks():
    img = Image.open(io.BytesIO(_make_png()))

    def _diverging_scores(_img, name):
        return 0.15 if name == "primary" else 0.85

    with patch("app.services.visual_forensics._score_single_model", side_effect=_diverging_scores):
        score, active, per_model, disagree, _warn = _real_score_image(
            img,
            model_name="primary",
            general_ai_model_name="secondary",
            disagreement_threshold=0.35,
            visual_backend="legacy_ensemble",
        )
    assert score == pytest.approx(0.5, abs=0.001)
    assert set(active) == {"primary", "secondary"}
    assert per_model["primary"] == 0.15 and per_model["secondary"] == 0.85
    assert disagree is not None and "disagreement" in disagree.lower()

    # Plug-in fallback when optional deps/dirs are absent
    with patch("app.services.visual_forensics._score_single_model", return_value=0.25):
        s2, a2, _pm2, _d2, w2 = _real_score_image(
            img,
            model_name="primary",
            general_ai_model_name=None,
            visual_backend="siglip_dinov2_onnx",
            plugin_model_dir="",
        )
    assert s2 == 0.25
    assert a2 == ["primary"]
    assert w2 is not None


def test_xlsr_wild_logit_to_fake_prob():
    from app.services.audio_forensics import xlsr_logit_to_fake_prob

    # High positive logit => real (1) => fake probability near 0.0
    assert xlsr_logit_to_fake_prob(5.0) < 0.01
    # Zero logit => 50/50
    assert xlsr_logit_to_fake_prob(0.0) == pytest.approx(0.5, abs=0.001)
    # High negative logit => fake (0) => fake probability near 1.0
    assert xlsr_logit_to_fake_prob(-5.0) > 0.99


def test_attach_tx_rejects_invalid_and_unverified_tx():
    with TestClient(app) as client:
        # Invalid tx_hash format -> 422
        r_bad = client.post(
            "/api/v1/records/nonexistent-id/attach-tx",
            json={"tx_hash": "not-a-hash"},
        )
        assert r_bad.status_code == 422

        # Unknown analysis_id -> 404
        r_missing = client.post(
            "/api/v1/records/00000000-0000-0000-0000-000000000000/attach-tx",
            json={"tx_hash": "0x" + "a" * 64},
        )
        assert r_missing.status_code == 404
