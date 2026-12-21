import hashlib
import io
import sys
from pathlib import Path
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from PIL import Image

from app.config import Settings, get_settings
from app.main import _RATE_BUCKETS, app, get_chain_client
from app.services.merkle import build_merkle_tree, verify_merkle_proof

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "ml"))
from sign_model_manifest import sign_manifest, verify_manifest  # noqa: E402


def _make_png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=(156, 82, 54)).save(buf, format="PNG")
    return buf.getvalue()


def test_c2pa_soft_binding_discovery_matches_and_ssrf():
    with TestClient(app) as client:
        wk = client.get("/.well-known/c2pa-soft-binding-resolution")
        assert wk.status_code == 200
        wk_data = wk.json()
        assert wk_data["c2paSpecificationVersion"] == "2.5.0"
        assert "com.signet.dhash64.v1" in wk_data["softBindingAlgorithms"]

        cap = client.get("/services/capabilities")
        assert cap.status_code == 200
        assert cap.json()["byReferenceEnabled"] is False

        # SSRF protections on byReference
        assert client.get("/v1/matches/byReference?url=http://127.0.0.1:8000/health").status_code == 400
        assert client.get("/v1/matches/byReference?url=http://169.254.169.254/latest/meta-data").status_code == 400
        assert client.get("/v1/matches/byReference?url=file:///etc/passwd").status_code == 400
        # Public URL returns 501 disabled by default
        assert client.get("/v1/matches/byReference?url=https://example.com/media.png").status_code == 501

        # Analyze PNG, then find via byContent and byBinding
        png = _make_png()
        r = client.post("/api/v1/analyze", files={"file": ("sb_test.png", png, "image/png")})
        assert r.status_code == 200
        phash = r.json()["perceptual_hash"]
        aid = r.json()["analysis_id"]

        by_c = client.post("/v1/matches/byContent", files={"file": ("sb_test.png", png, "image/png")})
        assert by_c.status_code == 200
        assert any(m["analysisId"] == aid for m in by_c.json()["matches"])

        by_b = client.get(f"/v1/matches/byBinding?alg=com.signet.dhash64.v1&value={phash}")
        assert by_b.status_code == 200
        assert any(m["analysisId"] == aid for m in by_b.json()["matches"])

        by_b_post = client.post(
            "/v1/matches/byBinding",
            json={"alg": "com.signet.dhash64.v1", "value": phash, "maxDistance": 2},
        )
        assert by_b_post.status_code == 200
        assert any(m["analysisId"] == aid for m in by_b_post.json()["matches"])

        client.delete(f"/api/v1/history/{aid}")


def test_model_manifest_sign_verify_and_tamper(tmp_path):
    w = tmp_path / "model.safetensors"
    w.write_bytes(b"fake-safetensors-weights-v1")
    manifest = sign_manifest(w, base_model="test-base", dataset="test-ds")
    assert manifest["attestationMethod"] == "classical-sha256-sidecar"
    assert "ML-DSA" in manifest["pqNote"]

    st, _ = verify_manifest(w)
    assert st == "verified"

    w.write_bytes(b"fake-safetensors-weights-TAMPERED")
    st2, _ = verify_manifest(w)
    assert st2 == "mismatch"


def test_magic_byte_spoof_rejection_and_rate_limit():
    _RATE_BUCKETS.clear()
    with TestClient(app) as client:
        # Plain text bytes disguised as .png / image/png -> 415 magic byte mismatch
        r = client.post("/api/v1/analyze", files={"file": ("evil.png", b"not actually a png file", "image/png")})
        assert r.status_code == 415
        assert "magic-byte" in r.json()["detail"].lower()

        # Verify rate limiting triggers 429 when limit is exceeded
        tight = Settings(signet_env="dev", signet_rate_limit_per_min=2)
        app.dependency_overrides[get_settings] = lambda: tight
        # Patch module-level get_settings lookup inside middleware by resetting buckets and overriding
        from app import main as app_main

        orig_get = app_main.get_settings
        app_main.get_settings = lambda: tight
        try:
            _RATE_BUCKETS.clear()
            assert client.post("/api/v1/rag/query", json={"question": "test 1"}).status_code == 200
            assert client.post("/api/v1/rag/query", json={"question": "test 2"}).status_code == 200
            assert client.post("/api/v1/rag/query", json={"question": "test 3"}).status_code == 429
        finally:
            app_main.get_settings = orig_get
            app.dependency_overrides.pop(get_settings, None)
            _RATE_BUCKETS.clear()


def test_attach_tx_rejects_wrong_contract_recipient():
    with TestClient(app) as client:
        r = client.post("/api/v1/analyze", files={"file": ("tx_test.png", _make_png(), "image/png")})
        assert r.status_code == 200
        aid = r.json()["analysis_id"]

        fake_chain = MagicMock()
        fake_chain.is_connected.return_value = True
        fake_chain.contract_address = "0x5FbDB2315678afecb367f032d93F642f64180aa3"
        fake_chain.w3.eth.get_transaction_receipt.return_value = {
            "status": 1,
            "to": "0x000000000000000000000000000000000000dEaD",
            "blockNumber": 12,
            "logs": [],
        }
        app.dependency_overrides[get_chain_client] = lambda: fake_chain
        try:
            res = client.post(
                f"/api/v1/records/{aid}/attach-tx",
                json={"tx_hash": "0x" + "b" * 64},
            )
            assert res.status_code == 400
            assert "recipient" in res.json()["detail"].lower()
        finally:
            app.dependency_overrides.pop(get_chain_client, None)
            client.delete(f"/api/v1/history/{aid}")


def test_merkle_tree_sorted_pair_keccak_and_proofs():
    leaf_a = "0x" + hashlib.sha256(b"a").hexdigest()
    leaf_b = "0x" + hashlib.sha256(b"b").hexdigest()
    leaf_c = "0x" + hashlib.sha256(b"c").hexdigest()

    root, proofs = build_merkle_tree([leaf_a, leaf_b, leaf_c])
    assert verify_merkle_proof(root, leaf_a, proofs[leaf_a]) is True
    assert verify_merkle_proof(root, leaf_b, proofs[leaf_b]) is True
    assert verify_merkle_proof(root, leaf_c, proofs[leaf_c]) is True

    tampered = "0x" + hashlib.sha256(b"tampered").hexdigest()
    assert verify_merkle_proof(root, tampered, proofs[leaf_a]) is False


def test_resolve_fake_label_index_orderings_and_errors():
    import pytest

    from app.services.audio_forensics import resolve_fake_label_index

    assert resolve_fake_label_index({0: "real", 1: "fake"}) == 1
    assert resolve_fake_label_index({0: "fake", 1: "real"}) == 0
    assert resolve_fake_label_index({"0": "Deepfake", "1": "Human"}) == 0
    assert resolve_fake_label_index({0: "bonafide", 1: "other"}) == 1
    assert resolve_fake_label_index({0: "other", 1: "genuine"}) == 0
    assert resolve_fake_label_index({0: "bona fide", 1: "unlabeled"}) == 1

    with pytest.raises(ValueError, match="Unable to resolve"):
        resolve_fake_label_index({0: "LABEL_0", 1: "LABEL_1"})
    with pytest.raises(ValueError, match="empty"):
        resolve_fake_label_index({})


def test_local_model_manifest_integrity_if_present():
    import pytest

    from app.services.visual_forensics import verify_local_model_integrity

    ckpt_dir = ROOT / "ml" / "checkpoints" / "signet_vit_modern"
    weights = ckpt_dir / "model.safetensors"
    manifest = ckpt_dir / "model_manifest.json"
    if not weights.is_file() or not manifest.is_file():
        pytest.skip("Local gitignored signet_vit_modern checkpoint/manifest not present.")

    assert verify_local_model_integrity(str(ckpt_dir)) == "verified"
    with TestClient(app) as client:
        res = client.get("/health/ready")
        assert res.status_code == 200
        assert res.json().get("model_integrity") == "verified"


def test_community_forensics_single_logit_sigmoid_polarity():
    from app.services.visual_forensics import single_logit_to_fake_prob

    assert single_logit_to_fake_prob(0.0) == 0.5
    assert single_logit_to_fake_prob(4.0) > 0.98
    assert single_logit_to_fake_prob(-4.0) < 0.02
    assert single_logit_to_fake_prob(4.0, invert=True) < 0.02
    assert single_logit_to_fake_prob(1000.0) == 1.0
    assert single_logit_to_fake_prob(-1000.0) == 0.0


def test_logit_fusion_edge_clipping_and_audio_ensemble_helper():
    from app.config import Settings
    from app.services.audio_forensics import fuse_audio_probs
    from app.services.visual_forensics import fuse_probs_logit_space

    # Safe boundary clipping on exact 0.0 and 1.0
    assert fuse_probs_logit_space(0.0, 1.0, 0.5, 0.5) == 0.5
    assert fuse_probs_logit_space(0.0, 0.0, 0.5, 0.5) < 0.001
    assert fuse_probs_logit_space(1.0, 1.0, 0.5, 0.5) > 0.999

    # Audio ensemble blend helper
    assert fuse_audio_probs(0.2, 0.8, xlsr_weight=0.65) == 0.59
    assert fuse_audio_probs(0.2, 0.8, xlsr_weight=0.0) == 0.2
    assert fuse_audio_probs(0.2, 0.8, xlsr_weight=1.0) == 0.8

    # Default config promotes CF+modern logit ensemble & commercial-safe gustking audio
    cfg = Settings()
    assert cfg.signet_visual_backend == "ensemble"
    assert cfg.signet_visual_fusion == "logit"
    assert cfg.signet_audio_backend == "wav2vec2"
    assert cfg.signet_audio_ensemble_xlsr_weight == 0.65

    legacy = Settings(signet_visual_backend="legacy_ensemble")
    assert legacy.signet_visual_backend == "legacy_ensemble"
