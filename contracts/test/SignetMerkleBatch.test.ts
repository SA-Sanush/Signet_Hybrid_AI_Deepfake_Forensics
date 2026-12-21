import { execFileSync } from "child_process";
import fs from "fs";
import path from "path";
import { expect } from "chai";
import { ethers } from "hardhat";

function hashPair(a: string, b: string): string {
  const bufA = Buffer.from(a.slice(2), "hex");
  const bufB = Buffer.from(b.slice(2), "hex");
  const combined =
    Buffer.compare(bufA, bufB) <= 0
      ? Buffer.concat([bufA, bufB])
      : Buffer.concat([bufB, bufA]);
  return ethers.keccak256(combined);
}

interface PyMerkleFixture {
  root: string;
  proofs: Record<string, string[]>;
  leaves: string[];
}

function resolvePythonBin(repoRoot: string): string {
  if (process.env.SIGNET_PYTHON && process.env.SIGNET_PYTHON.trim()) {
    return process.env.SIGNET_PYTHON.trim();
  }
  const venvPy = path.join(repoRoot, "backend", ".venv", "bin", "python");
  if (fs.existsSync(venvPy)) {
    return venvPy;
  }
  return "python3";
}

function buildPythonMerkleFixture(leaves: string[]): PyMerkleFixture {
  const repoRoot = path.resolve(__dirname, "..", "..");
  const pyBin = resolvePythonBin(repoRoot);
  const script = `
import json, sys
sys.path.insert(0, ${JSON.stringify(path.join(repoRoot, "backend"))})
from app.services.merkle import build_merkle_tree
leaves = json.loads(sys.argv[1])
root, proofs = build_merkle_tree(leaves)
print(json.dumps({"root": root, "proofs": proofs, "leaves": leaves}))
`;
  let raw: string;
  try {
    raw = execFileSync(pyBin, ["-c", script, JSON.stringify(leaves)], {
      encoding: "utf-8",
    });
  } catch (err) {
    throw new Error(
      `Failed to run Python Merkle parity helper via '${pyBin}'. ` +
        `Ensure SIGNET_PYTHON or python3 with eth-utils/eth-hash[pycryptodome] is available. Cause: ${err}`
    );
  }
  return JSON.parse(raw) as PyMerkleFixture;
}

describe("SignetMerkleBatch", function () {
  async function deployBatch() {
    const Factory = await ethers.getContractFactory("SignetMerkleBatch");
    const batch = await Factory.deploy();
    await batch.waitForDeployment();
    return batch;
  }

  it("seals a single-leaf tree (root equals leaf, empty proof)", async function () {
    const batch = await deployBatch();
    const leaf = ethers.keccak256(ethers.toUtf8Bytes("solo-asset"));

    await expect(batch.sealBatch(leaf, 1, ethers.ZeroHash))
      .to.emit(batch, "BatchSealed");

    expect(await batch.verifyLeaf(leaf, leaf, [])).to.equal(true);
    const other = ethers.keccak256(ethers.toUtf8Bytes("other-asset"));
    expect(await batch.verifyLeaf(leaf, other, [])).to.equal(false);
    expect(await batch.verifyLeaf(leaf, ethers.ZeroHash, [])).to.equal(false);
  });

  it("seals even (4-leaf) and odd (3-leaf) trees and rejects tampered leaf/sibling proofs", async function () {
    const batch = await deployBatch();

    // 4-leaf balanced tree
    const l = ["a", "b", "c", "d"].map((s) => ethers.keccak256(ethers.toUtf8Bytes(`asset-${s}`)));
    const p01 = hashPair(l[0], l[1]);
    const p23 = hashPair(l[2], l[3]);
    const root4 = hashPair(p01, p23);

    await batch.sealBatch(root4, 4, ethers.ZeroHash);
    expect(await batch.verifyLeaf(root4, l[0], [l[1], p23])).to.equal(true);
    expect(await batch.verifyLeaf(root4, l[1], [l[0], p23])).to.equal(true);
    expect(await batch.verifyLeaf(root4, l[2], [l[3], p01])).to.equal(true);
    expect(await batch.verifyLeaf(root4, l[3], [l[2], p01])).to.equal(true);

    // Tampered leaf and tampered sibling
    const tampered = ethers.keccak256(ethers.toUtf8Bytes("asset-tampered"));
    expect(await batch.verifyLeaf(root4, tampered, [l[1], p23])).to.equal(false);
    expect(await batch.verifyLeaf(root4, l[0], [tampered, p23])).to.equal(false);

    // 3-leaf odd tree (l[2] promoted unchanged)
    const root3 = hashPair(p01, l[2]);
    await batch.sealBatch(root3, 3, ethers.ZeroHash);
    expect(await batch.verifyLeaf(root3, l[0], [l[1], l[2]])).to.equal(true);
    expect(await batch.verifyLeaf(root3, l[1], [l[0], l[2]])).to.equal(true);
    expect(await batch.verifyLeaf(root3, l[2], [p01])).to.equal(true);
    expect(await batch.verifyLeaf(root3, l[2], [l[0]])).to.equal(false);
  });

  it("reverts on zero root, empty batch, duplicate root, and unknown root verification", async function () {
    const batch = await deployBatch();
    const root = ethers.keccak256(ethers.toUtf8Bytes("root-1"));

    await expect(batch.sealBatch(ethers.ZeroHash, 1, ethers.ZeroHash)).to.be.revertedWithCustomError(
      batch,
      "ZeroRoot"
    );
    await expect(batch.sealBatch(root, 0, ethers.ZeroHash)).to.be.revertedWithCustomError(
      batch,
      "EmptyBatch"
    );
    await expect(batch.verifyLeaf(root, root, [])).to.be.revertedWithCustomError(
      batch,
      "BatchNotFound"
    );

    await batch.sealBatch(root, 1, ethers.ZeroHash);
    await expect(batch.sealBatch(root, 1, ethers.ZeroHash)).to.be.revertedWithCustomError(
      batch,
      "BatchAlreadySealed"
    );
  });

  it("records and returns valid parentRoot lineage chaining via getBatch()", async function () {
    const batch = await deployBatch();
    const [signer] = await ethers.getSigners();
    const parentRoot = ethers.keccak256(ethers.toUtf8Bytes("parent-batch"));
    const childRoot = ethers.keccak256(ethers.toUtf8Bytes("child-batch"));

    await batch.sealBatch(parentRoot, 2, ethers.ZeroHash);
    await expect(batch.sealBatch(childRoot, 5, parentRoot))
      .to.emit(batch, "BatchSealed");

    const rec = await batch.getBatch(childRoot);
    expect(rec.exists).to.equal(true);
    expect(rec.merkleRoot).to.equal(childRoot);
    expect(rec.parentRoot).to.equal(parentRoot);
    expect(rec.leafCount).to.equal(5n);
    expect(rec.submitter).to.equal(signer.address);
    expect(rec.timestamp).to.be.gt(0n);
  });

  it("matches Python backend/app/services/merkle.py proofs for 1, 3, 4, and 5 leaves", async function () {
    const batch = await deployBatch();
    const sizes = [1, 3, 4, 5];

    for (const size of sizes) {
      const leaves = Array.from({ length: size }, (_, i) =>
        ethers.keccak256(ethers.toUtf8Bytes(`py-parity-${size}-${i}`))
      );
      const fixture = buildPythonMerkleFixture(leaves);

      await batch.sealBatch(fixture.root, size, ethers.ZeroHash);

      for (const leaf of fixture.leaves) {
        const proof = fixture.proofs[leaf];
        expect(await batch.verifyLeaf(fixture.root, leaf, proof)).to.equal(true);

        // Flip 1 bit in leaf and confirm rejection
        const flippedBuf = Buffer.from(leaf.slice(2), "hex");
        flippedBuf[flippedBuf.length - 1] ^= 0x01;
        const flippedLeaf = "0x" + flippedBuf.toString("hex");
        expect(await batch.verifyLeaf(fixture.root, flippedLeaf, proof)).to.equal(false);
      }
    }
  });
});
