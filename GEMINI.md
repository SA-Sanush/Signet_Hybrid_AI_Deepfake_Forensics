# Signet — Antigravity Workspace Rules & Skill Orchestration

## Project Scope
Signet: Hybrid AI Deepfake Forensics and Blockchain Media Provenance Vault (MCA Sem 4 Major Project).
Monorepo: `contracts/` (Solidity ^0.8.24 + Hardhat), `backend/` (FastAPI + c2pa-python + AES-256-GCM + web3.py + SQLAlchemy/SQLite), `ml/` (PyTorch Wav2Vec 2.0 + ViT + codec benchmarks), `frontend/` (React + Vite + Tailwind + WaveSurfer.js + Recharts).

## Skill Routing Protocol
1. **GSD**: Maintain specs, phase checklists, and atomic milestone summaries in `.planning/`. Never skip to the next phase until the current phase's verification gate passes.
2. **Kilo Code**: Use Architect mode before creating new modules, Code mode for clean implementation, and Debug mode for root-cause fixes (never patch blindly).
3. **Ralph Loop**: Only run autonomous loops with an explicit CLI exit gate (`npx hardhat test`, `pytest -v`, or `npm run build`) and a hard cap (`max_iterations: 6`) to avoid infinite retries.
4. **CodeRabbit**: Run a security-focused review after every phase passes tests. Prioritize: smart contract access control/immutability, AES-256-GCM nonce uniqueness, file upload size/MIME validation, path traversal, and secret hygiene.
5. **UI/UX ProMax + TasteSkill**: Mandatory before writing any React component or Matplotlib chart.

## Hard Technical & Security Rules
- **Privacy-by-Design**: Never store raw media or PII on-chain. Encrypt uploads off-chain using AES-256-GCM (unique 12-byte nonce per file); anchor ONLY `bytes32 mediaHash`, `bytes32 reportHash`, `uint16 aiSpoofScoreBps` (0–10000), `verdict`, and `timestamp`.
- **Immutability**: `SignetRegistry.sol` must revert on duplicate `mediaHash` writes.
- **CPU Dev Toggle**: Backend ML must support `SIGNET_ML_MODE=light|real` so local demos and tests run reliably without a GPU.

## Visual Taste Guardrails (TasteSkill + UI/UX ProMax)
- Editorial architectural daylight aesthetic: Warm Ivory (`#F7F4EE`) canvas, Travertine (`#EFECE4`) secondary surface, Paper (`#FCFBF8`) cards, Hairline Stone (`#DCD5C8`) borders, Charcoal Ink (`#181715`), Burnished Bronze (`#9C5236`), Slate (`#284B5A`), Verified Sage (`#345E4E`), Tamper Crimson (`#8F3434`).
- Typography: Editorial serif display headings, clean sans-serif UI body, monospace strictly for hashes, timestamps, and metrics.
- Reject all generic AI UI tropes: no dark-neon cyberpunk themes, no glowing borders, no purple/blue gradients, no glassmorphism blur spam, no decorative floating orbs.
