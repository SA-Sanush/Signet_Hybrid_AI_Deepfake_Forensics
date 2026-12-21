#!/usr/bin/env python3
"""
Live End-to-End 4-Step Viva Smoke Test.
Spins up a local Hardhat node + FastAPI server, deploys SignetRegistry.sol,
and executes all 4 viva steps over HTTP + real on-chain EVM transactions.
"""

import os
import socket
import subprocess
import tempfile
import time
from pathlib import Path

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent
CONTRACTS_DIR = ROOT_DIR / "contracts"
BACKEND_DIR = ROOT_DIR / "backend"
DEMO_DIR = ROOT_DIR / "demo_samples"


def _wait_for_port(host: str, port: int, timeout_sec: float = 20.0) -> None:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.3)
    raise RuntimeError(f"Timed out waiting for {host}:{port}")


def main() -> None:
    if not (DEMO_DIR / "genuine_voice.wav").exists():
        raise SystemExit("Run scripts/generate_demo_samples.py first.")

    procs: list[subprocess.Popen] = []
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        db_path = tmp_path / "e2e.db"
        vault_path = tmp_path / "vault"

        try:
            # 1. Start Hardhat node
            hh_env = {**os.environ, "CI": "true"}
            hh_proc = subprocess.Popen(
                ["npx", "hardhat", "node", "--port", "8545"],
                cwd=CONTRACTS_DIR,
                env=hh_env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            procs.append(hh_proc)
            _wait_for_port("127.0.0.1", 8545, timeout_sec=25.0)

            # 2. Deploy SignetRegistry.sol
            deploy = subprocess.run(
                ["npx", "hardhat", "run", "scripts/deploy.ts", "--network", "localhost"],
                cwd=CONTRACTS_DIR,
                env=hh_env,
                capture_output=True,
                text=True,
                check=True,
            )
            print(deploy.stdout.strip())

            # 3. Start FastAPI on port 8011
            api_env = {
                **os.environ,
                "SIGNET_ENV": "dev",
                "SIGNET_ML_MODE": "light",
                "SIGNET_RPC_URL": "http://127.0.0.1:8545",
                "SIGNET_DATABASE_URL": f"sqlite:///{db_path}",
                "SIGNET_VAULT_DIR": str(vault_path),
            }
            api_proc = subprocess.Popen(
                [str(BACKEND_DIR / ".venv" / "bin" / "uvicorn"), "app.main:app", "--host", "127.0.0.1", "--port", "8011"],
                cwd=BACKEND_DIR,
                env=api_env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            procs.append(api_proc)
            _wait_for_port("127.0.0.1", 8011, timeout_sec=15.0)

            base = "http://127.0.0.1:8011"
            with httpx.Client(base_url=base, timeout=20.0, trust_env=False) as client:
                health = None
                for _ in range(15):
                    try:
                        rh = client.get("/health")
                        if rh.status_code == 200:
                            health = rh.json()
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.3)
                assert health is not None, "FastAPI /health did not become ready"
                assert health["chain_connected"] is True, f"Expected chain_connected=True, got {health}"

                # Step 1: Analyze genuine_voice.wav -> Seal on-chain
                genuine_bytes = (DEMO_DIR / "genuine_voice.wav").read_bytes()
                r1 = client.post(
                    "/api/v1/analyze",
                    files={"file": ("genuine_voice.wav", genuine_bytes, "audio/wav")},
                )
                assert r1.status_code == 200, r1.text
                a1 = r1.json()
                assert a1["ai_forensics"]["ai_spoof_score_bps"] < 5000, a1

                r_seal = client.post(f"/api/v1/seal/{a1['analysis_id']}", json={"encrypt_vault": True})
                assert r_seal.status_code == 201, r_seal.text
                seal = r_seal.json()
                assert seal["chain_mode"] == "on_chain", seal
                assert seal["tx_hash"].startswith("0x") and len(seal["tx_hash"]) == 66
                assert seal["block_number"] is not None
                print(f"[Step 1 PASS] Sealed genuine_voice.wav on-chain tx={seal['tx_hash']} block={seal['block_number']}")

                # Step 2: Verify exact hash on-chain + exact file match
                r_ver = client.get(f"/api/v1/verify/{a1['media_hash']}")
                assert r_ver.status_code == 200, r_ver.text
                ver = r_ver.json()
                assert ver["found"] is True
                assert ver["integrity_status"] == "MATCH"
                assert ver["on_chain"]["anchored"] is True
                assert ver["on_chain"]["chain_mode"] == "on_chain"
                print(f"[Step 2 PASS] Verified on-chain hash match for {a1['media_hash'][:18]}...")

                # Step 3: 1-Byte Tamper Test via /verify/compare/{certificate_id}
                tampered_bytes = (DEMO_DIR / "genuine_voice_tampered_1byte.wav").read_bytes()
                r_cmp = client.post(
                    f"/api/v1/verify/compare/{seal['certificate_id']}",
                    files={"file": ("genuine_voice_tampered_1byte.wav", tampered_bytes, "audio/wav")},
                )
                assert r_cmp.status_code == 200, r_cmp.text
                cmp_body = r_cmp.json()
                assert cmp_body["hash_match"] is False
                assert cmp_body["tamper_detected"] is True
                assert cmp_body["verdict"] == "TAMPERED"
                print("[Step 3 PASS] 1-byte tamper detected -> verdict=TAMPERED")

                # Step 4: Synthetic deepfake detection
                syn_bytes = (DEMO_DIR / "synthetic_clone.wav").read_bytes()
                r_syn = client.post(
                    "/api/v1/analyze",
                    files={"file": ("synthetic_clone.wav", syn_bytes, "audio/wav")},
                )
                assert r_syn.status_code == 200, r_syn.text
                syn_body = r_syn.json()
                assert syn_body["verdict"] == "SYNTHETIC_DEEPFAKE", syn_body
                assert len(syn_body["ai_forensics"]["timeline_segments"]) > 0
                print(f"[Step 4 PASS] Synthetic clone flagged -> verdict=SYNTHETIC_DEEPFAKE (score={syn_body['ai_forensics']['ai_spoof_score_bps']} bps)")

            print("\nALL 4 VIVA SMOKE TEST STEPS PASSED ON LIVE HARDHAT + FASTAPI!")
        finally:
            for p in procs:
                if p.poll() is None:
                    p.terminate()
                    try:
                        p.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        p.kill()


if __name__ == "__main__":
    main()
