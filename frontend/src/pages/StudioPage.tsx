import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Archive,
  ArrowRight,
  ArrowUpRight,
  BarChart3,
  Check,
  ChevronDown,
  Copy,
  Download,
  FileAudio,
  FileImage,
  FileJson,
  Fingerprint,
  Lock,
  ScanSearch,
  ShieldAlert,
  ShieldCheck,
  Upload,
  Wallet,
} from "lucide-react";
import {
  analyzeMedia,
  attachUserWalletTx,
  fetchDemoSampleFile,
  getExportDossierUrl,
  getVaultDecryptUrl,
  sealAnalysis,
} from "../lib/api";
import { getTargetContractAddress, sealWithBrowserWallet } from "../lib/wallet";
import staticCaseStudies from "../data/demo_case_studies.json";
import type { AnalyzeResponse, SealResponse, VerdictType } from "../types/api";
import { AudioInspector } from "../components/AudioInspector";
import { ContextualHint } from "../components/ContextualHint";
import { ForensicCopilot } from "../components/ForensicCopilot";
import { VerdictBadge } from "../components/VerdictBadge";
import { VisualInspector } from "../components/VisualInspector";

const ACCEPTED_TYPES =
  ".wav,.mp3,.flac,.ogg,.jpg,.jpeg,.png,.webp,.mp4,audio/*,image/*,video/mp4";

const DEMO_SAMPLES = [
  {
    name: "genuine_voice.wav",
    label: "Genuine Voice (.wav)",
    what: "A clean, natural multi-harmonic voice recording.",
    todo: "Click to scan, then click 'Seal on Blockchain' to seal it.",
  },
  {
    name: "synthetic_clone.wav",
    label: "AI Voice Clone (.wav)",
    what: "A synthetic audio sample with vocoder artifacts and stripped metadata.",
    todo: "Click to watch Signet flag it as SYNTHETIC / DEEPFAKE.",
  },
  {
    name: "genuine_image.png",
    label: "Genuine Photo (.png)",
    what: "A clean editorial image with natural pixel gradients.",
    todo: "Click to inspect ELA residuals and per-frame risk.",
  },
  {
    name: "genuine_voice_tampered_1byte.wav",
    label: "1-Byte Tampered (.wav)",
    what: "Identical to Genuine Voice except 1 bit flipped in the final byte.",
    todo: "Use in Verify → 1-Byte Tamper Test after sealing Genuine Voice.",
  },
];

function getFriendlyVerdictHeadline(verdict: VerdictType, sealed: boolean): string {
  if (verdict === "VERIFIED_AUTHENTIC") {
    return sealed ? "Verified Authentic & Sealed" : "Verified Authentic";
  }
  if (verdict === "SYNTHETIC_DEEPFAKE") {
    return "Warning: Likely AI-Generated";
  }
  if (verdict === "TAMPERED") {
    return "Tampered File Detected";
  }
  return sealed ? "Looks Genuine — Sealed On-Chain" : "Looks Genuine — Not Sealed Yet";
}

export function StudioPage() {
  const navigate = useNavigate();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const workspaceRef = useRef<HTMLElement | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [loadingSample, setLoadingSample] = useState<string | null>(null);
  const [hoveredSample, setHoveredSample] = useState<string | null>(null);
  const [sealing, setSealing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [analysis, setAnalysis] = useState<AnalyzeResponse | null>(null);
  const [isStaticDemo, setIsStaticDemo] = useState(false);
  const [batchResults, setBatchResults] = useState<Array<{ file: File; analysis: AnalyzeResponse }>>([]);
  const [sealResult, setSealResult] = useState<SealResponse | null>(null);
  const [copiedHash, setCopiedHash] = useState(false);
  const [walletAddress, setWalletAddress] = useState<string | null>(null);

  const scrollToWorkspace = () => {
    workspaceRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const handleConnectWallet = async () => {
    const eth = (window as unknown as { ethereum?: { request: (args: { method: string }) => Promise<string[]> } }).ethereum;
    if (!eth) {
      setError("No browser wallet (MetaMask) detected. Backend relayer sealing remains active.");
      return;
    }
    try {
      const accounts = await eth.request({ method: "eth_requestAccounts" });
      if (accounts?.[0]) setWalletAddress(accounts[0]);
    } catch {
      setError("Wallet connection cancelled.");
    }
  };

  const handleFile = async (file: File) => {
    setError(null);
    setSealResult(null);
    setIsStaticDemo(false);
    setSelectedFile(file);
    setAnalyzing(true);
    try {
      const res = await analyzeMedia(file);
      setAnalysis(res);
      setBatchResults((prev) => [{ file, analysis: res }, ...prev.filter((p) => p.analysis.analysis_id !== res.analysis_id)].slice(0, 8));
    } catch (err) {
      setAnalysis(null);
      setError(err instanceof Error ? err.message : "Analysis failed.");
    } finally {
      setAnalyzing(false);
    }
  };

  const handleFiles = async (fileList: FileList | File[]) => {
    const files = Array.from(fileList);
    for (const f of files) {
      await handleFile(f);
    }
  };

  const handleDemoSample = async (sampleName: string) => {
    setError(null);
    setLoadingSample(sampleName);
    try {
      const file = await fetchDemoSampleFile(sampleName);
      await handleFile(file);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load demo sample.");
    } finally {
      setLoadingSample(null);
    }
  };

  const handleSeal = async () => {
    if (!analysis) return;
    if (isStaticDemo) {
      setError("Pre-computed case study cannot be sealed on-chain. Run the live backend to seal real uploads.");
      return;
    }
    setError(null);
    setSealing(true);
    try {
      if (walletAddress && getTargetContractAddress()) {
        const walletTx = await sealWithBrowserWallet({
          mediaHash: analysis.media_hash,
          reportHash: analysis.report_hash,
          aiSpoofScoreBps: analysis.ai_forensics.ai_spoof_score_bps,
          verdict: analysis.verdict,
        });
        await attachUserWalletTx(analysis.analysis_id, walletTx.txHash, walletTx.submitter);
        setSealResult({
          certificate_id: analysis.analysis_id,
          analysis_id: analysis.analysis_id,
          media_hash: analysis.media_hash,
          report_hash: analysis.report_hash,
          ai_spoof_score_bps: analysis.ai_forensics.ai_spoof_score_bps,
          verdict: analysis.verdict,
          vault_status: "encrypted",
          cipher: "AES-256-GCM",
          tx_hash: walletTx.txHash,
          block_number: null,
          contract_address: walletTx.contractAddress,
          chain_id: walletTx.chainId,
          on_chain_timestamp: Math.floor(Date.now() / 1000),
          chain_mode: "on_chain",
          sealed_at: new Date().toISOString(),
        });
      } else {
        const res = await sealAnalysis(analysis.analysis_id);
        setSealResult(res);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to seal record.");
    } finally {
      setSealing(false);
    }
  };

  const copyHash = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedHash(true);
      setTimeout(() => setCopiedHash(false), 1800);
    } catch {
      // Clipboard API unavailable
    }
  };

  const spoofPct = analysis ? (analysis.ai_forensics.ai_spoof_score_bps / 100).toFixed(2) : "0.00";
  const hasAudio = Boolean(
    selectedFile && analysis && analysis.ai_forensics.timeline_segments.length > 0
  );
  const hasVisual = Boolean(
    selectedFile && analysis && (analysis.media_type === "image" || analysis.media_type === "video")
  );

  const bentoFeatures = [
    {
      title: "Deepfake Detector",
      desc: "Inspects audio waveforms and video key-frames with multimodal neural models.",
      what: "Runs Wav2Vec 2.0 on voice and dual ViT classifiers on images & video.",
      todo: "Click to jump to the uploader and drop any media file.",
      Icon: ScanSearch,
      action: () => scrollToWorkspace(),
    },
    {
      title: "Blockchain Seal",
      desc: "Anchors an immutable SHA-256 receipt on-chain while keeping raw files private.",
      what: "Encrypts your file with AES-256-GCM off-chain and writes only hashes on-chain.",
      todo: "Scan a file above, then click 'Seal on Blockchain'.",
      Icon: Lock,
      action: () => scrollToWorkspace(),
    },
    {
      title: "1-Byte Tamper Test",
      desc: "Exposes even a single altered bit against a sealed authenticity certificate.",
      what: "Re-hashes a candidate file and compares it byte-for-byte against the sealed digest.",
      todo: "Click to open Verify and test a modified copy.",
      Icon: ShieldAlert,
      action: () => navigate("/verify?tab=tamper"),
    },
    {
      title: "Certificate Lookup",
      desc: "Verifies any SHA-256 fingerprint on-chain and prints an official certificate.",
      what: "Queries SignetRegistry.sol and formats a print-ready Authenticity Certificate.",
      todo: "Click to paste a 0x... hash and verify its provenance.",
      Icon: Fingerprint,
      action: () => navigate("/verify?tab=lookup"),
    },
    {
      title: "Compression Benchmarks",
      desc: "Shows how Signet stays accurate after WhatsApp-style lossy compression.",
      what: "Evaluates ROC-AUC and F1 across MP3, Opus 24k, and JPEG Q25 sweeps.",
      todo: "Click to explore interactive degradation charts.",
      Icon: BarChart3,
      action: () => navigate("/benchmarks"),
    },
    {
      title: "Private Vault History",
      desc: "Search, filter, and revisit every file you have scanned or sealed.",
      what: "Lists your local SQLite audit trail with status pills and quick verify links.",
      todo: "Click to browse past scans and certificates.",
      Icon: Archive,
      action: () => navigate("/history"),
    },
  ];

  return (
    <div className="space-y-12">
      {/* Motion Graphics Designer Poster Hero (THE EDGE + TULIP + GLOW inspired) */}
      <section className="poster-stage px-6 py-8 sm:px-12 sm:py-11">
        <div aria-hidden="true" className="poster-grain pointer-events-none absolute inset-0 opacity-70" />

        {/* Vertical Edge Marginalia */}
        <div
          aria-hidden="true"
          className="vertical-label pointer-events-none absolute right-4 top-1/2 hidden -translate-y-1/2 font-mono text-[10px] font-semibold uppercase tracking-[0.3em] text-secondary/60 lg:block"
        >
          PROVENANCE VAULT · AES-256-GCM · EVM
        </div>

        {/* Centered Editorial Top Rule */}
        <div className="relative z-10 flex flex-wrap items-center justify-center gap-4 border-b border-stone pb-4 font-mono text-[11px] font-semibold uppercase tracking-[0.22em] text-slate">
          <span>FORENSIC STUDIO</span>
          <span className="text-stone" aria-hidden="true">|</span>
          <span>2026</span>
          <span className="text-stone" aria-hidden="true">|</span>
          <span className="text-bronze">EDITION 01</span>
        </div>

        {/* Centerpiece Typography + Non-Colliding Sculpted Focal Medallion */}
        <div className="relative z-10 mt-7 grid items-center gap-8 lg:grid-cols-12">
          <div className="text-center lg:col-span-8 lg:text-left">
            <div className="mb-4 flex flex-wrap items-center justify-center gap-2 lg:justify-start">
              <span className="rounded-md bg-slate px-3 py-1 font-mono text-[11px] font-semibold uppercase tracking-wider text-surface shadow-sm">
                AI + C2PA
              </span>
              <span className="rounded-md bg-bronze px-3 py-1 font-mono text-[11px] font-semibold uppercase tracking-wider text-surface shadow-sm">
                1-BYTE PROOF
              </span>
            </div>

            <h1 className="type-h1 motion-rise select-none text-bronze">
              SIGNET
            </h1>

            <p className="type-body1 motion-rise-delay-1 mx-auto mt-4 max-w-2xl text-secondary lg:mx-0">
              Verify what’s real with <span className="font-display italic text-ink">multimodal AI forensics</span> and immutable blockchain sealing.
            </p>

            {/* Primary Actions */}
            <div className="motion-rise-delay-2 mt-6 flex flex-wrap items-center justify-center gap-4 lg:justify-start">
              <button
                type="button"
                onClick={scrollToWorkspace}
                className="type-btn inline-flex min-h-[44px] items-center gap-2 rounded-full bg-bronze px-6 py-2.5 text-surface shadow-sm transition-all hover:bg-bronze-hover active:scale-[0.98]"
              >
                Upload &amp; Inspect
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </button>
              <Link
                to="/verify?tab=tamper"
                className="type-link inline-flex items-center gap-1.5 text-slate hover:underline"
              >
                1-Byte Tamper Test
                <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
              </Link>
            </div>
          </div>

          {/* Dedicated Right Focal Medallion (Zero Text Collision, Upright Checkmark) */}
          <div
            aria-hidden="true"
            className="hidden items-center justify-center lg:col-span-4 lg:flex"
          >
            <div className="poster-float relative flex h-44 w-44 items-center justify-center">
              <div className="h-36 w-28 rotate-3 rounded-3xl bg-slate shadow-lg" />
              <svg
                viewBox="0 0 180 180"
                className="motion-orbit absolute h-44 w-44 text-bronze"
              >
                <circle cx="90" cy="90" r="80" fill="none" stroke="currentColor" strokeWidth="1.5" strokeDasharray="6 8" opacity="0.55" />
                <circle cx="90" cy="90" r="58" fill="none" stroke="#DCD5C8" strokeWidth="1.5" opacity="0.7" />
              </svg>
              <div className="absolute flex h-14 w-14 items-center justify-center rounded-full bg-surface text-ink shadow-md ring-1 ring-stone">
                <ShieldCheck className="h-7 w-7 text-bronze" />
              </div>
            </div>
          </div>
        </div>

        {/* Bottom Poster Stamp & Barcode Strip (THE EDGE-inspired) */}
        <div className="relative z-10 mt-9 flex flex-wrap items-center justify-between gap-4 border-t border-stone pt-5">
          <div className="flex items-center gap-3">
            <div className="flex h-6 items-end gap-1" aria-hidden="true">
              {[0.1, 0.35, 0.6, 0.2, 0.75].map((delay, i) => (
                <span
                  key={i}
                  className="motion-bar w-1 rounded-full bg-bronze/75"
                  style={{ height: "22px", animationDelay: `${delay}s` }}
                />
              ))}
            </div>
            <span className="font-mono text-[11px] font-semibold uppercase tracking-widest text-ink">
              STEP INTO PROVENANCE
            </span>
          </div>

          <div className="poster-barcode hidden sm:block" aria-hidden="true" />

          <div className="flex flex-wrap items-center gap-2 text-xs text-secondary">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-surface px-3 py-1 ring-1 ring-stone">
              <FileAudio className="h-3.5 w-3.5 text-bronze" aria-hidden="true" />
              WAV · MP3 · FLAC · OGG
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-full bg-surface px-3 py-1 ring-1 ring-stone">
              <FileImage className="h-3.5 w-3.5 text-slate" aria-hidden="true" />
              JPG · PNG · WEBP · MP4
            </span>
          </div>
        </div>
      </section>

      {/* Tactile Drop Zone Bento Tile */}
      <section ref={workspaceRef} id="studio-workspace" className="scroll-mt-20 space-y-6 motion-rise-delay-1">
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            if (e.dataTransfer.files?.length) void handleFiles(e.dataTransfer.files);
          }}
          className={`bento-card relative rounded-[28px] border-2 border-dashed p-9 text-center transition-all duration-200 apple-ease ${
            dragging
              ? "border-bronze bg-bronze/5 shadow-md"
              : "border-stone bg-surface hover:border-bronze/50"
          }`}
        >
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-canvas text-ink">
            <Upload className="h-5 w-5" aria-hidden="true" />
          </div>
          <div className="mt-3.5 flex items-center justify-center">
            <h2 className="type-body1 font-semibold text-ink">
              {selectedFile ? selectedFile.name : "Drop media to inspect"}
            </h2>
            <ContextualHint
              title="Forensic Uploader"
              whatItDoes="Computes a SHA-256 fingerprint, inspects C2PA credentials, runs AI deepfake models, and encrypts the file off-chain with AES-256-GCM."
              whatToDo="Drag any audio, image, or MP4 (up to 25 MB) here, or click Select Media File."
            />
          </div>
          <p className="mt-1 text-xs text-secondary">
            Encrypted privately off-chain (max 25 MB). Only cryptographic hashes are anchored on-chain.
          </p>
          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept={ACCEPTED_TYPES}
            className="hidden"
            onChange={(e) => {
              if (e.target.files?.length) void handleFiles(e.target.files);
            }}
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            disabled={analyzing}
            className="type-btn mt-5 inline-flex min-h-[48px] items-center gap-2 rounded-full bg-bronze px-7 py-2.5 text-surface transition-all hover:bg-bronze-hover active:scale-[0.98] disabled:opacity-50"
          >
            {analyzing ? "Inspecting Media..." : "Select Media File"}
          </button>

          {/* 1-Click Sample Pills with Individual Contextual Popups */}
          <div className="mt-6 border-t border-stone pt-5">
            <p className="text-xs font-medium text-secondary">
              Try a sample (hover for details):
            </p>
            <div className="mt-3 flex flex-wrap items-center justify-center gap-2.5">
              {DEMO_SAMPLES.map((s) => (
                <div
                  key={s.name}
                  className="relative"
                  onMouseEnter={() => setHoveredSample(s.name)}
                  onMouseLeave={() => setHoveredSample(null)}
                >
                  <button
                    type="button"
                    disabled={analyzing || loadingSample !== null}
                    onClick={() => void handleDemoSample(s.name)}
                    className="type-link inline-flex min-h-[38px] items-center rounded-full bg-canvas px-4 py-1 text-ink ring-1 ring-stone transition-all hover:bg-recessed hover:ring-bronze/50 disabled:opacity-50"
                  >
                    {loadingSample === s.name ? "Loading..." : s.label}
                  </button>
                  {hoveredSample === s.name && (
                    <div
                      role="tooltip"
                      className="pointer-events-none absolute bottom-full left-1/2 z-40 mb-2.5 w-60 -translate-x-1/2 rounded-2xl border border-stone bg-surface/96 p-3.5 text-left shadow-[0_12px_36px_rgba(24,23,21,0.12)] backdrop-blur-xl"
                    >
                      <div className="text-xs font-semibold text-ink">{s.label}</div>
                      <p className="mt-1 text-[11px] leading-relaxed text-secondary">{s.what}</p>
                      <p className="mt-1.5 border-t border-stone pt-1.5 text-[11px] font-medium text-bronze">
                        {s.todo}
                      </p>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>

          {/* Pre-computed Static Case Studies (always works offline on GitHub Pages) */}
          <div className="mt-4 border-t border-stone/60 pt-4">
            <p className="text-[11px] font-medium text-secondary">
              Explore pre-computed case studies (works offline):
            </p>
            <div className="mt-2.5 flex flex-wrap items-center justify-center gap-2">
              {staticCaseStudies.map((cs) => (
                <button
                  key={cs.id}
                  type="button"
                  onClick={() => {
                    setError(null);
                    setSealResult(null);
                    setSelectedFile(null);
                    setIsStaticDemo(true);
                    setAnalysis(cs.analysis as unknown as AnalyzeResponse);
                  }}
                  className="inline-flex min-h-[34px] items-center rounded-full bg-recessed px-3.5 py-1 text-xs font-medium text-ink ring-1 ring-stone/80 transition-all hover:bg-stone/40 hover:ring-bronze/40"
                >
                  {cs.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Static Demo Notice */}
        {isStaticDemo && analysis && !analyzing && (
          <div className="rounded-2xl border border-stone bg-canvas px-4 py-2.5 text-xs text-secondary">
            Viewing pre-computed case study (live FastAPI backend offline).
          </div>
        )}

        {/* Error Alert */}
        {error && (
          <div
            role="alert"
            className="rounded-2xl bg-tamper-bg px-5 py-3.5 text-sm font-medium text-tamper-text"
          >
            {error}
          </div>
        )}

        {/* Loading Skeleton */}
        {analyzing && (
          <div className="bento-card space-y-4 p-6 animate-pulse">
            <div className="h-6 w-48 rounded-full bg-recessed" />
            <div className="h-4 w-full rounded-full bg-recessed" />
            <div className="h-28 w-full rounded-2xl bg-canvas" />
          </div>
        )}

        {/* 12-Column Results Bento Grid */}
        {analysis && !analyzing && (
          <div className="grid grid-cols-12 gap-5 motion-rise">
            {/* Hero Verdict Tile */}
            <section className="bento-card col-span-12 space-y-5 p-6 sm:p-7">
              <div className="flex flex-col justify-between gap-6 lg:flex-row lg:items-center">
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <VerdictBadge
                      verdict={analysis.verdict}
                      verdictDetail={analysis.verdict_detail}
                      size="lg"
                    />
                    <span className="rounded-full bg-recessed px-3 py-1 font-mono text-[11px] font-medium text-secondary">
                      MODE: {analysis.ai_forensics.ml_mode.toUpperCase()}
                    </span>
                  </div>
                  {analysis.ai_forensics.model_warning && (
                    <div className="rounded-xl bg-caution-bg px-3 py-1.5 text-xs text-caution-text">
                      {analysis.ai_forensics.model_warning}
                    </div>
                  )}
                  {analysis.ai_forensics.disagreement_warning && (
                    <div className="rounded-xl border border-bronze/30 bg-bronze/10 px-3 py-1.5 text-xs text-bronze">
                      <strong>Model Disagreement:</strong> {analysis.ai_forensics.disagreement_warning}
                    </div>
                  )}
                  {analysis.ai_forensics.per_model_scores &&
                    Object.keys(analysis.ai_forensics.per_model_scores).length > 0 && (
                      <div className="flex flex-wrap items-center gap-2">
                        {Object.entries(analysis.ai_forensics.per_model_scores).map(([modelName, score]) => {
                          const pct = (score * 100).toFixed(1);
                          const shortName = modelName.includes("/")
                            ? modelName.split("/").pop() ?? modelName
                            : modelName;
                          const isHigh = score >= 0.5;
                          return (
                            <span
                              key={modelName}
                              title={modelName}
                              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[11px] tabular-nums ${
                                isHigh
                                  ? "border-bronze/40 bg-bronze/10 text-bronze"
                                  : "border-stone/80 bg-canvas text-secondary"
                              }`}
                            >
                              <span className="max-w-[160px] truncate">{shortName}:</span>
                              <span className="font-semibold">{pct}%</span>
                            </span>
                          );
                        })}
                      </div>
                    )}
                  <h3 className="type-body1 font-semibold text-ink">
                    {getFriendlyVerdictHeadline(analysis.verdict, Boolean(sealResult))}
                  </h3>
                  <p className="text-sm leading-relaxed text-secondary">
                    {analysis.verdict_rationale}
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-7 border-t border-black/6 pt-4 lg:border-l lg:border-t-0 lg:pl-8 lg:pt-0">
                  <div>
                    <div className="flex items-center text-xs font-medium text-secondary">
                      <span>AI Spoof Risk</span>
                      <ContextualHint
                        title="AI Spoof Risk"
                        whatItDoes="Probability (0–100%) that the file was synthetically generated or manipulated."
                        whatToDo="50%+ triggers a SYNTHETIC / DEEPFAKE alert."
                      />
                    </div>
                    <div
                      className={`mt-1 text-3xl font-semibold tracking-tight tabular-nums sm:text-4xl ${
                        analysis.ai_forensics.ai_spoof_score_bps >= 5000
                          ? "text-tamper-text"
                          : "text-verified-text"
                      }`}
                    >
                      {spoofPct}%
                    </div>
                  </div>
                  <div>
                    <div className="flex items-center text-xs font-medium text-secondary">
                      <span>Confidence</span>
                      <ContextualHint
                        title="Verdict Confidence"
                        whatItDoes="Certainty of the verdict based on AI score separation and cryptographic proof."
                        whatToDo="Higher values indicate stronger forensic certainty."
                      />
                    </div>
                    <div className="mt-1 text-3xl font-semibold tracking-tight tabular-nums text-ink sm:text-4xl">
                      {(analysis.ai_forensics.ai_confidence * 100).toFixed(1)}%
                    </div>
                  </div>

                  {!sealResult ? (
                    <div className="flex items-center">
                      <button
                        type="button"
                        onClick={() => void handleSeal()}
                        disabled={sealing}
                        className="type-btn inline-flex min-h-[48px] items-center gap-2 rounded-full bg-bronze px-6 py-2.5 text-surface transition-all hover:bg-bronze-hover active:scale-[0.98] disabled:opacity-50"
                      >
                        <ShieldCheck className="h-5 w-5" aria-hidden="true" />
                        {sealing ? "Sealing..." : "Seal on Blockchain"}
                      </button>
                      <ContextualHint
                        align="right"
                        title="Seal on Blockchain"
                        whatItDoes="Stamps this file's SHA-256 hash and verdict permanently onto SignetRegistry.sol."
                        whatToDo="Click once to create a tamper-proof certificate you can verify later."
                      />
                    </div>
                  ) : (
                    <Link
                      to={`/verify?tab=tamper&hash=${encodeURIComponent(sealResult.media_hash)}&cert=${encodeURIComponent(sealResult.certificate_id)}`}
                      className="type-btn inline-flex min-h-[48px] items-center gap-1.5 rounded-full bg-verified-text px-6 py-2.5 text-white transition-all hover:opacity-90"
                    >
                      Test 1-Byte Tamper
                      <ArrowUpRight className="h-5 w-5" aria-hidden="true" />
                    </Link>
                  )}
                </div>
              </div>

              {/* Recessed SHA-256 Copy Bar */}
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-canvas px-4 py-2.5">
                <div className="flex min-w-0 flex-1 items-center gap-2">
                  <span className="flex shrink-0 items-center text-xs font-medium text-secondary">
                    SHA-256
                    <ContextualHint
                      align="left"
                      title="SHA-256 Fingerprint"
                      whatItDoes="A unique 64-character cryptographic digest of this exact file."
                      whatToDo="Copy it to look up this file's record anytime in Verify."
                    />
                  </span>
                  <code className="truncate font-mono text-xs text-ink">{analysis.media_hash}</code>
                </div>
                <button
                  type="button"
                  onClick={() => void copyHash(analysis.media_hash)}
                  aria-label="Copy SHA-256 hash"
                  className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-surface px-3.5 py-1 text-xs font-medium text-ink shadow-2xs ring-1 ring-black/6 transition-colors hover:bg-recessed"
                >
                  {copiedHash ? (
                    <Check className="h-3.5 w-3.5 text-verified-text" />
                  ) : (
                    <Copy className="h-3.5 w-3.5 text-secondary" />
                  )}
                  {copiedHash ? "Copied" : "Copy"}
                </button>
              </div>
            </section>

            {/* Primary Media Inspector */}
            <div className="col-span-12 space-y-5 lg:col-span-8">
              {hasAudio && selectedFile && (
                <AudioInspector
                  file={selectedFile}
                  segments={analysis.ai_forensics.timeline_segments}
                  spectralFeatures={analysis.ai_forensics.spectral_features}
                />
              )}
              {hasVisual && selectedFile && (
                <VisualInspector
                  file={selectedFile}
                  mediaType={analysis.media_type as "image" | "video"}
                  frameScores={analysis.ai_forensics.frame_scores}
                  visualFeatures={analysis.ai_forensics.visual_features}
                />
              )}
            </div>

            {/* Provenance & Private Vault */}
            <aside className="bento-card col-span-12 flex flex-col justify-between space-y-5 p-6 lg:col-span-4">
              <div className="space-y-4">
                <div className="flex items-center justify-between">
                  <h3 className="type-body1 font-semibold text-ink">Provenance &amp; Vault</h3>
                  <span className="flex h-8 w-8 items-center justify-center rounded-full bg-recessed text-ink">
                    <Lock className="h-4 w-4" aria-hidden="true" />
                  </span>
                </div>

                <dl className="space-y-3 text-xs">
                  <div className="flex items-center justify-between border-b border-black/6 pb-2.5">
                    <dt className="flex items-center text-secondary">
                      C2PA Label
                      <ContextualHint
                        align="left"
                        title="C2PA Content Credentials"
                        whatItDoes="Reads hidden cryptographic provenance signatures embedded by cameras or AI tools."
                        whatToDo="Missing labels mean provenance was stripped; AI declarations flag synthetic media."
                      />
                    </dt>
                    <dd className="font-medium text-ink">
                      {analysis.c2pa.has_c2pa
                        ? analysis.c2pa.c2pa_declares_ai
                          ? "Declares AI-Generated"
                          : analysis.c2pa.valid
                            ? "Present · Valid"
                            : "Present · Invalid"
                        : "Stripped / Missing"}
                    </dd>
                  </div>
                  <div className="flex items-center justify-between border-b border-black/6 pb-2.5">
                    <dt className="text-secondary">Signer</dt>
                    <dd className="font-mono text-ink">{analysis.c2pa.signer ?? "None"}</dd>
                  </div>
                  <div className="flex items-center justify-between border-b border-black/6 pb-2.5">
                    <dt className="text-secondary">Perceptual Hash</dt>
                    <dd className="font-mono text-ink">{analysis.perceptual_hash ?? "n/a"}</dd>
                  </div>
                  <div className="flex items-center justify-between">
                    <dt className="flex items-center text-secondary">
                      Private Vault
                      <ContextualHint
                        align="left"
                        title="AES-256-GCM Vault"
                        whatItDoes="Encrypts your uploaded file off-chain using a unique 12-byte random nonce."
                        whatToDo="Keeps raw media private—only hashes go on-chain."
                      />
                    </dt>
                    <dd className="font-mono text-ink">AES-256-GCM</dd>
                  </div>
                </dl>

                {analysis.near_duplicate_match && (
                  <div className="rounded-2xl bg-caution-bg p-3 text-xs text-caution-text">
                    <div className="font-semibold">
                      Near-Duplicate Match (pHash distance: {analysis.near_duplicate_match.hamming_distance} bits)
                    </div>
                    <div className="mt-0.5 text-[11px]">
                      Similar to <strong>{analysis.near_duplicate_match.filename}</strong> ({analysis.near_duplicate_match.verdict}).
                    </div>
                  </div>
                )}

                <div className="flex flex-wrap gap-2 pt-1">
                  <a
                    href={getVaultDecryptUrl(analysis.analysis_id)}
                    className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-full bg-canvas px-3 py-2 text-xs font-medium text-ink ring-1 ring-stone hover:bg-recessed"
                  >
                    <Download className="h-3.5 w-3.5" aria-hidden="true" />
                    Decrypt Vault
                  </a>
                  <a
                    href={getExportDossierUrl(analysis.analysis_id)}
                    className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-full bg-canvas px-3 py-2 text-xs font-medium text-ink ring-1 ring-stone hover:bg-recessed"
                  >
                    <FileJson className="h-3.5 w-3.5" aria-hidden="true" />
                    Export Dossier
                  </a>
                </div>

                <button
                  type="button"
                  onClick={() => void handleConnectWallet()}
                  className="inline-flex w-full items-center justify-center gap-1.5 rounded-full bg-canvas px-3 py-1.5 font-mono text-[11px] font-medium text-slate ring-1 ring-stone hover:bg-recessed"
                >
                  <Wallet className="h-3.5 w-3.5" aria-hidden="true" />
                  {walletAddress
                    ? `Wallet: ${walletAddress.slice(0, 6)}...${walletAddress.slice(-4)}`
                    : "Connect Browser Wallet (Optional)"}
                </button>
                <div className="text-center font-mono text-[10px] text-secondary">
                  Seal mode:{" "}
                  <span className="font-semibold text-ink">
                    {walletAddress && getTargetContractAddress()
                      ? "User Wallet (Direct Owner)"
                      : "Server Relay (API-Auth Guarded)"}
                  </span>
                </div>

                {sealResult && (
                  <div className="rounded-2xl bg-verified-bg p-3.5 text-xs text-verified-text">
                    <div className="flex items-center gap-1.5 font-semibold">
                      <ShieldCheck className="h-4 w-4" aria-hidden="true" />
                      Sealed ({sealResult.chain_mode === "on_chain" ? "On-Chain" : "Fallback"})
                    </div>
                    <div className="mt-1 truncate font-mono text-[11px]">
                      TX: {sealResult.tx_hash}
                    </div>
                  </div>
                )}
              </div>

              <details className="group rounded-2xl bg-canvas p-3.5 text-xs">
                <summary className="flex cursor-pointer list-none items-center justify-between font-semibold text-ink">
                  <span>Technical Details</span>
                  <ChevronDown className="h-4 w-4 text-secondary transition-transform group-open:rotate-180" />
                </summary>
                <div className="mt-3 space-y-2 border-t border-black/6 pt-3 font-mono text-[11px] text-secondary">
                  <div className="break-all">
                    <span className="text-ink">Analysis ID:</span> {analysis.analysis_id}
                  </div>
                  <div className="break-all">
                    <span className="text-ink">Report Hash:</span> {analysis.report_hash}
                  </div>
                  <div>
                    <span className="text-ink">Container:</span>{" "}
                    {analysis.container_metadata.format_name ?? analysis.mime_type} (
                    {analysis.file_size_bytes.toLocaleString()} bytes)
                  </div>
                  <div>
                    <span className="text-ink">Flags:</span>{" "}
                    {analysis.container_metadata.suspicious_flags.length > 0
                      ? analysis.container_metadata.suspicious_flags.join(", ")
                      : "None"}
                  </div>
                </div>
              </details>
            </aside>

            {/* Forensic RAG Copilot */}
            <div className="col-span-12">
              <ForensicCopilot
                analysisId={analysis.analysis_id}
                mediaHash={analysis.media_hash}
                filename={analysis.filename}
              />
            </div>

            {/* Batch Queue Switcher */}
            {batchResults.length > 1 && (
              <div className="bento-card col-span-12 p-4 sm:p-5">
                <p className="mb-2.5 font-mono text-[10px] font-semibold uppercase tracking-widest text-secondary">
                  Batch Queue ({batchResults.length} scanned)
                </p>
                <div className="flex flex-wrap gap-2">
                  {batchResults.map((item) => (
                    <button
                      key={item.analysis.analysis_id}
                      type="button"
                      onClick={() => {
                        setSelectedFile(item.file);
                        setAnalysis(item.analysis);
                        setSealResult(null);
                      }}
                      className={`rounded-full px-3.5 py-1.5 text-xs font-medium ring-1 transition-all ${
                        analysis.analysis_id === item.analysis.analysis_id
                          ? "bg-bronze text-surface ring-bronze"
                          : "bg-canvas text-ink ring-stone hover:bg-recessed"
                      }`}
                    >
                      {item.file.name} · {(item.analysis.ai_forensics.ai_spoof_score_bps / 100).toFixed(0)}%
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </section>

      {/* Apple Bento Feature Grid */}
      <section className="space-y-6 pt-2 motion-rise-delay-2">
        <div>
          <h2 className="type-h2 font-display text-ink">Capabilities</h2>
          <p className="mt-1.5 text-sm text-secondary">
            Hover the info icon on any card to see how it works and what to do.
          </p>
        </div>

        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {bentoFeatures.map((item) => {
            const { Icon } = item;
            return (
              <div
                key={item.title}
                onClick={item.action}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    item.action();
                  }
                }}
                className="bento-card group cursor-pointer p-6 hover:-translate-y-1 hover:shadow-lg"
              >
                <div className="flex items-start justify-between">
                  <span className="flex h-10 w-10 items-center justify-center rounded-full bg-canvas text-ink transition-colors group-hover:bg-bronze group-hover:text-surface">
                    <Icon className="h-5 w-5" aria-hidden="true" />
                  </span>
                  <ContextualHint
                    align="right"
                    title={item.title}
                    whatItDoes={item.what}
                    whatToDo={item.todo}
                  />
                </div>
                <h3 className="type-body1 mt-4 font-semibold text-ink">{item.title}</h3>
                <p className="mt-1.5 text-xs leading-relaxed text-secondary">{item.desc}</p>
                <div className="type-link mt-4 inline-flex items-center gap-1 text-bronze">
                  Open
                  <ArrowRight
                    className="h-4 w-4 transition-transform group-hover:translate-x-1"
                    aria-hidden="true"
                  />
                </div>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
