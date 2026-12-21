"""Stream a balanced OpenFake visual holdout set into ml/data/visual_holdout/.

Usage:
    backend/.venv/bin/python ml/prepare_openfake_holdout.py \
        --output-dir ml/data/visual_holdout \
        --per-class 60 \
        --max-per-model 10

Streams ComplexDataLab/OpenFake (core, test) at a pinned revision, skips
corrupted or <128x128 px images, caps images per synthetic generator `model`,
and records revision, live HF Hub license, and per-image `model` in manifest.json.
"""

from __future__ import annotations

import argparse
import json
import urllib.request
from pathlib import Path
from typing import Any

OPENFAKE_REPO = "ComplexDataLab/OpenFake"
OPENFAKE_CONFIG = "core"
OPENFAKE_SPLIT = "test"
OPENFAKE_REVISION = "d55c35d7425ae688a161c5026000352e0e91d331"
MIN_SIDE_PX = 128


def fetch_hf_dataset_license_and_sha(repo_id: str, timeout: float = 10.0) -> tuple[str, str]:
    url = f"https://huggingface.co/api/datasets/{repo_id}"
    req = urllib.request.Request(url, headers={"User-Agent": "signet-eval/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            info = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        return f"unknown ({exc})", "unknown"

    sha = str(info.get("sha") or "unknown")
    card_lic = (info.get("cardData") or {}).get("license")
    if isinstance(card_lic, str) and card_lic.strip():
        return card_lic.strip(), sha
    if isinstance(card_lic, list) and card_lic:
        return ", ".join(str(x) for x in card_lic), sha
    for tag in info.get("tags") or []:
        if isinstance(tag, str) and tag.startswith("license:"):
            return tag.split("license:", 1)[1].strip(), sha
    return "unspecified", sha


def main() -> None:
    parser = argparse.ArgumentParser(description="Stream balanced OpenFake visual holdout set.")
    parser.add_argument("--repo-id", type=str, default=OPENFAKE_REPO)
    parser.add_argument("--config", type=str, default=OPENFAKE_CONFIG)
    parser.add_argument("--split", type=str, default=OPENFAKE_SPLIT)
    parser.add_argument("--revision", type=str, default=OPENFAKE_REVISION)
    parser.add_argument("--output-dir", type=Path, default=Path("ml/data/visual_holdout"))
    parser.add_argument("--per-class", type=int, default=60)
    parser.add_argument("--max-per-model", type=int, default=10)
    parser.add_argument("--min-side", type=int, default=MIN_SIDE_PX)
    args = parser.parse_args()

    from datasets import load_dataset
    from PIL import Image

    live_license, live_sha = fetch_hf_dataset_license_and_sha(args.repo_id)
    print(
        f"Streaming {args.repo_id} config={args.config} split={args.split} "
        f"rev={args.revision} (live_sha={live_sha}, license={live_license})",
        flush=True,
    )

    ds = load_dataset(
        args.repo_id,
        args.config,
        split=args.split,
        revision=args.revision,
        streaming=True,
    ).select_columns(["image", "label", "model"])

    real_dir = args.output_dir / "real"
    fake_dir = args.output_dir / "fake"
    real_dir.mkdir(parents=True, exist_ok=True)
    fake_dir.mkdir(parents=True, exist_ok=True)

    counts = {0: 0, 1: 0}
    model_counts: dict[str, int] = {}
    skipped_small = 0
    skipped_corrupt = 0
    entries: list[dict[str, Any]] = []

    for idx, row in enumerate(ds):
        if counts[0] >= args.per_class and counts[1] >= args.per_class:
            break

        raw_label = str(row.get("label", "")).strip().lower()
        is_fake = raw_label in {"1", "fake", "ai", "synthetic", "generated"}
        label = 1 if is_fake else 0
        if counts[label] >= args.per_class:
            continue

        model_name = str(row.get("model") or ("real" if label == 0 else "unknown")).strip()
        if label == 1 and args.max_per_model > 0 and model_counts.get(model_name, 0) >= args.max_per_model:
            continue

        try:
            img = row["image"]
            if not isinstance(img, Image.Image):
                continue
            w, h = img.size
            if w < args.min_side or h < args.min_side:
                skipped_small += 1
                continue
            rgb = img.convert("RGB")
        except Exception:
            skipped_corrupt += 1
            continue

        safe_model = "".join(c if c.isalnum() or c in "-_" else "_" for c in model_name).lower()[:32]
        folder = fake_dir if label == 1 else real_dir
        fname = f"{safe_model}_{counts[label]:04d}.jpg"
        dest = folder / fname
        rgb.save(dest, format="JPEG", quality=92)

        counts[label] += 1
        if label == 1:
            model_counts[model_name] = model_counts.get(model_name, 0) + 1

        entries.append(
            {
                "path": str(dest.relative_to(args.output_dir)),
                "label": label,
                "class_name": "fake" if label == 1 else "real",
                "model": model_name,
                "width": w,
                "height": h,
            }
        )
        if (counts[0] + counts[1]) % 10 == 0:
            print(
                f"Collected real={counts[0]}/{args.per_class} fake={counts[1]}/{args.per_class} "
                f"(models={len(model_counts)}, skipped_small={skipped_small}, skipped_corrupt={skipped_corrupt})",
                flush=True,
            )

    manifest = {
        "datasets": [
            {
                "repo_id": args.repo_id,
                "config": args.config,
                "split": args.split,
                "revision": args.revision,
                "live_sha": live_sha,
                "license": live_license,
            }
        ],
        "counts": {"real": counts[0], "fake": counts[1], "total": counts[0] + counts[1]},
        "fake_model_counts": model_counts,
        "skipped": {"small_lt_min_side": skipped_small, "corrupt": skipped_corrupt},
        "samples": entries,
    }
    manifest_path = args.output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {manifest_path} ({counts[0]} real, {counts[1]} fake across {len(model_counts)} fake generators)", flush=True)


if __name__ == "__main__":
    main()
