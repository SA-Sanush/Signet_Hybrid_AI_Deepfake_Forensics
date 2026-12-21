import io
import os
import wave
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.config import Settings, get_settings
from app.db.database import Base, engine
from app.main import app, get_chain_client
from app.services.chain_client import ChainSealResult, ChainVerifyResult
from app.services.crypto_vault import (
    compute_sha256,
    decrypt_media_aes256,
    encrypt_media_aes256,
    inspect_c2pa_manifest,
)


def _make_png_bytes(color: tuple[int, int, int] = (24, 23, 21)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color=color).save(buf, format="PNG")
    return buf.getvalue()


def _make_wav_bytes(duration_sec: float = 0.25, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    n_frames = int(duration_sec * sample_rate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * n_frames)
    return buf.getvalue()


@pytest.fixture()
def client(tmp_path: Path):
    vault_dir = tmp_path / "vault"
    test_settings = Settings(
        signet_env="dev",
        signet_aes_key_hex="11" * 32,
        signet_max_upload_bytes=1024 * 1024,  # 1 MB for fast oversize tests
        signet_vault_dir=vault_dir,
    )
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    app.dependency_overrides[get_settings] = lambda: test_settings
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def test_sha256_determinism_and_format():
    payload = b"signet-forensic-test"
    h1 = compute_sha256(payload)
    h2 = compute_sha256(payload)
    assert h1 == h2
    assert h1.startswith("0x")
    assert len(h1) == 66


def test_aes256_gcm_roundtrip_and_unique_nonces(tmp_path: Path):
    key = os.urandom(32)
    plaintext = b"sensitive-audio-master-bytes"
    vault_dir = tmp_path / "vault_storage"

    blob_1, nonce_1 = encrypt_media_aes256(plaintext, key, vault_dir)
    blob_2, nonce_2 = encrypt_media_aes256(plaintext, key, vault_dir)

    assert nonce_1 != nonce_2
    assert len(bytes.fromhex(nonce_1)) == 12
    assert len(bytes.fromhex(nonce_2)) == 12
    assert decrypt_media_aes256(blob_1, nonce_1, key, vault_dir) == plaintext
    assert decrypt_media_aes256(blob_2, nonce_2, key, vault_dir) == plaintext


def test_c2pa_stripped_fallback_on_clean_png_and_wav():
    png_res = inspect_c2pa_manifest(_make_png_bytes(), "image/png")
    assert png_res.has_c2pa is False
    assert png_res.valid is False
    assert png_res.status_code == "c2pa.manifest.missing_or_stripped"

    wav_res = inspect_c2pa_manifest(_make_wav_bytes(), "audio/wav")
    assert wav_res.has_c2pa is False
    assert wav_res.valid is False
    assert wav_res.status_code == "c2pa.manifest.missing_or_stripped"


def test_upload_validation_rejects_disallowed_extension_and_oversized(client: TestClient):
    res_exe = client.post(
        "/api/v1/analyze",
        files={"file": ("malware.exe", b"MZ\x90\x00", "application/octet-stream")},
    )
    assert res_exe.status_code == 415

    oversized = b"\x00" * (1024 * 1024 + 10)
    res_big = client.post(
        "/api/v1/analyze",
        files={"file": ("huge.wav", oversized, "audio/wav")},
    )
    assert res_big.status_code == 413


def test_analyze_and_history_flow(client: TestClient):
    wav_bytes = _make_wav_bytes()
    res = client.post(
        "/api/v1/analyze",
        files={"file": ("../evil_path/sample.wav", wav_bytes, "audio/wav")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["filename"] == "sample.wav"
    assert body["media_hash"] == compute_sha256(wav_bytes)
    assert body["verdict"] == "UNVERIFIED_LIKELY_GENUINE"
    assert body["ai_forensics"]["audio_score_bps"] is not None
    assert len(body["ai_forensics"]["timeline_segments"]) > 0

    hist = client.get("/api/v1/history")
    assert hist.status_code == 200
    hist_body = hist.json()
    assert hist_body["total"] == 1
    assert hist_body["items"][0]["analysis_id"] == body["analysis_id"]


def test_one_byte_tamper_detection_via_compare(client: TestClient):
    png_bytes = bytearray(_make_png_bytes())
    res_analyze = client.post(
        "/api/v1/analyze",
        files={"file": ("master.png", bytes(png_bytes), "image/png")},
    )
    assert res_analyze.status_code == 200
    cert_id = res_analyze.json()["analysis_id"]

    # Exact match check
    res_match = client.post(
        f"/api/v1/verify/compare/{cert_id}",
        files={"file": ("master_copy.png", bytes(png_bytes), "image/png")},
    )
    assert res_match.status_code == 200
    assert res_match.json()["hash_match"] is True
    assert res_match.json()["tamper_detected"] is False

    # Flip 1 byte
    tampered_bytes = bytearray(png_bytes)
    tampered_bytes[-1] ^= 0x01
    res_tamper = client.post(
        f"/api/v1/verify/compare/{cert_id}",
        files={"file": ("tampered.png", bytes(tampered_bytes), "image/png")},
    )
    assert res_tamper.status_code == 200
    t_body = res_tamper.json()
    assert t_body["hash_match"] is False
    assert t_body["tamper_detected"] is True
    assert t_body["verdict"] == "TAMPERED"


def test_mocked_chain_client_seal_and_verify(client: TestClient):
    png_bytes = _make_png_bytes((10, 20, 30))
    media_hash = compute_sha256(png_bytes)

    mock_chain = MagicMock()
    mock_chain.is_connected.return_value = True
    mock_chain.seal_on_chain.return_value = ChainSealResult(
        tx_hash="0x" + "ab" * 32,
        block_number=7,
        contract_address="0x5FbDB2315678afecb367f032d93F642f64180aa3",
        chain_id=31337,
        on_chain_timestamp=1797096000,
        chain_mode="on_chain",
    )
    mock_chain.verify_on_chain.return_value = ChainVerifyResult(
        anchored=True,
        media_hash=media_hash,
        report_hash="0x" + "cd" * 32,
        ai_spoof_score_bps=900,
        verdict="UNVERIFIED_LIKELY_GENUINE",
        timestamp=1797096000,
        submitter="0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266",
        revoked=False,
        contract_address="0x5FbDB2315678afecb367f032d93F642f64180aa3",
        chain_mode="on_chain",
    )
    app.dependency_overrides[get_chain_client] = lambda: mock_chain

    analyze_res = client.post(
        "/api/v1/analyze",
        files={"file": ("evidence.png", png_bytes, "image/png")},
    )
    assert analyze_res.status_code == 200
    analysis_id = analyze_res.json()["analysis_id"]

    seal_res = client.post(f"/api/v1/seal/{analysis_id}", json={"encrypt_vault": True})
    assert seal_res.status_code == 201
    seal_body = seal_res.json()
    assert seal_body["chain_mode"] == "on_chain"
    assert seal_body["block_number"] == 7

    verify_res = client.get(f"/api/v1/verify/{media_hash}")
    assert verify_res.status_code == 200
    v_body = verify_res.json()
    assert v_body["found"] is True
    assert v_body["integrity_status"] == "MATCH"
    assert v_body["on_chain"]["anchored"] is True
    assert v_body["off_chain"]["certificate_id"] == analysis_id


def test_demo_samples_allowlist_and_traversal_rejection(client: TestClient):
    ok_res = client.get("/api/v1/demo-samples/genuine_voice.wav")
    assert ok_res.status_code == 200
    assert len(ok_res.content) > 1000

    bad_res = client.get("/api/v1/demo-samples/secret.env")
    assert bad_res.status_code == 404

    traversal_res = client.get("/api/v1/demo-samples/..%2F..%2F.env")
    assert traversal_res.status_code in (400, 404)
