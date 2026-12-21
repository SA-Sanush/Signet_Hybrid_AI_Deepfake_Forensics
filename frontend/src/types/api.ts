export type VerdictType =
  | "VERIFIED_AUTHENTIC"
  | "TAMPERED"
  | "SYNTHETIC_DEEPFAKE"
  | "UNVERIFIED_LIKELY_GENUINE";

export interface C2PAInfo {
  has_c2pa: boolean;
  valid: boolean;
  c2pa_tampered?: boolean;
  c2pa_declares_ai?: boolean;
  signer: string | null;
  claim_generator: string | null;
  status_code: string;
  errors: string[];
}

export interface ContainerMetadata {
  format_name: string | null;
  has_metadata: boolean;
  suspicious_flags: string[];
  details: Record<string, unknown>;
}

export interface SegmentScore {
  start_sec: number;
  end_sec: number;
  spoof_score_bps: number;
  risk_score: number;
  label: "authentic" | "suspicious" | "synthetic";
}

export interface FrameScore {
  frame_index: number;
  timestamp_sec: number;
  spoof_score_bps: number;
  risk_score: number;
  ela_score: number;
  hf_artifact_score: number;
}

export interface AIForensicsInfo {
  ml_mode: "light" | "real";
  ai_spoof_score_bps: number;
  ai_confidence: number;
  audio_score_bps: number | null;
  visual_score_bps: number | null;
  model_versions: Record<string, string | null>;
  active_models?: string[];
  per_model_scores?: Record<string, number>;
  disagreement_warning?: string | null;
  model_warning?: string | null;
  timeline_segments: SegmentScore[];
  frame_scores: FrameScore[];
  spectral_features: Record<string, number>;
  visual_features: Record<string, number | string | null>;
}

export interface NearDuplicateMatch {
  analysis_id: string;
  filename: string;
  media_hash: string;
  hamming_distance: number;
  verdict: VerdictType;
  sealed: boolean;
}

export interface AnalyzeResponse {
  analysis_id: string;
  media_hash: string;
  perceptual_hash?: string | null;
  near_duplicate_match?: NearDuplicateMatch | null;
  report_hash: string;
  filename: string;
  media_type: "audio" | "video" | "image";
  mime_type: string;
  file_size_bytes: number;
  c2pa: C2PAInfo;
  container_metadata: ContainerMetadata;
  ai_forensics: AIForensicsInfo;
  verdict: VerdictType;
  verdict_detail?: string | null;
  source_reason?: string | null;
  verdict_rationale: string;
  created_at: string;
}

export interface SealResponse {
  certificate_id: string;
  analysis_id: string;
  media_hash: string;
  report_hash: string;
  ai_spoof_score_bps: number;
  verdict: VerdictType;
  vault_status: string;
  cipher: string;
  tx_hash: string;
  block_number: number | null;
  contract_address: string | null;
  chain_id: number | null;
  on_chain_timestamp: number | null;
  chain_mode: "on_chain" | "offline_fallback";
  sealed_at: string;
}

export interface VerifyResponse {
  found: boolean;
  integrity_status: "MATCH" | "NOT_FOUND";
  on_chain: {
    anchored: boolean;
    media_hash: string;
    report_hash: string | null;
    ai_spoof_score_bps: number | null;
    verdict: string | null;
    timestamp: number | null;
    submitter: string | null;
    revoked: boolean;
    contract_address: string | null;
    chain_id?: number | null;
    chain_mode: "on_chain" | "offline_fallback";
  };
  off_chain: {
    certificate_id: string;
    analysis_id: string;
    filename: string;
    media_type: string;
    c2pa_valid: boolean;
    sealed_at: string | null;
  } | null;
}

export interface CompareResponse {
  certificate_id: string;
  expected_media_hash: string;
  candidate_media_hash: string;
  hash_match: boolean;
  tamper_detected: boolean;
  verdict: VerdictType;
  byte_delta_bytes: number;
  sealed_ai_spoof_score_bps: number;
  candidate_ai_spoof_score_bps: number;
  details: string;
  compared_at: string;
}

export interface BenchmarkRow {
  codec: string;
  bitrate_kbps: number;
  label: string;
  modality: "audio" | "visual";
  sample_count: number;
  spoof_score_drift_bps: number;
  accuracy: number;
  precision: number;
  recall: number;
  f1_score: number;
  roc_auc: number;
  eer: number;
  confusion_matrix: number[][];
  roc_curve: { fpr: number[]; tpr: number[] };
}

export interface BenchmarkResponse {
  generated_at: string;
  ml_mode: string;
  audio_model?: string | null;
  visual_model?: string | null;
  dataset_summary?: string | null;
  summary: {
    best_codec: string;
    worst_codec: string;
    mean_auroc: number;
    hybrid_tamper_catch_rate: number;
  };
  tamper_suite: {
    total_genuine_tested: number;
    c2pa_only_tamper_catch_rate: number;
    ai_only_tamper_catch_rate: number;
    signet_hybrid_tamper_catch_rate: number;
    c2pa_only_stripped_catch_rate: number;
    ai_only_stripped_catch_rate: number;
    signet_hybrid_stripped_catch_rate: number;
  };
  results: BenchmarkRow[];
  chart_assets: { id: string; title: string; url: string }[];
}

export interface HistoryItem {
  analysis_id: string;
  certificate_id: string | null;
  media_hash: string;
  filename: string;
  media_type: string;
  ai_spoof_score_bps: number;
  verdict: VerdictType;
  sealed: boolean;
  tx_hash: string | null;
  created_at: string;
  sealed_at: string | null;
}

export interface HistoryResponse {
  total: number;
  limit: number;
  offset: number;
  items: HistoryItem[];
}

export interface HealthResponse {
  status: string;
  ml_mode: string;
  chain_connected: boolean;
}

export interface RevokeResponse {
  media_hash: string;
  revoked: boolean;
  tx_hash: string;
  chain_mode: "on_chain" | "offline_fallback";
  reason: string;
}

export interface DeleteHistoryResponse {
  deleted_count: number;
  status: string;
}

export interface RagCitation {
  source_id: string;
  source_type: "analysis" | "precedent" | "benchmark" | "knowledge";
  title: string;
  snippet: string;
  score: number;
}

export interface RagQueryResponse {
  answer: string;
  mode: "gemini_rag" | "local_extractive_rag";
  citations: RagCitation[];
  retrieved_precedents: Array<{
    analysis_id: string;
    filename: string;
    media_type: string;
    verdict: VerdictType;
    ai_spoof_score_bps: number;
    hamming_distance: number | null;
    sealed: boolean;
  }>;
}
