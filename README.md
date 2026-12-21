# SIGNET — Hybrid AI Deepfake Forensics & Blockchain Media Provenance Vault

**Signet** is a privacy-preserving media authenticity platform combining **Multimodal AI Forensics** (Wav2Vec 2.0 audio + Vision Transformer / ELA visual inspection), **Cryptographic Provenance** (C2PA Content Credentials + AES-256-GCM off-chain encrypted vault), **Immutable EVM Anchoring** (`SignetRegistry.sol` in Solidity `^0.8.24`), and **Codec Compression Robustness Benchmarking**.

## Live Deployments (Base Sepolia · `chainId: 84532`)

| Contract / App | Address / URL | Verification |
|---|---|---|
| **SignetRegistry.sol** | [`0x0aC741A0F9Bb3872bc6a157a171Af6CDC664f295`](https://sepolia.basescan.org/address/0x0aC741A0F9Bb3872bc6a157a171Af6CDC664f295) | [Sourcify (`exact_match`)](https://repo.sourcify.dev/84532/0x0aC741A0F9Bb3872bc6a157a171Af6CDC664f295) |
| **SignetMerkleBatch.sol** | [`0x743EE6F02dd4795C3a1C31450e95D44D74Ec90Bb`](https://sepolia.basescan.org/address/0x743EE6F02dd4795C3a1C31450e95D44D74Ec90Bb) | [Sourcify (`exact_match`)](https://repo.sourcify.dev/84532/0x743EE6F02dd4795C3a1C31450e95D44D74Ec90Bb) |
| **Frontend (GitHub Pages)** | [sa-sanush.github.io/Signet_Hybrid_AI_Deepfake_Forensics](https://sa-sanush.github.io/Signet_Hybrid_AI_Deepfake_Forensics/) | Offline showcase + live Base Sepolia MetaMask wiring |

## Architecture

```mermaid
flowchart LR
    U["Media Upload (Audio / Image / Video)"] --> API["FastAPI Forensic Engine"]
    API --> C2PA["C2PA Manifest & Container Metadata"]
    API --> ML["Multimodal AI (Wav2Vec 2.0 + ViT / ELA)"]
    API --> VAULT["AES-256-GCM Off-Chain Vault (Unique 12-byte Nonce)"]
    C2PA --> MATRIX["Dual-Layer Verdict Matrix"]
    ML --> MATRIX
    MATRIX --> CHAIN["SignetRegistry.sol (bytes32 mediaHash, reportHash, scoreBps, verdict)"]
    API --> UI["React Forensic Studio (WaveSurfer.js + Recharts)"]
    BENCH["FFmpeg Codec Sweep & 1-Byte Tamper Suite"] --> API
```

## Architecture & Security Documentation
See [docs/ARCHITECTURE_AND_SECURITY.md](docs/ARCHITECTURE_AND_SECURITY.md) for the full Mermaid sequence diagram, STRIDE threat matrix, and dataset provenance/license table.

- **Additive Merkle Batch Contract:** `contracts/contracts/SignetMerkleBatch.sol` anchors sorted-pair `keccak256` batch roots with optional `parentRoot` chaining (`POST /api/v1/batch/merkle`). `SignetRegistry.sol` remains unmodified.
- **C2PA 2.5 Soft Binding Resolution API:** `GET /.well-known/c2pa-soft-binding-resolution`, `GET /services/capabilities`, `POST /v1/matches/byContent`, `GET|POST /v1/matches/byBinding`, and SSRF-safe `GET /v1/matches/byReference`.
- **Model-Weight Provenance Sidecar:** Run `backend/.venv/bin/python ml/sign_model_manifest.py sign --weights ml/checkpoints/signet_vit_modern/model.safetensors` to generate a SHA-256 JSON-LD sidecar verified automatically by `GET /health/ready` (`model_integrity`).

## Monorepo Layout
- `contracts/` — Solidity `^0.8.24` `SignetRegistry.sol`, Hardhat TypeScript config, deploy script, and unit tests.
- `backend/` — FastAPI, `c2pa-python`, `cryptography` (AES-256-GCM), `web3.py`, SQLAlchemy/SQLite, and `pytest` suite.
- `ml/` — Multimodal training (`train_wav2vec2_asvspoof.py`), evaluation (`eval_vit_frames.py`), and codec benchmark + 300 DPI editorial chart pipeline (`benchmark_codecs.py`).
- `frontend/` — Vite + React + TypeScript + Tailwind CSS v4 Forensic Studio (`WaveSurfer.js` + `Recharts`).
- `scripts/` — One-command dev launcher (`dev_up.sh`), `flip_one_byte.py`, `generate_demo_samples.py`, and live E2E smoke test (`e2e_viva_smoke.py`).

---

## Quickstart Setup

### Option A: One-Command Local Stack (`./scripts/dev_up.sh`)
Starts a local Hardhat node (`127.0.0.1:8545`), deploys `SignetRegistry.sol`, starts FastAPI (`127.0.0.1:8000`), and launches Vite (`http://localhost:5173`):
```bash
./scripts/dev_up.sh
```

### Option B: Manual 3-Terminal Setup
**Terminal 1 — Local Blockchain & Contract Deploy**
```bash
cd contracts
npx hardhat node
# In another shell:
npx hardhat run scripts/deploy.ts --network localhost
```

**Terminal 2 — FastAPI Backend (`SIGNET_ML_MODE=light`)**
```bash
cd backend
SIGNET_ENV=dev SIGNET_ML_MODE=light SIGNET_RPC_URL=http://127.0.0.1:8545 \
  .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Terminal 3 — React Forensic Studio**
```bash
cd frontend
npm run dev
```

---

## Optional: Multi-Network Testnet Deployment (Base Sepolia & Ethereum Sepolia)
Because RPC endpoints and `chainId` are kept fully env-configurable (including to prepare for Ethereum Sepolia's proposed 2027 sunsetting), Signet supports both **Base Sepolia (`chainId: 84532`)** and **Ethereum Sepolia (`chainId: 11155111`)**:
- **Base Sepolia (recommended testnet, public RPC `https://sepolia.base.org`):**
  ```bash
  export DEPLOYER_PRIVATE_KEY=0x...
  ./scripts/deploy_base_sepolia.sh
  # Verify free with Sourcify (no API key needed):
  ./contracts/scripts/verify_sourcify.sh baseSepolia <CONTRACT_ADDRESS>
  ```
- **Ethereum Sepolia (`chainId: 11155111`):**
  1. Set `SEPOLIA_RPC_URL` and testnet-only `DEPLOYER_PRIVATE_KEY` in `contracts/.env`.
  2. Run `./scripts/deploy_sepolia.sh` (exports ABI + address + explorer URL to both `backend/app/contracts/SignetRegistry.json` and `frontend/src/contracts/SignetRegistry.json`).
- **Direct Wallet Ownership vs. Server Relay:** When a MetaMask/EIP-1193 wallet is connected and `VITE_CONTRACT_ADDRESS` is set, `Seal on Blockchain` executes directly from the user's wallet (`User Wallet (Direct Owner)`), attaching the verified tx receipt via `POST /api/v1/records/{id}/attach-tx`. Otherwise it falls back to `Server Relay (API-Auth Guarded)`.

## Opt-In Next-Gen Model Plug-Ins & A/B Benchmarking
Defaults stay untouched (`ensemble` visual + `wav2vec2` audio). Opt-in adapters can be selected via env vars:
- **Visual (`SIGNET_VISUAL_BACKEND=ensemble|siglip_dinov2|siglip_dinov2_onnx`):**
  - `siglip_dinov2`: `Bombek1/ai-image-detector-siglip-dinov2` (requires optional `timm`/`peft` + `SIGNET_SIGLIP_DINOV2_DIR`).
  - `siglip_dinov2_onnx`: `kilianssl/ai-picture-detector` split CPU int8 graphs (`384×384` bilinear `[-1, 1]` SigLIP2, `392×392` bicubic ImageNet DINOv2; requires `onnxruntime` + `SIGNET_SIGLIP_DINOV2_ONNX_DIR`).
  - *Caveats:* Photographic focus; weaker below `128×128 px`; ~9% FPR on cluttered COCO-style photos; quantized graphs can false-alarm on filtered selfies/portrait mode/heavy HDR.
- **Visual (`SIGNET_VISUAL_BACKEND=ensemble|legacy_ensemble|dima806|community_forensics|siglip_dinov2|siglip_dinov2_onnx`):**
  - **Promoted default (`ensemble`):** `buildborderless/CommunityForensics-DeepfakeDet-ViT` (`mit`, FP32 `model.safetensors`) + `signet_vit_modern` fused in **logit space** (`SIGNET_VISUAL_FUSION=logit`, `SIGNET_CF_TEMP=1.0`). On 120 unseen `OpenFake core/test` images (15 generators), `dima806` exhibited severe OOD inversion (`0.1422` ROC-AUC), whereas `CommunityForensics + signet_vit_modern` logit fusion reaches **`0.9311` ROC-AUC** (`0.8480` 5-fold OOF F1 with `T=4.0`). `dima806` remains available via `SIGNET_VISUAL_BACKEND=legacy_ensemble` or `dima806` for ablation reproducibility.
- **Audio (`SIGNET_AUDIO_BACKEND=wav2vec2|gustking|xlsr_wild|ensemble`, `SIGNET_AUDIO_MODEL_ID`):**
  - Default commercial-safe `wav2vec2` / `gustking` model: `Gustking/wav2vec2-large-xlsr-deepfake-audio-classification` (`apache-2.0`, Safetensors `AutoModelForAudioClassification`, `Wav2Vec2-XLS-R-300M` fine-tuned on ASVspoof 2019; `id2label` resolved dynamically).
  - Opt-in `ensemble` blends `Gustking` (`apache-2.0`) + `xlsr_wild` (`CC-BY-NC-4.0`, non-commercial caveat!) via `SIGNET_AUDIO_ENSEMBLE_XLSR_WEIGHT=0.65` (**`0.9568` ROC-AUC**, **`0.9277` 5-fold OOF F1**, **`55%` `elevenlabs` recall**, **`95%` real specificity** on 240 paired clips).
  - Optional alternatives:
    - `garystafford/wav2vec2-deepfake-voice-detector` (transfer-learned from `Gustking` on 1,866 modern TTS clips; small 187-clip validation set)
    - `MelodyMachine/Deepfake-audio-detection-V2` (lighter 378 MB `wav2vec2-base` `apache-2.0`; self-reported accuracy only)
  - `xlsr_wild`: `eliya/forensics_0.3B_xlsr_wild_deepfake_classifier` (`1 = real`, `0 = fake` => `fake_prob = 1 - sigmoid(logit)`, 5 s chunks, configurable `SIGNET_XLSR_THRESHOLD=0.15`).
  ```bash
  SIGNET_ML_MODE=real backend/.venv/bin/python ml/eval_ablation.py --dataset-dir /path/to/images --visual-backend ensemble
  SIGNET_ML_MODE=real backend/.venv/bin/python ml/eval_audio_real.py --dataset-dir /path/to/audio --audio-backend wav2vec2
  ```

## Production Hosting Templates
- **Cloud Run (`scripts/deploy_cloudrun.sh`):** Uses `$PORT` (`backend/Dockerfile`), `/health/live`, `/health/ready`, `SIGNET_ALLOWED_ORIGINS`, and Secret Manager secrets. *Caveat:* Cloud Run container filesystems are ephemeral—mount durable storage (Cloud Storage / Cloud SQL) for `signet.db` and `vault_storage/`.
- **Oracle Always Free / VPS (`docker-compose.prod.yml`):** Includes persistent named volumes (`signet_db`, `signet_vault`) and an optional `--profile proxy` Caddy TLS reverse proxy.
- **GitHub Pages CI (`.github/workflows/deploy-pages.yml`):** Set repository variables `VITE_API_BASE_URL`, `VITE_CHAIN_ID`, and `VITE_CONTRACT_ADDRESS` to connect the hosted frontend to a live backend/contract; leaving them blank preserves the offline case-study showcase.

## Switching to Real PyTorch Models (`SIGNET_ML_MODE=real`)
On Linux with Python 3.12/3.13/3.15 (CPU wheels are served from the PyTorch CPU index; `torchvision` is omitted):
```bash
backend/.venv/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu
backend/.venv/bin/pip install transformers
SIGNET_ML_MODE=real backend/.venv/bin/uvicorn app.main:app --port 8000
```

### Missing `ml/checkpoints/signet_vit_modern/model.safetensors` Setup
The 328 MB trained checkpoint (`ml/checkpoints/signet_vit_modern/model.safetensors`) is gitignored.
- **Fallback Behavior:** If absent, Signet automatically falls back to `dima806/deepfake_vs_real_image_detection` (or `Organika/sdxl-detector`) and surfaces a `model_warning` / `active_models` field in the API & Studio UI.
- **Retraining:** Run `ml/Signet_ViT_Colab_Trainer.ipynb` on a Google Colab T4 GPU (or `ml/train_vit_ai_detector.py` locally) and extract the checkpoint to `ml/checkpoints/signet_vit_modern/`.
- **Ensemble Calibration:** Override weights/threshold/temperature with `SIGNET_DIMA_WEIGHT`, `SIGNET_MODERN_WEIGHT`, `SIGNET_AI_THRESHOLD`, and `SIGNET_MODERN_TEMP`.

### Dataset Distinction
- **`Celeb-DF` / `FaceForensics++`:** Used for **facial deepfake evaluation** (`ml/eval_vit_frames.py`).
- **`Defactify_Image_Dataset`:** Used for **modern text-to-image generator fine-tuning** (Midjourney v6, SD3, SDXL, DALL-E 3 vs. MS COCO real). Check dataset licensing terms before redistributing derived weights or samples.
- **Audio Real-Mode Evaluation:** Evaluate Wav2Vec 2.0 on a labeled holdout set with:
  ```bash
  SIGNET_ML_MODE=real backend/.venv/bin/python ml/eval_audio_real.py --dataset-dir /path/to/audio_holdout
  ```
- **Ablation & Calibration Table:** Compare `C2PA only` vs. `AI only` vs. `Dual-ViT` vs. `Hybrid (C2PA + Dual-ViT)` with ECE on a labeled image folder:
  ```bash
  SIGNET_ML_MODE=real backend/.venv/bin/python ml/eval_ablation.py --dataset-dir /path/to/labeled_images
  ```
- **C2PA Spec Coverage:** RAG static knowledge reflects **C2PA v2.5 (October 2026)** including optional post-quantum `ML-DSA` signatures (NIST FIPS 204), AI model weights (`ONNX`/`SafeTensors`), `Apache Parquet`, trust-list snapshot recording, and v2.2–v2.4 audit caveats.

---

## Known Limitations & Security Notes
1. **Single-Wallet Server Relay vs. MetaMask Ownership:** When the backend relays `sealMedia()` using a single server wallet (`SIGNET_PRIVATE_KEY`), that server wallet is the on-chain `submitter`. Set `SIGNET_API_KEY` and `SIGNET_REQUIRE_AUTH=true` in production so `/api/v1/revoke`, `/api/v1/vault/{id}/decrypt`, and `DELETE /api/v1/history` cannot be called unauthenticated.
2. **AES-256-GCM Master Key Persistence:** Always set a persistent 64-char hex `SIGNET_VAULT_KEY` (or `SIGNET_AES_KEY_HEX`) in production. Ephemeral dev keys are only allowed when `SIGNET_ENV=dev|test` (or `SIGNET_ALLOW_EPHEMERAL_KEY=true`) and log a warning because old `.enc` blobs cannot be decrypted after a restart.
3. **Perceptual Hashing (`dHash`) Limits:** 64-bit `dHash` detects recompression/resizing well, but is sensitive to heavy cropping, aspect-ratio changes, and mirroring.
4. **MS COCO Domain Shift:** The initial 2,000-image `Defactify_Image_Dataset` fine-tune used MS COCO for the real class, which can push unedited smartphone selfies or clean graphics higher than expected. Expand `dataset/real/` with modern smartphone photos, screenshots, and unedited PNGs when retraining.
5. **Static GitHub Pages Frontend:** GitHub Pages hosts only the static React frontend; live AI inference, AES-256 vault, RAG (`GEMINI_API_KEY` + `GEMINI_MODEL=gemini-3.5-flash-lite`), and blockchain sealing require running `backend/` + Hardhat/Sepolia separately (e.g., via `docker compose up`).

---

## 4-Step Live Viva Demo Script
Generate fresh demo files anytime with `backend/.venv/bin/python scripts/generate_demo_samples.py` (`demo_samples/`):

1. **Step 1 — Authentic Media Seal (`Studio` `/`)**:
   - Upload `demo_samples/genuine_voice.wav`.
   - Observe low AI spoof risk, acoustic WaveSurfer.js regions, and click **Seal on Blockchain** to anchor the SHA-256 digest on `SignetRegistry.sol`.
2. **Step 2 — Public On-Chain Verification (`Verify` `/verify`)**:
   - Click **Open Certificate** (or paste the `0x...` SHA-256 hash into **Hash Lookup**).
   - Observe `Integrity Status: MATCH (on_chain)` and the printable **Signet Authenticity Certificate**.
3. **Step 3 — 1-Byte Tamper Detection (`Verify -> 1-Byte Tamper Test`)**:
   - Generate or use `demo_samples/genuine_voice_tampered_1byte.wav` (created via `python scripts/flip_one_byte.py demo_samples/genuine_voice.wav`).
   - Upload it against the sealed Certificate ID -> observe **TAMPERED · 1-BYTE ALERT** with side-by-side expected vs. computed SHA-256 hashes.
4. **Step 4 — Stripped-Metadata Deepfake Detection (`Studio` `/`)**:
   - Upload `demo_samples/synthetic_clone.wav`.
   - Observe `SYNTHETIC / DEEPFAKE` verdict with crimson/bronze `timeline_segments` highlighted on the waveform.

---

## Verification Commands
```bash
# 1. Smart Contract Tests
cd contracts && CI=true npx hardhat test

# 2. Backend & ML Forensics + Benchmark Tests
SIGNET_ML_MODE=light backend/.venv/bin/pytest -v backend/tests

# 3. Frontend Type-Check & Production Build
cd frontend && npx tsc --noEmit && npm run build

# 4. Live 4-Step End-to-End Viva Smoke Test
backend/.venv/bin/python scripts/e2e_viva_smoke.py
```
