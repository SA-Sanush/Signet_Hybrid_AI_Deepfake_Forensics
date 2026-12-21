import ipaddress
import json
import socket
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.database import get_db
from app.db.models import AnalysisRecord
from app.services.crypto_vault import compute_perceptual_hash, perceptual_hamming_distance

router = APIRouter(tags=["c2pa-soft-binding"])

_SUPPORTED_ALGS = [
    "com.signet.dhash64.v1",
    "com.signet.audio-energy64.v1",
]
_PLANNED_ALGS = [
    "org.c2pa.pdq",
    "com.signet.embedding.v1",
]


class ByBindingRequest(BaseModel):
    alg: str = Field(min_length=1, max_length=128)
    value: str = Field(min_length=4, max_length=256)
    maxDistance: int = Field(default=6, ge=0, le=32)


def _match_record_to_dict(rec: AnalysisRecord, distance: int) -> dict:
    c2pa = json.loads(rec.c2pa_json or "{}")
    return {
        "analysisId": rec.id,
        "mediaHash": rec.media_hash,
        "perceptualHash": rec.perceptual_hash,
        "hammingDistance": distance,
        "filename": rec.filename_sanitized,
        "mediaType": rec.media_type,
        "verdict": rec.verdict,
        "sealed": rec.tx_hash is not None,
        "txHash": rec.tx_hash,
        "c2paStatus": c2pa.get("status_code", "c2pa.manifest.missing_or_stripped"),
        "c2paValid": bool(c2pa.get("valid", False)),
        "verifyUrl": f"/verify?hash={rec.media_hash}",
    }


def _find_matches(db: Session, binding: str, max_distance: int, media_type: str | None = None) -> list[dict]:
    query = db.query(AnalysisRecord).filter(AnalysisRecord.perceptual_hash.is_not(None))
    if media_type:
        query = query.filter(AnalysisRecord.media_type == media_type)
    candidates = query.order_by(AnalysisRecord.created_at.desc()).limit(250).all()

    matches: list[dict] = []
    for rec in candidates:
        dist = perceptual_hamming_distance(binding.lower(), (rec.perceptual_hash or "").lower())
        if dist <= max_distance:
            matches.append(_match_record_to_dict(rec, dist))
    matches.sort(key=lambda m: m["hammingDistance"])
    return matches


def _is_unsafe_ssrf_url(raw_url: str) -> bool:
    """Block non-HTTP(S) schemes and private/loopback/link-local/reserved IP targets."""
    try:
        parsed = urlparse(raw_url)
    except Exception:
        return True
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return True
    host = parsed.hostname.strip().lower()
    if host in {"localhost", "metadata.google.internal"}:
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None)
        for info in infos:
            addr = info[4][0]
            ip = ipaddress.ip_address(addr)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
                return True
    except socket.gaierror:
        return False
    return False


@router.get("/.well-known/c2pa-soft-binding-resolution")
def well_known_soft_binding() -> dict:
    return {
        "c2paSpecificationVersion": "2.5.0",
        "apiVersion": "v1",
        "serviceName": "Signet Soft Binding Resolution Service",
        "softBindingAlgorithms": _SUPPORTED_ALGS,
        "plannedAlgorithms": _PLANNED_ALGS,
        "notes": (
            "com.signet.dhash64.v1 and com.signet.audio-energy64.v1 are custom/experimental soft bindings. "
            "dHash does not reliably survive heavy cropping, mirroring, or aspect-ratio changes."
        ),
        "links": {
            "capabilities": "/services/capabilities",
            "byContent": "/v1/matches/byContent",
            "byBinding": "/v1/matches/byBinding",
            "byReference": "/v1/matches/byReference",
        },
    }


@router.get("/services/capabilities")
def service_capabilities(settings: Settings = Depends(get_settings)) -> dict:
    return {
        "c2paSpecificationVersion": "2.5.0",
        "apiVersion": "v1",
        "supportedMimeTypes": [
            "image/jpeg",
            "image/png",
            "image/webp",
            "audio/wav",
            "audio/mpeg",
            "audio/flac",
            "audio/ogg",
            "video/mp4",
        ],
        "softBindingAlgorithms": _SUPPORTED_ALGS,
        "maxPayloadBytes": settings.signet_max_upload_bytes,
        "byReferenceEnabled": settings.signet_enable_by_reference,
        "authRequired": bool(settings.signet_api_key.strip()) or settings.signet_require_auth,
    }


@router.post("/v1/matches/byContent")
async def match_by_content(
    file: UploadFile = File(...),
    maxDistance: int = Query(default=6, ge=0, le=32),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> dict:
    data = await file.read(settings.signet_max_upload_bytes + 1)
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")
    if len(data) > settings.signet_max_upload_bytes:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="File exceeds max upload size.")

    mime = (file.content_type or "").split(";")[0].strip().lower()
    media_type = "audio" if mime.startswith("audio/") else ("video" if mime.startswith("video/") else "image")
    alg = "com.signet.audio-energy64.v1" if media_type == "audio" else "com.signet.dhash64.v1"
    binding = compute_perceptual_hash(data, media_type)
    matches = _find_matches(db, binding, maxDistance, media_type=media_type)
    return {
        "c2paSpecificationVersion": "2.5.0",
        "algorithm": alg,
        "bindingValue": binding,
        "maxDistance": maxDistance,
        "matches": matches,
    }


@router.get("/v1/matches/byBinding")
def match_by_binding_get(
    alg: str = Query(..., min_length=1, max_length=128),
    value: str = Query(..., min_length=4, max_length=256),
    maxDistance: int = Query(default=6, ge=0, le=32),
    db: Session = Depends(get_db),
) -> dict:
    if alg not in _SUPPORTED_ALGS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported algorithm '{alg}'. Supported: {_SUPPORTED_ALGS}",
        )
    media_type = "audio" if "audio" in alg else None
    matches = _find_matches(db, value, maxDistance, media_type=media_type)
    return {
        "c2paSpecificationVersion": "2.5.0",
        "algorithm": alg,
        "bindingValue": value,
        "maxDistance": maxDistance,
        "matches": matches,
    }


@router.post("/v1/matches/byBinding")
def match_by_binding_post(
    body: ByBindingRequest,
    db: Session = Depends(get_db),
) -> dict:
    if body.alg not in _SUPPORTED_ALGS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported algorithm '{body.alg}'. Supported: {_SUPPORTED_ALGS}",
        )
    media_type = "audio" if "audio" in body.alg else None
    matches = _find_matches(db, body.value, body.maxDistance, media_type=media_type)
    return {
        "c2paSpecificationVersion": "2.5.0",
        "algorithm": body.alg,
        "bindingValue": body.value,
        "maxDistance": body.maxDistance,
        "matches": matches,
    }


@router.get("/v1/matches/byReference")
def match_by_reference(
    url: str = Query(..., min_length=4, max_length=2048),
    settings: Settings = Depends(get_settings),
) -> dict:
    if _is_unsafe_ssrf_url(url):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsafe reference URL rejected (only public HTTP/HTTPS targets allowed; loopback/private IPs blocked).",
        )
    if not settings.signet_enable_by_reference:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="byReference resolution is disabled by default (SIGNET_ENABLE_BY_REFERENCE=false).",
        )
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="Remote URL fetching is not enabled in this local build.",
    )
