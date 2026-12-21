from app.models.schemas import C2PAInfo, VerdictEnum

SPOOF_THRESHOLD_BPS = 5000


def compute_confidence(verdict: VerdictEnum, c2pa: C2PAInfo, ai_spoof_score_bps: int) -> float:
    """
    Compute binary certainty in [0.5, 1.0] that scales monotonically up
    as spoof_score moves away from 0.5, boosted by verified cryptographic proof.
    """
    spoof_prob = ai_spoof_score_bps / 10000.0
    ai_certainty = max(spoof_prob, 1.0 - spoof_prob)

    if verdict == VerdictEnum.TAMPERED:
        return round(max(ai_certainty, 0.999), 4)
    if verdict == VerdictEnum.VERIFIED_AUTHENTIC:
        return round(max(ai_certainty, 0.95), 4)
    if verdict == VerdictEnum.SYNTHETIC_DEEPFAKE:
        if c2pa.c2pa_declares_ai:
            return round(max(ai_certainty, 0.999), 4)
        return round(ai_certainty, 4)

    # UNVERIFIED_LIKELY_GENUINE: scales monotonically with ai_certainty, capped at 0.92
    return round(min(ai_certainty, 0.92), 4)


def compute_verdict_details(
    c2pa: C2PAInfo,
    ai_spoof_score_bps: int,
    threshold_bps: int = SPOOF_THRESHOLD_BPS,
) -> tuple[str | None, str]:
    """
    Return (verdict_detail, source_reason) distinguishing transparently disclosed AI
    (C2PA trainedAlgorithmicMedia) from undeclared synthetic manipulation.
    """
    if c2pa.has_c2pa and (c2pa.c2pa_tampered or not c2pa.valid):
        return ("INTEGRITY_MISMATCH", "c2pa_integrity_failure")
    if c2pa.c2pa_declares_ai:
        return ("AI_GENERATED_DISCLOSED", "c2pa_disclosed_ai")
    if ai_spoof_score_bps >= threshold_bps:
        return ("UNDECLARED_SYNTHETIC_SUSPECTED", "ai_detector_threshold")
    if c2pa.has_c2pa and c2pa.valid:
        return ("AUTHENTIC_PROVENANCE_VERIFIED", "c2pa_verified")
    return ("UNVERIFIED_MISSING_PROVENANCE", "no_c2pa_manifest")


def compute_verdict(
    c2pa: C2PAInfo,
    ai_spoof_score_bps: int,
    threshold_bps: int = SPOOF_THRESHOLD_BPS,
) -> tuple[VerdictEnum, str]:
    """
    Signet Dual-Layer Decision Matrix combining cryptographic C2PA provenance
    with multimodal AI deepfake forensics.
    """
    pct = ai_spoof_score_bps / 100.0
    threshold_pct = threshold_bps / 100.0

    if c2pa.has_c2pa and (c2pa.c2pa_tampered or not c2pa.valid):
        return (
            VerdictEnum.TAMPERED,
            f"C2PA manifest is present but failed cryptographic integrity validation ({c2pa.status_code}); "
            f"AI spoof score is {pct:.2f}%.",
        )

    if c2pa.c2pa_declares_ai:
        return (
            VerdictEnum.SYNTHETIC_DEEPFAKE,
            f"C2PA manifest transparently discloses AI-generated media (AI_GENERATED_DISCLOSED; AI spoof score {pct:.2f}%).",
        )

    if ai_spoof_score_bps >= threshold_bps:
        return (
            VerdictEnum.SYNTHETIC_DEEPFAKE,
            f"AI forensics detected synthetic manipulation (spoof score {pct:.2f}% >= {threshold_pct:.2f}% threshold).",
        )

    if c2pa.has_c2pa and c2pa.valid:
        return (
            VerdictEnum.VERIFIED_AUTHENTIC,
            f"Valid C2PA Content Credentials verified and AI spoof score is low ({pct:.2f}%).",
        )

    return (
        VerdictEnum.UNVERIFIED_LIKELY_GENUINE,
        f"No C2PA manifest found (stripped or absent), but AI forensics indicates likely genuine media ({pct:.2f}% spoof score).",
    )
