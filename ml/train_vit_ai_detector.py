"""Fine-tune a Vision Transformer (ViT) on modern AI-generated images (GPT-Image-1 / Flux / SDXL) vs. real photos.

Usage (Google Colab T4 GPU or local):
    python ml/train_vit_ai_detector.py \
        --dataset-dir /path/to/dataset \
        --output-dir ml/checkpoints/signet_vit_modern \
        --epochs 5 --batch-size 16

Expected dataset directory layout:
    dataset/
      real/   (smartphone photos, DSLR images, real scenes)
      ai/     (ChatGPT / GPT-Image-1, Gemini, Midjourney, Flux, SDXL)

After training, point Signet's backend to the saved checkpoint:
    SIGNET_GENERAL_AI_VISUAL_MODEL=/abs/path/to/ml/checkpoints/signet_vit_modern
"""

from __future__ import annotations

import argparse
import io
import json
import random
from pathlib import Path

import numpy as np
from PIL import Image
from sklearn.metrics import f1_score, roc_auc_score
from sklearn.model_selection import train_test_split

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def collect_samples(dataset_dir: Path) -> tuple[list[Path], list[int]]:
    real_dir = dataset_dir / "real"
    ai_dir = dataset_dir / "ai"
    if not real_dir.is_dir() or not ai_dir.is_dir():
        raise FileNotFoundError(
            f"Expected 'real/' and 'ai/' subdirectories inside {dataset_dir}"
        )

    paths: list[Path] = []
    labels: list[int] = []
    for p in sorted(real_dir.rglob("*")):
        if p.suffix.lower() in IMAGE_EXTS:
            paths.append(p)
            labels.append(0)  # 0 = Real
    for p in sorted(ai_dir.rglob("*")):
        if p.suffix.lower() in IMAGE_EXTS:
            paths.append(p)
            labels.append(1)  # 1 = AI / Fake

    if len(paths) < 10:
        raise ValueError(f"Found only {len(paths)} images; provide at least 10 labeled images.")
    return paths, labels


def augment_image(img: Image.Image, rng: random.Random) -> Image.Image:
    """Apply realistic social-media JPEG recompression + horizontal flip augmentation."""
    out = img.convert("RGB")
    if rng.random() < 0.5:
        out = out.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if rng.random() < 0.65:
        quality = rng.randint(45, 92)
        buf = io.BytesIO()
        out.save(buf, format="JPEG", quality=quality)
        buf.seek(0)
        out = Image.open(buf).convert("RGB")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Fine-tune ViT for modern AI-vs-Real image detection.")
    parser.add_argument("--dataset-dir", type=Path, required=True, help="Root folder with real/ and ai/ subfolders.")
    parser.add_argument(
        "--base-model",
        type=str,
        default="google/vit-base-patch16-224-in21k",
        help="Hugging Face base ViT model ID.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("ml/checkpoints/signet_vit_modern"),
        help="Directory to save fine-tuned weights and processor.",
    )
    parser.add_argument("--epochs", type=int, default=5)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--lr", type=float, default=3e-5)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    import torch
    from torch.utils.data import DataLoader, Dataset
    from transformers import AutoImageProcessor, AutoModelForImageClassification

    torch.manual_seed(args.seed)
    rng = random.Random(args.seed)

    paths, labels = collect_samples(args.dataset_dir)
    tr_paths, val_paths, tr_labels, val_labels = train_test_split(
        paths, labels, test_size=0.2, stratify=labels, random_state=args.seed
    )

    processor = AutoImageProcessor.from_pretrained(args.base_model)
    model = AutoModelForImageClassification.from_pretrained(
        args.base_model,
        num_labels=2,
        id2label={0: "Real", 1: "Fake"},
        label2id={"Real": 0, "Fake": 1},
        ignore_mismatched_sizes=True,
    )

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device)

    class ImageDataset(Dataset):
        def __init__(self, item_paths: list[Path], item_labels: list[int], train: bool):
            self.item_paths = item_paths
            self.item_labels = item_labels
            self.train = train

        def __len__(self) -> int:
            return len(self.item_paths)

        def __getitem__(self, idx: int):
            with Image.open(self.item_paths[idx]) as raw:
                img = augment_image(raw, rng) if self.train else raw.convert("RGB")
            enc = processor(images=img, return_tensors="pt")
            return enc["pixel_values"].squeeze(0), torch.tensor(self.item_labels[idx], dtype=torch.long)

    train_loader = DataLoader(ImageDataset(tr_paths, tr_labels, train=True), batch_size=args.batch_size, shuffle=True)
    val_loader = DataLoader(ImageDataset(val_paths, val_labels, train=False), batch_size=args.batch_size, shuffle=False)

    counts = np.bincount(tr_labels, minlength=2).astype(np.float32)
    weights = torch.tensor(counts.sum() / np.maximum(counts, 1.0), device=device)
    criterion = torch.nn.CrossEntropyLoss(weight=weights)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)

    best_auc = -1.0
    args.output_dir.mkdir(parents=True, exist_ok=True)

    for epoch in range(1, args.epochs + 1):
        model.train()
        total_loss = 0.0
        for x, y in train_loader:
            x, y = x.to(device), y.to(device)
            optimizer.zero_grad()
            logits = model(pixel_values=x).logits
            loss = criterion(logits, y)
            loss.backward()
            optimizer.step()
            total_loss += float(loss.item())

        model.eval()
        val_probs, val_true = [], []
        with torch.no_grad():
            for x, y in val_loader:
                probs = torch.softmax(model(pixel_values=x.to(device)).logits, dim=-1)[:, 1].cpu().numpy()
                val_probs.extend(probs.tolist())
                val_true.extend(y.numpy().tolist())

        auc = float(roc_auc_score(val_true, val_probs)) if len(set(val_true)) > 1 else 0.5
        preds = [1 if p >= 0.5 else 0 for p in val_probs]
        f1 = float(f1_score(val_true, preds, zero_division=0))

        # Calibration metrics: ECE (10-bin) and False Positive Rate on real class
        probs_arr = np.asarray(val_probs, dtype=np.float64)
        true_arr = np.asarray(val_true, dtype=np.float64)
        ece = 0.0
        for bin_idx in range(10):
            lo, hi = bin_idx / 10.0, (bin_idx + 1) / 10.0
            mask = (probs_arr >= lo) & (probs_arr < hi if bin_idx < 9 else probs_arr <= hi)
            if np.any(mask):
                ece += float(np.mean(mask)) * abs(float(np.mean(probs_arr[mask])) - float(np.mean(true_arr[mask])))
        real_mask = true_arr == 0
        real_fpr = float(np.mean(probs_arr[real_mask] >= 0.5)) if np.any(real_mask) else 0.0
        opt_thresh, opt_f1 = 0.5, f1
        for cand in np.linspace(0.3, 0.85, 56):
            cf1 = float(f1_score(val_true, (probs_arr >= cand).astype(int), zero_division=0))
            if cf1 > opt_f1:
                opt_f1, opt_thresh = cf1, float(cand)

        print(
            f"Epoch {epoch}/{args.epochs} | loss={total_loss / max(len(train_loader), 1):.4f} | "
            f"val_auc={auc:.4f} | val_f1={f1:.4f} | ece={ece:.4f} | real_fpr={real_fpr:.4f} | opt_t={opt_thresh:.2f}"
        )

        if auc >= best_auc:
            best_auc = auc
            model.save_pretrained(args.output_dir)
            processor.save_pretrained(args.output_dir)
            (args.output_dir / "training_metrics.json").write_text(
                json.dumps(
                    {
                        "best_val_auc": round(best_auc, 4),
                        "last_val_f1": round(f1, 4),
                        "ece": round(ece, 4),
                        "real_fpr_at_0_5": round(real_fpr, 4),
                        "optimal_threshold": round(opt_thresh, 2),
                        "samples": len(paths),
                        "note": "Expand dataset/real/ with modern smartphone photos, screenshots, and unedited PNGs to reduce MS COCO domain shift.",
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )

    print(f"Saved best checkpoint to {args.output_dir} (val_auc={best_auc:.4f})")


if __name__ == "__main__":
    main()
