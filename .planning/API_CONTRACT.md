# Signet — API Contract Specification (`v1`)

Base path: `/api/v1`

## Shared Conventions
- **Media & Report Hashes**: `0x`-prefixed 64-character lowercase hexadecimal SHA-256 digests (`^0x[0-9a-f]{64}$`).
- **Spoof Score**: `ai_spoof_score_bps` is an integer in `[0, 10000]` (basis points; `10000` = `100.00%` spoof probability).
- **Timestamps**: ISO 8601 UTC strings (`YYYY-MM-DDTHH:MM:SSZ`) for API responses; `uint256` Unix epoch seconds on-chain.
- **Dual-Layer Verdict Enum**:
  - `AUTHENTIC`: Valid C2PA provenance AND AI forensics indicates authentic (`ai_spoof_score_bps < 5000`).
  - `SUSPICIOUS`: Missing/untrusted C2PA with authentic AI score, OR valid C2PA with elevated AI spoof score.
  - `TAMPERED`: Invalid/corrupted C2PA with spoofed AI score, OR candidate file hash mismatch during comparison.
  - `UNVERIFIED`: Analysis could not be completed or media is unsupported.
- **Error Envelope**:
  ```json
  {
    "detail": "Human-readable error explanation",
    "error_code": "ERR_MACHINE_CODE"
  }
  ```

---

## 1. `POST /api/v1/analyze`
Upload a media file for C2PA manifest inspection and multimodal AI deepfake analysis. Does **not** anchor on-chain yet.

### Request
- **Content-Type**: `multipart/form-data`
- **Form Fields**:
  - `file` (required): Binary media file (validated for max size and allowed MIME types: `audio/*`, `video/*`, `image/*`).
  - `ml_mode` (optional, string): `"light"` or `"real"`. Defaults to server `SIGNET_ML_MODE`.

### Response (`200 OK`)
```json
{
  "analysis_id": "7f3c9b2e-4a1d-4e8a-9c31-1a2b3c4d5e6f",
  "media_hash": "0x9b71d224bd62f3785d96d46ad3ea3d73319bfbc2890caadae2dff72519673ca7",
  "report_hash": "0x4e07408562bedb8b60ce05c1decfe3ad16b72230967de01f640b7e4729b49fce",
  "filename": "interview_clip.wav",
  "media_type": "audio",
  "mime_type": "audio/wav",
  "file_size_bytes": 1048576,
  "c2pa": {
    "present": true,
    "valid": true,
    "signer": "Signet Studio CA",
    "claim_generator": "c2pa-python/0.6",
    "errors": []
  },
  "ai_forensics": {
    "ml_mode": "light",
    "ai_spoof_score_bps": 820,
    "ai_confidence": 0.918,
    "audio_score_bps": 820,
    "visual_score_bps": null,
    "model_versions": {
      "audio": "wav2vec2-base-light-v1",
      "visual": null
    },
    "segment_scores": [
      { "start_sec": 0.0, "end_sec": 2.0, "spoof_score_bps": 790 },
      { "start_sec": 2.0, "end_sec": 4.0, "spoof_score_bps": 850 }
    ]
  },
  "verdict": "AUTHENTIC",
  "verdict_rationale": "Valid C2PA manifest and low AI spoof probability (8.20%).",
  "created_at": "2026-12-12T17:05:00Z"
}
```

### Error Responses
- `400 Bad Request`: Invalid MIME type or malformed upload (`ERR_INVALID_MIME`).
- `413 Payload Too Large`: Exceeds configured max upload size (`ERR_FILE_TOO_LARGE`).

---

## 2. `POST /api/v1/seal/{analysis_id}`
Encrypt the analyzed media off-chain via AES-256-GCM (unique 12-byte nonce) and anchor its provenance record on `SignetRegistry.sol`.

### Path Parameters
- `analysis_id` (UUID string, required)

### Request (`application/json`, optional)
```json
{
  "encrypt_vault": true
}
```

### Response (`201 Created`)
```json
{
  "certificate_id": "c1a8e412-9d0b-4f77-b310-88a12f4c9e01",
  "analysis_id": "7f3c9b2e-4a1d-4e8a-9c31-1a2b3c4d5e6f",
  "media_hash": "0x9b71d224bd62f3785d96d46ad3ea3d73319bfbc2890caadae2dff72519673ca7",
  "report_hash": "0x4e07408562bedb8b60ce05c1decfe3ad16b72230967de01f640b7e4729b49fce",
  "ai_spoof_score_bps": 820,
  "verdict": "AUTHENTIC",
  "vault_status": "encrypted",
  "cipher": "AES-256-GCM",
  "tx_hash": "0xabc1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcd",
  "block_number": 42,
  "contract_address": "0x5FbDB2315678afecb367f032d93F642f64180aa3",
  "chain_id": 31337,
  "on_chain_timestamp": 1797095160,
  "sealed_at": "2026-12-12T17:06:00Z"
}
```

### Error Responses
- `404 Not Found`: `analysis_id` does not exist (`ERR_ANALYSIS_NOT_FOUND`).
- `409 Conflict`: `media_hash` already anchored on-chain; `SignetRegistry.sol` reverted (`ERR_DUPLICATE_MEDIA_HASH`).

---

## 3. `GET /api/v1/verify/{media_hash}`
Verify a `media_hash` against the on-chain `SignetRegistry.sol` contract and local off-chain metadata.

### Path Parameters
- `media_hash` (`0x`-prefixed 64-char hex string, required)

### Response (`200 OK`)
```json
{
  "found": true,
  "integrity_status": "MATCH",
  "on_chain": {
    "anchored": true,
    "media_hash": "0x9b71d224bd62f3785d96d46ad3ea3d73319bfbc2890caadae2dff72519673ca7",
    "report_hash": "0x4e07408562bedb8b60ce05c1decfe3ad16b72230967de01f640b7e4729b49fce",
    "ai_spoof_score_bps": 820,
    "verdict": "AUTHENTIC",
    "timestamp": 1797095160,
    "submitter": "0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266",
    "contract_address": "0x5FbDB2315678afecb367f032d93F642f64180aa3"
  },
  "off_chain": {
    "certificate_id": "c1a8e412-9d0b-4f77-b310-88a12f4c9e01",
    "analysis_id": "7f3c9b2e-4a1d-4e8a-9c31-1a2b3c4d5e6f",
    "filename": "interview_clip.wav",
    "media_type": "audio",
    "c2pa_valid": true,
    "sealed_at": "2026-12-12T17:06:00Z"
  }
}
```
If not found on-chain, returns `200 OK` with `"found": false`, `"integrity_status": "NOT_FOUND"`, `"on_chain": { "anchored": false, ... }`, and `"off_chain": null`.

### Error Responses
- `422 Unprocessable Entity`: Malformed `media_hash` format (`ERR_INVALID_HASH`).

---

## 4. `POST /api/v1/verify/compare/{certificate_id}`
Upload a candidate media file to compare its cryptographic digest and AI spoof score against an existing sealed certificate.

### Path Parameters
- `certificate_id` (UUID string, required)

### Request
- **Content-Type**: `multipart/form-data`
- **Form Fields**:
  - `file` (required): Candidate binary media file.

### Response (`200 OK`)
```json
{
  "certificate_id": "c1a8e412-9d0b-4f77-b310-88a12f4c9e01",
  "expected_media_hash": "0x9b71d224bd62f3785d96d46ad3ea3d73319bfbc2890caadae2dff72519673ca7",
  "candidate_media_hash": "0x1111111111111111111111111111111111111111111111111111111111111111",
  "hash_match": false,
  "tamper_detected": true,
  "verdict": "TAMPERED",
  "byte_delta_bytes": 4096,
  "sealed_ai_spoof_score_bps": 820,
  "candidate_ai_spoof_score_bps": 6410,
  "details": "SHA-256 digest mismatch against sealed on-chain record; candidate exhibits elevated spoof probability.",
  "compared_at": "2026-12-12T17:10:00Z"
}
```

### Error Responses
- `404 Not Found`: `certificate_id` not found (`ERR_CERTIFICATE_NOT_FOUND`).

---

## 5. `GET /api/v1/benchmarks`
Retrieve codec compression robustness benchmark metrics and generated editorial chart references.

### Query Parameters
- `modality` (optional): `"audio" | "video" | "all"` (default `"all"`).
- `codec` (optional): e.g. `"aac"`, `"opus"`, `"mp3"`, `"h264"`.

### Response (`200 OK`)
```json
{
  "generated_at": "2026-12-12T17:00:00Z",
  "ml_mode": "light",
  "summary": {
    "best_codec": "opus-128k",
    "worst_codec": "mp3-32k",
    "mean_auroc": 0.912
  },
  "results": [
    {
      "codec": "opus",
      "bitrate_kbps": 128,
      "modality": "audio",
      "accuracy": 0.94,
      "f1_score": 0.935,
      "auroc": 0.968,
      "spoof_score_drift_bps": 180,
      "sample_count": 50
    }
  ],
  "chart_assets": [
    {
      "id": "auroc-by-codec",
      "title": "Detector AUROC Across Lossy Codecs",
      "url": "/static/benchmarks/auroc_by_codec.png"
    }
  ]
}
```

---

## 6. `GET /api/v1/history`
Paginated audit log of analyzed and sealed media records.

### Query Parameters
- `limit` (optional, int, default `20`, max `100`)
- `offset` (optional, int, default `0`)
- `verdict` (optional, string): filter by `AUTHENTIC | SUSPICIOUS | TAMPERED | UNVERIFIED`.

### Response (`200 OK`)
```json
{
  "total": 1,
  "limit": 20,
  "offset": 0,
  "items": [
    {
      "analysis_id": "7f3c9b2e-4a1d-4e8a-9c31-1a2b3c4d5e6f",
      "certificate_id": "c1a8e412-9d0b-4f77-b310-88a12f4c9e01",
      "media_hash": "0x9b71d224bd62f3785d96d46ad3ea3d73319bfbc2890caadae2dff72519673ca7",
      "filename": "interview_clip.wav",
      "media_type": "audio",
      "ai_spoof_score_bps": 820,
      "verdict": "AUTHENTIC",
      "sealed": true,
      "tx_hash": "0xabc1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcd",
      "created_at": "2026-12-12T17:05:00Z",
      "sealed_at": "2026-12-12T17:06:00Z"
    }
  ]
}
```
