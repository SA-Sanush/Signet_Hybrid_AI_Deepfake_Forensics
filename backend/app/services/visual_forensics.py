import base64
import io
import logging
import os
import re
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import cv2
import numpy as np
from PIL import Image, ImageChops

from app.models.schemas import FrameScore
from app.services.exceptions import CorruptMediaError

logger = logging.getLogger(__name__)
MAX_VIDEO_KEYFRAMES = 8

_SPOOF_LABEL_RE = re.compile(
    r"(?:^|[^a-z])(fake|spoof|artificial|ai|synthetic|deepfake|generated)(?:$|[^a-z])"
)
_REAL_LABEL_RE = re.compile(
    r"(?:^|[^a-z])(real|human|hum|realism|authentic|bonafide)(?:$|[^a-z])"
)


def extract_spoof_probability(probs: np.ndarray, id2label: dict[Any, Any] | None) -> float:
    """
    Resolve the spoof/AI-generated probability from softmax probs using id2label.
    Never assumes index 1 is fake: matches spoof keywords first, then falls back to 1 - p(real).
    """
    mapping = id2label or {}
    for raw_idx, raw_label in mapping.items():
        low = str(raw_label).lower()
        if _SPOOF_LABEL_RE.search(low):
            idx = int(raw_idx)
            if 0 <= idx < probs.size:
                return round(float(np.clip(probs[idx], 0.0, 1.0)), 4)

    for raw_idx, raw_label in mapping.items():
        low = str(raw_label).lower()
        if _REAL_LABEL_RE.search(low):
            idx = int(raw_idx)
            if 0 <= idx < probs.size:
                return round(float(np.clip(1.0 - probs[idx], 0.0, 1.0)), 4)

    fallback = float(probs[1]) if probs.size >= 2 else float(probs[0])
    return round(float(np.clip(fallback, 0.0, 1.0)), 4)


def _compute_ela_and_hf(img: Image.Image) -> tuple[float, float]:
    """Compute Error Level Analysis (ELA) residual and high-frequency artifact score in [0, 1]."""
    rgb = img.convert("RGB")
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=90)
    buf.seek(0)
    with Image.open(buf) as recompressed:
        diff = ImageChops.difference(rgb, recompressed.convert("RGB"))
        diff_arr = np.asarray(diff, dtype=np.float32)

    ela_mean = float(np.mean(diff_arr)) / 255.0
    ela_score = round(float(np.clip(ela_mean * 8.0, 0.0, 1.0)), 4)

    gray = np.asarray(rgb.convert("L"), dtype=np.float32) / 255.0
    if gray.shape[0] >= 4 and gray.shape[1] >= 4:
        lap = (
            -4.0 * gray[1:-1, 1:-1]
            + gray[:-2, 1:-1]
            + gray[2:, 1:-1]
            + gray[1:-1, :-2]
            + gray[1:-1, 2:]
        )
        hf_energy = float(np.mean(np.abs(lap)))
        hf_score = round(float(np.clip(hf_energy * 4.5, 0.0, 1.0)), 4)
    else:
        hf_score = 0.0

    return ela_score, hf_score


@lru_cache(maxsize=4)
def _load_real_visual_model(model_name: str):
    import torch  # lazy import strictly for SIGNET_ML_MODE=real
    from transformers import AutoImageProcessor, AutoModelForImageClassification

    processor = AutoImageProcessor.from_pretrained(model_name)
    model = AutoModelForImageClassification.from_pretrained(model_name)
    model.eval()
    logger.info("Loaded visual model %s with id2label=%s", model_name, model.config.id2label)
    return processor, model, torch


def _score_single_model(img: Image.Image, model_name: str) -> float:
    processor, model, torch = _load_real_visual_model(model_name)
    inputs = processor(images=img.convert("RGB"), return_tensors="pt")
    with torch.no_grad():
        logits = model(**inputs).logits
        probs = torch.softmax(logits, dim=-1).squeeze(0).cpu().numpy()
    return extract_spoof_probability(probs, getattr(model.config, "id2label", None))


def _apply_temperature(prob: float, temperature: float) -> float:
    """Apply optional temperature scaling in logit space (temperature > 1 softens overconfident scores)."""
    if temperature <= 0.0 or abs(temperature - 1.0) < 1e-6:
        return float(np.clip(prob, 0.0, 1.0))
    eps = 1e-6
    p = float(np.clip(prob, eps, 1.0 - eps))
    logit = float(np.log(p / (1.0 - p)))
    scaled = 1.0 / (1.0 + float(np.exp(-logit / temperature)))
    return round(float(np.clip(scaled, 0.0, 1.0)), 4)


def _public_model_label(model_ref: str) -> str:
    """Shorten local workstation absolute paths to repo-relative or basename labels."""
    if not model_ref:
        return model_ref
    if model_ref.startswith("/") or model_ref.startswith("./") or model_ref.startswith("../"):
        parts = Path(model_ref).parts
        if "ml" in parts:
            idx = len(parts) - 1 - parts[::-1].index("ml")
            return "/".join(parts[idx:])
        return Path(model_ref).name
    return model_ref


def _is_missing_local_checkpoint(model_ref: str | None) -> bool:
    if not model_ref:
        return False
    p = Path(model_ref)
    if model_ref.startswith("/") or model_ref.startswith("./") or model_ref.startswith("../"):
        return not (p.is_dir() and (p / "model.safetensors").exists())
    return False


def _real_score_image(
    img: Image.Image,
    model_name: str,
    general_ai_model_name: str | None = None,
    primary_weight: float = 0.5,
    secondary_weight: float = 0.5,
    modern_temp: float = 1.0,
) -> tuple[float, list[str], str | None]:
    """Run dual visual check with configurable weights, temperature scaling, and graceful missing-checkpoint fallback."""
    primary = _score_single_model(img, model_name)
    active = [_public_model_label(model_name)]
    warning: str | None = None

    if general_ai_model_name and general_ai_model_name != model_name:
        display_secondary = _public_model_label(general_ai_model_name)
        if _is_missing_local_checkpoint(general_ai_model_name):
            warning = (
                f"Local checkpoint '{display_secondary}' not found; "
                f"running primary model '{active[0]}' only."
            )
            logger.warning(warning)
            return round(primary, 4), active, warning
        try:
            raw_secondary = _score_single_model(img, general_ai_model_name)
            secondary = _apply_temperature(raw_secondary, modern_temp)
            active.append(display_secondary)
            if primary >= 0.65 and secondary >= 0.65:
                return round(max(primary, secondary), 4), active, None
            w_sum = max(primary_weight + secondary_weight, 1e-6)
            blended = (primary_weight * primary + secondary_weight * secondary) / w_sum
            return round(float(np.clip(blended, 0.0, 1.0)), 4), active, None
        except Exception as exc:
            warning = f"General AI visual model '{display_secondary}' failed ({exc}); fell back to '{active[0]}'."
            logger.warning(warning)
    return round(primary, 4), active, warning


def _extract_image_frames(data: bytes) -> list[tuple[int, float, Image.Image]]:
    try:
        with Image.open(io.BytesIO(data)) as raw_img:
            raw_img.load()
            return [(0, 0.0, raw_img.convert("RGB"))]
    except Exception as exc:
        raise CorruptMediaError(f"Unable to decode image: {exc}") from exc


def _extract_video_keyframes(data: bytes) -> list[tuple[int, float, Image.Image]]:
    tmp_path: str | None = None
    cap: cv2.VideoCapture | None = None
    frames: list[tuple[int, float, Image.Image]] = []
    try:
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tmp:
            tmp.write(data)
            tmp_path = tmp.name

        cap = cv2.VideoCapture(tmp_path)
        if not cap.isOpened():
            raise CorruptMediaError("Unable to open video container.")

        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
        fps = float(cap.get(cv2.CAP_PROP_FPS)) or 30.0
        if total_frames <= 0:
            indices = [0]
        else:
            count = min(MAX_VIDEO_KEYFRAMES, total_frames)
            indices = sorted({int(round(i)) for i in np.linspace(0, total_frames - 1, count)})

        for idx in indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, bgr = cap.read()
            if not ok or bgr is None:
                continue
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            pil_img = Image.fromarray(rgb)
            frames.append((idx, round(idx / fps, 3), pil_img))

        if not frames:
            raise CorruptMediaError("No decodable video frames found.")
        return frames
    except CorruptMediaError:
        raise
    except Exception as exc:
        raise CorruptMediaError(f"Unable to decode video stream: {exc}") from exc
    finally:
        if cap is not None:
            cap.release()
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def _generate_saliency_heatmap_b64(img: Image.Image) -> str:
    """Generate a transparent PNG spatial artifact heatmap (ELA + HF gradient) as a data URI."""
    resized = img.convert("RGB").resize((256, 256), Image.Resampling.BILINEAR)
    buf = io.BytesIO()
    resized.save(buf, format="JPEG", quality=85)
    buf.seek(0)
    recompressed = Image.open(buf).convert("RGB")
    diff = np.asarray(ImageChops.difference(resized, recompressed), dtype=np.float32)
    ela_map = np.mean(diff, axis=2)

    gray = np.asarray(resized.convert("L"), dtype=np.float32)
    lap = np.abs(cv2.Laplacian(gray, cv2.CV_32F, ksize=3))

    combined = 0.65 * (ela_map / (float(np.percentile(ela_map, 99)) + 1e-5)) + 0.35 * (
        lap / (float(np.percentile(lap, 99)) + 1e-5)
    )
    norm = np.clip(combined, 0.0, 1.0)
    # Smooth lightly so heatmap highlights coherent regions
    norm = cv2.GaussianBlur(norm, (11, 11), 0)
    norm = np.clip(norm / (float(np.max(norm)) + 1e-5), 0.0, 1.0)

    rgba = np.zeros((256, 256, 4), dtype=np.uint8)
    # Blend from Burnished Bronze (#9C5236) to Tamper Crimson (#8F3434) / Amber
    rgba[..., 0] = np.clip(156 + norm * 85, 0, 255).astype(np.uint8)
    rgba[..., 1] = np.clip(110 - norm * 65, 0, 255).astype(np.uint8)
    rgba[..., 2] = np.clip(54 - norm * 10, 0, 255).astype(np.uint8)
    rgba[..., 3] = np.where(norm > 0.18, np.clip(norm * 185, 0, 185), 0).astype(np.uint8)

    out = Image.fromarray(rgba, mode="RGBA")
    out_buf = io.BytesIO()
    out.save(out_buf, format="PNG")
    encoded = base64.b64encode(out_buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _compute_temporal_consistency(raw_frames: list[tuple[int, float, Image.Image]], risks: list[float]) -> float | None:
    """Compute frame-to-frame temporal consistency (1.0 = steady, 0.0 = high jitter) for videos."""
    if len(raw_frames) < 2:
        return None
    diffs: list[float] = []
    prev_gray = np.asarray(raw_frames[0][2].convert("L").resize((128, 128)), dtype=np.float32) / 255.0
    for _, _, frame in raw_frames[1:]:
        curr_gray = np.asarray(frame.convert("L").resize((128, 128)), dtype=np.float32) / 255.0
        diffs.append(float(np.mean(np.abs(curr_gray - prev_gray))))
        prev_gray = curr_gray
    risk_std = float(np.std(risks)) if len(risks) > 1 else 0.0
    jitter = 0.6 * float(np.mean(diffs)) + 0.4 * risk_std
    return round(float(np.clip(1.0 - jitter * 1.5, 0.0, 1.0)), 4)


def analyze_visual(
    data: bytes,
    media_type: Literal["image", "video"],
    ml_mode: Literal["light", "real"] = "light",
    model_name: str = "dima806/deepfake_vs_real_image_detection",
    general_ai_model_name: str | None = "Organika/sdxl-detector",
    primary_weight: float = 0.5,
    secondary_weight: float = 0.5,
    modern_temp: float = 1.0,
) -> dict[str, Any]:
    """Analyze image or video key-frames with ELA + high-frequency residuals or dual ViT."""
    raw_frames = _extract_image_frames(data) if media_type == "image" else _extract_video_keyframes(data)

    frame_scores: list[FrameScore] = []
    risks: list[float] = []
    ela_vals: list[float] = []
    hf_vals: list[float] = []
    active_models: list[str] = ["vit-ela-light-v1"] if ml_mode != "real" else []
    model_warning: str | None = None

    for frame_idx, ts_sec, img in raw_frames:
        ela_score, hf_score = _compute_ela_and_hf(img)
        if ml_mode == "real":
            risk, active_models, warn = _real_score_image(
                img,
                model_name,
                general_ai_model_name,
                primary_weight=primary_weight,
                secondary_weight=secondary_weight,
                modern_temp=modern_temp,
            )
            if warn:
                model_warning = warn
        else:
            risk = round(float(np.clip(0.55 * ela_score + 0.45 * hf_score, 0.04, 0.95)), 4)

        risks.append(risk)
        ela_vals.append(ela_score)
        hf_vals.append(hf_score)
        frame_scores.append(
            FrameScore(
                frame_index=frame_idx,
                timestamp_sec=ts_sec,
                spoof_score_bps=int(round(risk * 10000)),
                risk_score=risk,
                ela_score=ela_score,
                hf_artifact_score=hf_score,
            )
        )

    overall_score = round(float(np.mean(risks)), 4) if risks else 0.0
    saliency_b64 = _generate_saliency_heatmap_b64(raw_frames[0][2]) if raw_frames else None
    temporal_score = _compute_temporal_consistency(raw_frames, risks) if media_type == "video" else None
    model_desc = " + ".join(active_models) if active_models else "vit-ela-light-v1"
    return {
        "overall_spoof_score": overall_score,
        "ai_spoof_score_bps": int(round(overall_score * 10000)),
        "frame_scores": frame_scores,
        "visual_features": {
            "ela_residual_mean": round(float(np.mean(ela_vals)), 4) if ela_vals else 0.0,
            "hf_artifact_score": round(float(np.mean(hf_vals)), 4) if hf_vals else 0.0,
            "frames_analyzed": len(frame_scores),
            "temporal_consistency_score": temporal_score,
            "saliency_heatmap_b64": saliency_b64,
        },
        "model_version": model_desc,
        "active_models": active_models,
        "model_warning": model_warning,
    }
