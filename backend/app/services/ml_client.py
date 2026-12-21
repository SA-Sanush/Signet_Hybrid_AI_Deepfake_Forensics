from typing import Literal

from app.config import Settings, get_settings
from app.models.schemas import AIForensicsInfo
from app.services.audio_forensics import analyze_audio
from app.services.visual_forensics import analyze_visual


def run_ml_forensics(
    data: bytes,
    media_type: Literal["audio", "video", "image"],
    media_hash: str,
    ml_mode: Literal["light", "real"] = "light",
    settings: Settings | None = None,
) -> AIForensicsInfo:
    """Route uploaded media to audio_forensics and/or visual_forensics."""
    cfg = settings or get_settings()

    audio_res = None
    visual_res = None

    plugin_dir = (
        cfg.signet_siglip_dinov2_onnx_dir
        if cfg.signet_visual_backend == "siglip_dinov2_onnx"
        else cfg.signet_siglip_dinov2_dir
    )

    if media_type == "audio":
        audio_res = analyze_audio(
            data,
            ml_mode=ml_mode,
            model_name=cfg.effective_audio_model_id,
            audio_backend=cfg.signet_audio_backend,
            xlsr_threshold=cfg.signet_xlsr_threshold,
            xlsr_weight=cfg.signet_audio_ensemble_xlsr_weight,
        )
    elif media_type == "image":
        visual_res = analyze_visual(
            data,
            media_type="image",
            ml_mode=ml_mode,
            model_name=cfg.signet_visual_model,
            general_ai_model_name=cfg.signet_general_ai_visual_model,
            primary_weight=cfg.signet_dima_weight,
            secondary_weight=cfg.signet_modern_weight,
            modern_temp=cfg.signet_modern_temp,
            disagreement_threshold=cfg.signet_disagreement_threshold,
            visual_backend=cfg.signet_visual_backend,
            plugin_model_dir=plugin_dir,
            visual_fusion=cfg.signet_visual_fusion,
            cf_temp=cfg.signet_cf_temp,
        )
    elif media_type == "video":
        visual_res = analyze_visual(
            data,
            media_type="video",
            ml_mode=ml_mode,
            model_name=cfg.signet_visual_model,
            general_ai_model_name=cfg.signet_general_ai_visual_model,
            primary_weight=cfg.signet_dima_weight,
            secondary_weight=cfg.signet_modern_weight,
            modern_temp=cfg.signet_modern_temp,
            disagreement_threshold=cfg.signet_disagreement_threshold,
            visual_backend=cfg.signet_visual_backend,
            plugin_model_dir=plugin_dir,
            visual_fusion=cfg.signet_visual_fusion,
            cf_temp=cfg.signet_cf_temp,
        )
        try:
            audio_res = analyze_audio(
                data,
                ml_mode=ml_mode,
                model_name=cfg.effective_audio_model_id,
                audio_backend=cfg.signet_audio_backend,
                xlsr_threshold=cfg.signet_xlsr_threshold,
                xlsr_weight=cfg.signet_audio_ensemble_xlsr_weight,
            )
        except Exception:
            # Silent video streams without an audio track are valid
            audio_res = None

    scores = []
    active_models: list[str] = []
    per_model_scores: dict[str, float] = {}
    disagreement_warning: str | None = None
    model_warning: str | None = None
    if audio_res is not None:
        scores.append(audio_res["ai_spoof_score_bps"])
        if audio_res.get("model_version"):
            active_models.append(str(audio_res["model_version"]))
    if visual_res is not None:
        scores.append(visual_res["ai_spoof_score_bps"])
        active_models.extend(visual_res.get("active_models") or [])
        per_model_scores = visual_res.get("per_model_scores") or {}
        disagreement_warning = visual_res.get("disagreement_warning")
        model_warning = visual_res.get("model_warning")

    combined_bps = int(round(sum(scores) / len(scores))) if scores else 0
    spoof_prob = combined_bps / 10000.0
    confidence = round(max(spoof_prob, 1.0 - spoof_prob), 4)

    return AIForensicsInfo(
        ml_mode=ml_mode,
        ai_spoof_score_bps=combined_bps,
        ai_confidence=confidence,
        audio_score_bps=audio_res["ai_spoof_score_bps"] if audio_res else None,
        visual_score_bps=visual_res["ai_spoof_score_bps"] if visual_res else None,
        model_versions={
            "audio": audio_res["model_version"] if audio_res else None,
            "visual": visual_res["model_version"] if visual_res else None,
        },
        active_models=active_models,
        per_model_scores=per_model_scores,
        disagreement_warning=disagreement_warning,
        model_warning=model_warning,
        timeline_segments=audio_res["timeline_segments"] if audio_res else [],
        frame_scores=visual_res["frame_scores"] if visual_res else [],
        spectral_features=audio_res["spectral_features"] if audio_res else {},
        visual_features=visual_res["visual_features"] if visual_res else {},
    )
