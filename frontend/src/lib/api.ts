import type {
  AnalyzeResponse,
  BenchmarkResponse,
  CompareResponse,
  DeleteHistoryResponse,
  HealthResponse,
  HistoryResponse,
  RagQueryResponse,
  RevokeResponse,
  SealResponse,
  VerifyResponse,
} from "../types/api";

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "";

export const OFFLINE_BACKEND_MSG =
  "Live FastAPI backend is offline. Live scanning, vault decryption, and blockchain sealing require a running backend (set VITE_API_BASE_URL or run ./scripts/dev_up.sh locally).";

export function isOfflineError(err: unknown): boolean {
  if (!(err instanceof Error)) return false;
  const msg = err.message.toLowerCase();
  return (
    msg.includes("backend is offline") ||
    msg.includes("failed to fetch") ||
    msg.includes("networkerror") ||
    msg.includes("request failed (404)")
  );
}

async function isBackendReachable(): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/health`, { method: "GET" });
    const ct = res.headers.get("content-type") ?? "";
    return res.ok && ct.includes("application/json");
  } catch {
    return false;
  }
}

async function handleResponse<T>(res: Response): Promise<T> {
  const contentType = res.headers.get("content-type") ?? "";
  if (contentType.includes("text/html")) {
    throw new Error(OFFLINE_BACKEND_MSG);
  }
  if (!res.ok) {
    if (res.status === 404 && !API_BASE && !contentType.includes("application/json")) {
      throw new Error(OFFLINE_BACKEND_MSG);
    }
    if (res.status >= 500 && !contentType.includes("application/json")) {
      const reachable = await isBackendReachable();
      if (!reachable) {
        throw new Error(OFFLINE_BACKEND_MSG);
      }
      throw new Error(`Server error (${res.status}): backend responded with non-JSON error.`);
    }
    let detail = `Request failed (${res.status})`;
    try {
      const data = (await res.json()) as { detail?: string };
      if (data?.detail) detail = data.detail;
    } catch {
      // keep fallback detail
    }
    throw new Error(detail);
  }
  if (!contentType.includes("application/json")) {
    throw new Error(OFFLINE_BACKEND_MSG);
  }
  return (await res.json()) as T;
}

export async function fetchHealth(): Promise<HealthResponse> {
  const res = await fetch(`${API_BASE}/health`);
  return handleResponse<HealthResponse>(res);
}

export async function analyzeMedia(file: File): Promise<AnalyzeResponse> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${API_BASE}/api/v1/analyze`, {
    method: "POST",
    body: form,
  });
  return handleResponse<AnalyzeResponse>(res);
}

export async function sealAnalysis(analysisId: string): Promise<SealResponse> {
  const res = await fetch(`${API_BASE}/api/v1/seal/${encodeURIComponent(analysisId)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ encrypt_vault: true }),
  });
  return handleResponse<SealResponse>(res);
}

export async function verifyByHash(mediaHash: string): Promise<VerifyResponse> {
  const res = await fetch(`${API_BASE}/api/v1/verify/${encodeURIComponent(mediaHash.trim())}`);
  return handleResponse<VerifyResponse>(res);
}

export async function compareAgainstCertificate(
  certificateId: string,
  file: File
): Promise<CompareResponse> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(
    `${API_BASE}/api/v1/verify/compare/${encodeURIComponent(certificateId.trim())}`,
    {
      method: "POST",
      body: form,
    }
  );
  return handleResponse<CompareResponse>(res);
}

export async function fetchBenchmarks(): Promise<BenchmarkResponse> {
  const res = await fetch(`${API_BASE}/api/v1/benchmarks`);
  return handleResponse<BenchmarkResponse>(res);
}

export async function fetchHistory(params?: {
  limit?: number;
  offset?: number;
  verdict?: string;
}): Promise<HistoryResponse> {
  const search = new URLSearchParams();
  if (params?.limit) search.set("limit", String(params.limit));
  if (params?.offset) search.set("offset", String(params.offset));
  if (params?.verdict) search.set("verdict", params.verdict);
  const qs = search.toString();
  const res = await fetch(`${API_BASE}/api/v1/history${qs ? `?${qs}` : ""}`);
  return handleResponse<HistoryResponse>(res);
}

export async function fetchDemoSampleFile(sampleName: string): Promise<File> {
  const res = await fetch(`${API_BASE}/api/v1/demo-samples/${encodeURIComponent(sampleName)}`);
  const contentType = res.headers.get("content-type") ?? "";
  if (contentType.includes("text/html") || (!res.ok && res.status === 404 && !API_BASE)) {
    throw new Error(OFFLINE_BACKEND_MSG);
  }
  if (!res.ok) {
    throw new Error(`Could not load demo sample (${res.status})`);
  }
  const blob = await res.blob();
  const mime = contentType || (sampleName.endsWith(".png") ? "image/png" : "audio/wav");
  return new File([blob], sampleName, { type: mime });
}

export async function queryForensicRag(params: {
  question: string;
  analysis_id?: string;
  media_hash?: string;
  top_k?: number;
}): Promise<RagQueryResponse> {
  const res = await fetch(`${API_BASE}/api/v1/rag/query`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
  });
  return handleResponse<RagQueryResponse>(res);
}

export async function revokeSealedMedia(
  mediaHash: string,
  reason: string
): Promise<RevokeResponse> {
  const res = await fetch(`${API_BASE}/api/v1/revoke/${encodeURIComponent(mediaHash.trim())}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reason }),
  });
  return handleResponse<RevokeResponse>(res);
}

export async function clearAllHistory(): Promise<DeleteHistoryResponse> {
  const res = await fetch(`${API_BASE}/api/v1/history`, { method: "DELETE" });
  return handleResponse<DeleteHistoryResponse>(res);
}

export async function deleteHistoryRecord(analysisId: string): Promise<DeleteHistoryResponse> {
  const res = await fetch(`${API_BASE}/api/v1/history/${encodeURIComponent(analysisId)}`, {
    method: "DELETE",
  });
  return handleResponse<DeleteHistoryResponse>(res);
}

export function getVaultDecryptUrl(analysisId: string): string {
  return `${API_BASE}/api/v1/vault/${encodeURIComponent(analysisId)}/decrypt`;
}

export function getExportDossierUrl(analysisId: string): string {
  return `${API_BASE}/api/v1/export/${encodeURIComponent(analysisId)}`;
}

export async function attachUserWalletTx(
  analysisId: string,
  txHash: string,
  submitter?: string
): Promise<{
  analysis_id: string;
  tx_hash: string;
  block_number: number | null;
  chain_id: number | null;
  submitter: string | null;
  verified_on_chain: boolean;
}> {
  const res = await fetch(`${API_BASE}/api/v1/records/${encodeURIComponent(analysisId)}/attach-tx`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ tx_hash: txHash, submitter }),
  });
  return handleResponse(res);
}
