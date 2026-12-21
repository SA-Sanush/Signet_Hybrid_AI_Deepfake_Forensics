# SIGNET — Hybrid AI Deepfake Forensics & Blockchain Media Provenance Vault

**Signet** is a privacy-preserving media authenticity platform combining **Multimodal AI Forensics** (Wav2Vec 2.0 audio + Vision Transformer / ELA visual inspection), **Cryptographic Provenance** (C2PA Content Credentials + AES-256-GCM off-chain encrypted vault), **Immutable EVM Anchoring** (`SignetRegistry.sol` in Solidity `^0.8.24`), and **Codec Compression Robustness Benchmarking**.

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

## Optional: Ethereum Sepolia Testnet Deployment (`chainId: 11155111`)
1. Copy `contracts/.env.example` to `contracts/.env` and set `SEPOLIA_RPC_URL` and a testnet-only `DEPLOYER_PRIVATE_KEY`.
2. Fund the deployer address using a zero-mainnet-ETH Sepolia faucet (e.g., **Google Cloud Web3 Faucet** or **pk910 Sepolia PoW Faucet**).
3. Deploy and export the ABI + address to `backend/app/contracts/SignetRegistry.json`:
   ```bash
   cd contracts
   npx hardhat run scripts/deploy.ts --network sepolia
   ```
4. Point `backend/.env` `SIGNET_RPC_URL` to your Sepolia RPC URL and `SIGNET_PRIVATE_KEY` to your testnet signer.

## Switching to Real PyTorch Models (`SIGNET_ML_MODE=real`)
On Linux with Python 3.15 (CPU wheels are served from the PyTorch CPU index; `torchvision` is omitted):
```bash
backend/.venv/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu
backend/.venv/bin/pip install transformers
SIGNET_ML_MODE=real backend/.venv/bin/uvicorn app.main:app --port 8000
```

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
