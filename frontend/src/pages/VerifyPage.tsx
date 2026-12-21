import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ExternalLink, FileCheck2, Printer, Search, ShieldAlert, ShieldCheck, ShieldOff, Sparkles, Upload } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { compareAgainstCertificate, fetchDemoSampleFile, revokeSealedMedia, verifyByHash } from "../lib/api";
import { getExplorerAddressUrl, getTargetChainId } from "../lib/wallet";
import type { CompareResponse, VerifyResponse } from "../types/api";
import { ContextualHint } from "../components/ContextualHint";
import { ForensicCopilot } from "../components/ForensicCopilot";
import { VerdictBadge } from "../components/VerdictBadge";

export function VerifyPage() {
  const [searchParams] = useSearchParams();
  const initialTab =
    searchParams.get("tab") === "tamper" || searchParams.get("cert") ? "compare" : "lookup";
  const [tab, setTab] = useState<"lookup" | "compare">(initialTab);

  // Hash lookup state
  const [hashInput, setHashInput] = useState(searchParams.get("hash") ?? "");
  const [verifyRes, setVerifyRes] = useState<VerifyResponse | null>(null);
  const [lookupLoading, setLookupLoading] = useState(false);

  // Compare state
  const [certInput, setCertInput] = useState(searchParams.get("cert") ?? "");
  const [compareRes, setCompareRes] = useState<CompareResponse | null>(null);
  const [compareLoading, setCompareLoading] = useState(false);
  const compareFileRef = useRef<HTMLInputElement | null>(null);
  const [revokeReason, setRevokeReason] = useState("");
  const [revoking, setRevoking] = useState(false);

  const [error, setError] = useState<string | null>(null);

  const handleRevoke = async () => {
    if (!verifyRes?.on_chain.media_hash || !revokeReason.trim()) return;
    setRevoking(true);
    setError(null);
    try {
      await revokeSealedMedia(verifyRes.on_chain.media_hash, revokeReason.trim());
      setRevokeReason("");
      await runLookup(verifyRes.on_chain.media_hash);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Revocation failed.");
    } finally {
      setRevoking(false);
    }
  };

  useEffect(() => {
    const t = searchParams.get("tab");
    if (t === "tamper") setTab("compare");
    else if (t === "lookup") setTab("lookup");

    const initialHash = searchParams.get("hash");
    if (initialHash) {
      setHashInput(initialHash);
      void runLookup(initialHash);
    }
    const initialCert = searchParams.get("cert");
    if (initialCert) {
      setCertInput(initialCert);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams]);

  const runLookup = async (targetHash: string) => {
    if (!targetHash.trim()) return;
    setError(null);
    setLookupLoading(true);
    try {
      const res = await verifyByHash(targetHash);
      setVerifyRes(res);
    } catch (err) {
      setVerifyRes(null);
      setError(err instanceof Error ? err.message : "Lookup failed.");
    } finally {
      setLookupLoading(false);
    }
  };

  const runCompare = async (file: File) => {
    if (!certInput.trim()) {
      setError("Please enter a Certificate ID before uploading a candidate file.");
      return;
    }
    setError(null);
    setCompareLoading(true);
    try {
      const res = await compareAgainstCertificate(certInput, file);
      setCompareRes(res);
    } catch (err) {
      setCompareRes(null);
      setError(err instanceof Error ? err.message : "Comparison failed.");
    } finally {
      setCompareLoading(false);
    }
  };

  const runDemoTamper = async () => {
    if (!certInput.trim()) {
      setError("Paste a sealed Certificate ID first (seal genuine_voice.wav in Studio to get one).");
      return;
    }
    setError(null);
    setCompareLoading(true);
    try {
      const file = await fetchDemoSampleFile("genuine_voice_tampered_1byte.wav");
      await runCompare(file);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not run demo tamper test.");
      setCompareLoading(false);
    }
  };

  return (
    <div className="space-y-8">
      {/* Split-Block Architectural Poster Header (BREWORA + Serendipity inspired) */}
      <section className="poster-stage grid overflow-hidden md:grid-cols-12">
        <div aria-hidden="true" className="poster-grain pointer-events-none absolute inset-0 opacity-65" />

        {/* Left Main Editorial Panel */}
        <div className="relative z-10 flex flex-col justify-between p-7 sm:p-10 md:col-span-8">
          <div className="flex items-center justify-between gap-3 border-b border-stone pb-3 font-mono text-[11px] font-semibold uppercase tracking-[0.2em] text-secondary">
            <span>02 / ON-CHAIN INTEGRITY</span>
            <span className="text-bronze">(002) ▼</span>
          </div>

          <div className="my-6">
            <div className="inline-flex items-center">
              <h1 className="type-h2 motion-rise text-ink">VERIFY</h1>
              <ContextualHint
                title="Certificate & Tamper Verifier"
                whatItDoes="Verifies any media hash on SignetRegistry.sol or tests a candidate file against a sealed certificate."
                whatToDo="Choose Hash Lookup to inspect a record, or 1-Byte Tamper Test to compare files."
              />
            </div>
            <p className="type-body1 motion-rise-delay-1 mt-3 max-w-2xl text-secondary">
              Query on-chain provenance or catch a single altered byte.
            </p>
          </div>

          {/* Segmented Control */}
          <div className="flex flex-wrap items-center justify-between gap-4 border-t border-stone pt-5">
            <div
              role="tablist"
              className="no-print motion-rise-delay-2 inline-flex items-center gap-1 rounded-full bg-recessed p-1 ring-1 ring-stone/70"
            >
              <button
                type="button"
                role="tab"
                aria-selected={tab === "lookup"}
                onClick={() => {
                  setTab("lookup");
                  setError(null);
                }}
                className={`type-link min-h-[42px] rounded-full px-5 py-1 transition-all duration-200 ${
                  tab === "lookup"
                    ? "bg-surface text-ink shadow-sm"
                    : "text-secondary hover:text-ink"
                }`}
              >
                Hash Lookup
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={tab === "compare"}
                onClick={() => {
                  setTab("compare");
                  setError(null);
                }}
                className={`type-link min-h-[42px] rounded-full px-5 py-1 transition-all duration-200 ${
                  tab === "compare"
                    ? "bg-surface text-ink shadow-sm"
                    : "text-secondary hover:text-ink"
                }`}
              >
                1-Byte Tamper Test
              </button>
            </div>
            <div className="poster-barcode hidden sm:block" aria-hidden="true" />
          </div>
        </div>

        {/* Right Split-Color Architectural Panel */}
        <div className="relative z-10 flex flex-col justify-between bg-slate p-7 text-surface md:col-span-4">
          <div className="flex items-center justify-between font-mono text-[10px] uppercase tracking-[0.25em] text-surface/75">
            <span>SHA-256 · EVM</span>
            <span>AUDIT</span>
          </div>

          <div className="relative my-6 flex items-center justify-center">
            <svg
              aria-hidden="true"
              viewBox="0 0 180 180"
              className="motion-orbit h-36 w-36 text-surface/35"
            >
              <circle cx="90" cy="90" r="80" fill="none" stroke="currentColor" strokeWidth="1.5" strokeDasharray="6 8" />
              <circle cx="90" cy="90" r="56" fill="none" stroke="#9C5236" strokeWidth="2.5" />
            </svg>
            <div className="poster-float absolute flex h-20 w-20 items-center justify-center rounded-2xl bg-bronze text-surface shadow-lg">
              <ShieldCheck className="h-9 w-9" aria-hidden="true" />
            </div>
            <span
              aria-hidden="true"
              className="vertical-label absolute right-0 top-1/2 -translate-y-1/2 font-mono text-[11px] font-bold uppercase tracking-[0.28em] text-surface/40"
            >
              IMMUTABLE
            </span>
          </div>

          <div className="flex items-center justify-between border-t border-surface/20 pt-3 font-mono text-[10px] uppercase tracking-widest text-surface/80">
            <span>1-BYTE SENSITIVITY</span>
            <span>100%</span>
          </div>
        </div>
      </section>

      {error && (
        <div
          role="alert"
          className="mx-auto max-w-3xl rounded-2xl bg-tamper-bg px-5 py-3.5 text-sm font-medium text-tamper-text"
        >
          {error}
        </div>
      )}

      {tab === "lookup" && (
        <div className="mx-auto max-w-3xl space-y-6">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void runLookup(hashInput);
            }}
            className="no-print flex flex-col gap-3 sm:flex-row"
          >
            <label htmlFor="media-hash-input" className="sr-only">
              SHA-256 Media Hash
            </label>
            <input
              id="media-hash-input"
              type="text"
              value={hashInput}
              onChange={(e) => setHashInput(e.target.value)}
              placeholder="0x9b71d224bd62f3785d96d46ad3ea3d73319bfbc2890caadae2dff72519673ca7"
              className="flex-1 rounded-full border border-stone bg-surface px-5 py-3 font-mono text-xs text-ink placeholder:text-secondary/60 focus:border-bronze focus:outline-none focus:ring-4 focus:ring-bronze/15"
            />
            <button
              type="submit"
              disabled={lookupLoading}
              className="type-btn inline-flex min-h-[48px] items-center justify-center gap-2 rounded-full bg-bronze px-7 py-2.5 text-surface transition-all hover:bg-bronze-hover active:scale-[0.98] disabled:opacity-50"
            >
              <Search className="h-5 w-5" aria-hidden="true" />
              {lookupLoading ? "Querying..." : "Verify Hash"}
            </button>
          </form>

          {verifyRes && (
            <div className="bento-card print-certificate space-y-6 p-7 sm:p-8">
              <div className="flex flex-wrap items-start justify-between gap-4 border-b border-black/8 pb-5">
                <div className="flex items-center gap-3.5">
                  <span className="flex h-11 w-11 items-center justify-center rounded-full bg-ink text-white">
                    <ShieldCheck className="h-5 w-5" aria-hidden="true" />
                  </span>
                  <div>
                    <p className="text-[11px] font-semibold uppercase tracking-widest text-secondary">
                      Signet Authenticity Certificate
                    </p>
                    <h2 className="type-body1 mt-0.5 font-semibold text-ink">
                      {verifyRes.found ? "Provenance Record Verified" : "No Record Found"}
                    </h2>
                  </div>
                </div>
                <div className="flex items-center gap-2.5">
                  {verifyRes.on_chain.verdict && (
                    <VerdictBadge verdict={verifyRes.on_chain.verdict} />
                  )}
                  <button
                    type="button"
                    onClick={() => window.print()}
                    className="no-print type-link inline-flex min-h-[40px] items-center gap-1.5 rounded-full bg-recessed px-4 py-1 text-ink transition-colors hover:bg-black/10"
                  >
                    <Printer className="h-4 w-4" aria-hidden="true" />
                    Download / Print PDF Certificate
                  </button>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-stone/70 bg-canvas p-4">
                <div className="min-w-0 flex-1 space-y-1 text-xs">
                  <p className="font-mono text-[10px] font-semibold uppercase tracking-widest text-secondary">
                    QR Verification Proof
                  </p>
                  <p className="text-ink">
                    Scan to independently verify this SHA-256 fingerprint and on-chain status.
                  </p>
                  {getExplorerAddressUrl(
                    verifyRes.on_chain.chain_id ?? getTargetChainId(),
                    verifyRes.on_chain.contract_address
                  ) && (
                    <a
                      href={
                        getExplorerAddressUrl(
                          verifyRes.on_chain.chain_id ?? getTargetChainId(),
                          verifyRes.on_chain.contract_address
                        ) ?? "#"
                      }
                      target="_blank"
                      rel="noreferrer"
                      className="no-print inline-flex items-center gap-1 font-mono text-[11px] text-bronze hover:underline"
                    >
                      View Contract on Explorer
                      <ExternalLink className="h-3 w-3" aria-hidden="true" />
                    </a>
                  )}
                </div>
                <div className="rounded-xl bg-white p-2 ring-1 ring-stone">
                  <QRCodeSVG
                    value={`${window.location.origin}${import.meta.env.BASE_URL}verify?hash=${encodeURIComponent(verifyRes.on_chain.media_hash)}`}
                    size={76}
                    level="M"
                  />
                </div>
              </div>

              <dl className="grid gap-4 text-xs sm:grid-cols-2">
                <div className="rounded-2xl bg-canvas p-4">
                  <dt className="flex items-center font-medium text-secondary">
                    Media SHA-256
                    <ContextualHint
                      align="left"
                      title="Media SHA-256"
                      whatItDoes="The exact digital fingerprint stored on the blockchain when the file was sealed."
                    />
                  </dt>
                  <dd className="mt-1.5 break-all font-mono text-ink">
                    {verifyRes.on_chain.media_hash}
                  </dd>
                </div>
                <div className="rounded-2xl bg-canvas p-4">
                  <dt className="font-medium text-secondary">Integrity Status</dt>
                  <dd className="mt-1.5 font-mono font-semibold tabular-nums text-ink">
                    {verifyRes.integrity_status} ({verifyRes.on_chain.chain_mode})
                  </dd>
                </div>
                <div className="rounded-2xl bg-canvas p-4">
                  <dt className="font-medium text-secondary">Report Hash</dt>
                  <dd className="mt-1.5 break-all font-mono text-ink">
                    {verifyRes.on_chain.report_hash ?? "—"}
                  </dd>
                </div>
                <div className="rounded-2xl bg-canvas p-4">
                  <dt className="font-medium text-secondary">Off-Chain Artifact &amp; Timestamp</dt>
                  <dd className="mt-1.5 font-mono tabular-nums text-ink">
                    {verifyRes.off_chain
                      ? `${verifyRes.off_chain.filename} (${verifyRes.off_chain.media_type})`
                      : "Not in local vault"}
                  </dd>
                  {verifyRes.on_chain.timestamp && (
                    <dd className="mt-1 font-mono text-[11px] tabular-nums text-secondary">
                      Anchored: {new Date(verifyRes.on_chain.timestamp * 1000).toLocaleString()}
                    </dd>
                  )}
                </div>
              </dl>

              {verifyRes.found && (
                <div className="no-print flex flex-wrap items-center justify-between gap-3 border-t border-black/8 pt-4">
                  {verifyRes.on_chain.revoked ? (
                    <span className="inline-flex items-center gap-1.5 rounded-full bg-tamper-bg px-3.5 py-1.5 text-xs font-semibold text-tamper-text">
                      <ShieldOff className="h-3.5 w-3.5" aria-hidden="true" />
                      Record Revoked On-Chain
                    </span>
                  ) : (
                    <div className="flex flex-1 flex-wrap items-center gap-2">
                      <input
                        type="text"
                        value={revokeReason}
                        onChange={(e) => setRevokeReason(e.target.value)}
                        placeholder="Revocation reason (e.g. superseded key)..."
                        className="min-w-[200px] flex-1 rounded-full border border-stone bg-canvas px-4 py-1.5 text-xs text-ink placeholder:text-secondary/70 focus:border-bronze focus:outline-none"
                      />
                      <button
                        type="button"
                        disabled={revoking || !revokeReason.trim()}
                        onClick={() => void handleRevoke()}
                        className="inline-flex items-center gap-1.5 rounded-full bg-tamper-bg px-4 py-1.5 text-xs font-semibold text-tamper-text transition-colors hover:bg-tamper-text hover:text-surface disabled:opacity-50"
                      >
                        <ShieldOff className="h-3.5 w-3.5" aria-hidden="true" />
                        {revoking ? "Revoking..." : "Revoke Seal"}
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {verifyRes && (
            <div className="no-print">
              <ForensicCopilot
                analysisId={verifyRes.off_chain?.analysis_id}
                mediaHash={verifyRes.on_chain.media_hash}
                filename={verifyRes.off_chain?.filename}
              />
            </div>
          )}
        </div>
      )}

      {tab === "compare" && (
        <div className="mx-auto max-w-3xl space-y-6">
          <div className="bento-card grid gap-5 p-6 md:grid-cols-2">
            <div className="space-y-2">
              <label
                htmlFor="cert-id-input"
                className="flex items-center text-xs font-semibold text-secondary"
              >
                <span>Sealed Certificate ID</span>
                <ContextualHint
                  align="left"
                  title="Sealed Certificate ID"
                  whatItDoes="Identifies the original sealed record you want to compare against."
                  whatToDo="Copy a Certificate ID from Studio after sealing or from History."
                />
              </label>
              <input
                id="cert-id-input"
                type="text"
                value={certInput}
                onChange={(e) => setCertInput(e.target.value)}
                placeholder="e.g. 7f3c9b2e-4a1d-4e8a-9c31-1a2b3c4d5e6f"
                className="w-full rounded-2xl border border-stone bg-canvas px-4 py-3 font-mono text-xs text-ink focus:border-bronze focus:outline-none focus:ring-4 focus:ring-bronze/15"
              />
              <p className="text-[11px] text-secondary">
                Paste the Certificate ID of a sealed file to test any copy against it.
              </p>
            </div>

            <div className="flex flex-col justify-between space-y-2.5">
              <span className="flex items-center text-xs font-semibold text-secondary">
                <span>Candidate File to Compare</span>
                <ContextualHint
                  align="right"
                  title="1-Byte Tamper Comparison"
                  whatItDoes="Recomputes the candidate file's SHA-256 digest and compares it byte-for-byte with the sealed original."
                  whatToDo="Upload any copy—even a 1-bit change triggers TAMPERED · 1-BYTE ALERT."
                />
              </span>
              <input
                ref={compareFileRef}
                type="file"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) void runCompare(f);
                }}
              />
              <button
                type="button"
                onClick={() => compareFileRef.current?.click()}
                disabled={compareLoading}
                className="type-btn inline-flex min-h-[48px] items-center justify-center gap-2 rounded-full bg-bronze px-6 py-2.5 text-surface transition-all hover:bg-bronze-hover active:scale-[0.98] disabled:opacity-50"
              >
                <Upload className="h-5 w-5" aria-hidden="true" />
                {compareLoading ? "Comparing..." : "Upload Candidate Media"}
              </button>
              <button
                type="button"
                onClick={() => void runDemoTamper()}
                disabled={compareLoading || !certInput.trim()}
                className="type-link inline-flex min-h-[40px] items-center justify-center gap-1.5 rounded-full bg-recessed px-4 py-1.5 text-ink transition-colors hover:bg-stone/50 disabled:opacity-50"
              >
                <Sparkles className="h-4 w-4 text-bronze" aria-hidden="true" />
                Try Demo Tampered File
              </button>
            </div>
          </div>

          {compareRes && (
            <div
              className={`bento-card space-y-5 p-7 ${
                compareRes.tamper_detected
                  ? "ring-2 ring-tamper-text/30"
                  : "ring-2 ring-verified-text/30"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  {compareRes.tamper_detected ? (
                    <span className="flex h-10 w-10 items-center justify-center rounded-full bg-tamper-bg text-tamper-text">
                      <ShieldAlert className="h-5 w-5" aria-hidden="true" />
                    </span>
                  ) : (
                    <span className="flex h-10 w-10 items-center justify-center rounded-full bg-verified-bg text-verified-text">
                      <FileCheck2 className="h-5 w-5" aria-hidden="true" />
                    </span>
                  )}
                  <h2 className="type-body1 font-semibold text-ink">
                    {compareRes.tamper_detected
                      ? "TAMPERED · 1-BYTE ALERT"
                      : "EXACT MATCH · INTEGRITY INTACT"}
                  </h2>
                </div>
                <VerdictBadge
                  verdict={compareRes.verdict}
                  tamperAlert={compareRes.tamper_detected}
                  size="lg"
                />
              </div>

              <p className="text-sm text-secondary">{compareRes.details}</p>

              <div className="grid gap-3 md:grid-cols-2">
                <div className="rounded-2xl bg-canvas p-4">
                  <div className="text-[11px] font-medium text-secondary">
                    Expected Sealed SHA-256
                  </div>
                  <div className="mt-1.5 break-all font-mono text-xs text-ink">
                    {compareRes.expected_media_hash}
                  </div>
                </div>
                <div
                  className={`rounded-2xl p-4 ${
                    compareRes.hash_match ? "bg-verified-bg/60" : "bg-tamper-bg/70"
                  }`}
                >
                  <div className="text-[11px] font-medium text-secondary">
                    Candidate Computed SHA-256
                  </div>
                  <div
                    className={`mt-1.5 break-all font-mono text-xs font-semibold ${
                      compareRes.hash_match ? "text-verified-text" : "text-tamper-text"
                    }`}
                  >
                    {compareRes.candidate_media_hash}
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
