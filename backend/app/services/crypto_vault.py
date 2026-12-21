import hashlib
import io
import json
import os
import uuid
import wave
from pathlib import Path
from typing import Any

import c2pa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from mutagen import File as MutagenFile
from PIL import Image

from app.models.schemas import C2PAInfo, ContainerMetadata

_SUSPICIOUS_SOFTWARE_KEYWORDS = (
    "photoshop",
    "gimp",
    "stable diffusion",
    "midjourney",
    "dall-e",
    "elevenlabs",
    "ffmpeg",
)


def compute_sha256(data: bytes) -> str:
    """Return 0x-prefixed 64-char lowercase hex SHA-256 digest matching Solidity bytes32."""
    return "0x" + hashlib.sha256(data).hexdigest()


def compute_report_hash(report_payload: dict[str, Any]) -> str:
    """Return deterministic 0x-prefixed SHA-256 digest of canonicalized report JSON."""
    canonical = json.dumps(report_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "0x" + hashlib.sha256(canonical).hexdigest()


def load_vault_key_from_env() -> bytes:
    """Load the 32-byte AES-256-GCM vault key directly from env with prod guard."""
    raw_hex = (os.getenv("SIGNET_VAULT_KEY") or os.getenv("SIGNET_AES_KEY_HEX") or "").strip()
    if raw_hex:
        try:
            key = bytes.fromhex(raw_hex)
        except ValueError as exc:
            raise ValueError("SIGNET_VAULT_KEY / SIGNET_AES_KEY_HEX must be valid hexadecimal") from exc
        if len(key) != 32:
            raise ValueError("SIGNET_VAULT_KEY / SIGNET_AES_KEY_HEX must decode to exactly 32 bytes (64 hex chars)")
        return key

    env = (os.getenv("SIGNET_ENV") or "dev").strip().lower()
    allow_ephemeral = (os.getenv("SIGNET_ALLOW_EPHEMERAL_KEY") or "").strip().lower() in {"1", "true", "yes"}
    if env in {"dev", "test"} or allow_ephemeral:
        return os.urandom(32)

    raise RuntimeError(
        "Persistent SIGNET_VAULT_KEY (or SIGNET_AES_KEY_HEX) must be set when SIGNET_ENV != 'dev'. "
        "Refusing to generate an ephemeral key in production."
    )


def _safe_vault_path(vault_dir: Path, blob_id: str) -> Path:
    """Validate blob_id is a strict UUID and resolve strictly inside vault_dir."""
    parsed = uuid.UUID(blob_id)
    normalized_id = str(parsed)
    vault_root = vault_dir.resolve()
    vault_root.mkdir(parents=True, exist_ok=True)
    target = (vault_root / f"{normalized_id}.enc").resolve()
    if target.parent != vault_root:
        raise ValueError("Invalid vault path traversal attempt")
    return target


def encrypt_media_aes256(
    data: bytes,
    key: bytes,
    vault_dir: Path,
    blob_id: str | None = None,
) -> tuple[str, str]:
    """Encrypt media bytes with AES-256-GCM and a fresh 12-byte random nonce."""
    if len(key) != 32:
        raise ValueError("AES-256-GCM requires a 32-byte key")
    assigned_id = str(uuid.UUID(blob_id)) if blob_id else str(uuid.uuid4())
    target_path = _safe_vault_path(vault_dir, assigned_id)
    nonce = os.urandom(12)
    ciphertext = AESGCM(key).encrypt(nonce, data, None)
    target_path.write_bytes(ciphertext)
    return assigned_id, nonce.hex()


def decrypt_media_aes256(
    blob_id: str,
    nonce_hex: str,
    key: bytes,
    vault_dir: Path,
) -> bytes:
    """Decrypt media bytes from the off-chain AES-256-GCM vault."""
    if len(key) != 32:
        raise ValueError("AES-256-GCM requires a 32-byte key")
    nonce = bytes.fromhex(nonce_hex)
    if len(nonce) != 12:
        raise ValueError("AES-256-GCM nonce must be exactly 12 bytes")
    target_path = _safe_vault_path(vault_dir, blob_id)
    ciphertext = target_path.read_bytes()
    return AESGCM(key).decrypt(nonce, ciphertext, None)


_AI_DIGITAL_SOURCE_MARKERS = (
    "trainedalgorithmicmedia",
    "compositewithtrainedalgorithmicmedia",
)
_AI_CLAIM_GENERATORS = (
    "chatgpt",
    "openai",
    "dall-e",
    "dalle",
    "midjourney",
    "firefly",
    "sora",
    "runway",
    "stable diffusion",
)


def _detect_c2pa_ai_declaration(active_manifest: dict[str, Any], claim_generator: str | None) -> bool:
    """Inspect C2PA assertions/actions and claim_generator for explicit AI-generation markers."""
    gen_lower = (claim_generator or "").lower()
    if any(kw in gen_lower for kw in _AI_CLAIM_GENERATORS):
        return True

    serialized = json.dumps(active_manifest).lower()
    if any(marker in serialized for marker in _AI_DIGITAL_SOURCE_MARKERS):
        return True

    for assertion in active_manifest.get("assertions", []) or []:
        if not isinstance(assertion, dict):
            continue
        blob = json.dumps(assertion).lower()
        if any(marker in blob for marker in _AI_DIGITAL_SOURCE_MARKERS):
            return True
    return False


_HARD_TAMPER_CODES = (
    "assertion.datahash.mismatch",
    "claimsignature.mismatch",
    "assertion.hasheduri.mismatch",
    "assertion.bmffhash.mismatch",
)
_TRUST_WARNING_CODES = (
    "signingcredential.untrusted",
    "signingcredential.ocsp.skipped",
)


def _is_hard_tamper_code(code: str) -> bool:
    low = code.lower()
    if any(k in low for k in _HARD_TAMPER_CODES):
        return True
    if "mismatch" in low or "corrupt" in low:
        return True
    if any(k in low for k in _TRUST_WARNING_CODES):
        return False
    return False


def inspect_c2pa_manifest(data: bytes, mime_type: str) -> C2PAInfo:
    """Inspect embedded C2PA Content Credentials using c2pa-python with graceful fallback."""
    try:
        with c2pa.Reader(mime_type, io.BytesIO(data)) as reader:
            manifest_json = json.loads(reader.json())
        active_label = manifest_json.get("active_manifest")
        manifests = manifest_json.get("manifests", {})
        active = manifests.get(active_label, {}) if active_label else {}
        validation_status = manifest_json.get("validation_status", []) or []

        status_codes = [
            str(item.get("code"))
            for item in validation_status
            if isinstance(item, dict) and item.get("code")
        ]
        errors = [
            str(item.get("explanation") or item.get("code") or item)
            for item in validation_status
            if isinstance(item, dict) and item.get("code")
        ]

        sig_info = active.get("signature_info") or {}
        signer = sig_info.get("issuer") or sig_info.get("common_name")
        claim_generator = active.get("claim_generator")
        has_c2pa = bool(active or manifests)
        c2pa_tampered = has_c2pa and any(_is_hard_tamper_code(c) for c in status_codes)
        valid = has_c2pa and not c2pa_tampered
        declares_ai = _detect_c2pa_ai_declaration(active, claim_generator) if has_c2pa else False

        if not has_c2pa:
            status_code = "c2pa.manifest.missing_or_stripped"
        elif c2pa_tampered:
            status_code = "c2pa.manifest.invalid"
        elif status_codes:
            status_code = "c2pa.manifest.valid_untrusted_root"
        else:
            status_code = "c2pa.manifest.valid"

        return C2PAInfo(
            has_c2pa=has_c2pa,
            valid=valid,
            c2pa_tampered=c2pa_tampered,
            c2pa_declares_ai=declares_ai,
            signer=signer,
            claim_generator=claim_generator,
            status_code=status_code,
            errors=errors,
        )
    except Exception as exc:
        err_msg = str(exc)
        low_err = err_msg.lower()
        is_corrupt = "corrupt" in low_err or "jumbf" in low_err and "notfound" not in low_err
        return C2PAInfo(
            has_c2pa=is_corrupt,
            valid=False,
            c2pa_tampered=is_corrupt,
            c2pa_declares_ai=False,
            signer=None,
            claim_generator=None,
            status_code="c2pa.manifest.invalid" if is_corrupt else "c2pa.manifest.missing_or_stripped",
            errors=[err_msg] if err_msg else [],
        )


def extract_container_metadata(data: bytes, mime_type: str) -> ContainerMetadata:
    """Extract EXIF/container metadata for images and audio, flagging anomalies."""
    flags: list[str] = []
    details: dict[str, Any] = {}

    if mime_type.startswith("image/"):
        try:
            with Image.open(io.BytesIO(data)) as img:
                details["format"] = img.format
                details["width"] = img.width
                details["height"] = img.height
                details["mode"] = img.mode
                exif = img.getexif()
                exif_dict = {str(k): str(v) for k, v in exif.items()} if exif else {}
                if not exif_dict:
                    flags.append("missing_exif_metadata")
                else:
                    details["exif_tag_count"] = len(exif_dict)
                    software = exif_dict.get("305", "").lower()
                    if any(kw in software for kw in _SUSPICIOUS_SOFTWARE_KEYWORDS):
                        flags.append(f"editing_software_detected:{software}")
                return ContainerMetadata(
                    format_name=img.format,
                    has_metadata=bool(exif_dict),
                    suspicious_flags=flags,
                    details=details,
                )
        except Exception as exc:
            return ContainerMetadata(
                format_name=None,
                has_metadata=False,
                suspicious_flags=["image_metadata_parse_error"],
                details={"error": str(exc)},
            )

    if mime_type.startswith("audio/"):
        if mime_type in ("audio/wav", "audio/x-wav"):
            try:
                with wave.open(io.BytesIO(data), "rb") as wf:
                    frames = wf.getnframes()
                    rate = wf.getframerate()
                    duration = round(frames / float(rate), 3) if rate else 0.0
                    details.update(
                        {
                            "channels": wf.getnchannels(),
                            "sample_rate_hz": rate,
                            "sample_width_bytes": wf.getsampwidth(),
                            "duration_sec": duration,
                        }
                    )
                return ContainerMetadata(
                    format_name="WAV",
                    has_metadata=True,
                    suspicious_flags=flags,
                    details=details,
                )
            except Exception as exc:
                flags.append("wav_header_parse_error")
                details["error"] = str(exc)

        try:
            audio = MutagenFile(io.BytesIO(data))
            if audio is not None:
                info = getattr(audio, "info", None)
                if info is not None:
                    details["duration_sec"] = round(float(getattr(info, "length", 0.0)), 3)
                    details["bitrate"] = getattr(info, "bitrate", None)
                    details["sample_rate_hz"] = getattr(info, "sample_rate", None)
                tags = dict(audio.tags) if getattr(audio, "tags", None) else {}
                if not tags:
                    flags.append("missing_audio_tags")
                else:
                    details["tag_keys"] = list(tags.keys())[:15]
                return ContainerMetadata(
                    format_name=type(audio).__name__,
                    has_metadata=bool(tags),
                    suspicious_flags=flags,
                    details=details,
                )
        except Exception as exc:
            flags.append("audio_metadata_parse_error")
            details["error"] = str(exc)

    return ContainerMetadata(
        format_name=mime_type,
        has_metadata=False,
        suspicious_flags=["container_metadata_unavailable"],
        details=details,
    )


def _dhash_pil(img: Image.Image) -> str:
    """Compute 64-bit difference perceptual hash (16 hex chars) for an image."""
    gray = img.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    pixels = list(gray.get_flattened_data())
    bits = 0
    for row in range(8):
        offset = row * 9
        for col in range(8):
            bits = (bits << 1) | (1 if pixels[offset + col] > pixels[offset + col + 1] else 0)
    return f"{bits:016x}"


def compute_perceptual_hash(data: bytes, media_type: str) -> str:
    """Compute a 64-bit perceptual hash for near-duplicate / recompression matching."""
    if media_type == "image":
        try:
            with Image.open(io.BytesIO(data)) as img:
                return _dhash_pil(img)
        except Exception:
            pass
    elif media_type == "audio":
        # 64-bin energy delta fingerprint over audio payload
        payload = data[44:] if data[:4] == b"RIFF" and len(data) > 64 else data
        if len(payload) >= 65:
            step = max(1, len(payload) // 65)
            energies = [
                sum(payload[i * step : (i + 1) * step]) / step for i in range(65)
            ]
            bits = 0
            for idx in range(64):
                bits = (bits << 1) | (1 if energies[idx] > energies[idx + 1] else 0)
            return f"{bits:016x}"

    # Fallback 64-bit structural fingerprint
    return hashlib.sha256(data).hexdigest()[:16]


def perceptual_hamming_distance(h1: str | None, h2: str | None) -> int:
    """Return Hamming bit distance between two 16-char hex perceptual hashes."""
    if not h1 or not h2 or len(h1) != len(h2):
        return 64
    try:
        return (int(h1, 16) ^ int(h2, 16)).bit_count()
    except ValueError:
        return 64
