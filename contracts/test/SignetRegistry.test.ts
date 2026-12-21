import { expect } from "chai";
import { ethers } from "hardhat";
import { SignetRegistry } from "../typechain-types";

describe("SignetRegistry", function () {
  let registry: SignetRegistry;

  const SAMPLE_MEDIA_HASH = ethers.keccak256(ethers.toUtf8Bytes("sample-media-bytes"));
  const SAMPLE_REPORT_HASH = ethers.keccak256(ethers.toUtf8Bytes("sample-forensic-report"));
  const ZERO_HASH = ethers.ZeroHash;

  beforeEach(async function () {
    const Factory = await ethers.getContractFactory("SignetRegistry");
    registry = (await Factory.deploy()) as SignetRegistry;
    await registry.waitForDeployment();
  });

  it("seals a fresh media record and emits MediaSealed", async function () {
    const [submitter] = await ethers.getSigners();
    const scoreBps = 820;
    const verdict = 1; // VERIFIED_AUTHENTIC

    const tx = await registry.sealMedia(SAMPLE_MEDIA_HASH, SAMPLE_REPORT_HASH, scoreBps, verdict);
    const receipt = await tx.wait();
    const block = await ethers.provider.getBlock(receipt!.blockNumber);

    await expect(tx)
      .to.emit(registry, "MediaSealed")
      .withArgs(
        SAMPLE_MEDIA_HASH,
        SAMPLE_REPORT_HASH,
        scoreBps,
        verdict,
        block!.timestamp,
        submitter.address
      );

    const rec = await registry.verifyMedia(SAMPLE_MEDIA_HASH);
    expect(rec.exists).to.equal(true);
    expect(rec.mediaHash).to.equal(SAMPLE_MEDIA_HASH);
    expect(rec.reportHash).to.equal(SAMPLE_REPORT_HASH);
    expect(rec.aiSpoofScoreBps).to.equal(scoreBps);
    expect(rec.verdict).to.equal(verdict);
    expect(rec.submitter).to.equal(submitter.address);
    expect(rec.revoked).to.equal(false);
    expect(rec.timestamp).to.equal(block!.timestamp);
  });

  it("reverts with AlreadyRegistered on duplicate mediaHash", async function () {
    await registry.sealMedia(SAMPLE_MEDIA_HASH, SAMPLE_REPORT_HASH, 500, 1);

    await expect(
      registry.sealMedia(SAMPLE_MEDIA_HASH, SAMPLE_REPORT_HASH, 9000, 2)
    )
      .to.be.revertedWithCustomError(registry, "AlreadyRegistered")
      .withArgs(SAMPLE_MEDIA_HASH);
  });

  it("reverts with ZeroHash when mediaHash or reportHash is zero", async function () {
    await expect(
      registry.sealMedia(ZERO_HASH, SAMPLE_REPORT_HASH, 100, 1)
    ).to.be.revertedWithCustomError(registry, "ZeroHash");

    await expect(
      registry.sealMedia(SAMPLE_MEDIA_HASH, ZERO_HASH, 100, 1)
    ).to.be.revertedWithCustomError(registry, "ZeroHash");
  });

  it("reverts with InvalidScore when aiSpoofScoreBps > 10000", async function () {
    await expect(
      registry.sealMedia(SAMPLE_MEDIA_HASH, SAMPLE_REPORT_HASH, 10001, 2)
    )
      .to.be.revertedWithCustomError(registry, "InvalidScore")
      .withArgs(10001);
  });

  it("allows boundary score of exactly 10000", async function () {
    await expect(
      registry.sealMedia(SAMPLE_MEDIA_HASH, SAMPLE_REPORT_HASH, 10000, 2)
    ).to.emit(registry, "MediaSealed");
  });

  it("returns exists=false for unregistered mediaHash in verifyMedia", async function () {
    const unknown = ethers.keccak256(ethers.toUtf8Bytes("non-existent"));
    const rec = await registry.verifyMedia(unknown);
    expect(rec.exists).to.equal(false);
    expect(rec.submitter).to.equal(ethers.ZeroAddress);
  });

  it("allows original submitter to revoke a record and emits RecordRevoked", async function () {
    const [submitter] = await ethers.getSigners();
    await registry.sealMedia(SAMPLE_MEDIA_HASH, SAMPLE_REPORT_HASH, 350, 1);

    const reason = "Replaced by re-encoded master";
    const tx = await registry.revokeRecord(SAMPLE_MEDIA_HASH, reason);
    const receipt = await tx.wait();
    const block = await ethers.provider.getBlock(receipt!.blockNumber);

    await expect(tx)
      .to.emit(registry, "RecordRevoked")
      .withArgs(SAMPLE_MEDIA_HASH, submitter.address, block!.timestamp, reason);

    const rec = await registry.verifyMedia(SAMPLE_MEDIA_HASH);
    expect(rec.revoked).to.equal(true);
  });

  it("reverts with NotRegistered when revoking an unknown mediaHash", async function () {
    await expect(registry.revokeRecord(SAMPLE_MEDIA_HASH, "missing"))
      .to.be.revertedWithCustomError(registry, "NotRegistered")
      .withArgs(SAMPLE_MEDIA_HASH);
  });

  it("reverts with UnauthorizedRevoker when a non-submitter attempts revocation", async function () {
    const [, attacker] = await ethers.getSigners();
    await registry.sealMedia(SAMPLE_MEDIA_HASH, SAMPLE_REPORT_HASH, 200, 1);

    await expect(
      registry.connect(attacker).revokeRecord(SAMPLE_MEDIA_HASH, "malicious")
    ).to.be.revertedWithCustomError(registry, "UnauthorizedRevoker");
  });

  it("reverts with AlreadyRevoked on duplicate revocation", async function () {
    await registry.sealMedia(SAMPLE_MEDIA_HASH, SAMPLE_REPORT_HASH, 200, 1);
    await registry.revokeRecord(SAMPLE_MEDIA_HASH, "first revoke");

    await expect(registry.revokeRecord(SAMPLE_MEDIA_HASH, "second revoke"))
      .to.be.revertedWithCustomError(registry, "AlreadyRevoked")
      .withArgs(SAMPLE_MEDIA_HASH);
  });
});
