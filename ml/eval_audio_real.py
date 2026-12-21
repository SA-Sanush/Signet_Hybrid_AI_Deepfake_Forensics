"""Evaluate Signet's real-mode Wav2Vec 2.0 audio deepfake detector on a labeled holdout set.

Usage:
    SIGNET_ML_MODE=real backend/.venv/bin/python ml/eval_audio_real.py \
        --dataset-dir /path/to/audio_holdout \
        --output-json ml/reports/audio_real_eval.json

Expected folder layout:
    audio_holdout/
      real/   (.wav, .mp3, .flac, .ogg)
      fake/   (.wav, .mp3, .flac, .ogg)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
from sklearn.metrics import f1_score, roc_auc_score, roc_curve

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.config import get_settings  # noqa: E402
from app.services.audio_forensics import analyze_audio  # noqa: E402

AUDIO_EXTS = {".wav", ".mp3", ".flac", ".ogg"}


def compute_eer(y_true: list[int], y_scores: list[float]) -> float:
    fpr, tpr, _ = roc_curve(y_true, y_scores)
    fnr = 1.0 - tpr
    idx = int(np.nanargmin(np.abs(fnr - fpr)))
    return float((fpr[idx] + fnr[idx]) / 2.0)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate real-mode Wav2Vec 2.0 audio detector.")
    parser.add_argument("--dataset-dir", type=Path, required=True, help="Folder with real/ and fake/ audio subfolders.")
    parser.add_argument("--model-name", type=str, default=None, help="Override SIGNET_AUDIO_MODEL_ID.")
    parser.add_argument("--audio-backend", choices=("wav2vec2", "xlsr_wild"), default="wav2vec2")
    parser.add_argument("--ml-mode", choices=("light", "real"), default="real")
    parser.add_argument("--output-json", type=Path, default=Path("ml/reports/audio_real_eval.json"))
    args = parser.parse_args()

    real_dir = args.dataset_dir / "real"
    fake_dir = args.dataset_dir / "fake"
    if not real_dir.is_dir() or not fake_dir.is_dir():
        raise FileNotFoundError(f"Expected 'real/' and 'fake/' folders inside {args.dataset_dir}")

    settings = get_settings()
    model_name = args.model_name or settings.effective_audio_model_id

    samples: list[tuple[Path, int]] = []
    for p in sorted(real_dir.rglob("*")):
        if p.suffix.lower() in AUDIO_EXTS:
            samples.append((p, 0))
    for p in sorted(fake_dir.rglob("*")):
        if p.suffix.lower() in AUDIO_EXTS:
            samples.append((p, 1))

    if len(samples) < 2:
        raise ValueError(f"Need at least 2 audio files (found {len(samples)}).")

    y_true: list[int] = []
    y_scores: list[float] = []
    latencies_ms: list[float] = []

    for path, label in samples:
        raw = path.read_bytes()
        t0 = time.perf_counter()
        res = analyze_audio(
            raw,
            ml_mode=args.ml_mode,
            model_name=model_name,
            audio_backend=args.audio_backend,
            xlsr_threshold=settings.signet_xlsr_threshold,
        )
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        y_true.append(label)
        y_scores.append(float(res["overall_spoof_score"]))

    auc = float(roc_auc_score(y_true, y_scores)) if len(set(y_true)) > 1 else 0.5
    preds = [1 if s >= 0.5 else 0 for s in y_scores]
    f1 = float(f1_score(y_true, preds, zero_division=0))
    eer = compute_eer(y_true, y_scores) if len(set(y_true)) > 1 else 0.5

    summary = {
        "ml_mode": args.ml_mode,
        "audio_model": model_name if args.ml_mode == "real" else "wav2vec2-dsp-light-v1",
        "samples_evaluated": len(samples),
        "roc_auc": round(auc, 4),
        "f1_score": round(f1, 4),
        "eer": round(eer, 4),
        "mean_latency_ms": round(float(np.mean(latencies_ms)), 2),
    }

    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
