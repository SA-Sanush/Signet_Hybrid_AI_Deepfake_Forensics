# Signet — Agent Workspace Rules & Phase Gates

## 1. Workflow & Skill Discipline
- **GSD Workflow**: Maintain specs, phase checklists, and milestone summaries in `.planning/`; enforce each phase's verification gate before advancing to the next phase.
- **Kilo Code Discipline**: Architect before creating new modules, switch to Code for clean implementation, and use Debug for root-cause fixes (never patch blindly).
- **Ralph Loop Gating**: Gate autonomous loops on explicit CLI exit gates (`npx hardhat test`, `pytest -v`, or `npm run build`) with `max_iterations: 6`.
- **CodeRabbit Security Review**: Run a security review after each phase passes tests covering smart contract access control/immutability, AES-256-GCM nonce uniqueness, upload size/MIME validation, path traversal, and secret hygiene.

## 2. Core Technical Invariants
- **Privacy-by-Design**: Encrypt uploaded media off-chain with **AES-256-GCM** using a unique **12-byte nonce** per file (`vault_storage/`). Never store raw media or PII on-chain.
- **On-Chain Minimalism**: Anchor only `bytes32 mediaHash`, `bytes32 reportHash`, `uint16 aiSpoofScoreBps` (0–10000), `verdict`, and `timestamp` on-chain.
- **Immutability**: `SignetRegistry.sol` must revert on duplicate `mediaHash` writes.
- **CPU Dev Toggle**: Support `SIGNET_ML_MODE=light|real` across ML inference and forensics pipelines so local demos and tests run reliably without a GPU.

## 3. Visual & Aesthetic Guardrails
- **Daylight Editorial Palette**: Warm Ivory (`#F7F4EE`) canvas, Travertine (`#EFECE4`) secondary surface, Crisp Paper (`#FCFBF8`) cards, Hairline Stone (`#DCD5C8`) 1px borders, Charcoal Ink (`#181715`), Burnished Bronze (`#9C5236`), Architectural Slate (`#284B5A`), Verified Sage (`#345E4E`), Tamper Crimson (`#8F3434`).
- **Typography**: Editorial serif (`Playfair Display`) display headings, clean sans-serif (`Plus Jakarta Sans`) UI body, monospace (`JetBrains Mono`) strictly for hashes, timestamps, and metrics.
- **No AI Slop**: Zero neon/RGB clutter, zero dark cyberpunk themes, zero glowing borders, zero glassmorphism blur spam.
