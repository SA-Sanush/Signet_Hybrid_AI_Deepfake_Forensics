# Signet — Pre-Freeze Demo & Evaluation Checklist

Use these exact commands before the final live defense / deployment freeze. Do **not** replace committed `benchmark_results.json` with synthetic demo runs — only update it from real labeled holdout datasets.

## 1. Visual ViT Retrain & Model-Weight Provenance Sidecar
1. Open [Signet_ViT_Colab_Trainer.ipynb](file:///home/crystal/Desktop/SIGNET/ml/Signet_ViT_Colab_Trainer.ipynb) in Google Colab (T4 GPU runtime) and run all cells on your curated labeled dataset (`real/` + `fake/`).
2. Download `signet_vit_modern.zip` and extract into `ml/checkpoints/signet_vit_modern/`.
3. Regenerate the classical SHA-256 provenance sidecar (`model_manifest.json`):
   ```bash
   backend/.venv/bin/python ml/sign_model_manifest.py sign \
     --weights ml/checkpoints/signet_vit_modern/model.safetensors \
     --base-model google/vit-base-patch16-224-in21k \
     --dataset "<dataset-name-and-version>"
   backend/.venv/bin/python ml/sign_model_manifest.py verify \
     --weights ml/checkpoints/signet_vit_modern/model.safetensors
   ```
4. Confirm `GET /health/ready` reports `"model_integrity": "verified"`.

## 2. Real-Mode Evaluation Suite (`SIGNET_ML_MODE=real`)
1. **Audio classifier evaluation** (`Gustking/wav2vec2-large-xlsr-deepfake-audio-classification` default; alternatives: `garystafford/wav2vec2-deepfake-voice-detector`, `MelodyMachine/Deepfake-audio-detection-V2`):
   ```bash
   SIGNET_ML_MODE=real backend/.venv/bin/python ml/eval_audio_real.py \
     --dataset-dir /path/to/labeled_audio \
     --output-json ml/reports/audio_real_eval.json
   ```
2. **Visual ablation table** (C2PA-only vs. AI-only vs. Dual-ViT vs. Hybrid):
   ```bash
   SIGNET_ML_MODE=real backend/.venv/bin/python ml/eval_ablation.py \
     --dataset-dir /path/to/labeled_images \
     --output-json ml/reports/ablation_summary.json \
     --output-md ml/reports/ablation_summary.md
   ```
3. **Codec compression robustness sweep**:
   ```bash
   SIGNET_ML_MODE=real backend/.venv/bin/python ml/benchmark_codecs.py \
     --dataset-dir /path/to/labeled_media
   ```
   Copy the updated `backend/app/data/benchmark_results.json` to `frontend/src/data/benchmark_results.json` before rebuilding Pages.

## 3. Record 90-Second Backup Demo Video
Capture a crisp 1080p screen recording covering the 4-step live viva flow in case venue Wi-Fi or GPU/RPC stalls:
1. Upload `genuine_voice.wav` -> inspect waveform & metadata -> seal on-chain (`tx_hash`).
2. Re-upload exact `genuine_voice.wav` -> confirm `VERIFIED_AUTHENTIC` via on-chain hash match.
3. Upload `genuine_voice_tampered_1byte.wav` -> show side-by-side SHA-256 avalanche (`TAMPERED · 1-BYTE ALERT`).
4. Upload `synthetic_clone.wav` (or an AI image) -> show risk timeline / saliency wipe slider + QR certificate print preview.

## 4. Final Single-Shot Deployment
1. **Base Sepolia contract deploy + Sourcify verification** (`chainId: 84532`):
   ```bash
   export BASE_SEPOLIA_RPC_URL="https://sepolia.base.org"
   export DEPLOYER_PRIVATE_KEY="<your-testnet-key>"
   ./scripts/deploy_base_sepolia.sh
   ./contracts/scripts/verify_sourcify.sh
   ```
2. **Backend deploy** (choose one):
   - **Cloud Run:** `./scripts/deploy_cloudrun.sh` (set `SIGNET_VAULT_KEY`, `SIGNET_API_KEY`, `SIGNET_REQUIRE_AUTH=true`, `SIGNET_ML_MODE`, `SIGNET_AUDIO_MODEL_ID`, `GEMINI_API_KEY`).
   - **Live-demo `SIGNET_CF_TEMP` recommendation:** `config.py` defaults to `SIGNET_CF_TEMP=1.0` (conservative: `OpenFake 120` @ `0.50` → `TP=26/60`, `FP=0/60`, `F1=0.6047`, `disagreement_warning=41.7%`). For live demos at `SIGNET_AI_THRESHOLD=0.50`, consider `SIGNET_CF_TEMP=4.0` (`TP=38/60`, `FP=3/60`, `F1=0.7525`, `disagreement_warning=36.7%`). Keep in mind `compute_verdict()` uses a hard binary cutoff at `0.50` and `T=4.0` was tuned on a modest `n=60/60` sample size.
   - **Oracle / VPS:** run `docker compose up -d --build` behind TLS reverse proxy with Redis/edge rate limiting.
3. **GitHub Pages variables:** set `VITE_API_BASE_URL` (and contract/chain vars) in repository Actions variables, push to `main`, and verify live `/`, `/verify`, `/benchmarks`, and `/history`.
