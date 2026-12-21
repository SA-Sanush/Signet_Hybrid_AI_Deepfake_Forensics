from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


def test_get_benchmarks_returns_valid_metrics_and_curves():
    with TestClient(app) as client:
        res = client.get("/api/v1/benchmarks")
    assert res.status_code == 200
    body = res.json()

    assert "generated_at" in body
    assert "summary" in body
    assert "tamper_suite" in body
    assert "results" in body
    assert "chart_assets" in body

    assert len(body["results"]) >= 8
    for row in body["results"]:
        for key in ("accuracy", "precision", "recall", "f1_score", "roc_auc", "eer"):
            assert 0.0 <= row[key] <= 1.0
        assert len(row["roc_curve"]["fpr"]) >= 2
        assert len(row["roc_curve"]["tpr"]) >= 2

    assert body["tamper_suite"]["signet_hybrid_tamper_catch_rate"] == 1.0
    assert len(body["chart_assets"]) == 3

    reports_dir = Path(__file__).resolve().parent.parent.parent / "ml" / "reports"
    for filename in (
        "codec_degradation_curves.png",
        "roc_and_eer_summary.png",
        "hybrid_tamper_matrix.png",
    ):
        assert (reports_dir / filename).exists()
