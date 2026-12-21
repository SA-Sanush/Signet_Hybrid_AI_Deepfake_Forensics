import * as fs from "fs";
import * as path from "path";
import hre, { ethers } from "hardhat";

async function main(): Promise<void> {
  const [deployer] = await ethers.getSigners();
  console.log("Deploying SignetMerkleBatch with account:", deployer.address);

  const Factory = await ethers.getContractFactory("SignetMerkleBatch");
  const contract = await Factory.deploy();
  await contract.waitForDeployment();

  const address = await contract.getAddress();
  const network = await ethers.provider.getNetwork();
  const artifact = await hre.artifacts.readArtifact("SignetMerkleBatch");

  const chainIdNum = Number(network.chainId);
  const metaMap: Record<number, { networkName: string; explorerBaseUrl: string }> = {
    31337: { networkName: "Hardhat Local", explorerBaseUrl: "" },
    11155111: { networkName: "Ethereum Sepolia", explorerBaseUrl: "https://sepolia.etherscan.io" },
    84532: { networkName: "Base Sepolia", explorerBaseUrl: "https://sepolia.basescan.org" },
    80002: { networkName: "Polygon Amoy", explorerBaseUrl: "https://amoy.polygonscan.com" },
  };
  const meta = metaMap[chainIdNum] ?? { networkName: `Chain ${chainIdNum}`, explorerBaseUrl: "" };

  const outputPath = path.resolve(
    __dirname,
    "..",
    "..",
    "backend",
    "app",
    "contracts",
    "SignetMerkleBatch.json"
  );
  fs.mkdirSync(path.dirname(outputPath), { recursive: true });
  const payload = {
    contractName: "SignetMerkleBatch",
    address,
    chainId: chainIdNum,
    networkName: meta.networkName,
    explorerBaseUrl: meta.explorerBaseUrl,
    abi: artifact.abi,
  };
  fs.writeFileSync(outputPath, JSON.stringify(payload, null, 2) + "\n", "utf-8");

  console.log(`SignetMerkleBatch deployed to ${address} (chainId=${network.chainId}, ${meta.networkName})`);
  console.log(`Exported ABI & address to ${outputPath}`);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
