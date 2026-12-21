import * as fs from "fs";
import * as path from "path";
import hre, { ethers } from "hardhat";

async function main(): Promise<void> {
  const [deployer] = await ethers.getSigners();
  console.log("Deploying SignetRegistry with account:", deployer.address);

  const SignetRegistry = await ethers.getContractFactory("SignetRegistry");
  const registry = await SignetRegistry.deploy();
  await registry.waitForDeployment();

  const address = await registry.getAddress();
  const network = await ethers.provider.getNetwork();
  const artifact = await hre.artifacts.readArtifact("SignetRegistry");

  const outputPath = path.resolve(
    __dirname,
    "..",
    "..",
    "backend",
    "app",
    "contracts",
    "SignetRegistry.json"
  );
  fs.mkdirSync(path.dirname(outputPath), { recursive: true });

  const chainIdNum = Number(network.chainId);
  const metaMap: Record<number, { networkName: string; explorerBaseUrl: string }> = {
    31337: { networkName: "Hardhat Local", explorerBaseUrl: "" },
    11155111: { networkName: "Ethereum Sepolia", explorerBaseUrl: "https://sepolia.etherscan.io" },
    84532: { networkName: "Base Sepolia", explorerBaseUrl: "https://sepolia.basescan.org" },
    80002: { networkName: "Polygon Amoy", explorerBaseUrl: "https://amoy.polygonscan.com" },
  };
  const meta = metaMap[chainIdNum] ?? { networkName: `Chain ${chainIdNum}`, explorerBaseUrl: "" };

  const payload = {
    contractName: "SignetRegistry",
    address,
    chainId: chainIdNum,
    networkName: meta.networkName,
    explorerBaseUrl: meta.explorerBaseUrl,
    abi: artifact.abi,
  };

  fs.writeFileSync(outputPath, JSON.stringify(payload, null, 2) + "\n", "utf-8");

  const frontendOutputPath = path.resolve(
    __dirname,
    "..",
    "..",
    "frontend",
    "src",
    "contracts",
    "SignetRegistry.json"
  );
  fs.mkdirSync(path.dirname(frontendOutputPath), { recursive: true });
  fs.writeFileSync(frontendOutputPath, JSON.stringify(payload, null, 2) + "\n", "utf-8");

  console.log(`SignetRegistry deployed to ${address} (chainId=${network.chainId}, ${meta.networkName})`);
  console.log(`Exported ABI & address to ${outputPath} and ${frontendOutputPath}`);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
