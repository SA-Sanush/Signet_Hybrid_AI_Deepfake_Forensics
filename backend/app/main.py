import json
import re
import secrets
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.database import get_db, init_db
from app.db.models import AnalysisRecord
from app.models.schemas import (
    AnalyzeResponse,
    AttachTxRequest,
    AttachTxResponse,
    BenchmarkResponse,
    C2PAInfo,
    CompareResponse,
    ContainerMetadata,
    DeleteHistoryResponse,
    HealthResponse,
    HistoryItem,
    HistoryResponse,
    NearDuplicateMatch,
    OffChainVerifyInfo,
    OnChainVerifyInfo,
    RagQueryRequest,
    RagQueryResponse,
    RevokeRequest,
    RevokeResponse,
    SealRequest,
    SealResponse,
    VerdictEnum,
    VerifyResponse,
)
from app.services.chain_client import ChainClient, DuplicateMediaHashError
from app.services.exceptions import CorruptMediaError
from app.services.crypto_vault import (
    compute_perceptual_hash,
    compute_report_hash,
    compute_sha256,
    decrypt_media_aes256,
    encrypt_media_aes256,
    extract_container_metadata,
    inspect_c2pa_manifest,
    perceptual_hamming_distance,
)
from app.services.ml_client import run_ml_forensics
from app.services.rag_engine import query_forensic_rag
from app.routers import soft_binding
from app.services.merkle import build_merkle_tree
from app.services.visual_forensics import verify_local_model_integrity
from app.services.verdict_engine import compute_confidence, compute_verdict, compute_verdict_details

ALLOWED_EXTENSIONS: dict[str, Literal["audio", "video", "image"]] = {
    ".wav": "audio",
    ".mp3": "audio",
    ".flac": "audio",
    ".ogg": "audio",
    ".jpg": "image",
    ".jpeg": "image",
    ".png": "image",
    ".webp": "image",
    ".mp4": "video",
}

ALLOWED_MIME_TYPES: dict[str, Literal["audio", "video", "image"]] = {
    "audio/wav": "audio",
    "audio/x-wav": "audio",
    "audio/wave": "audio",
    "audio/mpeg": "audio",
    "audio/mp3": "audio",
    "audio/flac": "audio",
    "audio/x-flac": "audio",
    "audio/ogg": "audio",
    "image/jpeg": "image",
    "image/png": "image",
    "image/webp": "image",
    "video/mp4": "video",
}

_HASH_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Signet Forensic & Provenance API",
    version="0.1.0",
    lifespan=lifespan,
)

_settings_boot = get_settings()
_allowed_origins = [
    o.strip() for o in _settings_boot.signet_allowed_origins.split(",") if o.strip()
] or ["http://localhost:5173"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def _security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_RATE_LIMITED_PATHS = {"/api/v1/analyze", "/api/v1/rag/query", "/v1/matches/byContent"}


@app.middleware("http")
async def _rate_limit_middleware(request: Request, call_next):
    if request.url.path in _RATE_LIMITED_PATHS:
        limit = get_settings().signet_rate_limit_per_min
        if limit > 0:
            now = time.monotonic()
            ip = (request.client.host if request.client else "unknown") or "unknown"
            bucket = _RATE_BUCKETS[ip]
            while bucket and now - bucket[0] > 60.0:
                bucket.popleft()
            if len(bucket) >= limit:
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={"detail": f"Rate limit exceeded ({limit} requests/min). Please retry shortly."},
                )
            bucket.append(now)
    return await call_next(request)


app.include_router(soft_binding.router)

_REPORTS_DIR = Path(__file__).resolve().parent.parent.parent / "ml" / "reports"
if _REPORTS_DIR.exists():
    app.mount("/static/benchmarks", StaticFiles(directory=str(_REPORTS_DIR)), name="benchmarks")

_DEMO_SAMPLES_DIR = Path(__file__).resolve().parent.parent.parent / "demo_samples"
_ALLOWED_DEMO_SAMPLES: dict[str, tuple[str, str]] = {
    "genuine_voice.wav": ("genuine_voice.wav", "audio/wav"),
    "synthetic_clone.wav": ("synthetic_clone.wav", "audio/wav"),
    "genuine_image.png": ("genuine_image.png", "image/png"),
    "genuine_voice_tampered_1byte.wav": ("genuine_voice_tampered_1byte.wav", "audio/wav"),
}


def get_chain_client(settings: Settings = Depends(get_settings)) -> ChainClient:
    return ChainClient(settings)


def _sanitize_filename(filename: str | None) -> str:
    base = Path(filename or "upload.bin").name
    cleaned = _SAFE_NAME_RE.sub("_", base).strip("._")
    return cleaned[:200] or "upload.bin"


def _validate_magic_bytes(data: bytes, ext: str) -> bool:
    """Pure-Python magic-byte signature validation (no OS libmagic dependency)."""
    if len(data) < 4:
        return False
    if ext == ".png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in {".jpg", ".jpeg"}:
        return data.startswith(b"\xff\xd8\xff")
    if ext == ".webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if ext == ".wav":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    if ext == ".flac":
        return data.startswith(b"fLaC")
    if ext == ".ogg":
        return data.startswith(b"OggS")
    if ext == ".mp3":
        return data.startswith(b"ID3") or (data[0] == 0xFF and (data[1] & 0xE0) == 0xE0)
    if ext == ".mp4":
        return len(data) >= 12 and data[4:8] == b"ftyp"
    return True


async def _read_and_validate_upload(
    file: UploadFile,
    settings: Settings,
) -> tuple[bytes, str, str, Literal["audio", "video", "image"]]:
    safe_name = _sanitize_filename(file.filename)
    ext = Path(safe_name).suffix.lower()
    mime = (file.content_type or "").split(";")[0].strip().lower()

    if ext not in ALLOWED_EXTENSIONS or mime not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported file extension '{ext}' or MIME type '{mime}'.",
        )

    data = await file.read(settings.signet_max_upload_bytes + 1)
    if len(data) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )
    if len(data) > settings.signet_max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {settings.signet_max_upload_bytes} bytes.",
        )
    if not _validate_magic_bytes(data, ext):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"File contents do not match declared '{ext}' magic-byte signature.",
        )

    media_type = ALLOWED_EXTENSIONS[ext]
    return data, safe_name, mime, media_type


@app.get("/health", response_model=HealthResponse)
def health(
    settings: Settings = Depends(get_settings),
    chain: ChainClient = Depends(get_chain_client),
) -> HealthResponse:
    return HealthResponse(
        status="ok",
        ml_mode=settings.signet_ml_mode,
        chain_connected=chain.is_connected(),
    )


@app.get("/health/live")
def health_live() -> dict[str, str]:
    return {"status": "alive"}


@app.get("/health/ready")
def health_ready(
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
    chain: ChainClient = Depends(get_chain_client),
) -> JSONResponse:
    from sqlalchemy import text

    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    has_persistent_key = bool((settings.signet_vault_key or settings.signet_aes_key_hex).strip())
    is_prod = settings.signet_env.lower() not in {"dev", "test"}
    ckpt_path = Path(settings.signet_general_ai_visual_model)
    ckpt_ok = True
    if settings.signet_general_ai_visual_model.startswith("/"):
        ckpt_ok = ckpt_path.is_dir() and (ckpt_path / "model.safetensors").exists()

    model_integrity = (
        verify_local_model_integrity(settings.signet_general_ai_visual_model)
        if settings.signet_general_ai_visual_model.startswith("/")
        else "remote_hf"
    )
    ready = db_ok and (has_persistent_key or not is_prod)
    body = {
        "status": "ready" if ready else "not_ready",
        "database_ok": db_ok,
        "persistent_vault_key": has_persistent_key,
        "chain_connected": chain.is_connected(),
        "ml_mode": settings.signet_ml_mode,
        "visual_backend": settings.signet_visual_backend,
        "audio_backend": settings.signet_audio_backend,
        "local_checkpoint_present": ckpt_ok,
        "model_integrity": model_integrity,
    }
    return JSONResponse(status_code=200 if ready else 503, content=body)


@app.post("/api/v1/analyze", response_model=AnalyzeResponse)
async def analyze_media(
    file: UploadFile = File(...),
    ml_mode: Literal["light", "real"] | None = Form(default=None),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> AnalyzeResponse:
    data, safe_name, mime, media_type = await _read_and_validate_upload(file, settings)
    effective_mode = ml_mode or settings.signet_ml_mode

    media_hash = compute_sha256(data)
    perceptual_hash = compute_perceptual_hash(data, media_type)
    c2pa_info: C2PAInfo = inspect_c2pa_manifest(data, mime)
    container_meta: ContainerMetadata = extract_container_metadata(data, mime)

    near_match: NearDuplicateMatch | None = None
    existing_candidates = (
        db.query(AnalysisRecord)
        .filter(
            AnalysisRecord.media_type == media_type,
            AnalysisRecord.perceptual_hash.is_not(None),
        )
        .order_by(AnalysisRecord.created_at.desc())
        .limit(50)
        .all()
    )
    best_dist = 7
    for cand in existing_candidates:
        if cand.media_hash == media_hash:
            continue
        dist = perceptual_hamming_distance(perceptual_hash, cand.perceptual_hash)
        if dist < best_dist:
            best_dist = dist
            near_match = NearDuplicateMatch(
                analysis_id=cand.id,
                filename=cand.filename_sanitized,
                media_hash=cand.media_hash,
                hamming_distance=dist,
                verdict=VerdictEnum(cand.verdict),
                sealed=cand.tx_hash is not None,
            )
    try:
        ai_info = run_ml_forensics(
            data, media_type, media_hash, ml_mode=effective_mode, settings=settings
        )
    except CorruptMediaError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    threshold_bps = int(round(settings.signet_ai_threshold * 10000))
    verdict, rationale = compute_verdict(c2pa_info, ai_info.ai_spoof_score_bps, threshold_bps=threshold_bps)
    verdict_detail, source_reason = compute_verdict_details(
        c2pa_info, ai_info.ai_spoof_score_bps, threshold_bps=threshold_bps
    )
    ai_info.ai_confidence = compute_confidence(verdict, c2pa_info, ai_info.ai_spoof_score_bps)

    report_payload = {
        "media_hash": media_hash,
        "mime_type": mime,
        "c2pa": c2pa_info.model_dump(),
        "ai_forensics": ai_info.model_dump(),
        "verdict": verdict.value,
        "verdict_detail": verdict_detail,
        "source_reason": source_reason,
    }
    report_hash = compute_report_hash(report_payload)

    analysis_id = str(uuid.uuid4())
    blob_id, nonce_hex = encrypt_media_aes256(
        data=data,
        key=settings.get_aes_key(),
        vault_dir=settings.signet_vault_dir,
        blob_id=analysis_id,
    )
    now = datetime.now(timezone.utc)

    record = AnalysisRecord(
        id=analysis_id,
        filename_sanitized=safe_name,
        mime_type=mime,
        media_type=media_type,
        file_size_bytes=len(data),
        media_hash=media_hash,
        perceptual_hash=perceptual_hash,
        report_hash=report_hash,
        vault_blob_id=blob_id,
        vault_nonce_hex=nonce_hex,
        ai_spoof_score=ai_info.ai_spoof_score_bps,
        verdict=verdict.value,
        verdict_rationale=rationale,
        c2pa_json=c2pa_info.model_dump_json(),
        exif_json=container_meta.model_dump_json(),
        ai_json=ai_info.model_dump_json(),
        created_at=now,
    )
    db.add(record)
    db.commit()

    return AnalyzeResponse(
        analysis_id=analysis_id,
        media_hash=media_hash,
        perceptual_hash=perceptual_hash,
        near_duplicate_match=near_match,
        report_hash=report_hash,
        filename=safe_name,
        media_type=media_type,
        mime_type=mime,
        file_size_bytes=len(data),
        c2pa=c2pa_info,
        container_metadata=container_meta,
        ai_forensics=ai_info,
        verdict=verdict,
        verdict_detail=verdict_detail,
        source_reason=source_reason,
        verdict_rationale=rationale,
        created_at=now,
    )


@app.post("/api/v1/seal/{analysis_id}", response_model=SealResponse, status_code=status.HTTP_201_CREATED)
def seal_analysis(
    analysis_id: str,
    _body: SealRequest | None = None,
    db: Session = Depends(get_db),
    chain: ChainClient = Depends(get_chain_client),
) -> SealResponse:
    record = db.query(AnalysisRecord).filter(AnalysisRecord.id == analysis_id).first()
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found.")

    if record.tx_hash is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Analysis has already been sealed on-chain.",
        )

    try:
        chain_res = chain.seal_on_chain(
            media_hash=record.media_hash,
            report_hash=record.report_hash,
            ai_spoof_score_bps=record.ai_spoof_score,
            verdict=record.verdict,
        )
    except DuplicateMediaHashError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"mediaHash {record.media_hash} is already registered on-chain.",
        ) from exc

    sealed_at = datetime.now(timezone.utc)
    record.tx_hash = chain_res.tx_hash
    record.block_number = chain_res.block_number
    record.contract_address = chain_res.contract_address
    record.chain_id = chain_res.chain_id
    record.chain_timestamp = chain_res.on_chain_timestamp
    record.sealed_at = sealed_at
    db.commit()

    return SealResponse(
        certificate_id=record.id,
        analysis_id=record.id,
        media_hash=record.media_hash,
        report_hash=record.report_hash,
        ai_spoof_score_bps=record.ai_spoof_score,
        verdict=VerdictEnum(record.verdict),
        vault_status="encrypted",
        cipher="AES-256-GCM",
        tx_hash=chain_res.tx_hash,
        block_number=chain_res.block_number,
        contract_address=chain_res.contract_address,
        chain_id=chain_res.chain_id,
        on_chain_timestamp=chain_res.on_chain_timestamp,
        chain_mode="on_chain" if chain_res.chain_mode == "on_chain" else "offline_fallback",
        sealed_at=sealed_at,
    )


@app.get("/api/v1/verify/{media_hash}", response_model=VerifyResponse)
def verify_media(
    media_hash: str,
    db: Session = Depends(get_db),
    chain: ChainClient = Depends(get_chain_client),
) -> VerifyResponse:
    if not _HASH_RE.match(media_hash):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="media_hash must be a 0x-prefixed 64-character hex SHA-256 digest.",
        )
    normalized_hash = media_hash.lower()
    chain_res = chain.verify_on_chain(normalized_hash)
    record = (
        db.query(AnalysisRecord)
        .filter(AnalysisRecord.media_hash == normalized_hash)
        .order_by(AnalysisRecord.created_at.desc())
        .first()
    )

    off_chain: OffChainVerifyInfo | None = None
    if record is not None:
        c2pa_dict = json.loads(record.c2pa_json or "{}")
        off_chain = OffChainVerifyInfo(
            certificate_id=record.id,
            analysis_id=record.id,
            filename=record.filename_sanitized,
            media_type=record.media_type,
            c2pa_valid=bool(c2pa_dict.get("valid", False)),
            sealed_at=record.sealed_at,
        )

    found = chain_res.anchored or (record is not None and record.tx_hash is not None)
    on_chain = OnChainVerifyInfo(
        anchored=chain_res.anchored,
        media_hash=chain_res.media_hash,
        report_hash=chain_res.report_hash or (record.report_hash if record and found else None),
        ai_spoof_score_bps=(
            chain_res.ai_spoof_score_bps
            if chain_res.ai_spoof_score_bps is not None
            else (record.ai_spoof_score if record and found else None)
        ),
        verdict=chain_res.verdict or (record.verdict if record and found else None),
        timestamp=chain_res.timestamp or (record.chain_timestamp if record and found else None),
        submitter=chain_res.submitter,
        revoked=chain_res.revoked or (record.revoked if record else False),
        contract_address=chain_res.contract_address,
        chain_mode="on_chain" if chain_res.chain_mode == "on_chain" else "offline_fallback",
    )

    return VerifyResponse(
        found=found,
        integrity_status="MATCH" if found else "NOT_FOUND",
        on_chain=on_chain,
        off_chain=off_chain,
    )


@app.post("/api/v1/verify/compare/{certificate_id}", response_model=CompareResponse)
async def compare_against_certificate(
    certificate_id: str,
    file: UploadFile = File(...),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> CompareResponse:
    record = db.query(AnalysisRecord).filter(AnalysisRecord.id == certificate_id).first()
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Certificate not found.")

    data, _safe_name, _mime, media_type = await _read_and_validate_upload(file, settings)
    candidate_hash = compute_sha256(data)
    try:
        candidate_ai = run_ml_forensics(
            data, media_type, candidate_hash, ml_mode=settings.signet_ml_mode, settings=settings
        )
    except CorruptMediaError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    hash_match = candidate_hash == record.media_hash
    tamper_detected = not hash_match
    verdict = VerdictEnum(record.verdict) if hash_match else VerdictEnum.TAMPERED
    byte_delta = abs(len(data) - record.file_size_bytes)

    details = (
        "Candidate media matches the sealed SHA-256 digest byte-for-byte."
        if hash_match
        else "SHA-256 digest mismatch against sealed certificate; tampering or re-encoding detected."
    )

    return CompareResponse(
        certificate_id=record.id,
        expected_media_hash=record.media_hash,
        candidate_media_hash=candidate_hash,
        hash_match=hash_match,
        tamper_detected=tamper_detected,
        verdict=verdict,
        byte_delta_bytes=byte_delta,
        sealed_ai_spoof_score_bps=record.ai_spoof_score,
        candidate_ai_spoof_score_bps=candidate_ai.ai_spoof_score_bps,
        details=details,
        compared_at=datetime.now(timezone.utc),
    )


@app.get("/api/v1/history", response_model=HistoryResponse)
def get_history(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    verdict: VerdictEnum | None = Query(default=None),
    db: Session = Depends(get_db),
) -> HistoryResponse:
    query = db.query(AnalysisRecord)
    if verdict is not None:
        query = query.filter(AnalysisRecord.verdict == verdict.value)

    total = query.count()
    rows = (
        query.order_by(AnalysisRecord.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    items = [
        HistoryItem(
            analysis_id=row.id,
            certificate_id=row.id if row.tx_hash else None,
            media_hash=row.media_hash,
            filename=row.filename_sanitized,
            media_type=row.media_type,
            ai_spoof_score_bps=row.ai_spoof_score,
            verdict=VerdictEnum(row.verdict),
            sealed=row.tx_hash is not None,
            tx_hash=row.tx_hash,
            created_at=row.created_at,
            sealed_at=row.sealed_at,
        )
        for row in rows
    ]

    return HistoryResponse(total=total, limit=limit, offset=offset, items=items)


@app.get("/api/v1/benchmarks", response_model=BenchmarkResponse)
def get_benchmarks(
    modality: Literal["audio", "visual", "all"] = Query(default="all"),
    codec: str | None = Query(default=None),
) -> BenchmarkResponse:
    bench_path = Path(__file__).resolve().parent / "data" / "benchmark_results.json"
    if not bench_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Benchmark results not yet generated. Run ml/benchmark_codecs.py first.",
        )

    payload = json.loads(bench_path.read_text(encoding="utf-8"))
    rows = payload.get("results", [])
    if modality != "all":
        rows = [r for r in rows if r.get("modality") == modality]
    if codec:
        rows = [r for r in rows if r.get("codec") == codec]
    payload["results"] = rows
    return BenchmarkResponse(**payload)


@app.get("/api/v1/demo-samples/{sample_name}")
def get_demo_sample(sample_name: str) -> FileResponse:
    if sample_name not in _ALLOWED_DEMO_SAMPLES:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Demo sample not found.",
        )
    filename, media_type = _ALLOWED_DEMO_SAMPLES[sample_name]
    target = (_DEMO_SAMPLES_DIR / filename).resolve()
    if target.parent != _DEMO_SAMPLES_DIR.resolve() or not target.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Demo sample file is unavailable.",
        )
    return FileResponse(path=target, media_type=media_type, filename=filename)


def _require_api_key(
    x_signet_api_key: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> None:
    """Enforce X-Signet-Api-Key when configured, or fail closed when SIGNET_REQUIRE_AUTH=true or in production."""
    configured = settings.signet_api_key.strip()
    must_enforce = settings.signet_require_auth or settings.signet_env.lower() not in {"dev", "test"}

    if configured:
        if not x_signet_api_key or not secrets.compare_digest(x_signet_api_key, configured):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing X-Signet-Api-Key header.",
            )
        return

    if must_enforce:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Server auth is required (SIGNET_REQUIRE_AUTH=true or prod mode), but SIGNET_API_KEY is not configured.",
        )


@app.post("/api/v1/revoke/{media_hash}", response_model=RevokeResponse)
def revoke_sealed_media(
    media_hash: str,
    body: RevokeRequest,
    _auth: None = Depends(_require_api_key),
    db: Session = Depends(get_db),
    chain: ChainClient = Depends(get_chain_client),
) -> RevokeResponse:
    """Revoke a sealed record on SignetRegistry.sol.

    Security note: When the backend relays sealMedia() through a single server wallet,
    that server wallet is the on-chain submitter. Application-level auth via
    SIGNET_API_KEY / SIGNET_REQUIRE_AUTH=true is mandatory to prevent unauthorized revocations.
    """
    if not _HASH_RE.match(media_hash):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="media_hash must be a 0x-prefixed 64-character hex SHA-256 digest.",
        )
    normalized = media_hash.lower()
    record = (
        db.query(AnalysisRecord)
        .filter(AnalysisRecord.media_hash == normalized)
        .order_by(AnalysisRecord.created_at.desc())
        .first()
    )
    if record is None or record.tx_hash is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No sealed record found for this media_hash.",
        )
    if record.revoked:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Record is already revoked.",
        )

    res = chain.revoke_on_chain(normalized, body.reason)
    record.revoked = True
    db.commit()
    return RevokeResponse(
        media_hash=normalized,
        revoked=True,
        tx_hash=res.tx_hash,
        chain_mode="on_chain" if res.chain_mode == "on_chain" else "offline_fallback",
        reason=body.reason,
    )


@app.delete("/api/v1/history", response_model=DeleteHistoryResponse)
def clear_history(
    _auth: None = Depends(_require_api_key),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> DeleteHistoryResponse:
    rows = db.query(AnalysisRecord).all()
    count = len(rows)
    for row in rows:
        if row.vault_blob_id:
            enc_path = (settings.signet_vault_dir / f"{row.vault_blob_id}.enc").resolve()
            if enc_path.parent == settings.signet_vault_dir.resolve() and enc_path.exists():
                enc_path.unlink()
    db.query(AnalysisRecord).delete()
    db.commit()
    return DeleteHistoryResponse(deleted_count=count, status="cleared")


@app.delete("/api/v1/history/{analysis_id}", response_model=DeleteHistoryResponse)
def delete_history_item(
    analysis_id: str,
    _auth: None = Depends(_require_api_key),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> DeleteHistoryResponse:
    row = db.query(AnalysisRecord).filter(AnalysisRecord.id == analysis_id).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found.")
    if row.vault_blob_id:
        enc_path = (settings.signet_vault_dir / f"{row.vault_blob_id}.enc").resolve()
        if enc_path.parent == settings.signet_vault_dir.resolve() and enc_path.exists():
            enc_path.unlink()
    db.delete(row)
    db.commit()
    return DeleteHistoryResponse(deleted_count=1, status="deleted")


@app.get("/api/v1/vault/{analysis_id}/decrypt")
def decrypt_vault_media(
    analysis_id: str,
    _auth: None = Depends(_require_api_key),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> Response:
    row = db.query(AnalysisRecord).filter(AnalysisRecord.id == analysis_id).first()
    if row is None or not row.vault_blob_id or not row.vault_nonce_hex:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Encrypted vault blob not found.")
    try:
        plaintext = decrypt_media_aes256(
            blob_id=row.vault_blob_id,
            nonce_hex=row.vault_nonce_hex,
            key=settings.get_aes_key(),
            vault_dir=settings.signet_vault_dir,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Vault blob unavailable: {exc}",
        ) from exc

    return Response(
        content=plaintext,
        media_type=row.mime_type,
        headers={
            "Content-Disposition": f'attachment; filename="{row.filename_sanitized}"',
        },
    )


@app.get("/api/v1/export/{analysis_id}")
def export_provenance_bundle(
    analysis_id: str,
    db: Session = Depends(get_db),
) -> JSONResponse:
    row = db.query(AnalysisRecord).filter(AnalysisRecord.id == analysis_id).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found.")
    bundle = {
        "@context": "https://w3id.org/security/v2",
        "type": "SignetProvenanceDossier",
        "analysis_id": row.id,
        "filename": row.filename_sanitized,
        "mime_type": row.mime_type,
        "media_hash": row.media_hash,
        "perceptual_hash": row.perceptual_hash,
        "report_hash": row.report_hash,
        "verdict": row.verdict,
        "verdict_rationale": row.verdict_rationale,
        "ai_spoof_score_bps": row.ai_spoof_score,
        "c2pa": json.loads(row.c2pa_json or "{}"),
        "container_metadata": json.loads(row.exif_json or "{}"),
        "on_chain": {
            "sealed": row.tx_hash is not None,
            "tx_hash": row.tx_hash,
            "block_number": row.block_number,
            "contract_address": row.contract_address,
            "chain_id": row.chain_id,
            "revoked": row.revoked,
        },
        "verify_url": f"http://localhost:5173/verify?hash={row.media_hash}",
    }
    return JSONResponse(
        content=bundle,
        headers={
            "Content-Disposition": f'attachment; filename="signet-dossier-{row.id[:8]}.json"',
        },
    )


@app.post("/api/v1/rag/query", response_model=RagQueryResponse)
def rag_query(
    body: RagQueryRequest,
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> RagQueryResponse:
    return query_forensic_rag(
        question=body.question,
        db=db,
        settings=settings,
        analysis_id=body.analysis_id,
        media_hash=body.media_hash,
        top_k=body.top_k,
    )


@app.post("/api/v1/records/{analysis_id}/attach-tx", response_model=AttachTxResponse)
def attach_user_wallet_tx(
    analysis_id: str,
    body: AttachTxRequest,
    db: Session = Depends(get_db),
    chain: ChainClient = Depends(get_chain_client),
) -> AttachTxResponse:
    """Attach an externally signed user wallet tx_hash ONLY after verifying the receipt on-chain."""
    record = db.query(AnalysisRecord).filter(AnalysisRecord.id == analysis_id).first()
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found.")

    if not chain.is_connected():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Blockchain RPC is unreachable; cannot verify transaction receipt on-chain.",
        )

    try:
        receipt = chain.w3.eth.get_transaction_receipt(body.tx_hash)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Transaction receipt not found or invalid: {exc}",
        ) from exc

    if not receipt or int(receipt.get("status", 0)) != 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Transaction was reverted or unconfirmed on-chain.",
        )

    tx_to = str(receipt.get("to") or "").lower()
    expected_contract = str(chain.contract_address or "").lower()
    if not expected_contract or tx_to != expected_contract:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Transaction recipient does not match configured SignetRegistry contract address.",
        )

    # Confirm the MediaSealed log matches this record's mediaHash if logs are present
    expected_topic = record.media_hash.lower()
    log_matched = False
    for entry in receipt.get("logs", []) or []:
        topics = [t.hex().lower() if hasattr(t, "hex") else str(t).lower() for t in (entry.get("topics") or [])]
        if any(t.endswith(expected_topic.removeprefix("0x")) for t in topics):
            log_matched = True
            break
    if not log_matched:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Transaction logs do not contain a MediaSealed event for this record's mediaHash.",
        )

    verify = chain.verify_on_chain(record.media_hash)
    if not verify.anchored:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Transaction did not anchor this record's mediaHash in SignetRegistry.",
        )

    record.tx_hash = body.tx_hash
    record.block_number = int(receipt["blockNumber"])
    record.contract_address = verify.contract_address
    record.chain_id = int(chain.w3.eth.chain_id)
    record.chain_timestamp = verify.timestamp
    record.sealed_at = datetime.now(timezone.utc)
    db.commit()

    return AttachTxResponse(
        analysis_id=record.id,
        tx_hash=body.tx_hash,
        block_number=record.block_number,
        chain_id=record.chain_id,
        submitter=verify.submitter or body.submitter,
        verified_on_chain=True,
    )


@app.post("/api/v1/batch/merkle")
def compute_merkle_batch(
    payload: dict,
    db: Session = Depends(get_db),
) -> dict:
    """Compute a sorted-pair keccak256 Merkle root and proofs compatible with SignetMerkleBatch.sol."""
    ids = payload.get("analysis_ids") or []
    if not isinstance(ids, list) or len(ids) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide a non-empty 'analysis_ids' list.",
        )
    records = db.query(AnalysisRecord).filter(AnalysisRecord.id.in_(ids)).all()
    if not records:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No matching analysis records found.",
        )
    ordered_hashes = [r.media_hash for r in records]
    root, proofs = build_merkle_tree(ordered_hashes)
    return {
        "merkle_root": root,
        "leaf_count": len(ordered_hashes),
        "leaf_hashes": ordered_hashes,
        "proofs": proofs,
    }
