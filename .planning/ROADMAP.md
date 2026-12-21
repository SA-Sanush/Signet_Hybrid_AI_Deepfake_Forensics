# Signet — 6-Stage Project Roadmap

## Phase 0: Workspace & Architecture Foundation (Current)
- [x] Persist workspace rules to `GEMINI.md` and `.gemini/rules/signet.md`
- [x] Initialize `.planning/` (`PROJECT.md`, `ROADMAP.md`, `STATE.md`)
- [x] Define `.planning/API_CONTRACT.md`
- [x] Scaffold monorepo directories (`contracts/`, `backend/`, `ml/`, `frontend/`, `scripts/`) and `.gitignore`
- [x] Run environment pre-flight check

## Phase 1A: Smart Contract Registry (`contracts/`)
- [x] Architect & implement `SignetRegistry.sol` (Solidity `^0.8.24`)
- [x] Enforce duplicate `mediaHash` revert, `aiSpoofScoreBps <= 10000` bounds, and immutable event emission
- [x] Write Hardhat unit & edge-case tests (`npx hardhat test` gate)
- [~] CodeRabbit security review (CLI failed with `con_err: webSocket connection failed`; manual security audit completed)

## Phase 1B: FastAPI Crypto Vault & Provenance Engine (`backend/`)
- [x] Implement AES-256-GCM encrypted vault storage with unique 12-byte nonce per file
- [x] Integrate `c2pa-python` manifest inspection + `web3.py` contract anchoring
- [x] Implement Dual-Layer Verdict Matrix (`VERIFIED_AUTHENTIC`, `TAMPERED`, `SYNTHETIC_DEEPFAKE`, `UNVERIFIED_LIKELY_GENUINE`)
- [x] Implement SQLAlchemy/SQLite persistence and all `/api/v1/*` endpoints per `API_CONTRACT.md`
- [x] Enforce upload size/MIME validation, path traversal guards, and `pytest -v` gate
- [~] CodeRabbit security review (CLI hit `con_err: webSocket connection failed`; structured manual security audit passed)

## Phase 2: Multimodal AI Forensics (`ml/`)
- [x] Implement `SIGNET_ML_MODE=light|real` abstraction
- [x] Integrate Wav2Vec 2.0 audio deepfake detector + ViT visual frame detector (plus Python 3.15 CPU DSP/ELA light path)
- [x] Wire real/light inference into `POST /api/v1/analyze` with segment-level & frame-level scores
- [x] Verify with `pytest -v` gate (11/11 passing) and security audit (CodeRabbit WebSocket failed; manual audit passed)

## Phase 3: Codec Compression Benchmark & Editorial Charts (`ml/`, `scripts/`)
- [x] Build FFmpeg codec degradation pipeline (WAV, MP3 128k/64k, Opus 24k, PNG, JPEG Q85/Q50/Q25 + 1-byte tamper suite)
- [x] Compute accuracy, F1, AUROC, EER, confusion matrix, and spoof score drift
- [x] Generate 300 DPI editorial Matplotlib charts adhering to TasteSkill + UI/UX ProMax palette
- [x] Expose results via `GET /api/v1/benchmarks` and verify with `pytest -v` (12/12 passing) + security audit

## Phase 4: React Forensic Studio (`frontend/`)
- [x] Load UI/UX ProMax + TasteSkill before authoring any component
- [x] Scaffold Vite + React + Tailwind v4 (`@tailwindcss/vite`) with editorial daylight design tokens
- [x] Build Forensic Studio (WaveSurfer.js + segment regions + ELA inspector), Verify & 1-Byte Tamper Compare, Robustness Analytics (Recharts), and Audit History
- [x] Verify with `npx tsc --noEmit && npm run build` gate and security/UX audit (CodeRabbit WebSocket failed; manual audit passed)

## Phase 5: Viva Demo & Final Security Audit
- [x] Build & rehearse 4-step viva demo (`scripts/flip_one_byte.py`, `scripts/generate_demo_samples.py`, `scripts/dev_up.sh`, `scripts/e2e_viva_smoke.py`, `README.md`)
- [x] Run full-repo verification (Hardhat 10/10, Pytest 12/12, Vite build, live E2E 4-step smoke test) & security/hygiene audit
- [x] Finalize milestone summary in `.planning/`
