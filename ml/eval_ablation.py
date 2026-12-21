"""Ablation evaluation helper comparing C2PA-only, AI-only, Dual-ViT, and Hybrid C2PA+AI.

Usage:
    SIGNET_ML_MODE=real backend/.venv/bin/python ml/eval_ablation.py \
        --dataset-dir /path/to/labeled_images \
        --output-json ml/reports/ablation_summary.json \
        --output-md ml/reports/ablation_summary.md

Expected folder layout:
    labeled_images/
      real/   (.jpg, .jpeg, .png, .webp)
      fake/   (.jpg, .jpeg, .png, .webp)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score, roc_auc_score

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.config import get_settings  # noqa: E402
from app.services.crypto_vault import inspect_c2pa_manifest  # noqa: E402
from app.services.visual_forensics import analyze_visual  # noqa: E402

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def _compute_ece(y_true: np.ndarray, probs: np.ndarray, bins: int = 10) -> float:
    ece = 0.0
    for i in range(bins):
        lo, hi = i / bins, (i + 1) / bins
        mask = (probs >= lo) & (probs < hi if i < bins - 1 else probs <= hi)
        if np.any(mask):
            ece += float(np.mean(mask)) * abs(float(np.mean(probs[mask])) - float(np.mean(y_true[mask])))
    return round(ece, 4)


def _metrics_row(name: str, y_true: list[int], scores: list[float], threshold: float = 0.5) -> dict[str, object]:
    yt = np.asarray(y_true, dtype=int)
    sc = np.asarray(scores, dtype=float)
    preds = (sc >= threshold).astype(int)
    auc = float(roc_auc_score(yt, sc)) if len(set(y_true)) > 1 else 0.5
    return {
        "system": name,
        "accuracy": round(float(accuracy_score(yt, preds)), 4),
        "precision": round(float(precision_score(yt, preds, zero_division=0)), 4),
        "recall": round(float(recall_score(yt, preds, zero_division=0)), 4),
        "f1_score": round(float(f1_score(yt, preds, zero_division=0)), 4),
        "roc_auc": round(auc, 4),
        "ece": _compute_ece(yt.astype(float), sc),
    }


def _to_markdown(rows: list[dict[str, object]]) -> str:
    lines = [
        "| System | Accuracy | Precision | Recall | F1-Score | ROC-AUC | ECE |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        lines.append(
            f"| {r['system']} | {r['accuracy']:.4f} | {r['precision']:.4f} | "
            f"{r['recall']:.4f} | {r['f1_score']:.4f} | {r['roc_auc']:.4f} | {r['ece']:.4f} |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Signet C2PA/AI/Dual-ViT/Hybrid ablation table.")
    parser.add_argument("--dataset-dir", type=Path, required=True)
    parser.add_argument("--visual-backend", choices=("ensemble", "siglip_dinov2", "siglip_dinov2_onnx"), default="ensemble")
    parser.add_argument("--output-json", type=Path, default=Path("ml/reports/ablation_summary.json"))
    parser.add_argument("--output-md", type=Path, default=Path("ml/reports/ablation_summary.md"))
    args = parser.parse_args()

    real_dir = args.dataset_dir / "real"
    fake_dir = args.dataset_dir / "fake"
    if not real_dir.is_dir() or not fake_dir.is_dir():
        raise FileNotFoundError(f"Expected 'real/' and 'fake/' subfolders in {args.dataset_dir}")

    cfg = get_settings()
    samples: list[tuple[Path, int]] = []
    for p in sorted(real_dir.rglob("*")):
        if p.suffix.lower() in IMAGE_EXTS:
            samples.append((p, 0))
    for p in sorted(fake_dir.rglob("*")):
        if p.suffix.lower() in IMAGE_EXTS:
            samples.append((p, 1))
    if len(samples) < 2:
        raise ValueError(f"Need at least 2 images (found {len(samples)}).")

    y_true: list[int] = []
    c2pa_scores: list[float] = []
    primary_ai_scores: list[float] = []
    dual_vit_scores: list[float] = []
    hybrid_scores: list[float] = []

    for path, label in samples:
        raw = path.read_bytes()
        mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
        c2pa = inspect_c2pa_manifest(raw, mime)
        c2pa_flag = 1.0 if (c2pa.c2pa_declares_ai or c2pa.c2pa_tampered) else 0.0

        prim = analyze_visual(
            raw,
            media_type="image",
            ml_mode=cfg.signet_ml_mode,
            model_name=cfg.signet_visual_model,
            general_ai_model_name=None,
        )["overall_spoof_score"]
        dual = analyze_visual(
            raw,
            media_type="image",
            ml_mode=cfg.signet_ml_mode,
            model_name=cfg.signet_visual_model,
            general_ai_model_name=cfg.signet_general_ai_visual_model,
            primary_weight=cfg.signet_dima_weight,
            secondary_weight=cfg.signet_modern_weight,
            modern_temp=cfg.signet_modern_temp,
            disagreement_threshold=cfg.signet_disagreement_threshold,
            visual_backend=args.visual_backend,
            plugin_model_dir=(
                cfg.signet_siglip_dinov2_onnx_dir
                if args.visual_backend == "siglip_dinov2_onnx"
                else cfg.signet_siglip_dinov2_dir
            ),
        )["overall_spoof_score"]
        hybrid = 1.0 if c2pa_flag >= 1.0 else dual

        y_true.append(label)
        c2pa_scores.append(c2pa_flag)
        primary_ai_scores.append(float(prim))
        dual_vit_scores.append(float(dual))
        hybrid_scores.append(float(hybrid))

    rows = [
        _metrics_row("C2PA only", y_true, c2pa_scores),
        _metrics_row("AI only (primary ViT)", y_true, primary_ai_scores),
        _metrics_row("Dual-ViT Ensemble", y_true, dual_vit_scores),
        _metrics_row("Hybrid (C2PA + Dual-ViT)", y_true, hybrid_scores, threshold=cfg.signet_ai_threshold),
    ]
    md = _to_markdown(rows)
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps({"samples": len(samples), "ml_mode": cfg.signet_ml_mode, "results": rows}, indent=2) + "\n", encoding="utf-8")
    args.output_md.write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
