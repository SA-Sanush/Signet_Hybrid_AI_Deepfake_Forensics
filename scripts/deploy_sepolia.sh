#!/usr/bin/env bash
set -euo pipefail

if [ -z "${SEPOLIA_RPC_URL:-}" ] || [ -z "${DEPLOYER_PRIVATE_KEY:-}" ]; then
  echo "Error: Set SEPOLIA_RPC_URL and DEPLOYER_PRIVATE_KEY before deploying to Sepolia." >&2
  exit 1
fi

cd "$(dirname "$0")/../contracts"
npx hardhat run scripts/deploy.ts --network sepolia
