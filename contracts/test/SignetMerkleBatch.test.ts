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

describe("SignetMerkleBatch", function () {
  it("seals a valid batch and verifies sorted-pair Merkle proofs", async function () {
    const Factory = await ethers.getContractFactory("SignetMerkleBatch");
    const batch = await Factory.deploy();
    await batch.waitForDeployment();

    const leafA = ethers.keccak256(ethers.toUtf8Bytes("asset-a"));
    const leafB = ethers.keccak256(ethers.toUtf8Bytes("asset-b"));
    const root = hashPair(leafA, leafB);

    await expect(batch.sealBatch(root, 2, ethers.ZeroHash))
      .to.emit(batch, "BatchSealed");

    expect(await batch.verifyLeaf(root, leafA, [leafB])).to.equal(true);
    expect(await batch.verifyLeaf(root, leafB, [leafA])).to.equal(true);

    const tampered = ethers.keccak256(ethers.toUtf8Bytes("asset-tampered"));
    expect(await batch.verifyLeaf(root, tampered, [leafB])).to.equal(false);
    expect(await batch.verifyLeaf(root, ethers.ZeroHash, [leafB])).to.equal(false);
  });

  it("reverts on zero root, empty batch, duplicate root, and unknown root verification", async function () {
    const Factory = await ethers.getContractFactory("SignetMerkleBatch");
    const batch = await Factory.deploy();
    await batch.waitForDeployment();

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
});
