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
import time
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
    parser.add_argument("--visual-backend", choices=("ensemble", "siglip_dinov2", "siglip_dinov2_onnx", "community_forensics"), default="ensemble")
    parser.add_argument("--v2-community-forensics", action="store_true", help="Run 5-row OpenFake v2 ablation breaking out signet_vit_modern solo & CommunityForensics.")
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

    manifest_models: dict[str, str] = {}
    manifest_meta: list[dict[str, object]] = []
    manifest_path = args.dataset_dir / "manifest.json"
    if manifest_path.is_file():
        try:
            mdata = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest_meta = list(mdata.get("datasets", []))
            for entry in mdata.get("samples", []):
                if isinstance(entry, dict) and entry.get("path"):
                    manifest_models[str(entry["path"])] = str(entry.get("model", "unknown"))
        except Exception:
            pass

    if args.v2_community_forensics:
        from PIL import Image
        from app.services.visual_forensics import (
            COMMUNITY_FORENSICS_LICENSE,
            COMMUNITY_FORENSICS_REPO_ID,
            _load_community_forensics_model,
            _score_community_forensics,
            _score_single_model,
        )

        _cf_p, _cf_m, _cf_t, cf_meta = _load_community_forensics_model()
        print(
            f"Loaded {COMMUNITY_FORENSICS_REPO_ID} missing_keys={len(cf_meta['missing_keys'])} "
            f"unexpected_keys={len(cf_meta['unexpected_keys'])}",
            flush=True,
        )

        y_true_v2: list[int] = []
        s_c2pa: list[float] = []
        s_dima: list[float] = []
        s_modern: list[float] = []
        s_cf: list[float] = []
        s_cf_mod: list[float] = []
        lat_dima: list[float] = []
        lat_mod: list[float] = []
        lat_cf: list[float] = []
        gens: list[str] = []

        for idx, (path, label) in enumerate(samples, start=1):
            raw = path.read_bytes()
            mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
            c2pa = inspect_c2pa_manifest(raw, mime)
            c2pa_flag = 1.0 if (c2pa.c2pa_declares_ai or c2pa.c2pa_tampered) else 0.0
            with Image.open(path) as im:
                rgb = im.convert("RGB")
                t0 = time.perf_counter()
                p_dima = float(_score_single_model(rgb, cfg.signet_visual_model))
                lat_dima.append((time.perf_counter() - t0) * 1000.0)

                t0 = time.perf_counter()
                p_mod = float(_score_single_model(rgb, cfg.signet_general_ai_visual_model))
                lat_mod.append((time.perf_counter() - t0) * 1000.0)

                t0 = time.perf_counter()
                p_cf = float(_score_community_forensics(rgb))
                lat_cf.append((time.perf_counter() - t0) * 1000.0)

            y_true_v2.append(label)
            s_c2pa.append(c2pa_flag)
            s_dima.append(p_dima)
            s_modern.append(p_mod)
            s_cf.append(p_cf)
            s_cf_mod.append(0.5 * p_cf + 0.5 * p_mod)
            rel = str(path.relative_to(args.dataset_dir))
            gens.append(manifest_models.get(rel, "real" if label == 0 else "unknown"))

            if idx % 20 == 0 or idx == len(samples):
                print(
                    f"[{idx}/{len(samples)}] dima_ms={np.mean(lat_dima):.1f} "
                    f"mod_ms={np.mean(lat_mod):.1f} cf_ms={np.mean(lat_cf):.1f}",
                    flush=True,
                )

        def _fpr_for(g_name: str, scores: list[float]) -> float | None:
            idxs = [i for i, g in enumerate(gens) if g == g_name and y_true_v2[i] == 0]
            if not idxs:
                return None
            return round(float(np.mean([1 if scores[i] >= 0.5 else 0 for i in idxs])), 4)

        def _gen_table(scores: list[float]) -> dict[str, dict[str, object]]:
            tbl: dict[str, dict[str, object]] = {}
            for g in sorted(set(gens)):
                idxs = [i for i, gg in enumerate(gens) if gg == g]
                lbl = int(y_true_v2[idxs[0]])
                sc = [scores[i] for i in idxs]
                acc = float(np.mean([(1 if s >= 0.5 else 0) == lbl for s in sc]))
                tbl[g] = {
                    "count": len(idxs),
                    "label": lbl,
                    "accuracy": round(acc, 4),
                    "mean_spoof_score": round(float(np.mean(sc)), 4),
                }
            return tbl

        rows_v2 = [
            _metrics_row("C2PA only", y_true_v2, s_c2pa),
            _metrics_row("dima806 solo", y_true_v2, s_dima),
            _metrics_row("signet_vit_modern solo", y_true_v2, s_modern),
            _metrics_row("CommunityForensics-DeepfakeDet-ViT solo", y_true_v2, s_cf),
            _metrics_row("CommunityForensics + signet_vit_modern", y_true_v2, s_cf_mod),
        ]
        md_v2 = _to_markdown(rows_v2)
        real_fpr_by_source = {
            "overall": round(float(np.mean([1 if s_cf_mod[i] >= 0.5 else 0 for i, y in enumerate(y_true_v2) if y == 0])), 4),
            "imagenet_cf_solo": _fpr_for("imagenet", s_cf),
            "docci_cf_solo": _fpr_for("docci", s_cf),
            "imagenet_cf_plus_modern": _fpr_for("imagenet", s_cf_mod),
            "docci_cf_plus_modern": _fpr_for("docci", s_cf_mod),
            "imagenet_modern_solo": _fpr_for("imagenet", s_modern),
            "docci_modern_solo": _fpr_for("docci", s_modern),
            "imagenet_dima_solo": _fpr_for("imagenet", s_dima),
            "docci_dima_solo": _fpr_for("docci", s_dima),
        }
        payload_v2 = {
            "samples": len(samples),
            "ml_mode": cfg.signet_ml_mode,
            "datasets": manifest_meta,
            "community_forensics": {
                "repo_id": COMMUNITY_FORENSICS_REPO_ID,
                "license": COMMUNITY_FORENSICS_LICENSE,
                "weights": "model.safetensors (FP32, num_labels=1, sigmoid=P(fake))",
                "missing_keys": cf_meta["missing_keys"],
                "unexpected_keys": cf_meta["unexpected_keys"],
            },
            "mean_latency_ms": {
                "dima806": round(float(np.mean(lat_dima)), 2),
                "signet_vit_modern": round(float(np.mean(lat_mod)), 2),
                "community_forensics": round(float(np.mean(lat_cf)), 2),
                "cf_plus_modern": round(float(np.mean(lat_cf) + np.mean(lat_mod)), 2),
            },
            "real_class_fpr": real_fpr_by_source,
            "results": rows_v2,
            "per_generator_cf_solo": _gen_table(s_cf),
            "per_generator_cf_plus_modern": _gen_table(s_cf_mod),
            "per_generator_modern_solo": _gen_table(s_modern),
        }
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(json.dumps(payload_v2, indent=2) + "\n", encoding="utf-8")
        args.output_md.write_text(md_v2, encoding="utf-8")
        print(md_v2, flush=True)
        return

    y_true: list[int] = []
    c2pa_scores: list[float] = []
    primary_ai_scores: list[float] = []
    dual_vit_scores: list[float] = []
    hybrid_scores: list[float] = []
    latencies_ms: list[float] = []
    gen_buckets: dict[str, dict[str, object]] = {}

    for idx, (path, label) in enumerate(samples, start=1):
        raw = path.read_bytes()
        mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
        t0 = time.perf_counter()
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
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        hybrid = 1.0 if c2pa_flag >= 1.0 else dual

        y_true.append(label)
        c2pa_scores.append(c2pa_flag)
        primary_ai_scores.append(float(prim))
        dual_vit_scores.append(float(dual))
        hybrid_scores.append(float(hybrid))

        rel = str(path.relative_to(args.dataset_dir))
        gen = manifest_models.get(rel, "real" if label == 0 else "unknown")
        bucket = gen_buckets.setdefault(gen, {"label": label, "scores": [], "correct": 0, "total": 0})
        bucket["scores"].append(float(hybrid))  # type: ignore[union-attr]
        bucket["total"] = int(bucket["total"]) + 1  # type: ignore[arg-type]
        if (1 if hybrid >= cfg.signet_ai_threshold else 0) == label:
            bucket["correct"] = int(bucket["correct"]) + 1  # type: ignore[arg-type]

        if idx % 20 == 0 or idx == len(samples):
            print(f"[{idx}/{len(samples)}] mean_latency_ms={np.mean(latencies_ms):.1f}", flush=True)

    rows = [
        _metrics_row("C2PA only", y_true, c2pa_scores),
        _metrics_row("AI only (primary ViT)", y_true, primary_ai_scores),
        _metrics_row("Dual-ViT Ensemble", y_true, dual_vit_scores),
        _metrics_row("Hybrid (C2PA + Dual-ViT)", y_true, hybrid_scores, threshold=cfg.signet_ai_threshold),
    ]
    real_scores = [s for y, s in zip(y_true, hybrid_scores) if y == 0]
    real_fpr = round(float(np.mean([1 if s >= cfg.signet_ai_threshold else 0 for s in real_scores])), 4) if real_scores else 0.0
    per_generator: dict[str, dict[str, object]] = {}
    for gen, b in sorted(gen_buckets.items()):
        total_g = int(b["total"])  # type: ignore[arg-type]
        correct_g = int(b["correct"])  # type: ignore[arg-type]
        sc_g = list(b["scores"])  # type: ignore[arg-type]
        per_generator[gen] = {
            "count": total_g,
            "label": int(b["label"]),  # type: ignore[arg-type]
            "accuracy": round(correct_g / max(1, total_g), 4),
            "mean_spoof_score": round(float(np.mean(sc_g)), 4) if sc_g else 0.0,
        }

    md = _to_markdown(rows)
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "samples": len(samples),
        "ml_mode": cfg.signet_ml_mode,
        "visual_backend": args.visual_backend,
        "datasets": manifest_meta,
        "real_class_fpr": real_fpr,
        "mean_latency_ms": round(float(np.mean(latencies_ms)), 2) if latencies_ms else 0.0,
        "results": rows,
        "per_generator": per_generator,
    }
    args.output_json.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    args.output_md.write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
