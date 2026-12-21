import base64
import hashlib
import io
import json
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

# Guard against decompression bombs
Image.MAX_IMAGE_PIXELS = 40_000_000


def verify_local_model_integrity(model_ref: str) -> str:
    """Verify SHA-256 of local model.safetensors against model_manifest.json if present."""
    p = Path(model_ref)
    weights = p / "model.safetensors" if p.is_dir() else p
    if not weights.is_file():
        return "missing"
    manifest_path = weights.parent / "model_manifest.json"
    if not manifest_path.is_file():
        return "unmanifested"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        expected = str(manifest.get("sha256", "")).lower()
        h = hashlib.sha256()
        with weights.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                h.update(chunk)
        actual = "0x" + h.hexdigest()
        if actual.lower() == expected:
            return "verified"
        logger.error("MODEL INTEGRITY MISMATCH for %s (expected=%s actual=%s)", weights, expected, actual)
        return "mismatch"
    except Exception as exc:
        logger.warning("Could not verify model manifest for %s: %s", weights, exc)
        return "mismatch"

from app.models.schemas import FrameScore
from app.services.exceptions import CorruptMediaError

logger = logging.getLogger(__name__)
MAX_VIDEO_KEYFRAMES = 8
COMMUNITY_FORENSICS_REPO_ID = "buildborderless/CommunityForensics-DeepfakeDet-ViT"
COMMUNITY_FORENSICS_LICENSE = "mit"


def single_logit_to_fake_prob(logit: float, invert: bool = False) -> float:
    """Convert a single binary logit to P(fake) via numerically stable sigmoid.

    For buildborderless/CommunityForensics-DeepfakeDet-ViT (num_labels=1),
    the README defines sigmoid(logit) = P(fake) directly (invert=False).
    """
    clipped = float(np.clip(logit, -40.0, 40.0))
    prob = 1.0 / (1.0 + float(np.exp(-clipped)))
    if invert:
        prob = 1.0 - prob
    return round(float(np.clip(prob, 0.0, 1.0)), 4)


@lru_cache(maxsize=2)
def _load_community_forensics_model(repo_id: str = COMMUNITY_FORENSICS_REPO_ID):
    """Load CommunityForensics-DeepfakeDet-ViT (FP32 model.safetensors, num_labels=1).

    Never uses quantized onnx/model_int8|uint8|q4.onnx exports.
    """
    import torch  # lazy import strictly for SIGNET_ML_MODE=real
    from transformers import CLIPImageProcessor, ViTForImageClassification

    processor = CLIPImageProcessor.from_pretrained(repo_id)
    model, loading_info = ViTForImageClassification.from_pretrained(
        repo_id,
        use_safetensors=True,
        output_loading_info=True,
    )
    if getattr(model.config, "num_labels", None) != 1:
        raise RuntimeError(
            f"Expected num_labels=1 for {repo_id}, got {getattr(model.config, 'num_labels', None)}"
        )
    missing = list(loading_info.get("missing_keys", []))
    unexpected = list(loading_info.get("unexpected_keys", []))
    logger.info(
        "Loaded community_forensics repo=%s num_labels=1 missing_keys=%d unexpected_keys=%d",
        repo_id,
        len(missing),
        len(unexpected),
    )
    if missing or unexpected:
        logger.warning(
            "community_forensics loading_info missing=%s unexpected=%s",
            missing[:10],
            unexpected[:10],
        )
    model.eval()
    return processor, model, torch, {"missing_keys": missing, "unexpected_keys": unexpected}


def fuse_probs_logit_space(
    p_a: float,
    p_b: float,
    weight_a: float = 0.5,
    weight_b: float = 0.5,
    eps: float = 1e-5,
) -> float:
    """Fuse two probabilities in logit space with safe boundary clipping."""
    pa = float(np.clip(p_a, eps, 1.0 - eps))
    pb = float(np.clip(p_b, eps, 1.0 - eps))
    w_sum = max(1e-6, weight_a + weight_b)
    wa, wb = weight_a / w_sum, weight_b / w_sum
    za = float(np.log(pa / (1.0 - pa)))
    zb = float(np.log(pb / (1.0 - pb)))
    z = float(np.clip(wa * za + wb * zb, -40.0, 40.0))
    return round(float(1.0 / (1.0 + np.exp(-z))), 4)


def _score_community_forensics(img: Image.Image, repo_id: str = COMMUNITY_FORENSICS_REPO_ID) -> float:
    processor, model, torch, _meta = _load_community_forensics_model(repo_id)
    inputs = processor(images=img.convert("RGB"), return_tensors="pt")
    with torch.no_grad():
        logits = model(**inputs).logits
        raw_logit = float(logits.float().squeeze().item())
    return single_logit_to_fake_prob(raw_logit, invert=False)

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


def preprocess_siglip_dinov2_onnx(img: Image.Image) -> tuple[np.ndarray, np.ndarray]:
    """Preprocess image for kilianssl/ai-picture-detector split ONNX graphs.

    SigLIP2: 384x384 bilinear normalized to [-1, 1] (no crop).
    DINOv2:  392x392 bicubic normalized with ImageNet mean/std (no crop).
    """
    rgb = img.convert("RGB")
    sig = np.asarray(rgb.resize((384, 384), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
    sig = (sig * 2.0 - 1.0).transpose(2, 0, 1)[None, ...]

    dino = np.asarray(rgb.resize((392, 392), Image.Resampling.BICUBIC), dtype=np.float32) / 255.0
    mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
    std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
    dino = ((dino - mean) / std).transpose(2, 0, 1)[None, ...]
    return sig, dino


def _try_siglip_dinov2_plugin(
    img: Image.Image,
    backend: Literal["siglip_dinov2", "siglip_dinov2_onnx"],
    model_dir: str = "",
) -> tuple[float | None, str | None, str | None]:
    """Opt-in adapter for Bombek1/ai-image-detector-siglip-dinov2 or kilianssl ONNX split graphs."""
    if backend == "siglip_dinov2":
        try:
            import timm  # noqa: F401
            import peft  # noqa: F401
        except ImportError:
            return (
                None,
                None,
                "Optional dependencies 'timm'/'peft' not installed for siglip_dinov2; falling back to default ensemble.",
            )
        if not model_dir or not Path(model_dir).is_dir():
            return (
                None,
                None,
                "SIGNET_SIGLIP_DINOV2_DIR not configured or missing; falling back to default ensemble.",
            )
        return None, None, "siglip_dinov2 weights require local pytorch_model.pt + model.py; falling back to default ensemble."

    # siglip_dinov2_onnx
    try:
        import onnxruntime as ort  # type: ignore[import-not-found]
    except ImportError:
        return (
            None,
            None,
            "Optional dependency 'onnxruntime' not installed for siglip_dinov2_onnx; falling back to default ensemble.",
        )
    if not model_dir:
        return (
            None,
            None,
            "SIGNET_SIGLIP_DINOV2_ONNX_DIR not configured; falling back to default ensemble.",
        )
    base = Path(model_dir)
    sig_path, dino_path, head_path = base / "siglip.int8.onnx", base / "dino.int8.onnx", base / "head.onnx"
    if not (sig_path.exists() and dino_path.exists() and head_path.exists()):
        return (
            None,
            None,
            "ONNX split files (siglip.int8.onnx, dino.int8.onnx, head.onnx) not found; falling back to default ensemble.",
        )
    sig_x, dino_x = preprocess_siglip_dinov2_onnx(img)
    s_sess = ort.InferenceSession(str(sig_path), providers=["CPUExecutionProvider"])
    d_sess = ort.InferenceSession(str(dino_path), providers=["CPUExecutionProvider"])
    h_sess = ort.InferenceSession(str(head_path), providers=["CPUExecutionProvider"])
    s_feat = s_sess.run(None, {s_sess.get_inputs()[0].name: sig_x})[0]
    d_feat = d_sess.run(None, {d_sess.get_inputs()[0].name: dino_x})[0]
    logits = np.asarray(h_sess.run(None, {h_sess.get_inputs()[0].name: np.concatenate([s_feat, d_feat], axis=-1)})[0]).ravel()
    prob = float(1.0 / (1.0 + np.exp(-float(logits[0])))) if logits.size == 1 else float(np.exp(logits[1]) / np.sum(np.exp(logits)))
    return round(float(np.clip(prob, 0.0, 1.0)), 4), "kilianssl/ai-picture-detector-onnx", None


def _real_score_image(
    img: Image.Image,
    model_name: str,
    general_ai_model_name: str | None = None,
    primary_weight: float = 0.5,
    secondary_weight: float = 0.5,
    modern_temp: float = 1.0,
    disagreement_threshold: float = 0.35,
    visual_backend: Literal[
        "ensemble",
        "legacy_ensemble",
        "dima806",
        "siglip_dinov2",
        "siglip_dinov2_onnx",
        "community_forensics",
    ] = "ensemble",
    plugin_model_dir: str = "",
    visual_fusion: Literal["logit", "prob"] = "logit",
    cf_temp: float = 1.0,
) -> tuple[float, list[str], dict[str, float], str | None, str | None]:
    """Run visual scoring with promoted CF+modern default, legacy dima806 option, and disagreement detection."""
    if visual_backend == "dima806":
        d_score = _score_single_model(img, model_name)
        d_label = _public_model_label(model_name)
        return d_score, [d_label], {d_label: d_score}, None, None

    if visual_backend == "community_forensics":
        try:
            cf_score = _apply_temperature(_score_community_forensics(img), cf_temp)
            return (
                cf_score,
                [COMMUNITY_FORENSICS_REPO_ID],
                {COMMUNITY_FORENSICS_REPO_ID: cf_score},
                None,
                None,
            )
        except Exception as exc:
            logger.warning("community_forensics backend failed, falling back to default ensemble: %s", exc)
            plugin_fallback_warn: str | None = f"community_forensics unavailable ({exc}); fell back to legacy ensemble."
    elif visual_backend in ("siglip_dinov2", "siglip_dinov2_onnx"):
        p_score, p_label, p_warn = _try_siglip_dinov2_plugin(img, visual_backend, plugin_model_dir)
        if p_score is not None and p_label:
            return p_score, [p_label], {p_label: p_score}, None, None
        plugin_fallback_warn = p_warn
    else:
        plugin_fallback_warn = None

    # Promoted default: CommunityForensics (FP32 MIT) + signet_vit_modern with logit-space fusion
    if visual_backend == "ensemble":
        try:
            cf_raw = _score_community_forensics(img)
            cf_score = _apply_temperature(cf_raw, cf_temp)
            cf_label = COMMUNITY_FORENSICS_REPO_ID
            active_models: list[str] = [cf_label]
            per_model_scores: dict[str, float] = {cf_label: cf_score}
            warnings: list[str] = []
            disagreement_warning: str | None = None

            if general_ai_model_name and general_ai_model_name != cf_label:
                if _is_missing_local_checkpoint(general_ai_model_name):
                    msg = f"Local checkpoint missing for {Path(general_ai_model_name).name}; using CommunityForensics solo."
                    warnings.append(msg)
                    return cf_score, active_models, per_model_scores, None, " ".join(warnings)
                mod_raw = _score_single_model(img, general_ai_model_name)
                mod_score = _apply_temperature(mod_raw, modern_temp)
                mod_label = _public_model_label(general_ai_model_name)
                active_models.append(mod_label)
                per_model_scores[mod_label] = mod_score
                if visual_fusion == "logit":
                    fused = fuse_probs_logit_space(cf_score, mod_score, primary_weight, secondary_weight)
                else:
                    w_sum = max(1e-6, primary_weight + secondary_weight)
                    fused = round(float(np.clip((primary_weight * cf_score + secondary_weight * mod_score) / w_sum, 0.0, 1.0)), 4)
                if abs(cf_score - mod_score) >= disagreement_threshold:
                    disagreement_warning = (
                        f"Detectors disagree by {abs(cf_score - mod_score) * 100:.1f}% "
                        f"({cf_label}={cf_score * 100:.1f}% vs. {mod_label}={mod_score * 100:.1f}%). "
                        "Review provenance metadata or inspect manually."
                    )
                return fused, active_models, per_model_scores, disagreement_warning, None
            return cf_score, active_models, per_model_scores, None, None
        except Exception as exc:
            logger.warning("Default CommunityForensics+modern ensemble unavailable, falling back to legacy dima806: %s", exc)
            plugin_fallback_warn = f"CommunityForensics unavailable ({exc}); fell back to legacy dima806 ensemble."

    primary = _score_single_model(img, model_name)
    primary_label = _public_model_label(model_name)
    active = [primary_label]
    per_model: dict[str, float] = {primary_label: round(primary, 4)}
    warning: str | None = plugin_fallback_warn
    disagreement: str | None = None

    if general_ai_model_name and general_ai_model_name != model_name:
        display_secondary = _public_model_label(general_ai_model_name)
        if _is_missing_local_checkpoint(general_ai_model_name):
            warning = (
                f"Local checkpoint '{display_secondary}' not found; "
                f"running primary model '{primary_label}' only."
            )
            logger.warning(warning)
            return round(primary, 4), active, per_model, disagreement, warning
        try:
            raw_secondary = _score_single_model(img, general_ai_model_name)
            secondary = _apply_temperature(raw_secondary, modern_temp)
            active.append(display_secondary)
            per_model[display_secondary] = round(secondary, 4)

            if abs(primary - secondary) >= disagreement_threshold:
                disagreement = (
                    f"Model disagreement detected ({primary_label}={primary*100:.1f}% vs. "
                    f"{display_secondary}={secondary*100:.1f}%; delta={abs(primary-secondary)*100:.1f}%). "
                    "Recommend human review or checking C2PA provenance metadata."
                )

            if primary >= 0.65 and secondary >= 0.65:
                return round(max(primary, secondary), 4), active, per_model, disagreement, warning
            w_sum = max(primary_weight + secondary_weight, 1e-6)
            blended = (primary_weight * primary + secondary_weight * secondary) / w_sum
            return round(float(np.clip(blended, 0.0, 1.0)), 4), active, per_model, disagreement, warning
        except Exception as exc:
            warning = f"General AI visual model '{display_secondary}' failed ({exc}); fell back to '{primary_label}'."
            logger.warning(warning)
    return round(primary, 4), active, per_model, disagreement, warning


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
    disagreement_threshold: float = 0.35,
    visual_backend: Literal[
        "ensemble",
        "legacy_ensemble",
        "dima806",
        "siglip_dinov2",
        "siglip_dinov2_onnx",
        "community_forensics",
    ] = "ensemble",
    plugin_model_dir: str = "",
    visual_fusion: Literal["logit", "prob"] = "logit",
    cf_temp: float = 1.0,
) -> dict[str, Any]:
    """Analyze image or video key-frames with ELA + high-frequency residuals or dual ViT."""
    raw_frames = _extract_image_frames(data) if media_type == "image" else _extract_video_keyframes(data)

    frame_scores: list[FrameScore] = []
    risks: list[float] = []
    ela_vals: list[float] = []
    hf_vals: list[float] = []
    active_models: list[str] = ["vit-ela-light-v1"] if ml_mode != "real" else []
    per_model_scores: dict[str, float] = {}
    disagreement_warning: str | None = None
    model_warning: str | None = None

    for frame_idx, ts_sec, img in raw_frames:
        ela_score, hf_score = _compute_ela_and_hf(img)
        if ml_mode == "real":
            risk, active_models, frame_per_model, frame_disagree, warn = _real_score_image(
                img,
                model_name,
                general_ai_model_name,
                primary_weight=primary_weight,
                secondary_weight=secondary_weight,
                modern_temp=modern_temp,
                disagreement_threshold=disagreement_threshold,
                visual_backend=visual_backend,
                plugin_model_dir=plugin_model_dir,
                visual_fusion=visual_fusion,
                cf_temp=cf_temp,
            )
            per_model_scores = frame_per_model
            if frame_disagree:
                disagreement_warning = frame_disagree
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
        "per_model_scores": per_model_scores,
        "disagreement_warning": disagreement_warning,
        "model_warning": model_warning,
    }
