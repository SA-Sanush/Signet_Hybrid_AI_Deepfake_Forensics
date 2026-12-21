from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class VerdictEnum(str, Enum):
    VERIFIED_AUTHENTIC = "VERIFIED_AUTHENTIC"
    TAMPERED = "TAMPERED"
    SYNTHETIC_DEEPFAKE = "SYNTHETIC_DEEPFAKE"
    UNVERIFIED_LIKELY_GENUINE = "UNVERIFIED_LIKELY_GENUINE"


class C2PAInfo(BaseModel):
    has_c2pa: bool
    valid: bool
    c2pa_tampered: bool = False
    c2pa_declares_ai: bool = False
    signer: str | None = None
    claim_generator: str | None = None
    status_code: str
    errors: list[str] = Field(default_factory=list)


class ContainerMetadata(BaseModel):
    format_name: str | None = None
    has_metadata: bool
    suspicious_flags: list[str] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class SegmentScore(BaseModel):
    start_sec: float
    end_sec: float
    spoof_score_bps: int = Field(ge=0, le=10000)
    risk_score: float = Field(default=0.0, ge=0.0, le=1.0)
    label: Literal["authentic", "suspicious", "synthetic"] = "authentic"


class FrameScore(BaseModel):
    frame_index: int
    timestamp_sec: float
    spoof_score_bps: int = Field(ge=0, le=10000)
    risk_score: float = Field(default=0.0, ge=0.0, le=1.0)
    ela_score: float = Field(default=0.0, ge=0.0, le=1.0)
    hf_artifact_score: float = Field(default=0.0, ge=0.0, le=1.0)


class AIForensicsInfo(BaseModel):
    ml_mode: Literal["light", "real"]
    ai_spoof_score_bps: int = Field(ge=0, le=10000)
    ai_confidence: float = Field(ge=0.0, le=1.0)
    audio_score_bps: int | None = Field(default=None, ge=0, le=10000)
    visual_score_bps: int | None = Field(default=None, ge=0, le=10000)
    model_versions: dict[str, str | None] = Field(default_factory=dict)
    active_models: list[str] = Field(default_factory=list)
    per_model_scores: dict[str, float] = Field(default_factory=dict)
    disagreement_warning: str | None = None
    model_warning: str | None = None
    timeline_segments: list[SegmentScore] = Field(default_factory=list)
    frame_scores: list[FrameScore] = Field(default_factory=list)
    spectral_features: dict[str, Any] = Field(default_factory=dict)
    visual_features: dict[str, Any] = Field(default_factory=dict)


class NearDuplicateMatch(BaseModel):
    analysis_id: str
    filename: str
    media_hash: str
    hamming_distance: int
    verdict: VerdictEnum
    sealed: bool


class AnalyzeResponse(BaseModel):
    analysis_id: str
    media_hash: str
    perceptual_hash: str | None = None
    near_duplicate_match: NearDuplicateMatch | None = None
    report_hash: str
    filename: str
    media_type: Literal["audio", "video", "image"]
    mime_type: str
    file_size_bytes: int
    c2pa: C2PAInfo
    container_metadata: ContainerMetadata
    ai_forensics: AIForensicsInfo
    verdict: VerdictEnum
    verdict_detail: str | None = None
    source_reason: str | None = None
    verdict_rationale: str
    created_at: datetime


class SealRequest(BaseModel):
    encrypt_vault: bool = True


class SealResponse(BaseModel):
    certificate_id: str
    analysis_id: str
    media_hash: str
    report_hash: str
    ai_spoof_score_bps: int = Field(ge=0, le=10000)
    verdict: VerdictEnum
    vault_status: str
    cipher: str
    tx_hash: str
    block_number: int | None = None
    contract_address: str | None = None
    chain_id: int | None = None
    on_chain_timestamp: int | None = None
    chain_mode: Literal["on_chain", "offline_fallback"] = "on_chain"
    sealed_at: datetime


class OnChainVerifyInfo(BaseModel):
    anchored: bool
    media_hash: str
    report_hash: str | None = None
    ai_spoof_score_bps: int | None = None
    verdict: str | None = None
    timestamp: int | None = None
    submitter: str | None = None
    revoked: bool = False
    contract_address: str | None = None
    chain_mode: Literal["on_chain", "offline_fallback"] = "on_chain"


class OffChainVerifyInfo(BaseModel):
    certificate_id: str
    analysis_id: str
    filename: str
    media_type: str
    c2pa_valid: bool
    sealed_at: datetime | None = None


class VerifyResponse(BaseModel):
    found: bool
    integrity_status: Literal["MATCH", "NOT_FOUND"]
    on_chain: OnChainVerifyInfo
    off_chain: OffChainVerifyInfo | None = None


class CompareResponse(BaseModel):
    certificate_id: str
    expected_media_hash: str
    candidate_media_hash: str
    hash_match: bool
    tamper_detected: bool
    verdict: VerdictEnum
    byte_delta_bytes: int
    sealed_ai_spoof_score_bps: int
    candidate_ai_spoof_score_bps: int
    details: str
    compared_at: datetime


class HistoryItem(BaseModel):
    analysis_id: str
    certificate_id: str | None = None
    media_hash: str
    filename: str
    media_type: str
    ai_spoof_score_bps: int
    verdict: VerdictEnum
    sealed: bool
    tx_hash: str | None = None
    created_at: datetime
    sealed_at: datetime | None = None


class HistoryResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[HistoryItem]


class HealthResponse(BaseModel):
    status: str
    ml_mode: str
    chain_connected: bool


class BenchmarkRow(BaseModel):
    codec: str
    bitrate_kbps: int
    label: str
    modality: Literal["audio", "visual"]
    sample_count: int
    spoof_score_drift_bps: int
    accuracy: float = Field(ge=0.0, le=1.0)
    precision: float = Field(ge=0.0, le=1.0)
    recall: float = Field(ge=0.0, le=1.0)
    f1_score: float = Field(ge=0.0, le=1.0)
    roc_auc: float = Field(ge=0.0, le=1.0)
    eer: float = Field(ge=0.0, le=1.0)
    confusion_matrix: list[list[int]]
    roc_curve: dict[str, list[float]]


class BenchmarkChartAsset(BaseModel):
    id: str
    title: str
    url: str


class BenchmarkResponse(BaseModel):
    generated_at: str
    ml_mode: str
    audio_model: str | None = None
    visual_model: str | None = None
    dataset_summary: str | None = None
    summary: dict[str, Any]
    tamper_suite: dict[str, Any]
    results: list[BenchmarkRow]
    chart_assets: list[BenchmarkChartAsset]


class RevokeRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=256)


class RevokeResponse(BaseModel):
    media_hash: str
    revoked: bool
    tx_hash: str
    chain_mode: Literal["on_chain", "offline_fallback"] = "on_chain"
    reason: str


class DeleteHistoryResponse(BaseModel):
    deleted_count: int
    status: str = "cleared"


class RagCitation(BaseModel):
    source_id: str
    source_type: Literal["analysis", "precedent", "benchmark", "knowledge"]
    title: str
    snippet: str
    score: float


class RagQueryRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    analysis_id: str | None = None
    media_hash: str | None = None
    top_k: int = Field(default=4, ge=1, le=8)


class RagQueryResponse(BaseModel):
    answer: str
    mode: Literal["gemini_rag", "local_extractive_rag"]
    citations: list[RagCitation] = Field(default_factory=list)
    retrieved_precedents: list[dict[str, Any]] = Field(default_factory=list)


class AttachTxRequest(BaseModel):
    tx_hash: str = Field(pattern=r"^0x[0-9a-fA-F]{64}$")
    submitter: str | None = None


class AttachTxResponse(BaseModel):
    analysis_id: str
    tx_hash: str
    block_number: int | None = None
    chain_id: int | None = None
    submitter: str | None = None
    verified_on_chain: bool
