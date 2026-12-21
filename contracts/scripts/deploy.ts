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

  const payload = {
    contractName: "SignetRegistry",
    address,
    chainId: Number(network.chainId),
    abi: artifact.abi,
  };

  fs.writeFileSync(outputPath, JSON.stringify(payload, null, 2) + "\n", "utf-8");

  console.log(`SignetRegistry deployed to ${address} (chainId=${network.chainId})`);
  console.log(`Exported ABI & address to ${outputPath}`);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
