"""Evaluate Signet's real-mode audio deepfake detector on a labeled holdout set.

Usage:
    # Balanced stratified 240-clip CPU eval (production-faithful sliding mode)
    SIGNET_ML_MODE=real backend/.venv/bin/python -u ml/eval_audio_real.py \
        --dataset-dir ml/data/audio_holdout \
        --stratified-per-engine 20 \
        --seed 42 \
        --eval-mode sliding \
        --output-json ml/reports/audio_eval_gustking_strat240.json

    # Full GPU batched sweep (Colab / Kaggle T4)
    SIGNET_ML_MODE=real python -u ml/eval_audio_real.py \
        --dataset-dir ml/data/audio_holdout \
        --eval-mode full-clip \
        --batch-size 16 \
        --output-json ml/reports/audio_eval_gustking_full.json
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.metrics import f1_score, roc_auc_score, roc_curve

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.config import get_settings  # noqa: E402
from app.services.audio_forensics import (  # noqa: E402
    TARGET_SR,
    analyze_audio,
    decode_audio_16k_mono,
    resolve_fake_label_index,
)

AUDIO_EXTS = {".wav", ".mp3", ".flac", ".ogg"}
TTS_PREFIX_MAP: dict[str, str] = {
    "el": "elevenlabs",
    "po": "amazon_polly",
    "hu": "hume_ai",
    "sp": "speechify",
    "lv": "luvvoice",
    "hg": "huggingface_kokoro",
    "yt": "youtube_real",
}


def compute_eer(y_true: list[int], y_scores: list[float]) -> float:
    fpr, tpr, _ = roc_curve(y_true, y_scores)
    fnr = 1.0 - tpr
    idx = int(np.nanargmin(np.abs(fnr - fpr)))
    return float((fpr[idx] + fnr[idx]) / 2.0)


def _infer_engine_from_filename(path: Path) -> str:
    prefix = path.stem.lower().split("_", 1)[0]
    return TTS_PREFIX_MAP.get(prefix, "unknown")


def _load_manifest_engines(dataset_dir: Path) -> dict[str, str]:
    manifest_path = dataset_dir / "manifest.json"
    if not manifest_path.is_file():
        return {}
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        return {
            str(entry["path"]): str(entry.get("tts_engine", "unknown"))
            for entry in data.get("samples", [])
            if isinstance(entry, dict) and entry.get("path")
        }
    except Exception:
        return {}


def _fmt_duration(seconds: float) -> str:
    sec = max(0, int(round(seconds)))
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}h{m:02d}m{s:02d}s"
    return f"{m}m{s:02d}s"


def _select_samples(
    dataset_dir: Path,
    manifest_engines: dict[str, str],
    stratified_per_engine: int | None,
    seed: int,
) -> tuple[list[tuple[Path, int, str, str]], str]:
    """Return list of (abs_path, label, rel_path, tts_engine) and sample_strategy."""
    real_dir = dataset_dir / "real"
    fake_dir = dataset_dir / "fake"
    if not real_dir.is_dir() or not fake_dir.is_dir():
        raise FileNotFoundError(f"Expected 'real/' and 'fake/' folders inside {dataset_dir}")

    all_real: list[tuple[Path, int, str, str]] = []
    all_fake: list[tuple[Path, int, str, str]] = []
    for p in sorted(real_dir.rglob("*")):
        if p.suffix.lower() in AUDIO_EXTS:
            rel = str(p.relative_to(dataset_dir))
            eng = manifest_engines.get(rel) or _infer_engine_from_filename(p)
            all_real.append((p, 0, rel, eng))
    for p in sorted(fake_dir.rglob("*")):
        if p.suffix.lower() in AUDIO_EXTS:
            rel = str(p.relative_to(dataset_dir))
            eng = manifest_engines.get(rel) or _infer_engine_from_filename(p)
            all_fake.append((p, 1, rel, eng))

    if not stratified_per_engine or stratified_per_engine <= 0:
        return all_real + all_fake, "full"

    rng = random.Random(seed)
    by_engine: dict[str, list[tuple[Path, int, str, str]]] = {}
    for item in all_fake:
        by_engine.setdefault(item[3], []).append(item)

    selected_fake: list[tuple[Path, int, str, str]] = []
    for eng in sorted(by_engine):
        pool = list(by_engine[eng])
        rng.shuffle(pool)
        take = min(stratified_per_engine, len(pool))
        selected_fake.extend(pool[:take])

    real_target = min(len(selected_fake), len(all_real))
    real_pool = list(all_real)
    rng.shuffle(real_pool)
    selected_real = real_pool[:real_target]

    selected = sorted(selected_real + selected_fake, key=lambda x: x[2])
    return selected, "stratified_per_engine"


def _load_checkpoint(ckpt_path: Path) -> dict[str, dict[str, Any]]:
    done: dict[str, dict[str, Any]] = {}
    if not ckpt_path.is_file():
        return done
    for line in ckpt_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
            if "path" in rec and "score" in rec:
                done[str(rec["path"])] = rec
        except json.JSONDecodeError:
            continue
    return done


def _score_full_clip_batch(
    waveforms: list[np.ndarray],
    extractor: Any,
    model: Any,
    torch_mod: Any,
    device: str,
    fake_idx: int,
    use_fp16: bool,
) -> list[float]:
    inputs = extractor(waveforms, sampling_rate=TARGET_SR, return_tensors="pt", padding=True)
    inputs = {k: v.to(device) for k, v in inputs.items()}
    with torch_mod.no_grad():
        if use_fp16 and device.startswith("cuda"):
            with torch_mod.autocast(device_type="cuda", dtype=torch_mod.float16):
                logits = model(**inputs).logits
        else:
            logits = model(**inputs).logits
        probs = torch_mod.softmax(logits.float(), dim=-1)[:, fake_idx].cpu().numpy()
    return [round(float(np.clip(p, 0.0, 1.0)), 4) for p in probs]


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate real-mode audio deepfake detector.")
    parser.add_argument("--dataset-dir", type=Path, required=True, help="Folder with real/ and fake/ audio subfolders.")
    parser.add_argument("--model-name", type=str, default=None, help="Override SIGNET_AUDIO_MODEL_ID.")
    parser.add_argument("--audio-backend", choices=("wav2vec2", "xlsr_wild"), default="wav2vec2")
    parser.add_argument("--ml-mode", choices=("light", "real"), default="real")
    parser.add_argument("--eval-mode", choices=("sliding", "full-clip"), default="sliding")
    parser.add_argument("--stratified-per-engine", type=int, default=0, help="If >0, sample K clips per fake TTS engine + K*num_engines real clips.")
    parser.add_argument("--clip-list-from", type=Path, default=None, help="Load exact selected_clip_paths from an existing eval JSON for paired comparison.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--batch-size", type=int, default=1, help="Batch size for full-clip mode (useful on GPU).")
    parser.add_argument("--resume", action="store_true", help="Resume from existing JSONL checkpoint.")
    parser.add_argument("--checkpoint-jsonl", type=Path, default=None, help="Optional explicit checkpoint JSONL path.")
    parser.add_argument("--output-json", type=Path, default=Path("ml/reports/audio_real_eval.json"))
    args = parser.parse_args()

    settings = get_settings()
    model_name = args.model_name or settings.effective_audio_model_id
    manifest_engines = _load_manifest_engines(args.dataset_dir)
    if args.clip_list_from is not None:
        ref = json.loads(args.clip_list_from.read_text(encoding="utf-8"))
        rel_list = list(ref["selected_clip_paths"])
        samples = []
        for rel in rel_list:
            abs_p = args.dataset_dir / rel
            label = 1 if str(rel).startswith("fake/") else 0
            eng = manifest_engines.get(rel) or _infer_engine_from_filename(abs_p)
            samples.append((abs_p, label, rel, eng))
        sample_strategy = f"paired_from:{args.clip_list_from.name}"
    else:
        samples, sample_strategy = _select_samples(
            args.dataset_dir,
            manifest_engines,
            stratified_per_engine=args.stratified_per_engine or None,
            seed=args.seed,
        )
    if len(samples) < 2:
        raise ValueError(f"Need at least 2 audio files (found {len(samples)}).")

    ckpt_path = args.checkpoint_jsonl or args.output_json.with_suffix(".checkpoint.jsonl")
    ckpt_path.parent.mkdir(parents=True, exist_ok=True)
    completed: dict[str, dict[str, Any]] = _load_checkpoint(ckpt_path) if args.resume else {}
    if not args.resume and ckpt_path.exists():
        ckpt_path.unlink()

    pending = [s for s in samples if s[2] not in completed]
    total = len(samples)
    print(
        f"Starting eval: model={model_name} ml_mode={args.ml_mode} eval_mode={args.eval_mode} "
        f"strategy={sample_strategy} seed={args.seed} total={total} resumed={len(completed)} pending={len(pending)}",
        flush=True,
    )

    # Optional lazy loader for full-clip batched inference (with CUDA fp16 when available)
    fc_state: tuple[Any, Any, Any, str, int, bool] | None = None
    extra_meta: dict[str, Any] = {}
    if args.audio_backend == "xlsr_wild" and args.ml_mode == "real":
        from app.services.audio_forensics import (
            XLSR_WILD_LICENSE,
            XLSR_WILD_REPO_ID,
            XLSR_WILD_REVISION,
            _load_xlsr_wild_model,
        )

        _m, _t, _d, load_meta = _load_xlsr_wild_model()
        model_name = f"{XLSR_WILD_REPO_ID}@{XLSR_WILD_REVISION[:7]}"
        extra_meta = {
            "license": XLSR_WILD_LICENSE,
            "revision": XLSR_WILD_REVISION,
            "missing_keys": load_meta["missing_keys"],
            "unexpected_keys": load_meta["unexpected_keys"],
            "missing_keys_count": len(load_meta["missing_keys"]),
            "unexpected_keys_count": len(load_meta["unexpected_keys"]),
        }
        print(
            f"Loaded xlsr_wild revision={XLSR_WILD_REVISION} "
            f"missing_keys={len(load_meta['missing_keys'])} unexpected_keys={len(load_meta['unexpected_keys'])}",
            flush=True,
        )
    elif args.eval_mode == "full-clip" and args.ml_mode == "real" and pending:
        import torch
        from transformers import AutoFeatureExtractor, AutoModelForAudioClassification

        device = "cuda" if torch.cuda.is_available() else "cpu"
        use_fp16 = device.startswith("cuda")
        extractor = AutoFeatureExtractor.from_pretrained(model_name)
        model = AutoModelForAudioClassification.from_pretrained(model_name).to(device)
        model.eval()
        fake_idx = resolve_fake_label_index(getattr(model.config, "id2label", None) or {})
        fc_state = (extractor, model, torch, device, fake_idx, use_fp16)
        print(
            f"Loaded full-clip model on device={device} fp16={use_fp16} "
            f"id2label={model.config.id2label} fake_idx={fake_idx}",
            flush=True,
        )

    t_start = time.perf_counter()
    new_latencies: list[float] = []
    batch_size = max(1, args.batch_size if args.eval_mode == "full-clip" else 1)

    if args.audio_backend == "xlsr_wild" and args.eval_mode == "full-clip" and args.ml_mode == "real":
        from app.services.audio_forensics import _xlsr_wild_score_chunk

        def _score_one_xlsr(raw: bytes) -> float:
            wav = decode_audio_16k_mono(raw)
            return _xlsr_wild_score_chunk(wav)
    else:
        _score_one_xlsr = None

    with ckpt_path.open("a", encoding="utf-8") as ckpt_fh:
        for b_start in range(0, len(pending), batch_size):
            batch = pending[b_start : b_start + batch_size]
            if fc_state is not None:
                extractor, model, torch_mod, device, fake_idx, use_fp16 = fc_state
                t0 = time.perf_counter()
                waves = [decode_audio_16k_mono(item[0].read_bytes()) for item in batch]
                scores = _score_full_clip_batch(waves, extractor, model, torch_mod, device, fake_idx, use_fp16)
                per_ms = ((time.perf_counter() - t0) * 1000.0) / len(batch)
                batch_results = list(zip(scores, [per_ms] * len(batch)))
            elif _score_one_xlsr is not None:
                batch_results = []
                for path, _lbl, _rel, _eng in batch:
                    raw = path.read_bytes()
                    t0 = time.perf_counter()
                    score = _score_one_xlsr(raw)
                    dt_ms = (time.perf_counter() - t0) * 1000.0
                    batch_results.append((score, dt_ms))
            else:
                batch_results = []
                for path, _lbl, _rel, _eng in batch:
                    raw = path.read_bytes()
                    t0 = time.perf_counter()
                    res = analyze_audio(
                        raw,
                        ml_mode=args.ml_mode,
                        model_name=model_name,
                        audio_backend=args.audio_backend,
                        xlsr_threshold=settings.signet_xlsr_threshold,
                    )
                    dt_ms = (time.perf_counter() - t0) * 1000.0
                    batch_results.append((float(res["overall_spoof_score"]), dt_ms))

            for (path, label, rel, engine), (score, dt_ms) in zip(batch, batch_results):
                rec = {
                    "path": rel,
                    "label": label,
                    "tts_engine": engine,
                    "score": round(score, 4),
                    "latency_ms": round(dt_ms, 2),
                }
                completed[rel] = rec
                new_latencies.append(dt_ms)
                ckpt_fh.write(json.dumps(rec) + "\n")
            ckpt_fh.flush()

            done_n = len(completed)
            elapsed = time.perf_counter() - t_start
            mean_ms = float(np.mean(new_latencies)) if new_latencies else 0.0
            remaining = total - done_n
            rate = len(new_latencies) / max(elapsed, 1e-6)
            eta_s = remaining / max(rate, 1e-6)
            if done_n == total or done_n % 5 == 0 or done_n == len(batch):
                print(
                    f"[{done_n}/{total}] elapsed={_fmt_duration(elapsed)} eta={_fmt_duration(eta_s)} "
                    f"mean_latency_ms={mean_ms:.1f} last={batch[-1][3]}:{batch_results[-1][0]:.4f}",
                    flush=True,
                )

    y_true: list[int] = []
    y_scores: list[float] = []
    all_latencies: list[float] = []
    engine_buckets: dict[str, dict[str, Any]] = {}
    selected_paths: list[str] = []

    for _path, label, rel, engine in samples:
        rec = completed[rel]
        score = float(rec["score"])
        selected_paths.append(rel)
        y_true.append(label)
        y_scores.append(score)
        all_latencies.append(float(rec["latency_ms"]))

        bucket = engine_buckets.setdefault(engine, {"label": label, "scores": [], "correct": 0, "total": 0})
        bucket["scores"].append(score)
        bucket["total"] += 1
        if (1 if score >= 0.5 else 0) == label:
            bucket["correct"] += 1

    auc = float(roc_auc_score(y_true, y_scores)) if len(set(y_true)) > 1 else 0.5
    preds = [1 if s >= 0.5 else 0 for s in y_scores]
    f1 = float(f1_score(y_true, preds, zero_division=0))
    eer = compute_eer(y_true, y_scores) if len(set(y_true)) > 1 else 0.5

    per_tts_engine: dict[str, dict[str, float | int]] = {}
    for engine, b in sorted(engine_buckets.items()):
        sc = b["scores"]
        eng_total = int(b["total"])
        eng_correct = int(b["correct"])
        per_tts_engine[engine] = {
            "count": eng_total,
            "accuracy": round(eng_correct / max(1, eng_total), 4),
            "mean_spoof_score": round(float(np.mean(sc)), 4) if sc else 0.0,
        }

    summary = {
        "ml_mode": args.ml_mode,
        "eval_mode": args.eval_mode,
        "audio_backend": args.audio_backend,
        "audio_model": model_name if args.ml_mode == "real" else "wav2vec2-dsp-light-v1",
        "sample_strategy": sample_strategy,
        "stratified_per_engine": args.stratified_per_engine if sample_strategy == "stratified_per_engine" else None,
        "seed": args.seed,
        "samples_evaluated": len(samples),
        "roc_auc": round(auc, 4),
        "f1_score": round(f1, 4),
        "eer": round(eer, 4),
        "mean_latency_ms": round(float(np.mean(all_latencies)), 2),
        "per_tts_engine": per_tts_engine,
        "selected_clip_paths": selected_paths,
        **extra_meta,
    }

    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    # Print concise summary without dumping all 240 paths to stdout
    print_summary = {k: v for k, v in summary.items() if k != "selected_clip_paths"}
    print_summary["selected_clip_count"] = len(selected_paths)
    print(json.dumps(print_summary, indent=2), flush=True)


if __name__ == "__main__":
    main()
