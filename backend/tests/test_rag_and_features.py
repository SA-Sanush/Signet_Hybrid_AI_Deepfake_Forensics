import io

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.main import app


def _make_textured_png_bytes() -> bytes:
    img = Image.new("RGB", (128, 128), color=(247, 244, 238))
    draw = ImageDraw.Draw(img)
    draw.rectangle([16, 16, 96, 96], fill=(156, 82, 54))
    draw.ellipse([40, 40, 112, 112], fill=(40, 75, 90))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_saliency_phash_near_duplicate_rag_decrypt_revoke_and_delete():
    png_bytes = _make_textured_png_bytes()

    with TestClient(app) as client:
        # 1. Analyze original PNG
        r1 = client.post(
            "/api/v1/analyze",
            files={"file": ("original.png", png_bytes, "image/png")},
        )
        assert r1.status_code == 200, r1.text
        d1 = r1.json()
        assert d1["perceptual_hash"]
        assert len(d1["perceptual_hash"]) == 16
        vf = d1["ai_forensics"]["visual_features"]
        assert isinstance(vf.get("saliency_heatmap_b64"), str)
        assert vf["saliency_heatmap_b64"].startswith("data:image/png;base64,")

        # 2. Re-save as JPEG (different SHA-256, near-identical pHash) -> near_duplicate_match
        with Image.open(io.BytesIO(png_bytes)) as img:
            jpg_buf = io.BytesIO()
            img.save(jpg_buf, format="JPEG", quality=70)
            jpg_bytes = jpg_buf.getvalue()

        r2 = client.post(
            "/api/v1/analyze",
            files={"file": ("recompressed.jpg", jpg_bytes, "image/jpeg")},
        )
        assert r2.status_code == 200, r2.text
        d2 = r2.json()
        assert d2["media_hash"] != d1["media_hash"]
        assert d2["near_duplicate_match"] is not None
        assert d2["near_duplicate_match"]["analysis_id"] == d1["analysis_id"]
        assert d2["near_duplicate_match"]["hamming_distance"] <= 6

        # 3. Vault decrypt roundtrip
        dec = client.get(f"/api/v1/vault/{d1['analysis_id']}/decrypt")
        assert dec.status_code == 200
        assert dec.content == png_bytes

        # 4. Export provenance bundle
        exp = client.get(f"/api/v1/export/{d1['analysis_id']}")
        assert exp.status_code == 200
        assert exp.json()["type"] == "SignetProvenanceDossier"

        # 5. Forensic RAG query
        rag = client.post(
            "/api/v1/rag/query",
            json={
                "question": "Why did Signet assign this verdict and could JPEG compression explain it?",
                "analysis_id": d1["analysis_id"],
                "top_k": 4,
            },
        )
        assert rag.status_code == 200, rag.text
        rag_data = rag.json()
        assert rag_data["mode"] == "local_extractive_rag"
        assert len(rag_data["citations"]) >= 1
        assert d1["filename"] in rag_data["answer"]

        # 6. Seal and Revoke
        seal = client.post(f"/api/v1/seal/{d1['analysis_id']}")
        assert seal.status_code == 201
        rev = client.post(
            f"/api/v1/revoke/{d1['media_hash']}",
            json={"reason": "test key rotation"},
        )
        assert rev.status_code == 200
        assert rev.json()["revoked"] is True

        ver = client.get(f"/api/v1/verify/{d1['media_hash']}")
        assert ver.status_code == 200
        assert ver.json()["on_chain"]["revoked"] is True

        # 7. Delete single record & clear remaining
        del1 = client.delete(f"/api/v1/history/{d1['analysis_id']}")
        assert del1.status_code == 200
        assert del1.json()["deleted_count"] == 1
        del_all = client.delete("/api/v1/history")
        assert del_all.status_code == 200
