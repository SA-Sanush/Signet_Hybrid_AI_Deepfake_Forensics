"""Generate and verify canonical SHA-256 + JSON-LD model-weight provenance sidecars.

Aligned with C2PA v2.5 SafeTensors/ONNX provenance goals using classical SHA-256
integrity attestation. Note: open-source c2pa-rs (v0.92.x) does not yet sign or verify
post-quantum ML-DSA claim signatures (-48/-49/-50) as of December 2026.

Usage:
    # Sign / generate manifest
    backend/.venv/bin/python ml/sign_model_manifest.py sign \
        --weights ml/checkpoints/signet_vit_modern/model.safetensors \
        --base-model google/vit-base-patch16-224-in21k \
        --dataset "Rajarshi-Roy-research/Defactify_Image_Dataset (check author license)"

    # Verify manifest
    backend/.venv/bin/python ml/sign_model_manifest.py verify \
        --weights ml/checkpoints/signet_vit_modern/model.safetensors
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return "0x" + h.hexdigest()


def sign_manifest(
    weights_path: Path,
    manifest_path: Path | None = None,
    base_model: str = "google/vit-base-patch16-224-in21k",
    dataset: str = "Rajarshi-Roy-research/Defactify_Image_Dataset (contact authors for redistribution license)",
    metrics_json: Path | None = None,
) -> dict:
    if not weights_path.is_file():
        raise FileNotFoundError(f"Weights file not found: {weights_path}")

    out_path = manifest_path or (weights_path.parent / "model_manifest.json")
    metrics = {}
    metrics_candidate = metrics_json or (weights_path.parent / "training_metrics.json")
    if metrics_candidate.is_file():
        metrics = json.loads(metrics_candidate.read_text(encoding="utf-8"))

    manifest = {
        "@context": "https://c2pa.org/specifications/v2.5",
        "type": "SignetModelWeightProvenance",
        "attestationMethod": "classical-sha256-sidecar",
        "pqNote": (
            "Uses classical SHA-256 integrity attestation aligned with C2PA 2.5 SafeTensors/ONNX goals. "
            "Open-source c2pa-rs (v0.92.x) does not yet verify or sign ML-DSA (-48/-49/-50) claim signatures as of Dec 2026."
        ),
        "weightsFilename": weights_path.name,
        "fileSizeBytes": weights_path.stat().st_size,
        "sha256": sha256_file(weights_path),
        "baseModel": base_model,
        "datasetProvenance": dataset,
        "metrics": metrics,
        "createdAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    out_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def verify_manifest(weights_path: Path, manifest_path: Path | None = None) -> tuple[str, dict]:
    if not weights_path.is_file():
        return "missing", {"reason": f"Weights file not found: {weights_path}"}
    m_path = manifest_path or (weights_path.parent / "model_manifest.json")
    if not m_path.is_file():
        return "unmanifested", {"reason": f"Manifest not found: {m_path}"}

    manifest = json.loads(m_path.read_text(encoding="utf-8"))
    actual = sha256_file(weights_path)
    expected = str(manifest.get("sha256", "")).lower()
    if actual.lower() == expected:
        return "verified", {"sha256": actual, "manifest": str(m_path)}
    return "mismatch", {"expected": expected, "actual": actual, "manifest": str(m_path)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Sign or verify a Signet model-weight provenance sidecar.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_sign = sub.add_parser("sign")
    p_sign.add_argument("--weights", type=Path, required=True)
    p_sign.add_argument("--manifest", type=Path, default=None)
    p_sign.add_argument("--base-model", type=str, default="google/vit-base-patch16-224-in21k")
    p_sign.add_argument("--dataset", type=str, default="Rajarshi-Roy-research/Defactify_Image_Dataset")

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--weights", type=Path, required=True)
    p_ver.add_argument("--manifest", type=Path, default=None)

    args = parser.parse_args()
    if args.cmd == "sign":
        m = sign_manifest(args.weights, args.manifest, args.base_model, args.dataset)
        print(json.dumps(m, indent=2))
    else:
        status_str, info = verify_manifest(args.weights, args.manifest)
        print(json.dumps({"status": status_str, **info}, indent=2))
        if status_str != "verified":
            raise SystemExit(1)


if __name__ == "__main__":
    main()
