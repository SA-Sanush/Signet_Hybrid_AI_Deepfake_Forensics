#!/usr/bin/env bash
set -euo pipefail

# Template for deploying Signet FastAPI backend to Google Cloud Run.
# NOTE: Cloud Run container filesystems are ephemeral; mount Cloud Storage / Cloud SQL
# for durable signet.db and vault_storage/ persistence in production.

PROJECT_ID="${GCP_PROJECT_ID:?Set GCP_PROJECT_ID}"
REGION="${GCP_REGION:-us-central1}"
SERVICE_NAME="${CLOUD_RUN_SERVICE:-signet-backend}"
ML_MODE="${SIGNET_ML_MODE:-light}"

MEMORY="1Gi"
CPU="1"
if [ "$ML_MODE" = "real" ]; then
  MEMORY="4Gi"
  CPU="2"
fi

gcloud run deploy "$SERVICE_NAME" \
  --project "$PROJECT_ID" \
  --region "$REGION" \
  --source ./backend \
  --memory "$MEMORY" \
  --cpu "$CPU" \
  --allow-unauthenticated \
  --set-env-vars "SIGNET_ENV=prod,SIGNET_ML_MODE=${ML_MODE},SIGNET_REQUIRE_AUTH=true,SIGNET_ALLOWED_ORIGINS=https://sa-sanush.github.io,GEMINI_MODEL=gemini-3.5-flash-lite" \
  --set-secrets "SIGNET_VAULT_KEY=SIGNET_VAULT_KEY:latest,SIGNET_API_KEY=SIGNET_API_KEY:latest,GEMINI_API_KEY=GEMINI_API_KEY:latest"
