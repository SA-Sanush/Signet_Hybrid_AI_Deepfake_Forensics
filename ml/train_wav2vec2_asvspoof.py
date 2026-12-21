"""
Reproducible Colab/Kaggle T4 GPU training script for fine-tuning facebook/wav2vec2-base
on ASVspoof 2019 Logical Access (LA) at 16 kHz, 4-second windows, with class-weighted
cross-entropy and ROC-AUC / F1 / Equal Error Rate (EER) evaluation.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
import torch.nn as nn
from sklearn.metrics import f1_score, roc_auc_score, roc_curve
from torch.utils.data import DataLoader, Dataset
from transformers import AutoFeatureExtractor, AutoModelForAudioClassification

SAMPLE_RATE = 16_000
WINDOW_SAMPLES = 4 * SAMPLE_RATE


def compute_eer(y_true: np.ndarray, y_score: np.ndarray) -> float:
    fpr, tpr, _ = roc_curve(y_true, y_score, pos_label=1)
    fnr = 1.0 - tpr
    idx = np.nanargmin(np.abs(fnr - fpr))
    return float((fpr[idx] + fnr[idx]) / 2.0)


class ASVspoofDataset(Dataset):
    def __init__(self, protocol_file: Path, audio_dir: Path, extractor) -> None:
        self.samples: list[tuple[Path, int]] = []
        self.extractor = extractor
        for line in protocol_file.read_text(encoding="utf-8").splitlines():
            parts = line.strip().split()
            if len(parts) < 5:
                continue
            utt_id, label_str = parts[1], parts[4]
            label = 0 if label_str == "bonafide" else 1
            flac_path = audio_dir / f"{utt_id}.flac"
            if flac_path.exists():
                self.samples.append((flac_path, label))

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, idx: int):
        path, label = self.samples[idx]
        wav, _sr = sf.read(path, dtype="float32")
        if wav.ndim > 1:
            wav = wav.mean(axis=1)
        if wav.shape[0] >= WINDOW_SAMPLES:
            wav = wav[:WINDOW_SAMPLES]
        else:
            wav = np.pad(wav, (0, WINDOW_SAMPLES - wav.shape[0]))
        return wav, label


def train(args: argparse.Namespace) -> None:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    extractor = AutoFeatureExtractor.from_pretrained(args.base_model)
    model = AutoModelForAudioClassification.from_pretrained(
        args.base_model, num_labels=2, ignore_mismatched_sizes=True
    ).to(device)

    train_ds = ASVspoofDataset(Path(args.train_protocol), Path(args.train_audio_dir), extractor)
    val_ds = ASVspoofDataset(Path(args.val_protocol), Path(args.val_audio_dir), extractor)

    def collate_fn(batch):
        wavs, labels = zip(*batch)
        inputs = extractor(list(wavs), sampling_rate=SAMPLE_RATE, return_tensors="pt", padding=True)
        return inputs, torch.tensor(labels, dtype=torch.long)

    train_loader = DataLoader(train_ds, batch_size=args.batch_size, shuffle=True, collate_fn=collate_fn)
    val_loader = DataLoader(val_ds, batch_size=args.batch_size, shuffle=False, collate_fn=collate_fn)

    labels_all = [lbl for _, lbl in train_ds.samples]
    n_bonafide = max(1, labels_all.count(0))
    n_spoof = max(1, labels_all.count(1))
    weights = torch.tensor([1.0 / n_bonafide, 1.0 / n_spoof], dtype=torch.float32, device=device)
    weights = weights / weights.sum() * 2.0
    criterion = nn.CrossEntropyLoss(weight=weights)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-2)

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    for epoch in range(1, args.epochs + 1):
        model.train()
        for inputs, labels in train_loader:
            inputs = {k: v.to(device) for k, v in inputs.items()}
            labels = labels.to(device)
            optimizer.zero_grad()
            logits = model(**inputs).logits
            loss = criterion(logits, labels)
            loss.backward()
            optimizer.step()

        model.eval()
        y_true, y_prob = [], []
        with torch.no_grad():
            for inputs, labels in val_loader:
                inputs = {k: v.to(device) for k, v in inputs.items()}
                probs = torch.softmax(model(**inputs).logits, dim=-1)[:, 1].cpu().numpy()
                y_prob.extend(probs.tolist())
                y_true.extend(labels.numpy().tolist())

        y_true_arr = np.asarray(y_true)
        y_prob_arr = np.asarray(y_prob)
        auroc = float(roc_auc_score(y_true_arr, y_prob_arr))
        f1 = float(f1_score(y_true_arr, (y_prob_arr >= 0.5).astype(int)))
        eer = compute_eer(y_true_arr, y_prob_arr)
        metrics = {"epoch": epoch, "roc_auc": round(auroc, 4), "f1": round(f1, 4), "eer": round(eer, 4)}
        print(json.dumps(metrics))

    model.save_pretrained(out_dir)
    extractor.save_pretrained(out_dir)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base_model", default="facebook/wav2vec2-base")
    parser.add_argument("--train_protocol", required=True)
    parser.add_argument("--train_audio_dir", required=True)
    parser.add_argument("--val_protocol", required=True)
    parser.add_argument("--val_audio_dir", required=True)
    parser.add_argument("--output_dir", default="ml/weights/wav2vec2-asvspoof")
    parser.add_argument("--epochs", type=int, default=5)
    parser.add_argument("--batch_size", type=int, default=8)
    parser.add_argument("--lr", type=float, default=3e-5)
    train(parser.parse_args())
