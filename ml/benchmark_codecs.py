"""
Signet Codec Compression Robustness Benchmark & Editorial Chart Generator.

Usage:
    SIGNET_ML_MODE=light backend/.venv/bin/python ml/benchmark_codecs.py --generate-synthetic-demo
    SIGNET_ML_MODE=real  backend/.venv/bin/python ml/benchmark_codecs.py --dataset-dir /path/to/data
"""

from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import soundfile as sf
from PIL import Image
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings
from app.services.audio_forensics import analyze_audio
from app.services.crypto_vault import compute_sha256, inspect_c2pa_manifest
from app.services.visual_forensics import analyze_visual

# Editorial Daylight Palette (TasteSkill + GEMINI.md)
PALETTE = {
    "canvas": "#F7F4EE",
    "surface": "#EFECE4",
    "paper": "#FCFBF8",
    "stone": "#DCD5C8",
    "ink": "#181715",
    "bronze": "#9C5236",
    "slate": "#284B5A",
    "muted": "#7A746A",
    "sage": "#345E4E",
    "crimson": "#8F3434",
}

REPORTS_DIR = ROOT_DIR / "ml" / "reports"
OUTPUT_JSON_PATH = BACKEND_DIR / "app" / "data" / "benchmark_results.json"
FFMPEG_TIMEOUT_SEC = 20


def _compute_eer(y_true: np.ndarray, y_score: np.ndarray) -> float:
    if len(np.unique(y_true)) < 2:
        return 0.0
    fpr, tpr, _ = roc_curve(y_true, y_score, pos_label=1)
    fnr = 1.0 - tpr
    idx = int(np.nanargmin(np.abs(fnr - fpr)))
    return float((fpr[idx] + fnr[idx]) / 2.0)


def _compute_metrics(y_true: list[int], y_score: list[float], threshold: float = 0.5) -> dict[str, Any]:
    yt = np.asarray(y_true, dtype=int)
    ys = np.asarray(y_score, dtype=float)
    yp = (ys >= threshold).astype(int)

    auroc = float(roc_auc_score(yt, ys)) if len(np.unique(yt)) > 1 else 0.5
    eer = _compute_eer(yt, ys)
    fpr, tpr, _ = roc_curve(yt, ys, pos_label=1) if len(np.unique(yt)) > 1 else ([0.0, 1.0], [0.0, 1.0], None)

    return {
        "accuracy": round(float(accuracy_score(yt, yp)), 4),
        "precision": round(float(precision_score(yt, yp, zero_division=0)), 4),
        "recall": round(float(recall_score(yt, yp, zero_division=0)), 4),
        "f1_score": round(float(f1_score(yt, yp, zero_division=0)), 4),
        "roc_auc": round(auroc, 4),
        "eer": round(eer, 4),
        "confusion_matrix": confusion_matrix(yt, yp, labels=[0, 1]).tolist(),
        "roc_curve": {
            "fpr": [round(float(x), 4) for x in fpr],
            "tpr": [round(float(x), 4) for x in tpr],
        },
    }


def _generate_synthetic_dataset(base_dir: Path, n_per_class: int = 12) -> tuple[list[tuple[bytes, int]], list[tuple[bytes, int]]]:
    """Generate balanced real vs. synthetic-artifact audio (WAV) and image (PNG) samples."""
    rng = np.random.default_rng(42)
    sr = 16_000
    duration_sec = 2.5
    t = np.linspace(0.0, duration_sec, int(sr * duration_sec), endpoint=False, dtype=np.float32)

    audio_samples: list[tuple[bytes, int]] = []
    for i in range(n_per_class):
        # Genuine: multi-harmonic speech-like formants + natural amplitude envelope + micro-variance
        f0 = 120.0 + i * 9.0
        env = 0.5 + 0.45 * np.sin(2.0 * np.pi * 2.2 * t + i * 0.3)
        sig = (
            0.40 * np.sin(2.0 * np.pi * f0 * t)
            + 0.25 * np.sin(2.0 * np.pi * (2.5 * f0) * t)
            + 0.15 * np.sin(2.0 * np.pi * (5.2 * f0) * t)
            + 0.08 * np.sin(2.0 * np.pi * 5200.0 * t)
            + 0.03 * rng.normal(0.0, 1.0, size=t.size)
        ) * env
        sig = np.clip(sig, -0.95, 0.95).astype(np.float32)
        buf = io.BytesIO()
        sf.write(buf, sig, sr, format="WAV", subtype="PCM_16")
        audio_samples.append((buf.getvalue(), 0))

        # Synthetic: robotic flat-RMS vocoder tone with high-frequency brick-wall truncation
        syn = 0.35 * np.sin(2.0 * np.pi * 220.0 * t) + 0.25 * rng.uniform(-0.15, 0.15, size=t.size)
        # Apply simple moving-average low-pass to simulate neural vocoder HF roll-off
        kernel = np.ones(7, dtype=np.float32) / 7.0
        syn = np.convolve(syn, kernel, mode="same")
        syn = np.clip(syn, -0.95, 0.95).astype(np.float32)
        buf_syn = io.BytesIO()
        sf.write(buf_syn, syn, sr, format="WAV", subtype="PCM_16")
        audio_samples.append((buf_syn.getvalue(), 1))

    visual_samples: list[tuple[bytes, int]] = []
    for i in range(n_per_class):
        # Genuine: smooth natural gradient
        xx, yy = np.meshgrid(np.linspace(0, 1, 128), np.linspace(0, 1, 128))
        base = np.stack(
            [
                np.clip(80 + 110 * xx + 20 * np.sin(i + yy * 3.0), 0, 255),
                np.clip(90 + 95 * yy + 15 * np.cos(i + xx * 2.5), 0, 255),
                np.clip(100 + 60 * (xx + yy) * 0.5, 0, 255),
            ],
            axis=-1,
        ).astype(np.uint8)
        buf_real = io.BytesIO()
        Image.fromarray(base, mode="RGB").save(buf_real, format="PNG")
        visual_samples.append((buf_real.getvalue(), 0))

        # Synthetic: checkerboard GAN upsampling artifacts + sharp pasted patch
        syn_img = base.copy()
        checker = ((np.arange(128)[:, None] + np.arange(128)[None, :]) % 2) * 42
        syn_img[:, :, 0] = np.clip(syn_img[:, :, 0].astype(int) + checker - 21, 0, 255).astype(np.uint8)
        syn_img[32:96, 32:96, 1] = np.clip(syn_img[32:96, 32:96, 1].astype(int) + 55, 0, 255).astype(np.uint8)
        buf_fake = io.BytesIO()
        Image.fromarray(syn_img, mode="RGB").save(buf_fake, format="PNG")
        visual_samples.append((buf_fake.getvalue(), 1))

    (base_dir / "audio_real_count.txt").write_text(str(n_per_class), encoding="utf-8")
    return audio_samples, visual_samples


def _load_dataset_dir(dataset_dir: Path) -> tuple[list[tuple[bytes, int]], list[tuple[bytes, int]]]:
    audio_samples: list[tuple[bytes, int]] = []
    visual_samples: list[tuple[bytes, int]] = []
    for label_name, label_val in (("real", 0), ("fake", 1)):
        sub = dataset_dir / label_name
        if not sub.exists():
            continue
        for p in sorted(sub.rglob("*")):
            ext = p.suffix.lower()
            if ext in {".wav", ".flac", ".mp3", ".ogg"}:
                audio_samples.append((p.read_bytes(), label_val))
            elif ext in {".png", ".jpg", ".jpeg", ".webp"}:
                visual_samples.append((p.read_bytes(), label_val))
    return audio_samples, visual_samples


def _transcode_audio_ffmpeg(wav_bytes: bytes, codec_args: list[str], out_ext: str) -> bytes:
    in_path: str | None = None
    out_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f_in:
            f_in.write(wav_bytes)
            in_path = f_in.name
        with tempfile.NamedTemporaryFile(suffix=out_ext, delete=False) as f_out:
            out_path = f_out.name

        cmd = ["ffmpeg", "-y", "-v", "error", "-i", in_path, *codec_args, out_path]
        proc = subprocess.run(cmd, capture_output=True, shell=False, timeout=FFMPEG_TIMEOUT_SEC, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg transcode failed: {proc.stderr.decode(errors='ignore')}")
        return Path(out_path).read_bytes()
    finally:
        for p in (in_path, out_path):
            if p and os.path.exists(p):
                try:
                    os.unlink(p)
                except OSError:
                    pass


def _reencode_jpeg(img_bytes: bytes, quality: int) -> bytes:
    with Image.open(io.BytesIO(img_bytes)) as img:
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=quality)
        return buf.getvalue()


def _style_axis(ax: plt.Axes) -> None:
    ax.set_facecolor(PALETTE["paper"])
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(PALETTE["stone"])
    ax.spines["bottom"].set_color(PALETTE["stone"])
    ax.tick_params(colors=PALETTE["ink"], labelsize=9)
    ax.grid(True, linestyle="--", linewidth=0.6, color=PALETTE["stone"], alpha=0.8)
    ax.set_axisbelow(True)


def _generate_charts(results: list[dict[str, Any]], tamper_suite: dict[str, Any]) -> list[dict[str, str]]:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update(
        {
            "figure.facecolor": PALETTE["canvas"],
            "axes.edgecolor": PALETTE["stone"],
            "axes.labelcolor": PALETTE["ink"],
            "text.color": PALETTE["ink"],
            "font.family": "DejaVu Serif",
        }
    )

    audio_rows = [r for r in results if r["modality"] == "audio"]
    visual_rows = [r for r in results if r["modality"] == "visual"]

    # 1. codec_degradation_curves.png
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.5, 5.2), dpi=300)
    fig.patch.set_facecolor(PALETTE["canvas"])

    for ax, rows, title in (
        (ax1, audio_rows, "Audio Compression Sweep (WAV -> Opus 24k)"),
        (ax2, visual_rows, "Visual Compression Sweep (PNG -> JPEG Q25)"),
    ):
        _style_axis(ax)
        labels = [r["label"] for r in rows]
        x = np.arange(len(labels))
        aurocs = [r["roc_auc"] for r in rows]
        f1s = [r["f1_score"] for r in rows]

        ax.plot(x, aurocs, marker="o", linewidth=2.4, color=PALETTE["bronze"], label="ROC-AUC")
        ax.plot(x, f1s, marker="s", linewidth=2.0, linestyle="--", color=PALETTE["slate"], label="F1-Score")

        for xi, au in zip(x, aurocs):
            ax.annotate(f"{au:.2f}", (xi, au), textcoords="offset points", xytext=(0, 8), va="bottom", ha="center", fontsize=8, color=PALETTE["bronze"], fontweight="bold")
        for xi, f1 in zip(x, f1s):
            offset_y = 8 if f1 < 0.15 else -14
            va_mode = "bottom" if f1 < 0.15 else "top"
            ax.annotate(f"{f1:.2f}", (xi, f1), textcoords="offset points", xytext=(0, offset_y), va=va_mode, ha="center", fontsize=8, color=PALETTE["slate"])

        ax.set_xticks(x)
        ax.set_xticklabels(labels, rotation=15, ha="right")
        ax.set_ylim(-0.05, 1.15)
        ax.set_ylabel("Score (0.0 - 1.0)")
        ax.set_title(title, fontsize=11, fontweight="bold", pad=12)
        ax.legend(frameon=True, facecolor=PALETTE["paper"], edgecolor=PALETTE["stone"], fontsize=8.5, loc="lower left")

    fig.suptitle("Signet Multimodal Reliability Across Lossy Social-Media Codecs", fontsize=13.5, fontweight="bold", y=0.98)
    fig.tight_layout(rect=[0, 0, 1, 0.93])
    p1 = REPORTS_DIR / "codec_degradation_curves.png"
    fig.savefig(p1, dpi=300, facecolor=PALETTE["canvas"])
    plt.close(fig)

    # 2. roc_and_eer_summary.png
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.5, 5.2), dpi=300)
    fig.patch.set_facecolor(PALETTE["canvas"])

    _style_axis(ax1)
    line_colors = [PALETTE["bronze"], PALETTE["slate"], PALETTE["sage"], PALETTE["crimson"]]
    for idx, r in enumerate(audio_rows[:4]):
        roc = r["roc_curve"]
        ax1.plot(roc["fpr"], roc["tpr"], linewidth=2.0, color=line_colors[idx % len(line_colors)], label=f"{r['label']} (AUC={r['roc_auc']:.2f})")
    ax1.plot([0, 1], [0, 1], linestyle=":", color=PALETTE["muted"], linewidth=1.2, label="Random Baseline")
    ax1.set_xlabel("False Positive Rate")
    ax1.set_ylabel("True Positive Rate")
    ax1.set_title("Audio ROC Curves by Codec", fontsize=11, fontweight="bold", pad=12)
    ax1.legend(frameon=True, facecolor=PALETTE["paper"], edgecolor=PALETTE["stone"], fontsize=8, loc="lower right")

    _style_axis(ax2)
    all_labels = [r["label"] for r in results]
    eers = [r["eer"] for r in results]
    f1s = [r["f1_score"] for r in results]
    x = np.arange(len(all_labels))
    w = 0.36
    ax2.bar(x - w / 2, f1s, width=w, color=PALETTE["slate"], label="F1-Score (higher better)")
    ax2.bar(x + w / 2, eers, width=w, color=PALETTE["crimson"], label="EER (lower better)")
    ax2.set_xticks(x)
    ax2.set_xticklabels(all_labels, rotation=25, ha="right", fontsize=8)
    ax2.set_ylim(0.0, 1.12)
    ax2.set_ylabel("Rate / Score")
    ax2.set_title("F1-Score vs. Equal Error Rate (EER)", fontsize=11, fontweight="bold", pad=12)
    ax2.legend(frameon=True, facecolor=PALETTE["paper"], edgecolor=PALETTE["stone"], fontsize=8.5, loc="upper right")

    fig.suptitle("Signet Discrimination & Equal Error Rate Summary", fontsize=13.5, fontweight="bold", y=0.98)
    fig.tight_layout(rect=[0, 0, 1, 0.93])
    p2 = REPORTS_DIR / "roc_and_eer_summary.png"
    fig.savefig(p2, dpi=300, facecolor=PALETTE["canvas"])
    plt.close(fig)

    # 3. hybrid_tamper_matrix.png
    fig, ax = plt.subplots(figsize=(9.5, 5.2), dpi=300)
    fig.patch.set_facecolor(PALETTE["canvas"])
    _style_axis(ax)

    categories = ["1-Byte Tail Tamper\nCatch Rate", "Stripped Metadata\nDeepfake Catch Rate"]
    c2pa_only = [tamper_suite["c2pa_only_tamper_catch_rate"], tamper_suite["c2pa_only_stripped_catch_rate"]]
    ai_only = [tamper_suite["ai_only_tamper_catch_rate"], tamper_suite["ai_only_stripped_catch_rate"]]
    hybrid = [tamper_suite["signet_hybrid_tamper_catch_rate"], tamper_suite["signet_hybrid_stripped_catch_rate"]]

    x = np.arange(len(categories))
    bw = 0.24
    b1 = ax.bar(x - bw, c2pa_only, width=bw, color=PALETTE["muted"], label="Metadata-Only (C2PA)")
    b2 = ax.bar(x, ai_only, width=bw, color=PALETTE["slate"], label="Standalone AI Detector")
    b3 = ax.bar(x + bw, hybrid, width=bw, color=PALETTE["bronze"], label="Signet Hybrid (AI + On-Chain Hash)")

    for bars in (b1, b2, b3):
        for bar in bars:
            h = bar.get_height()
            ax.annotate(f"{h * 100:.0f}%", (bar.get_x() + bar.get_width() / 2, h), textcoords="offset points", xytext=(0, 5), ha="center", fontsize=8.5, fontweight="bold")

    ax.set_xticks(x)
    ax.set_xticklabels(categories, fontsize=10)
    ax.set_ylim(0.0, 1.18)
    ax.set_ylabel("Detection Rate (0.0 - 1.0)")
    ax.set_title("Baseline Comparison: 1-Byte Tamper & Stripped-Metadata Resilience", fontsize=12, fontweight="bold", pad=28)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01), ncol=3, frameon=False, fontsize=8.8)

    fig.tight_layout()
    p3 = REPORTS_DIR / "hybrid_tamper_matrix.png"
    fig.savefig(p3, dpi=300, facecolor=PALETTE["canvas"])
    plt.close(fig)

    return [
        {"id": "codec-degradation-curves", "title": "Audio & Visual Codec Degradation Curves", "url": "/static/benchmarks/codec_degradation_curves.png"},
        {"id": "roc-and-eer-summary", "title": "ROC Curves & Equal Error Rate Summary", "url": "/static/benchmarks/roc_and_eer_summary.png"},
        {"id": "hybrid-tamper-matrix", "title": "Hybrid 1-Byte Tamper & Stripped Metadata Matrix", "url": "/static/benchmarks/hybrid_tamper_matrix.png"},
    ]


def format_codec_label(codec: str, bitrate_kbps: int) -> str:
    """Format codec identifiers cleanly without duplicated quality suffixes."""
    c = codec.strip().lower()
    if c == "wav":
        return "WAV (Lossless)"
    if c == "png":
        return "PNG (Lossless)"
    if c.startswith("jpeg-q"):
        q = c.removeprefix("jpeg-q")
        return f"JPEG Q{q}"
    if c == "jpeg":
        return f"JPEG Q{bitrate_kbps}"
    if c == "mp3":
        return f"MP3 {bitrate_kbps}k"
    if c == "opus":
        return f"Opus {bitrate_kbps}k"
    return f"{codec.upper()} ({bitrate_kbps})"


def run_benchmark(dataset_dir: Path | None, generate_demo: bool) -> dict[str, Any]:
    settings = get_settings()
    ml_mode = settings.signet_ml_mode

    with tempfile.TemporaryDirectory() as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        if generate_demo or dataset_dir is None:
            audio_samples, visual_samples = _generate_synthetic_dataset(tmp_dir, n_per_class=12)
        else:
            audio_samples, visual_samples = _load_dataset_dir(dataset_dir)

        results: list[dict[str, Any]] = []
        clean_audio_scores: list[int] = []
        clean_visual_scores: list[int] = []

        # Audio sweep
        audio_transforms = [
            ("wav", 256, "Clean WAV", lambda b: b),
            ("mp3", 128, "MP3 128k", lambda b: _transcode_audio_ffmpeg(b, ["-codec:a", "libmp3lame", "-b:a", "128k"], ".mp3")),
            ("mp3", 64, "MP3 64k", lambda b: _transcode_audio_ffmpeg(b, ["-codec:a", "libmp3lame", "-b:a", "64k"], ".mp3")),
            ("opus", 24, "Opus 24k", lambda b: _transcode_audio_ffmpeg(b, ["-codec:a", "libopus", "-b:a", "24k"], ".ogg")),
        ]

        for codec, bitrate_kbps, label, xform in audio_transforms:
            y_true, y_score, bps_list = [], [], []
            for raw_bytes, lbl in audio_samples:
                degraded = xform(raw_bytes)
                res = analyze_audio(degraded, ml_mode=ml_mode, model_name=settings.effective_audio_model_id)
                y_true.append(lbl)
                y_score.append(res["overall_spoof_score"])
                bps_list.append(res["ai_spoof_score_bps"])
            if codec == "wav":
                clean_audio_scores = bps_list
            drift = int(round(float(np.mean(np.abs(np.asarray(bps_list) - np.asarray(clean_audio_scores)))))) if clean_audio_scores else 0
            metrics = _compute_metrics(y_true, y_score)
            results.append(
                {
                    "codec": codec,
                    "bitrate_kbps": bitrate_kbps,
                    "label": label,
                    "modality": "audio",
                    "sample_count": len(y_true),
                    "spoof_score_drift_bps": drift,
                    **metrics,
                }
            )

        # Visual sweep
        visual_transforms = [
            ("png", 100, "Clean PNG", lambda b: b),
            ("jpeg-q85", 85, "JPEG Q85", lambda b: _reencode_jpeg(b, 85)),
            ("jpeg-q50", 50, "JPEG Q50", lambda b: _reencode_jpeg(b, 50)),
            ("jpeg-q25", 25, "JPEG Q25", lambda b: _reencode_jpeg(b, 25)),
        ]

        for codec, quality, label, xform in visual_transforms:
            y_true, y_score, bps_list = [], [], []
            for raw_bytes, lbl in visual_samples:
                degraded = xform(raw_bytes)
                res = analyze_visual(degraded, media_type="image", ml_mode=ml_mode, model_name=settings.signet_visual_model)
                y_true.append(lbl)
                y_score.append(res["overall_spoof_score"])
                bps_list.append(res["ai_spoof_score_bps"])
            if codec == "png":
                clean_visual_scores = bps_list
            drift = int(round(float(np.mean(np.abs(np.asarray(bps_list) - np.asarray(clean_visual_scores)))))) if clean_visual_scores else 0
            metrics = _compute_metrics(y_true, y_score)
            results.append(
                {
                    "codec": codec,
                    "bitrate_kbps": quality,
                    "label": label,
                    "modality": "visual",
                    "sample_count": len(y_true),
                    "spoof_score_drift_bps": drift,
                    **metrics,
                }
            )

        # 1-Byte Tamper & Stripped-Metadata Suite
        genuine_items = [(b, "audio/wav") for b, lbl in audio_samples if lbl == 0] + [
            (b, "image/png") for b, lbl in visual_samples if lbl == 0
        ]
        tamper_detected_hybrid = 0
        tamper_detected_c2pa = 0
        tamper_detected_ai = 0
        for raw_b, mime in genuine_items:
            sealed_hash = compute_sha256(raw_b)
            tampered = raw_b[:-1] + bytes([raw_b[-1] ^ 0x01])
            if compute_sha256(tampered) != sealed_hash:
                tamper_detected_hybrid += 1
            c2pa_res = inspect_c2pa_manifest(tampered, mime)
            if c2pa_res.has_c2pa and not c2pa_res.valid:
                tamper_detected_c2pa += 1
            # AI-only does not flag a 1-byte tail flip on a genuine file
            if mime.startswith("audio/"):
                ai_res = analyze_audio(tampered, ml_mode=ml_mode, model_name=settings.effective_audio_model_id)
            else:
                ai_res = analyze_visual(tampered, media_type="image", ml_mode=ml_mode, model_name=settings.signet_visual_model)
            if ai_res["overall_spoof_score"] >= 0.5:
                tamper_detected_ai += 1

        n_gen = max(1, len(genuine_items))
        # Stripped-metadata deepfake recall from Clean WAV + Clean PNG
        fake_ai_recall = round(float(np.mean([r["recall"] for r in results if r["codec"] in ("wav", "png")])), 4)
        tamper_suite = {
            "total_genuine_tested": len(genuine_items),
            "c2pa_only_tamper_catch_rate": round(tamper_detected_c2pa / n_gen, 4),
            "ai_only_tamper_catch_rate": round(tamper_detected_ai / n_gen, 4),
            "signet_hybrid_tamper_catch_rate": round(tamper_detected_hybrid / n_gen, 4),
            "c2pa_only_stripped_catch_rate": 0.0,
            "ai_only_stripped_catch_rate": fake_ai_recall,
            "signet_hybrid_stripped_catch_rate": fake_ai_recall,
        }

    chart_assets = _generate_charts(results, tamper_suite)

    best_row = max(results, key=lambda r: r["roc_auc"])
    worst_row = min(results, key=lambda r: r["roc_auc"])
    payload = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ml_mode": ml_mode,
        "audio_model": settings.effective_audio_model_id if ml_mode == "real" else "wav2vec2-dsp-light-v1",
        "visual_model": (
            f"{settings.signet_visual_model} + {settings.signet_general_ai_visual_model}"
            if ml_mode == "real"
            else "vit-ela-light-v1"
        ),
        "dataset_summary": (
            f"External dataset ({dataset_dir})"
            if dataset_dir is not None
            else f"Synthetic demo sweep ({tamper_suite['total_genuine_tested']} genuine samples tested)"
        ),
        "summary": {
            "best_codec": format_codec_label(str(best_row["codec"]), int(best_row["bitrate_kbps"])),
            "worst_codec": format_codec_label(str(worst_row["codec"]), int(worst_row["bitrate_kbps"])),
            "mean_auroc": round(float(np.mean([r["roc_auc"] for r in results])), 4),
            "hybrid_tamper_catch_rate": tamper_suite["signet_hybrid_tamper_catch_rate"],
        },
        "tamper_suite": tamper_suite,
        "results": results,
        "chart_assets": chart_assets,
    }

    OUTPUT_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(payload, indent=2) + "\n"
    OUTPUT_JSON_PATH.write_text(rendered, encoding="utf-8")
    frontend_snapshot = ROOT_DIR / "frontend" / "src" / "data" / "benchmark_results.json"
    if frontend_snapshot.parent.exists():
        frontend_snapshot.write_text(rendered, encoding="utf-8")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Signet Codec Compression Benchmark")
    parser.add_argument("--generate-synthetic-demo", action="store_true")
    parser.add_argument("--dataset-dir", type=Path, default=None)
    args = parser.parse_args()

    out = run_benchmark(args.dataset_dir, args.generate_synthetic_demo)
    print(f"Benchmark complete (ml_mode={out['ml_mode']}): mean_auroc={out['summary']['mean_auroc']}, tamper_catch={out['summary']['hybrid_tamper_catch_rate']}")


if __name__ == "__main__":
    main()
