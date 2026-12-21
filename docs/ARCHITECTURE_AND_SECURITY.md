# Signet — Architecture & Security Reference

## 1. End-to-End Forensic Sequence Diagram

```mermaid
sequenceDiagram
    participant U as User / Browser Wallet
    participant API as FastAPI Backend
    participant C2PA as C2PA v2.5 Inspector
    participant ML as Dual-ViT / Audio Models
    participant Vault as AES-256-GCM Vault
    participant Chain as SignetRegistry / SignetMerkleBatch

    U->>API: POST /api/v1/analyze (media file)
    API->>API: Validate extension, MIME & magic bytes (<= 25 MB, 40 MP cap)
    API->>API: Compute SHA-256 + 64-bit pHash (dHash / energy)
    API->>C2PA: Inspect JUMBF manifest & trainedAlgorithmicMedia
    API->>ML: Run audio (Wav2Vec 2.0 / XLS-R) or visual (Dual-ViT + ELA)
    API->>Vault: Encrypt raw bytes with AES-256-GCM (unique 12-byte nonce)
    API-->>U: Verdict, verdict_detail, saliency heatmap, SHA-256, pHash, RAG context
    alt Direct MetaMask Ownership
        U->>Chain: sealMedia() via EIP-1193 wallet (msg.sender = owner)
        U->>API: POST /api/v1/records/{id}/attach-tx (receipt + MediaSealed verified)
    else Server Relay Mode
        U->>API: POST /api/v1/seal/{id} (API-key guarded)
        API->>Chain: sealMedia() via server wallet
    end
```

## 2. STRIDE Threat Matrix

| Threat | Signet Mitigation | Remaining Gap (Honest Disclosure) |
|---|---|---|
| **Spoofing** (fake uploader / forged seal) | `attach-tx` checks `receipt.status == 1`, `receipt.to == SignetRegistry`, and `MediaSealed` topic; optional `X-Signet-Api-Key` (`secrets.compare_digest`). | Single-wallet server relay makes the server wallet the on-chain `submitter`; use direct MetaMask sealing for true creator ownership. |
| **Tampering** (1-byte edit / MIME spoof / malicious image) | SHA-256 avalanche check, pure-Python magic-byte validation (`415`), `Image.MAX_IMAGE_PIXELS=40_000_000`, `SignetRegistry.sol` duplicate-hash revert, sorted-pair `keccak256` Merkle proofs. | `dHash` soft binding does not survive heavy cropping, mirroring, or aspect-ratio changes. |
| **Repudiation** (disputed sealing or revocation) | Immutable `MediaSealed` / `RecordRevoked` / `BatchSealed` on-chain events + printable QR Authenticity Certificate. | Open-source `c2pa-rs` (`v0.92.x`) does not yet verify or sign post-quantum `ML-DSA` (`-48/-49/-50`) claim signatures as of Dec 2026; model sidecars use classical SHA-256. |
| **Information Disclosure** (raw media on-chain / SSRF / path traversal) | Raw media never written on-chain; AES-256-GCM off-chain vault (`UUID.enc`, strict parent check); SSRF filter blocks private/loopback/link-local IPs in `/v1/matches/byReference` (`501` disabled by default); local paths stripped via `_public_model_label()`. | Ephemeral container filesystems (e.g., default Cloud Run) lose `signet.db` and `vault_storage/` on restart unless durable storage is mounted. |
| **Denial of Service** (large uploads / API abuse) | 25 MB upload limit, `ffmpeg` timeout (`20s`, `shell=False`), per-IP rate limiting (`SIGNET_RATE_LIMIT_PER_MIN=60`) on `/analyze`, `/rag/query`, and `/v1/matches/byContent`. | In-memory rate limiter tracks counts per worker process; multi-worker or reverse-proxy deployments require Redis/edge rate limiting and trusted `X-Forwarded-For` handling. |
| **Elevation of Privilege** (unauth revoke / decrypt / delete) | Fail-closed `_require_api_key` when `SIGNET_REQUIRE_AUTH=true` or `SIGNET_ENV != dev|test`; production refuses ephemeral AES keys (`SIGNET_VAULT_KEY` required). | Add per-user JWT/RBAC if scaling beyond single-operator deployments. |

## 3. Dataset Provenance & License Table

| Dataset / Model | Role in Signet | Notes / License |
|---|---|---|
| `Celeb-DF` / `FaceForensics++` | Facial deepfake evaluation (`ml/eval_vit_frames.py`) | Research/academic access terms apply; verify institution agreement. |
| `Rajarshi-Roy-research/Defactify_Image_Dataset` | Modern text-to-image ViT fine-tuning (`signet_vit_modern`) | MS COCO real class creates domain shift on smartphone selfies; contact authors for redistribution licensing. |
| `ASVspoof 2019 LA` | Audio anti-spoofing training (`ml/train_wav2vec2_asvspoof.py`) | Research use under ASVspoof terms. |
| `Bombek1/ai-image-detector-siglip-dinov2` / `OpenFake` | Opt-in visual plug-in (`siglip_dinov2`) & OOD eval (`core/test`, 15 unseen generators) | `OpenFake` is `cc-by-nc-4.0`. `dima806` exhibited severe OOD inversion (`0.1422` ROC-AUC) on modern non-face OpenFake generators; default ensemble promoted to `CommunityForensics-DeepfakeDet-ViT` (`mit`, FP32) + `signet_vit_modern` (logit-space fusion, `0.9311` ROC-AUC). |
| `eliya/forensics_0.3B_xlsr_wild_deepfake_classifier` | Opt-in audio plug-in (`xlsr_wild` / `ensemble`) | `CC-BY-NC-4.0` (non-commercial). Default remains commercial-safe `Gustking` (`apache-2.0`); opt-in `0.35*gustking + 0.65*xlsr_wild` blend reaches `0.9568` ROC-AUC / `0.9277` OOF F1 on paired 240-clip holdout. |

## 4. Docker & Hygiene Notes
- `backend/.dockerignore` excludes `vault_storage/`, `*.db`, `.venv/`, `__pycache__/`, `.env*`, and model weights (`*.safetensors`, `*.pt`, `*.pth`, `*.onnx`) from Docker build contexts.
- `backend/Dockerfile` uses `python:3.12-slim` with `${PORT:-8000}` for Cloud Run compatibility.
