#!/usr/bin/env python3
"""
Generate lightweight (<200 KB total) deterministic media samples in demo_samples/
for the 4-step Signet viva demonstration.
"""

import io
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from PIL import Image

ROOT_DIR = Path(__file__).resolve().parent.parent
DEMO_DIR = ROOT_DIR / "demo_samples"
sys.path.insert(0, str(ROOT_DIR / "scripts"))
from flip_one_byte import flip_last_byte  # noqa: E402


def main() -> None:
    DEMO_DIR.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(7)
    sr = 16_000
    duration_sec = 2.0
    t = np.linspace(0.0, duration_sec, int(sr * duration_sec), endpoint=False, dtype=np.float32)

    # 1. Genuine voice-profile WAV (broadband natural harmonics + strong amplitude modulation)
    env = 0.25 + 0.70 * np.abs(np.sin(2.0 * np.pi * 2.4 * t))
    genuine_wav = (
        0.22 * np.sin(2.0 * np.pi * 145.0 * t)
        + 0.20 * np.sin(2.0 * np.pi * 880.0 * t)
        + 0.22 * np.sin(2.0 * np.pi * 2400.0 * t)
        + 0.25 * np.sin(2.0 * np.pi * 4800.0 * t)
        + 0.01 * rng.normal(0.0, 1.0, size=t.size)
    ) * env
    genuine_wav = np.clip(genuine_wav, -0.95, 0.95).astype(np.float32)
    genuine_path = DEMO_DIR / "genuine_voice.wav"
    sf.write(genuine_path, genuine_wav, sr, format="WAV", subtype="PCM_16")

    # 2. Synthetic-clone WAV (flat RMS vocoder carrier + HF brick-wall roll-off)
    syn = 0.35 * np.sin(2.0 * np.pi * 220.0 * t) + 0.25 * rng.uniform(-0.15, 0.15, size=t.size)
    kernel = np.ones(7, dtype=np.float32) / 7.0
    syn = np.convolve(syn, kernel, mode="same")
    syn = np.clip(syn, -0.95, 0.95).astype(np.float32)
    synthetic_path = DEMO_DIR / "synthetic_clone.wav"
    sf.write(synthetic_path, syn, sr, format="WAV", subtype="PCM_16")

    # 3. Genuine editorial image PNG
    xx, yy = np.meshgrid(np.linspace(0, 1, 128), np.linspace(0, 1, 128))
    img_arr = np.stack(
        [
            np.clip(85 + 100 * xx, 0, 255),
            np.clip(95 + 90 * yy, 0, 255),
            np.clip(110 + 50 * (xx + yy) * 0.5, 0, 255),
        ],
        axis=-1,
    ).astype(np.uint8)
    img_path = DEMO_DIR / "genuine_image.png"
    buf = io.BytesIO()
    Image.fromarray(img_arr, mode="RGB").save(buf, format="PNG")
    img_path.write_bytes(buf.getvalue())

    # 4. 1-byte tampered WAV
    tampered_path = DEMO_DIR / "genuine_voice_tampered_1byte.wav"
    flip_last_byte(genuine_path, tampered_path)

    total_kb = sum(p.stat().st_size for p in DEMO_DIR.iterdir() if p.is_file()) / 1024.0
    print(f"Generated demo_samples/ ({total_kb:.1f} KB total)")


if __name__ == "__main__":
    main()
