"""
Evaluation script for FaceForensics++ / Celeb-DF key-frame folders using a ViT classifier.
Outputs ROC-AUC, F1, and confusion matrix as JSON.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from sklearn.metrics import confusion_matrix, f1_score, roc_auc_score
from transformers import AutoImageProcessor, AutoModelForImageClassification


def evaluate(data_dir: Path, model_name: str, output_json: Path) -> None:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    processor = AutoImageProcessor.from_pretrained(model_name)
    model = AutoModelForImageClassification.from_pretrained(model_name).to(device)
    model.eval()

    records: list[tuple[Path, int]] = []
    for label_name, label_val in (("real", 0), ("fake", 1)):
        folder = data_dir / label_name
        if not folder.exists():
            continue
        for img_path in sorted(folder.rglob("*")):
            if img_path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
                records.append((img_path, label_val))

    if not records:
        raise SystemExit(f"No images found under {data_dir}/real or {data_dir}/fake")

    y_true, y_prob = [], []
    with torch.no_grad():
        for img_path, label_val in records:
            with Image.open(img_path) as img:
                inputs = processor(images=img.convert("RGB"), return_tensors="pt")
            inputs = {k: v.to(device) for k, v in inputs.items()}
            probs = torch.softmax(model(**inputs).logits, dim=-1).squeeze(0).cpu().numpy()
            spoof_prob = float(probs[1]) if probs.size >= 2 else float(probs[0])
            y_true.append(label_val)
            y_prob.append(spoof_prob)

    y_true_arr = np.asarray(y_true)
    y_prob_arr = np.asarray(y_prob)
    y_pred_arr = (y_prob_arr >= 0.5).astype(int)

    result = {
        "model": model_name,
        "samples": len(records),
        "roc_auc": round(float(roc_auc_score(y_true_arr, y_prob_arr)), 4),
        "f1": round(float(f1_score(y_true_arr, y_pred_arr)), 4),
        "confusion_matrix": confusion_matrix(y_true_arr, y_pred_arr).tolist(),
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data_dir", required=True, type=Path)
    parser.add_argument("--model_name", default="dima806/deepfake_vs_real_image_detection")
    parser.add_argument("--output_json", default=Path("ml/eval_vit_results.json"), type=Path)
    args = parser.parse_args()
    evaluate(args.data_dir, args.model_name, args.output_json)
