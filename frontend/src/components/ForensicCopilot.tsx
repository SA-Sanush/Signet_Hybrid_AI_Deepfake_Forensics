import { useState } from "react";
import { Sparkles, Send, FileText } from "lucide-react";
import { queryForensicRag } from "../lib/api";
import type { RagQueryResponse } from "../types/api";
import { ContextualHint } from "./ContextualHint";

interface ForensicCopilotProps {
  analysisId?: string;
  mediaHash?: string;
  filename?: string;
}

const QUICK_PROMPTS = [
  "Why did Signet assign this verdict?",
  "Could WhatsApp compression explain this score?",
  "Are there similar files in the vault?",
  "Explain C2PA & SHA-256 integrity status",
];

export function ForensicCopilot({
  analysisId,
  mediaHash,
  filename,
}: ForensicCopilotProps) {
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<RagQueryResponse | null>(null);

  const ask = async (q: string) => {
    const trimmed = q.trim();
    if (!trimmed) return;
    setQuestion(trimmed);
    setLoading(true);
    setError(null);
    try {
      const res = await queryForensicRag({
        question: trimmed,
        analysis_id: analysisId,
        media_hash: mediaHash,
        top_k: 4,
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "RAG query failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="bento-card space-y-5 p-6 sm:p-7">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-slate text-surface">
            <Sparkles className="h-4 w-4" aria-hidden="true" />
          </span>
          <div>
            <div className="flex items-center">
              <h3 className="type-body1 font-semibold text-ink">
                Forensic RAG Copilot
              </h3>
              <ContextualHint
                title="Forensic RAG Copilot"
                whatItDoes="Retrieves live evidence from this scan, vault precedents, C2PA 2.1 rules, and empirical codec benchmarks."
                whatToDo="Click a quick prompt or ask any question about this file's verdict or compression."
              />
            </div>
            <p className="text-xs text-secondary">
              {filename
                ? `Grounded on ${filename}, vault history & codec benchmarks`
                : "Grounded on Signet vault history, C2PA rules & benchmarks"}
            </p>
          </div>
        </div>
        {result && (
          <span className="rounded-full bg-canvas px-3 py-1 font-mono text-[10px] font-semibold uppercase tracking-wider text-slate ring-1 ring-stone">
            {result.mode === "gemini_rag" ? "GEMINI + RAG" : "LOCAL RAG"}
          </span>
        )}
      </div>

      {/* Quick Prompt Chips */}
      <div className="flex flex-wrap gap-2">
        {QUICK_PROMPTS.map((p) => (
          <button
            key={p}
            type="button"
            disabled={loading}
            onClick={() => void ask(p)}
            className="rounded-full bg-canvas px-3.5 py-1.5 text-xs font-medium text-ink ring-1 ring-stone transition-all hover:bg-recessed hover:ring-bronze/40 disabled:opacity-50"
          >
            {p}
          </button>
        ))}
      </div>

      {/* Custom Question Input */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void ask(question);
        }}
        className="flex flex-col gap-2.5 sm:flex-row"
      >
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ask about ELA residuals, C2PA flags, pHash matches, or codec drift..."
          aria-label="Ask Forensic RAG Copilot"
          className="flex-1 rounded-full border border-stone bg-canvas px-4 py-2.5 text-xs text-ink placeholder:text-secondary/70 focus:border-bronze focus:outline-none focus:ring-4 focus:ring-bronze/15"
        />
        <button
          type="submit"
          disabled={loading || !question.trim()}
          className="type-btn inline-flex min-h-[42px] items-center justify-center gap-2 rounded-full bg-slate px-5 py-2 text-surface transition-all hover:opacity-95 active:scale-[0.98] disabled:opacity-50"
        >
          <Send className="h-3.5 w-3.5" aria-hidden="true" />
          {loading ? "Retrieving..." : "Ask RAG"}
        </button>
      </form>

      {error && (
        <div role="alert" className="rounded-2xl bg-tamper-bg px-4 py-2.5 text-xs font-medium text-tamper-text">
          {error}
        </div>
      )}

      {result && (
        <div className="space-y-4 rounded-2xl border border-stone bg-canvas p-4 sm:p-5">
          <div className="whitespace-pre-line text-xs leading-relaxed text-ink sm:text-[13px]">
            {result.answer}
          </div>

          {result.citations.length > 0 && (
            <div className="border-t border-stone pt-3">
              <p className="mb-2 font-mono text-[10px] font-semibold uppercase tracking-widest text-secondary">
                Retrieved Evidence ({result.citations.length})
              </p>
              <div className="grid gap-2 sm:grid-cols-2">
                {result.citations.map((c) => (
                  <div
                    key={c.source_id}
                    className="rounded-xl bg-surface p-3 ring-1 ring-stone/80"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1 font-mono text-[10px] font-semibold uppercase text-bronze">
                        <FileText className="h-3 w-3" aria-hidden="true" />
                        {c.source_type}
                      </span>
                      <span className="font-mono text-[10px] text-secondary">
                        [{c.source_id}]
                      </span>
                    </div>
                    <p className="mt-1 text-xs font-semibold text-ink">{c.title}</p>
                    <p className="mt-1 line-clamp-2 text-[11px] text-secondary">
                      {c.snippet}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
