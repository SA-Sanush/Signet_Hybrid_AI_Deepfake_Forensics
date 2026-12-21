#!/usr/bin/env bash
set -euo pipefail

NETWORK="${1:-baseSepolia}"
ADDRESS="${2:-}"

if [ -z "$ADDRESS" ]; then
  echo "Usage: ./contracts/scripts/verify_sourcify.sh <network: baseSepolia|sepolia> <CONTRACT_ADDRESS>" >&2
  exit 1
fi

cd "$(dirname "$0")/.."
npx hardhat verify --network "$NETWORK" "$ADDRESS"
