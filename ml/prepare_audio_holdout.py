"""Prepare a labeled audio holdout set from Hugging Face without torchcodec.

Usage:
    backend/.venv/bin/python ml/prepare_audio_holdout.py \
        --dataset-repo garystafford/deepfake-audio-detection \
        --output-dir ml/data/audio_holdout \
        --max-per-class 100

Uses datasets.Audio(decode=False) + soundfile raw-byte decoding so datasets 4.x
never fails on a missing torchcodec dependency. Records the exact live license
string from each dataset's Hugging Face Hub card in manifest.json.
"""

from __future__ import annotations

import argparse
import io
import json
import urllib.request
from pathlib import Path
from typing import Any

import soundfile as sf

TTS_PREFIX_MAP: dict[str, str] = {
    "el": "elevenlabs",
    "po": "amazon_polly",
    "hu": "hume_ai",
    "sp": "speechify",
    "lv": "luvvoice",
    "hg": "huggingface_kokoro",
    "yt": "youtube_real",
}


def fetch_hf_dataset_license(repo_id: str, timeout: float = 10.0) -> str:
    """Fetch the exact license string from the Hugging Face Hub dataset API."""
    url = f"https://huggingface.co/api/datasets/{repo_id}"
    req = urllib.request.Request(url, headers={"User-Agent": "signet-eval/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            info = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        return f"unknown (fetch failed: {exc})"

    card_license = (info.get("cardData") or {}).get("license")
    if isinstance(card_license, str) and card_license.strip():
        return card_license.strip()
    if isinstance(card_license, list) and card_license:
        return ", ".join(str(x) for x in card_license)

    for tag in info.get("tags") or []:
        if isinstance(tag, str) and tag.startswith("license:"):
            return tag.split("license:", 1)[1].strip()
    return "unspecified"


def infer_tts_engine(filename: str, row: dict[str, Any] | None = None) -> str:
    """Infer TTS source engine from explicit metadata columns or filename prefix."""
    if row:
        for key in ("tts_engine", "generator", "source", "engine", "model"):
            val = row.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip().lower()
    stem = Path(filename).stem.lower()
    prefix = stem.split("_", 1)[0]
    return TTS_PREFIX_MAP.get(prefix, "unknown")


def _extract_audio_bytes_and_name(audio_entry: Any, fallback_name: str) -> tuple[bytes, str]:
    """Extract raw audio bytes and source filename from Audio(decode=False) dict."""
    if isinstance(audio_entry, dict):
        raw = audio_entry.get("bytes")
        path = audio_entry.get("path") or fallback_name
        if raw is None and path and Path(path).is_file():
            raw = Path(path).read_bytes()
        if raw is None:
            raise ValueError(f"Audio entry has neither bytes nor readable path: {path}")
        return bytes(raw), Path(path).name
    raise TypeError(f"Expected dict from Audio(decode=False), got {type(audio_entry)}")


def save_decoded_audio(raw_bytes: bytes, dest_path: Path) -> None:
    """Validate/decode raw bytes with soundfile (no torchcodec) and save FLAC/WAV."""
    data, sr = sf.read(io.BytesIO(raw_bytes), dtype="float32", always_2d=False)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    # Preserve container if already FLAC/WAV, else write WAV via soundfile
    ext = dest_path.suffix.lower()
    fmt = "FLAC" if ext == ".flac" else "WAV"
    sf.write(str(dest_path), data, int(sr), format=fmt)


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare HF audio holdout set with Audio(decode=False).")
    parser.add_argument("--dataset-repo", type=str, default="garystafford/deepfake-audio-detection")
    parser.add_argument("--split", type=str, default="train")
    parser.add_argument("--output-dir", type=Path, default=Path("ml/data/audio_holdout"))
    parser.add_argument("--max-per-class", type=int, default=0, help="0 keeps all clips.")
    parser.add_argument("--streaming", action="store_true", help="Stream from HF Hub instead of full download.")
    args = parser.parse_args()

    from datasets import Audio, load_dataset  # lazy import so helper functions stay unit-testable

    live_license = fetch_hf_dataset_license(args.dataset_repo)
    print(f"Dataset: {args.dataset_repo} | live license: {live_license}")

    ds = load_dataset(args.dataset_repo, split=args.split, streaming=args.streaming)
    # Critical safeguard: prevent datasets 4.x from requiring torchcodec
    ds = ds.cast_column("audio", Audio(decode=False))

    real_dir = args.output_dir / "real"
    fake_dir = args.output_dir / "fake"
    real_dir.mkdir(parents=True, exist_ok=True)
    fake_dir.mkdir(parents=True, exist_ok=True)

    counts = {0: 0, 1: 0}
    manifest_entries: list[dict[str, Any]] = []
    cap = args.max_per_class if args.max_per_class > 0 else None

    for idx, row in enumerate(ds):
        raw_label = row.get("label")
        label = 1 if str(raw_label).lower() in {"1", "fake", "spoof", "deepfake"} else 0
        if cap is not None and counts[label] >= cap:
            if counts[0] >= cap and counts[1] >= cap:
                break
            continue

        raw_bytes, src_name = _extract_audio_bytes_and_name(row["audio"], f"clip_{idx:05d}.flac")
        ext = Path(src_name).suffix.lower()
        out_ext = ext if ext in {".flac", ".wav"} else ".wav"
        folder = fake_dir if label == 1 else real_dir
        dest_name = Path(src_name).with_suffix(out_ext).name
        dest_path = folder / dest_name
        if dest_path.exists():
            dest_path = folder / f"{Path(src_name).stem}_{idx:05d}{out_ext}"

        save_decoded_audio(raw_bytes, dest_path)
        tts_engine = infer_tts_engine(src_name, row)
        counts[label] += 1
        manifest_entries.append(
            {
                "path": str(dest_path.relative_to(args.output_dir)),
                "label": label,
                "class_name": "fake" if label == 1 else "real",
                "tts_engine": tts_engine,
                "source_filename": src_name,
            }
        )

    manifest = {
        "datasets": [
            {
                "repo_id": args.dataset_repo,
                "split": args.split,
                "license": live_license,
                "decode_method": "datasets.Audio(decode=False)+soundfile",
            }
        ],
        "counts": {"real": counts[0], "fake": counts[1], "total": counts[0] + counts[1]},
        "samples": manifest_entries,
    }
    manifest_path = args.output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {manifest_path} ({counts[0]} real, {counts[1]} fake)")


if __name__ == "__main__":
    main()
