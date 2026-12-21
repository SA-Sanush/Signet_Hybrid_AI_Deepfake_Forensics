import json
import math
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import AnalysisRecord
from app.models.schemas import RagCitation, RagQueryResponse
from app.services.crypto_vault import perceptual_hamming_distance

_TOKEN_RE = re.compile(r"[a-z0-9_]+")

_STATIC_KNOWLEDGE: list[dict[str, str]] = [
    {
        "source_id": "kb-c2pa-v25",
        "title": "C2PA v2.5 (October 2026) Additions",
        "snippet": (
            "C2PA v2.5 introduces optional post-quantum ML-DSA signatures (NIST FIPS 204), provenance support "
            "for AI model weights (ONNX, SafeTensors), Apache Parquet datasets, append-only logs, subtitles "
            "(TTML, WebVTT), RSS/Atom feeds, web archives (WARC), and MIDI files. It also adds trust-list "
            "snapshot recording for reproducible historical verification and safer fetching of optional external "
            "validation data."
        ),
    },
    {
        "source_id": "kb-c2pa-ai",
        "title": "C2PA v2.2–v2.5 AI-Generation Disclosures",
        "snippet": (
            "Under C2PA v2.2–v2.5, manifests containing trainedAlgorithmicMedia, "
            "compositeWithTrainedAlgorithmicMedia, or a known generative claim generator "
            "(ChatGPT, OpenAI, DALL-E, Midjourney, Firefly, Gemini) represent disclosed AI media. "
            "Signet records verdict_detail='AI_GENERATED_DISCLOSED' (source_reason='c2pa_disclosed_ai') "
            "while mapping on-chain to SYNTHETIC_DEEPFAKE for SignetRegistry.sol enum compatibility."
        ),
    },
    {
        "source_id": "kb-c2pa-trust",
        "title": "C2PA v2.2–v2.5 Trust List, Revocation & Timestamp Caveats",
        "snippet": (
            "signingCredential.untrusted or signingCredential.ocsp.skipped means the local trust list lacks "
            "the signer's root CA certificate—not that bytes were altered. True integrity tampering occurs on "
            "assertion.dataHash.mismatch, claimSignature.mismatch, or corrupted JUMBF payloads. "
            "Ongoing security limitations from v2.2–v2.4 include revoked-certificate edge cases when offline "
            "and RFC 3161 timestamp replacement attacks if trust anchors are not strictly pinned; v2.5 trust-list "
            "snapshot recording mitigates post-hoc drift."
        ),
    },
    {
        "source_id": "kb-c2pa-limits",
        "title": "C2PA v2.2–v2.5 Metadata Stripping, Exclusions & Soft Bindings",
        "snippet": (
            "Social-media platforms frequently strip C2PA JUMBF manifests during transcoding. "
            "C2PA hard-binding exclusion-range blind spots can also permit unhashed metadata/padding edits "
            "if ranges are overly broad. C2PA v2.2–v2.5 soft-binding recovery (perceptual watermarks/fingerprints) "
            "and Signet's 64-bit pHash (dHash / spectral fingerprint) help reconnect stripped or recompressed copies."
        ),
    },
    {
        "source_id": "kb-crypto-vault",
        "title": "AES-256-GCM Off-Chain Vault & On-Chain Minimalism",
        "snippet": (
            "Signet never stores raw media or PII on-chain. Uploaded files are encrypted off-chain with "
            "AES-256-GCM using a unique 12-byte random nonce per file and a persistent SIGNET_VAULT_KEY / "
            "SIGNET_AES_KEY_HEX. Only bytes32 mediaHash, bytes32 reportHash, uint16 aiSpoofScoreBps, verdict, "
            "and timestamp are anchored in SignetRegistry.sol."
        ),
    },
    {
        "source_id": "kb-tamper-phash",
        "title": "SHA-256 1-Byte Sensitivity vs. Perceptual Hashing (pHash)",
        "snippet": (
            "SHA-256 exhibits strict avalanche behavior: flipping even 1 bit changes the entire 256-bit digest "
            "and triggers TAMPERED. A 64-bit perceptual hash (dHash / spectral fingerprint) complements SHA-256 by "
            "identifying near-duplicate re-compressed copies (e.g. WhatsApp/social forwarding) with Hamming distance <= 6."
        ),
    },
    {
        "source_id": "kb-visual-ela",
        "title": "ELA Residual, High-Frequency Artifacts & Saliency",
        "snippet": (
            "Error Level Analysis (ELA) measures JPEG re-compression residual variance across spatial blocks, "
            "while High-Frequency Laplacian score measures abnormal edge/noise textures common in diffusion or GAN "
            "synthesis. Video scans also compute frame-to-frame temporal consistency (1.0 = steady, lower = jitter)."
        ),
    },
]


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def _load_benchmark_chunks() -> list[dict[str, str]]:
    bench_path = Path(__file__).resolve().parent.parent / "data" / "benchmark_results.json"
    if not bench_path.exists():
        return []
    try:
        data = json.loads(bench_path.read_text(encoding="utf-8"))
    except Exception:
        return []

    chunks: list[dict[str, str]] = []
    summary = data.get("summary", {})
    tamper = data.get("tamper_suite", {})
    if summary:
        chunks.append(
            {
                "source_id": "bench-summary",
                "title": "Empirical Benchmark Summary",
                "snippet": (
                    f"Mode={data.get('ml_mode', 'light')}. Mean ROC-AUC={summary.get('mean_roc_auc')}, "
                    f"Best codec={summary.get('best_codec')}, Worst codec={summary.get('worst_codec')}. "
                    f"1-byte tamper catch rate: Signet Hybrid={tamper.get('signet_hybrid_tamper_catch_rate', 1.0) * 100:.0f}%, "
                    f"C2PA-Only={tamper.get('c2pa_only_tamper_catch_rate', 0.0) * 100:.0f}%."
                ),
            }
        )
    for row in data.get("results", []):
        chunks.append(
            {
                "source_id": f"bench-{row.get('modality')}-{row.get('codec')}",
                "title": f"Codec Sweep: {row.get('label')} ({row.get('modality')})",
                "snippet": (
                    f"{row.get('label')} ({row.get('modality')}, {row.get('bitrate_kbps')} kbps/Q): "
                    f"ROC-AUC={row.get('roc_auc')}, F1={row.get('f1_score')}, "
                    f"Precision={row.get('precision')}, Recall={row.get('recall')}, EER={row.get('eer')}."
                ),
            }
        )
    return chunks


def _score_chunk(query_tokens: list[str], chunk_text: str) -> float:
    if not query_tokens:
        return 0.0
    doc_tokens = set(_tokenize(chunk_text))
    if not doc_tokens:
        return 0.0
    hits = sum(1 for tok in query_tokens if tok in doc_tokens)
    return hits / math.sqrt(len(query_tokens) * max(len(doc_tokens), 1))


def _format_record_chunk(rec: AnalysisRecord, prefix: str = "Active File") -> dict[str, str]:
    c2pa = json.loads(rec.c2pa_json or "{}")
    ai = json.loads(rec.ai_json or "{}")
    vf = ai.get("visual_features", {})
    sf = ai.get("spectral_features", {})
    metrics_note = ""
    if vf:
        metrics_note = (
            f"ELA={vf.get('ela_residual_mean')}, HF={vf.get('hf_artifact_score')}, "
            f"Frames={vf.get('frames_analyzed')}, Temporal={vf.get('temporal_consistency_score')}."
        )
    elif sf:
        metrics_note = (
            f"SpectralCentroid={sf.get('spectral_centroid_hz')}Hz, Flatness={sf.get('spectral_flatness')}."
        )
    return {
        "source_id": f"analysis-{rec.id}",
        "title": f"{prefix}: {rec.filename_sanitized} ({rec.verdict})",
        "snippet": (
            f"Verdict={rec.verdict}, SpoofRisk={rec.ai_spoof_score / 100:.2f}%, "
            f"SHA256={rec.media_hash[:14]}..., pHash={rec.perceptual_hash or 'n/a'}, "
            f"C2PA_present={c2pa.get('has_c2pa')}, C2PA_declares_AI={c2pa.get('c2pa_declares_ai')}, "
            f"Sealed={rec.tx_hash is not None}, Revoked={rec.revoked}. {metrics_note} "
            f"Rationale: {rec.verdict_rationale}"
        ),
    }


def _call_gemini_rag(
    api_key: str,
    model_name: str,
    question: str,
    citations: list[RagCitation],
) -> str | None:
    context_block = "\n".join(
        f"[{c.source_id}] ({c.source_type}) {c.title}: {c.snippet}" for c in citations
    )
    prompt = (
        "You are Signet's Forensic Copilot. Answer concisely in plain English using ONLY the retrieved evidence below. "
        "Cite source IDs like [analysis-...] or [bench-...] where relevant. Never invent metrics.\n\n"
        f"Retrieved Evidence:\n{context_block}\n\nUser Question: {question}"
    )
    model_id = (model_name or "gemini-3.5-flash-lite").strip()
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model_id}:generateContent?key={api_key}"
    )
    payload = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        candidates = body.get("candidates", [])
        if candidates:
            parts = candidates[0].get("content", {}).get("parts", [])
            texts = [str(p["text"]).strip() for p in parts if isinstance(p, dict) and p.get("text")]
            if texts:
                return "\n".join(texts)
    except (urllib.error.URLError, TimeoutError, KeyError, json.JSONDecodeError, OSError):
        return None
    return None


def _synthesize_local_answer(
    question: str,
    active_record: AnalysisRecord | None,
    citations: list[RagCitation],
    precedents: list[dict[str, Any]],
) -> str:
    lines: list[str] = []
    if active_record is not None:
        lines.append(
            f"For **{active_record.filename_sanitized}**, Signet recorded `{active_record.verdict}` "
            f"with a **{active_record.ai_spoof_score / 100:.2f}%** AI spoof risk "
            f"({'sealed on-chain' if active_record.tx_hash else 'in private AES-256-GCM vault, not yet sealed'}). "
            f"{active_record.verdict_rationale}"
        )

    top_non_active = [c for c in citations if not c.source_id.startswith("analysis-")][:2]
    if top_non_active:
        lines.append("Grounded forensic context:")
        for c in top_non_active:
            lines.append(f"• **{c.title}** (`[{c.source_id}]`): {c.snippet}")

    if precedents:
        lines.append(
            f"Cross-vault retrieval found **{len(precedents)}** related record(s) in `signet.db` "
            f"(closest: `{precedents[0]['filename']}`, verdict `{precedents[0]['verdict']}`)."
        )

    if not lines:
        lines.append(
            f"No exact match found for '{question}', but Signet's dual-layer engine combines "
            "C2PA provenance, AI forensics, and SHA-256 + perceptual hashing."
        )
    return "\n\n".join(lines)


def query_forensic_rag(
    question: str,
    db: Session,
    settings: Settings,
    analysis_id: str | None = None,
    media_hash: str | None = None,
    top_k: int = 4,
) -> RagQueryResponse:
    """Retrieve grounded forensic context across vault records, benchmarks, and C2PA knowledge."""
    active_record: AnalysisRecord | None = None
    if analysis_id:
        active_record = db.query(AnalysisRecord).filter(AnalysisRecord.id == analysis_id).first()
    elif media_hash:
        active_record = (
            db.query(AnalysisRecord)
            .filter(AnalysisRecord.media_hash == media_hash.lower())
            .order_by(AnalysisRecord.created_at.desc())
            .first()
        )

    all_records = db.query(AnalysisRecord).order_by(AnalysisRecord.created_at.desc()).limit(50).all()
    precedents: list[dict[str, Any]] = []
    candidate_docs: list[tuple[str, str, str, str, float]] = []

    if active_record is not None:
        rec_chunk = _format_record_chunk(active_record, prefix="Active File")
        candidate_docs.append(
            (rec_chunk["source_id"], "analysis", rec_chunk["title"], rec_chunk["snippet"], 2.0)
        )

    q_tokens = _tokenize(question)

    for rec in all_records:
        if active_record is not None and rec.id == active_record.id:
            continue
        p_dist = (
            perceptual_hamming_distance(active_record.perceptual_hash, rec.perceptual_hash)
            if active_record is not None
            else 64
        )
        is_similar_phash = p_dist <= 10
        is_same_modality = active_record is not None and rec.media_type == active_record.media_type
        if is_similar_phash or is_same_modality or rec.tx_hash is not None:
            precedents.append(
                {
                    "analysis_id": rec.id,
                    "filename": rec.filename_sanitized,
                    "media_type": rec.media_type,
                    "verdict": rec.verdict,
                    "ai_spoof_score_bps": rec.ai_spoof_score,
                    "hamming_distance": p_dist if active_record is not None else None,
                    "sealed": rec.tx_hash is not None,
                }
            )
        chunk = _format_record_chunk(rec, prefix="Vault Precedent")
        boost = 0.6 if is_similar_phash else 0.0
        score = _score_chunk(q_tokens, f"{chunk['title']} {chunk['snippet']}") + boost
        candidate_docs.append((chunk["source_id"], "precedent", chunk["title"], chunk["snippet"], score))

    for b_chunk in _load_benchmark_chunks():
        score = _score_chunk(q_tokens, f"{b_chunk['title']} {b_chunk['snippet']}")
        candidate_docs.append(
            (b_chunk["source_id"], "benchmark", b_chunk["title"], b_chunk["snippet"], score)
        )

    for k_chunk in _STATIC_KNOWLEDGE:
        score = _score_chunk(q_tokens, f"{k_chunk['title']} {k_chunk['snippet']}")
        candidate_docs.append(
            (k_chunk["source_id"], "knowledge", k_chunk["title"], k_chunk["snippet"], score)
        )

    candidate_docs.sort(key=lambda item: item[4], reverse=True)
    selected = candidate_docs[:top_k]
    citations = [
        RagCitation(
            source_id=src_id,
            source_type=src_type,  # type: ignore[arg-type]
            title=title,
            snippet=snippet,
            score=round(float(score), 4),
        )
        for src_id, src_type, title, snippet, score in selected
    ]

    api_key = settings.gemini_api_key.strip()
    gemini_answer = (
        _call_gemini_rag(api_key, settings.gemini_model, question, citations)
        if api_key
        else None
    )
    if gemini_answer:
        return RagQueryResponse(
            answer=gemini_answer,
            mode="gemini_rag",
            citations=citations,
            retrieved_precedents=precedents[:5],
        )

    return RagQueryResponse(
        answer=_synthesize_local_answer(question, active_record, citations, precedents[:5]),
        mode="local_extractive_rag",
        citations=citations,
        retrieved_precedents=precedents[:5],
    )
