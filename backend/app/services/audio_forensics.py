import io
import logging
import math
import os
import re
import subprocess
import tempfile
from functools import lru_cache
from typing import Any, Literal

import numpy as np
import soundfile as sf
from scipy import signal

from app.models.schemas import SegmentScore
from app.services.exceptions import CorruptMediaError

logger = logging.getLogger(__name__)

TARGET_SR = 16_000
WINDOW_SEC = 2.0
HOP_SEC = 0.5
FFMPEG_TIMEOUT_SEC = 20
DEFAULT_AUDIO_MODEL_ID = "Gustking/wav2vec2-large-xlsr-deepfake-audio-classification"

_FAKE_LABEL_TOKENS = frozenset({"fake", "deepfake", "spoof", "synthetic", "ai"})
_REAL_LABEL_TOKENS = frozenset({"real", "bonafide", "human", "genuine"})
_LABEL_SPLIT_RE = re.compile(r"[^a-z]+")


def _decode_with_ffmpeg(data: bytes) -> tuple[np.ndarray, int]:
    """Decode arbitrary audio container to 16 kHz mono WAV via ffmpeg subprocess."""
    in_path: str | None = None
    out_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as in_tmp:
            in_tmp.write(data)
            in_path = in_tmp.name
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as out_tmp:
            out_path = out_tmp.name

        proc = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                in_path,
                "-ac",
                "1",
                "-ar",
                str(TARGET_SR),
                "-f",
                "wav",
                out_path,
            ],
            capture_output=True,
            shell=False,
            timeout=FFMPEG_TIMEOUT_SEC,
            check=False,
        )
        if proc.returncode != 0:
            raise CorruptMediaError("FFmpeg failed to decode audio stream.")

        samples, sr = sf.read(out_path, dtype="float32", always_2d=False)
        return np.asarray(samples, dtype=np.float32), int(sr)
    except subprocess.TimeoutExpired as exc:
        raise CorruptMediaError("Audio decoding timed out.") from exc
    except CorruptMediaError:
        raise
    except Exception as exc:
        raise CorruptMediaError(f"Unable to decode audio stream: {exc}") from exc
    finally:
        for path in (in_path, out_path):
            if path and os.path.exists(path):
                try:
                    os.unlink(path)
                except OSError:
                    pass


def decode_audio_16k_mono(data: bytes) -> np.ndarray:
    """Decode audio bytes to 16 kHz mono float32 numpy array."""
    samples: np.ndarray | None = None
    sr: int = TARGET_SR

    try:
        raw, orig_sr = sf.read(io.BytesIO(data), dtype="float32", always_2d=True)
        samples = raw.mean(axis=1)
        sr = int(orig_sr)
    except Exception:
        samples, sr = _decode_with_ffmpeg(data)

    if samples is None or samples.size == 0 or not np.isfinite(samples).all():
        raise CorruptMediaError("Decoded audio stream is empty or contains non-finite values.")

    if sr != TARGET_SR:
        gcd = math.gcd(sr, TARGET_SR)
        up = TARGET_SR // gcd
        down = sr // gcd
        samples = signal.resample_poly(samples, up, down).astype(np.float32)

    return np.clip(samples, -1.0, 1.0).astype(np.float32)


def _compute_spectral_features(chunk: np.ndarray, sr: int = TARGET_SR) -> dict[str, float]:
    """Compute interpretable spectral features for a mono audio array."""
    if chunk.size < 32:
        return {
            "spectral_centroid_hz": 0.0,
            "zero_crossing_rate": 0.0,
            "high_freq_rolloff_hz": 0.0,
            "spectral_flatness": 0.0,
        }

    # Zero-crossing rate
    signs = np.signbit(chunk)
    zcr = float(np.mean(signs[1:] != signs[:-1]))

    # Power spectrum via rFFT with Hann window
    window = np.hanning(chunk.size).astype(np.float32)
    spectrum = np.abs(np.fft.rfft(chunk * window)) + 1e-10
    freqs = np.fft.rfftfreq(chunk.size, d=1.0 / sr)
    power = spectrum**2
    total_power = float(np.sum(power)) + 1e-12

    centroid = float(np.sum(freqs * power) / total_power)

    # 85% spectral roll-off
    cum_power = np.cumsum(power)
    rolloff_idx = int(np.searchsorted(cum_power, 0.85 * total_power))
    rolloff_idx = min(rolloff_idx, len(freqs) - 1)
    rolloff_hz = float(freqs[rolloff_idx])

    # Spectral flatness (geometric mean / arithmetic mean)
    log_mean = float(np.mean(np.log(spectrum)))
    arith_mean = float(np.mean(spectrum))
    flatness = float(np.exp(log_mean) / (arith_mean + 1e-12))

    return {
        "spectral_centroid_hz": round(centroid, 2),
        "zero_crossing_rate": round(zcr, 5),
        "high_freq_rolloff_hz": round(rolloff_hz, 2),
        "spectral_flatness": round(min(max(flatness, 0.0), 1.0), 5),
    }


def _light_score_chunk(chunk: np.ndarray, features: dict[str, float]) -> float:
    """
    Deterministic CPU signal-processing spoof heuristic in [0.0, 1.0].
    Captures unnatural spectral flatness, high-frequency truncation, and low micro-variance.
    """
    if chunk.size == 0 or float(np.sqrt(np.mean(chunk**2))) < 1e-5:
        return 0.15

    flatness = features["spectral_flatness"]
    rolloff_ratio = min(features["high_freq_rolloff_hz"] / (TARGET_SR / 2.0), 1.0)
    hf_truncation = max(0.0, 1.0 - rolloff_ratio)

    # Short-frame RMS energy variance
    frame_len = 400
    n_frames = max(1, chunk.size // frame_len)
    trimmed = chunk[: n_frames * frame_len].reshape(n_frames, frame_len)
    frame_rms = np.sqrt(np.mean(trimmed**2, axis=1) + 1e-12)
    rms_cv = float(np.std(frame_rms) / (np.mean(frame_rms) + 1e-6))
    low_variance_penalty = max(0.0, 1.0 - min(rms_cv, 1.0))

    raw = 0.42 * flatness + 0.35 * hf_truncation + 0.23 * low_variance_penalty
    return round(float(np.clip(raw, 0.05, 0.95)), 4)


@lru_cache(maxsize=2)
def _load_real_audio_model(model_name: str):
    import torch  # lazy import strictly for SIGNET_ML_MODE=real
    from transformers import AutoFeatureExtractor, AutoModelForAudioClassification

    extractor = AutoFeatureExtractor.from_pretrained(model_name)
    model = AutoModelForAudioClassification.from_pretrained(model_name)
    model.eval()
    id2label = getattr(getattr(model, "config", None), "id2label", None) or {}
    fake_idx = resolve_fake_label_index(id2label)
    logger.info(
        "Loaded real-mode audio model=%s id2label=%s resolved_fake_idx=%d",
        model_name,
        id2label,
        fake_idx,
    )
    return extractor, model, torch, fake_idx


def resolve_fake_label_index(id2label: dict[Any, Any] | None) -> int:
    """Resolve the binary fake/spoof class index from model.config.id2label.

    Inspects labels case-insensitively against fake keywords first; if only a
    real/bonafide/human/genuine label is present in a binary mapping, returns
    the opposite index. Raises ValueError loudly if neither set matches.
    """
    mapping = id2label or {}
    if not mapping:
        raise ValueError("Cannot resolve fake label index: model.config.id2label is empty.")

    normalized: dict[int, tuple[str, set[str]]] = {}
    for raw_idx, raw_label in mapping.items():
        idx = int(raw_idx)
        low = str(raw_label).lower()
        tokens = {t for t in _LABEL_SPLIT_RE.split(low) if t}
        normalized[idx] = (low, tokens)

    for idx in sorted(normalized):
        _, tokens = normalized[idx]
        if tokens & _FAKE_LABEL_TOKENS:
            return idx

    for idx in sorted(normalized):
        low, tokens = normalized[idx]
        if (tokens & _REAL_LABEL_TOKENS) or "bona fide" in low:
            others = [other for other in sorted(normalized) if other != idx]
            if len(others) == 1:
                return others[0]
            if others:
                raise ValueError(
                    f"Ambiguous non-binary id2label with real label at index {idx}: {mapping}"
                )

    raise ValueError(
        f"Unable to resolve fake/spoof label index from id2label={mapping}. "
        f"Expected keywords in {sorted(_FAKE_LABEL_TOKENS)} or {sorted(_REAL_LABEL_TOKENS)}."
    )


def _real_score_chunk(chunk: np.ndarray, model_name: str) -> float:
    extractor, model, torch, fake_idx = _load_real_audio_model(model_name)
    inputs = extractor(chunk, sampling_rate=TARGET_SR, return_tensors="pt", padding=True)
    with torch.no_grad():
        logits = model(**inputs).logits
        probs = torch.softmax(logits, dim=-1).squeeze(0).cpu().numpy()
    if fake_idx >= probs.size or fake_idx < 0:
        raise ValueError(f"Resolved fake_idx={fake_idx} out of bounds for logits size={probs.size}.")
    spoof_prob = float(probs[fake_idx])
    return round(float(np.clip(spoof_prob, 0.0, 1.0)), 4)


def _risk_label(score: float) -> Literal["authentic", "suspicious", "synthetic"]:
    if score < 0.35:
        return "authentic"
    if score < 0.65:
        return "suspicious"
    return "synthetic"


def xlsr_logit_to_fake_prob(logit: float) -> float:
    """Convert XLS-R Wild binary logit to fake probability.

    Per model card for eliya/forensics_0.3B_xlsr_wild_deepfake_classifier:
    label 1 = real, label 0 = fake => fake_probability = 1 - sigmoid(logit).
    """
    clipped = max(-40.0, min(40.0, float(logit)))
    real_prob = 1.0 / (1.0 + math.exp(-clipped))
    return round(float(np.clip(1.0 - real_prob, 0.0, 1.0)), 4)


def _pad_or_trim_5s(chunk: np.ndarray, sr: int = TARGET_SR) -> np.ndarray:
    target = sr * 5
    if chunk.size == target:
        return chunk
    if chunk.size > target:
        return chunk[:target]
    return np.pad(chunk, (0, target - chunk.size), mode="constant")


def analyze_audio(
    data: bytes,
    ml_mode: Literal["light", "real"] = "light",
    model_name: str = DEFAULT_AUDIO_MODEL_ID,
    audio_backend: Literal["wav2vec2", "xlsr_wild"] = "wav2vec2",
    xlsr_threshold: float = 0.15,
) -> dict[str, Any]:
    """Run sliding-window audio deepfake forensics and return scores + spectral features."""
    samples = decode_audio_16k_mono(data)
    win_sec = 5.0 if audio_backend == "xlsr_wild" else WINDOW_SEC
    win_samples = int(win_sec * TARGET_SR)
    hop_samples = int(HOP_SEC * TARGET_SR)

    windows: list[tuple[float, float, np.ndarray]] = []
    if samples.size <= win_samples:
        chunk = _pad_or_trim_5s(samples) if audio_backend == "xlsr_wild" else samples
        windows.append((0.0, round(samples.size / TARGET_SR, 3), chunk))
    else:
        pos = 0
        while pos < samples.size:
            end = min(pos + win_samples, samples.size)
            chunk = samples[pos:end]
            if chunk.size >= TARGET_SR // 4:  # at least 0.25s
                if audio_backend == "xlsr_wild":
                    chunk = _pad_or_trim_5s(chunk)
                windows.append((round(pos / TARGET_SR, 3), round(end / TARGET_SR, 3), chunk))
            if end >= samples.size:
                break
            pos += hop_samples

    active_model_label = model_name if ml_mode == "real" else "wav2vec2-dsp-light-v1"
    if ml_mode == "real" and audio_backend == "xlsr_wild":
        active_model_label = f"xlsr_wild (fallback->{model_name}, thresh={xlsr_threshold})"

    segments: list[SegmentScore] = []
    scores: list[float] = []
    for start_sec, end_sec, chunk in windows:
        feats = _compute_spectral_features(chunk, TARGET_SR)
        if ml_mode == "real":
            risk = _real_score_chunk(chunk, model_name)
        else:
            risk = _light_score_chunk(chunk, feats)
        scores.append(risk)
        segments.append(
            SegmentScore(
                start_sec=start_sec,
                end_sec=end_sec,
                spoof_score_bps=int(round(risk * 10000)),
                risk_score=risk,
                label=_risk_label(risk),
            )
        )

    overall_score = round(float(np.mean(scores)), 4) if scores else 0.0
    global_features = _compute_spectral_features(samples, TARGET_SR)
    global_features["duration_sec"] = round(samples.size / TARGET_SR, 3)

    return {
        "overall_spoof_score": overall_score,
        "ai_spoof_score_bps": int(round(overall_score * 10000)),
        "timeline_segments": segments,
        "spectral_features": global_features,
        "model_version": active_model_label,
    }
