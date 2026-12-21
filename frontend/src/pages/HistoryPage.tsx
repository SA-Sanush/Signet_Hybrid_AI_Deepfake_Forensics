import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ChevronRight, Download, Search, Trash2 } from "lucide-react";
import { clearAllHistory, deleteHistoryRecord, fetchHistory, getVaultDecryptUrl, isOfflineError } from "../lib/api";
import type { HistoryItem, VerdictType } from "../types/api";
import { ContextualHint } from "../components/ContextualHint";
import { VerdictBadge } from "../components/VerdictBadge";

const VERDICT_FILTERS: Array<{ label: string; value: VerdictType | "ALL" }> = [
  { label: "All", value: "ALL" },
  { label: "Verified Authentic", value: "VERIFIED_AUTHENTIC" },
  { label: "Unverified Genuine", value: "UNVERIFIED_LIKELY_GENUINE" },
  { label: "Synthetic Deepfake", value: "SYNTHETIC_DEEPFAKE" },
  { label: "Tampered", value: "TAMPERED" },
];

export function HistoryPage() {
  const [items, setItems] = useState<HistoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);
  const [search, setSearch] = useState("");
  const [verdictFilter, setVerdictFilter] = useState<VerdictType | "ALL">("ALL");
  const [clearing, setClearing] = useState(false);

  const handleClearAll = async () => {
    if (items.length === 0 || clearing) return;
    setClearing(true);
    setError(null);
    try {
      await clearAllHistory();
      setItems([]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to clear history.");
    } finally {
      setClearing(false);
    }
  };

  const handleDeleteOne = async (analysisId: string) => {
    setError(null);
    try {
      await deleteHistoryRecord(analysisId);
      setItems((prev) => prev.filter((item) => item.analysis_id !== analysisId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete record.");
    }
  };

  useEffect(() => {
    let active = true;
    setLoading(true);
    fetchHistory({
      limit: 100,
      verdict: verdictFilter === "ALL" ? undefined : verdictFilter,
    })
      .then((res) => {
        if (active) {
          setItems(res.items);
          setOffline(false);
          setError(null);
        }
      })
      .catch((err) => {
        if (active) {
          if (isOfflineError(err)) {
            setOffline(true);
            setError(null);
          } else {
            setError(err instanceof Error ? err.message : "Failed to load history.");
          }
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [verdictFilter]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return items;
    return items.filter(
      (item) =>
        item.filename.toLowerCase().includes(q) ||
        item.media_hash.toLowerCase().includes(q) ||
        item.analysis_id.toLowerCase().includes(q)
    );
  }, [items, search]);

  return (
    <div className="space-y-8">
      {/* Editorial Archive Poster Header (Serendipity + BREWORA inspired) */}
      <section className="poster-stage grid overflow-hidden md:grid-cols-12">
        <div aria-hidden="true" className="poster-grain pointer-events-none absolute inset-0 opacity-65" />

        {/* Left Main Ledger Title */}
        <div className="relative z-10 flex flex-col justify-between p-7 sm:p-10 md:col-span-9">
          <div className="flex items-center justify-between gap-3 border-b border-stone pb-3 font-mono text-[11px] font-semibold uppercase tracking-[0.2em] text-secondary">
            <span>04 / VAULT LEDGER</span>
            <span className="text-bronze">(004) ▼</span>
          </div>

          <div className="my-6">
            <div className="inline-flex items-center">
              <h1 className="type-h2 motion-rise text-ink">HISTORY</h1>
              <ContextualHint
                title="Vault Audit History"
                whatItDoes="Displays every file analyzed and encrypted in your local AES-256-GCM vault."
                whatToDo="Click Verify > on any row to inspect its blockchain certificate or run a 1-byte tamper test."
              />
            </div>
            <p className="type-body1 motion-rise-delay-1 mt-3 max-w-2xl text-secondary">
              Chronological ledger of analyzed and on-chain sealed media records.
            </p>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4 border-t border-stone pt-4">
            <span className="font-mono text-[11px] font-semibold uppercase tracking-widest text-ink">
              AES-256-GCM OFF-CHAIN ARCHIVE
            </span>
            <div className="poster-barcode hidden sm:block" aria-hidden="true" />
          </div>
        </div>

        {/* Right Architectural Bronze Strip */}
        <div className="relative z-10 flex flex-col justify-between bg-bronze p-7 text-surface md:col-span-3">
          <span className="font-mono text-[10px] uppercase tracking-[0.24em] text-surface/80">
            RECORDS
          </span>
          <div className="my-4">
            <p className="font-mono text-4xl font-semibold tabular-nums tracking-tight">
              {items.length}
            </p>
            <p className="mt-1 font-mono text-[10px] uppercase tracking-widest text-surface/80">
              Vault Entries
            </p>
          </div>
          <span className="border-t border-surface/25 pt-3 font-mono text-[10px] uppercase tracking-widest text-surface/80">
            IMMUTABLE AUDIT
          </span>
        </div>
      </section>

      {offline && (
        <div className="rounded-2xl border border-stone bg-canvas px-5 py-3.5 text-xs text-secondary">
          Live FastAPI backend is offline. Vault audit history, decryption, and blockchain sealing require a running backend (<code className="font-mono text-ink">VITE_API_BASE_URL</code> or <code className="font-mono text-ink">./scripts/dev_up.sh</code>).
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="rounded-2xl bg-tamper-bg px-5 py-3.5 text-sm font-medium text-tamper-text"
        >
          {error}
        </div>
      )}

      <div className="bento-card overflow-hidden">
        {/* Filter & Search Header */}
        <div className="flex flex-col justify-between gap-4 border-b border-black/6 p-5 md:flex-row md:items-center">
          <div className="flex flex-wrap gap-1.5">
            {VERDICT_FILTERS.map((f) => (
              <button
                key={f.value}
                type="button"
                onClick={() => setVerdictFilter(f.value)}
                className={`rounded-full px-3.5 py-1.5 text-xs font-medium transition-all ${
                  verdictFilter === f.value
                    ? "bg-ink text-white shadow-2xs"
                    : "bg-recessed text-secondary hover:text-ink"
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <div className="relative w-full md:w-64">
              <Search
                className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-secondary"
                aria-hidden="true"
              />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search filename or 0x hash..."
                aria-label="Search audit history"
                className="w-full rounded-full border border-stone bg-canvas py-2 pl-9 pr-4 text-xs text-ink placeholder:text-secondary/70 focus:border-bronze focus:outline-none focus:ring-4 focus:ring-bronze/15"
              />
            </div>
            {items.length > 0 && (
              <button
                type="button"
                disabled={clearing}
                onClick={() => void handleClearAll()}
                className="inline-flex items-center gap-1.5 rounded-full bg-tamper-bg px-3.5 py-2 text-xs font-semibold text-tamper-text transition-colors hover:bg-tamper-text hover:text-surface disabled:opacity-50"
              >
                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                {clearing ? "Clearing..." : "Clear All"}
              </button>
            )}
          </div>
        </div>

        {loading ? (
          <div className="h-52 animate-pulse bg-surface p-6" />
        ) : filtered.length === 0 ? (
          <div className="p-12 text-center text-sm text-secondary">
            No audit records match the current filter. Analyze a file in{" "}
            <Link to="/" className="font-medium text-apple-blue hover:underline">
              Studio
            </Link>
            .
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-black/6 bg-canvas/70 text-[11px] font-semibold uppercase tracking-wider text-secondary">
                  <th className="px-3.5 py-3">Artifact</th>
                  <th className="px-3.5 py-3">SHA-256</th>
                  <th className="px-3.5 py-3">Risk</th>
                  <th className="px-3.5 py-3">Verdict</th>
                  <th className="px-3.5 py-3">Status</th>
                  <th className="px-3.5 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-black/5">
                {filtered.map((item) => (
                  <tr
                    key={item.analysis_id}
                    className="h-14 transition-colors hover:bg-canvas"
                  >
                    <td className="px-3.5 py-2.5">
                      <div
                        className="block max-w-[165px] truncate font-medium text-ink sm:max-w-[200px]"
                        title={item.filename}
                      >
                        {item.filename}
                      </div>
                      <div className="whitespace-nowrap font-mono text-[10px] tabular-nums text-secondary">
                        {item.media_type.toUpperCase()} ·{" "}
                        {new Date(item.created_at).toLocaleDateString()}
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-3.5 py-2.5 font-mono text-[11px] text-secondary">
                      {item.media_hash.slice(0, 10)}...{item.media_hash.slice(-6)}
                    </td>
                    <td className="whitespace-nowrap px-3.5 py-2.5 font-mono font-semibold tabular-nums text-ink">
                      {(item.ai_spoof_score_bps / 100).toFixed(2)}%
                    </td>
                    <td className="px-3.5 py-2.5">
                      <VerdictBadge verdict={item.verdict} />
                    </td>
                    <td className="px-3.5 py-2.5">
                      {item.sealed ? (
                        <span className="inline-flex shrink-0 items-center whitespace-nowrap rounded-full bg-verified-bg px-2.5 py-0.5 text-[11px] font-semibold text-verified-text">
                          Sealed
                        </span>
                      ) : (
                        <span className="inline-flex shrink-0 items-center whitespace-nowrap rounded-full bg-recessed px-2.5 py-0.5 text-[11px] font-medium text-secondary">
                          Vault Only
                        </span>
                      )}
                    </td>
                    <td className="px-3.5 py-2.5 text-right">
                      <div className="inline-flex items-center justify-end gap-1">
                        <a
                          href={getVaultDecryptUrl(item.analysis_id)}
                          title="Decrypt & download original from AES-256-GCM vault"
                          className="inline-flex items-center rounded-full p-1.5 text-secondary transition-colors hover:bg-recessed hover:text-ink"
                        >
                          <Download className="h-3.5 w-3.5" aria-hidden="true" />
                        </a>
                        <button
                          type="button"
                          onClick={() => void handleDeleteOne(item.analysis_id)}
                          title="Delete record"
                          className="inline-flex items-center rounded-full p-1.5 text-secondary transition-colors hover:bg-tamper-bg hover:text-tamper-text"
                        >
                          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                        </button>
                        <Link
                          to={`/verify?tab=lookup&hash=${encodeURIComponent(item.media_hash)}&cert=${encodeURIComponent(item.analysis_id)}`}
                          className="type-link inline-flex items-center gap-0.5 rounded-full px-2.5 py-1 text-bronze transition-colors hover:bg-bronze/10"
                        >
                          Verify
                          <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
                        </Link>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
