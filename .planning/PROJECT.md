# Signet — Project Specification

## Overview
**Signet** is a Hybrid AI Deepfake Forensics and Blockchain Media Provenance Vault (MCA Sem 4 Major Project). It combines cryptographic provenance (C2PA manifest inspection + AES-256-GCM off-chain encrypted vault + EVM smart-contract anchoring) with multimodal AI deepfake detection (Wav2Vec 2.0 for audio, Vision Transformer for visual frames) and codec-compression robustness benchmarking.

## Architecture
- `contracts/`: Solidity `^0.8.24` + Hardhat (`SignetRegistry.sol` immutable provenance registry).
- `backend/`: FastAPI + `c2pa-python` + AES-256-GCM + `web3.py` + SQLAlchemy/SQLite.
- `ml/`: PyTorch Wav2Vec 2.0 + ViT inference & codec compression benchmark suite (`SIGNET_ML_MODE=light|real`).
- `frontend/`: React + Vite + Tailwind CSS + WaveSurfer.js + Recharts Forensic Studio.
- `scripts/`: Utility, deployment, and demo orchestration scripts.

## Non-Negotiable Constraints
1. **Privacy-by-Design**: Raw media and PII are never stored on-chain. Off-chain files are encrypted with AES-256-GCM using a unique 12-byte nonce per file. On-chain records store ONLY `bytes32 mediaHash`, `bytes32 reportHash`, `uint16 aiSpoofScoreBps` (0–10000), `verdict`, and `timestamp`.
2. **Immutability**: `SignetRegistry.sol` must revert on duplicate `mediaHash` writes.
3. **CPU Dev Toggle**: `SIGNET_ML_MODE=light|real` enables deterministic, fast CPU execution for local development and CI tests.
4. **Editorial Daylight Aesthetic**: Warm Ivory (`#F7F4EE`), Travertine (`#EFECE4`), Paper (`#FCFBF8`), Hairline Stone (`#DCD5C8`), Charcoal Ink (`#181715`), Burnished Bronze (`#9C5236`), Slate (`#284B5A`), Verified Sage (`#345E4E`), Tamper Crimson (`#8F3434`).
