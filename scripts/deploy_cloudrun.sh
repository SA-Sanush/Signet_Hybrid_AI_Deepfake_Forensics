#!/usr/bin/env bash
set -euo pipefail

# Template for deploying Signet FastAPI backend to Google Cloud Run.
# NOTE: Cloud Run container filesystems are ephemeral; mount Cloud Storage / Cloud SQL
# for durable signet.db and vault_storage/ persistence in production.

PROJECT_ID="${GCP_PROJECT_ID:?Set GCP_PROJECT_ID}"
REGION="${GCP_REGION:-us-central1}"
SERVICE_NAME="${CLOUD_RUN_SERVICE:-signet-backend}"
ML_MODE="${SIGNET_ML_MODE:-light}"
CF_TEMP="${SIGNET_CF_TEMP:-4.0}"
RPC_URL="${SIGNET_RPC_URL:-https://sepolia.base.org}"
ALLOWED_ORIGINS="${SIGNET_ALLOWED_ORIGINS:-https://sa-sanush.github.io}"

MEMORY="1Gi"
CPU="1"
if [ "$ML_MODE" = "real" ]; then
  MEMORY="4Gi"
  CPU="2"
fi

# Note: --max-instances 1 keeps ephemeral signet.db and vault_storage/ consistent across
# analyze -> seal -> verify during live demos. Models are NOT baked into backend/Dockerfile;
# in SIGNET_ML_MODE=real, weights download from Hugging Face Hub on cold start.
ENV_VARS="SIGNET_ENV=prod,SIGNET_ML_MODE=${ML_MODE},SIGNET_CF_TEMP=${CF_TEMP},SIGNET_REQUIRE_AUTH=true,SIGNET_RPC_URL=${RPC_URL},SIGNET_ALLOWED_ORIGINS=${ALLOWED_ORIGINS},GEMINI_MODEL=gemini-3.5-flash-lite"
if [ -n "${SIGNET_CONTRACT_ADDRESS:-}" ]; then
  ENV_VARS="${ENV_VARS},SIGNET_CONTRACT_ADDRESS=${SIGNET_CONTRACT_ADDRESS}"
fi

gcloud run deploy "$SERVICE_NAME" \
  --project "$PROJECT_ID" \
  --region "$REGION" \
  --source ./backend \
  --memory "$MEMORY" \
  --cpu "$CPU" \
  --min-instances 0 \
  --max-instances 1 \
  --cpu-boost \
  --timeout 300 \
  --allow-unauthenticated \
  --set-env-vars "$ENV_VARS" \
  --set-secrets "SIGNET_VAULT_KEY=SIGNET_VAULT_KEY:latest,SIGNET_API_KEY=SIGNET_API_KEY:latest,GEMINI_API_KEY=GEMINI_API_KEY:latest"
