#!/usr/bin/env bash
set -euo pipefail

if [ -z "${DEPLOYER_PRIVATE_KEY:-}" ]; then
  echo "Error: Set DEPLOYER_PRIVATE_KEY (and optional BASE_SEPOLIA_RPC_URL, defaults to https://sepolia.base.org)." >&2
  exit 1
fi

export BASE_SEPOLIA_RPC_URL="${BASE_SEPOLIA_RPC_URL:-https://sepolia.base.org}"
cd "$(dirname "$0")/../contracts"
npx hardhat run scripts/deploy.ts --network baseSepolia
