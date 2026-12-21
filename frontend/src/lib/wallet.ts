import { BrowserProvider, Contract } from "ethers";
import type { VerdictType } from "../types/api";

const SIGNET_MIN_ABI = [
  "function sealMedia(bytes32 _mediaHash, bytes32 _reportHash, uint16 _aiSpoofScoreBps, uint8 _verdict) external",
  "function revokeRecord(bytes32 _mediaHash, string calldata _reason) external",
  "function verifyMedia(bytes32 _mediaHash) external view returns (tuple(bytes32 mediaHash, bytes32 reportHash, uint16 aiSpoofScoreBps, uint8 verdict, uint64 timestamp, address submitter, bool revoked, bool exists))",
];

const VERDICT_TO_UINT: Record<VerdictType | string, number> = {
  UNVERIFIED_LIKELY_GENUINE: 0,
  VERIFIED_AUTHENTIC: 1,
  SYNTHETIC_DEEPFAKE: 2,
  TAMPERED: 3,
};

export interface ChainMeta {
  chainId: number;
  hexChainId: string;
  name: string;
  rpcUrl: string;
  explorerBaseUrl: string;
  nativeCurrency: { name: string; symbol: string; decimals: number };
}

export const SUPPORTED_CHAINS: Record<number, ChainMeta> = {
  31337: {
    chainId: 31337,
    hexChainId: "0x7a69",
    name: "Hardhat Local",
    rpcUrl: "http://127.0.0.1:8545",
    explorerBaseUrl: "",
    nativeCurrency: { name: "Ether", symbol: "ETH", decimals: 18 },
  },
  11155111: {
    chainId: 11155111,
    hexChainId: "0xaa36a7",
    name: "Ethereum Sepolia",
    rpcUrl: "https://rpc.sepolia.org",
    explorerBaseUrl: "https://sepolia.etherscan.io",
    nativeCurrency: { name: "Sepolia Ether", symbol: "ETH", decimals: 18 },
  },
  84532: {
    chainId: 84532,
    hexChainId: "0x14a34",
    name: "Base Sepolia",
    rpcUrl: "https://sepolia.base.org",
    explorerBaseUrl: "https://sepolia.basescan.org",
    nativeCurrency: { name: "Ether", symbol: "ETH", decimals: 18 },
  },
};

export function getTargetChainId(): number {
  const envId = Number(import.meta.env.VITE_CHAIN_ID ?? "");
  if (Number.isFinite(envId) && envId > 0) return envId;
  return 84532; // Default public testnet target when env unset
}

export function getTargetContractAddress(): string {
  return ((import.meta.env.VITE_CONTRACT_ADDRESS as string | undefined) ?? "").trim();
}

export function getExplorerTxUrl(chainId: number | null | undefined, txHash: string | null | undefined): string | null {
  if (!chainId || !txHash) return null;
  const meta = SUPPORTED_CHAINS[chainId];
  if (!meta || !meta.explorerBaseUrl) return null;
  return `${meta.explorerBaseUrl}/tx/${txHash}`;
}

export function getExplorerAddressUrl(chainId: number | null | undefined, address: string | null | undefined): string | null {
  if (!chainId || !address) return null;
  const meta = SUPPORTED_CHAINS[chainId];
  if (!meta || !meta.explorerBaseUrl) return null;
  return `${meta.explorerBaseUrl}/address/${address}`;
}

function getEthereumProvider(): { request: (args: { method: string; params?: unknown[] }) => Promise<unknown> } | null {
  const eth = (window as unknown as { ethereum?: { request: (args: { method: string; params?: unknown[] }) => Promise<unknown> } }).ethereum;
  return eth ?? null;
}

export async function switchOrAddChain(targetChainId: number): Promise<void> {
  const eth = getEthereumProvider();
  if (!eth) throw new Error("No browser wallet (MetaMask / EIP-1193) detected.");
  const meta = SUPPORTED_CHAINS[targetChainId];
  if (!meta) return;
  try {
    await eth.request({
      method: "wallet_switchEthereumChain",
      params: [{ chainId: meta.hexChainId }],
    });
  } catch (err: unknown) {
    const code = (err as { code?: number })?.code;
    if (code === 4902) {
      await eth.request({
        method: "wallet_addEthereumChain",
        params: [
          {
            chainId: meta.hexChainId,
            chainName: meta.name,
            rpcUrls: [meta.rpcUrl],
            blockExplorerUrls: meta.explorerBaseUrl ? [meta.explorerBaseUrl] : [],
            nativeCurrency: meta.nativeCurrency,
          },
        ],
      });
    } else {
      throw err;
    }
  }
}

export async function sealWithBrowserWallet(params: {
  mediaHash: string;
  reportHash: string;
  aiSpoofScoreBps: number;
  verdict: VerdictType;
  contractAddress?: string;
  chainId?: number;
}): Promise<{ txHash: string; submitter: string; chainId: number; contractAddress: string }> {
  const eth = getEthereumProvider();
  if (!eth) throw new Error("No browser wallet detected.");
  const targetChainId = params.chainId ?? getTargetChainId();
  const address = (params.contractAddress || getTargetContractAddress()).trim();
  if (!address) {
    throw new Error("Contract address not configured (set VITE_CONTRACT_ADDRESS or use Server Relay).");
  }

  await switchOrAddChain(targetChainId);
  const provider = new BrowserProvider(eth);
  const signer = await provider.getSigner();
  const submitter = await signer.getAddress();
  const contract = new Contract(address, SIGNET_MIN_ABI, signer);
  const tx = await contract.sealMedia(
    params.mediaHash,
    params.reportHash,
    params.aiSpoofScoreBps,
    VERDICT_TO_UINT[params.verdict] ?? 0
  );
  await tx.wait();
  return {
    txHash: String(tx.hash),
    submitter,
    chainId: targetChainId,
    contractAddress: address,
  };
}

export async function revokeWithBrowserWallet(params: {
  mediaHash: string;
  reason: string;
  contractAddress?: string;
  chainId?: number;
}): Promise<{ txHash: string; submitter: string; chainId: number }> {
  const eth = getEthereumProvider();
  if (!eth) throw new Error("No browser wallet detected.");
  const targetChainId = params.chainId ?? getTargetChainId();
  const address = (params.contractAddress || getTargetContractAddress()).trim();
  if (!address) {
    throw new Error("Contract address not configured (set VITE_CONTRACT_ADDRESS or use Server Relay).");
  }

  await switchOrAddChain(targetChainId);
  const provider = new BrowserProvider(eth);
  const signer = await provider.getSigner();
  const submitter = await signer.getAddress();
  const contract = new Contract(address, SIGNET_MIN_ABI, signer);
  const tx = await contract.revokeRecord(params.mediaHash, params.reason);
  await tx.wait();
  return {
    txHash: String(tx.hash),
    submitter,
    chainId: targetChainId,
  };
}
