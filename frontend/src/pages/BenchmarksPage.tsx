import { useEffect, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  LabelList,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { fetchBenchmarks } from "../lib/api";
import fallbackBenchmarks from "../data/benchmark_results.json";
import oodSummary from "../data/ood_eval_summary.json";
import type { BenchmarkResponse } from "../types/api";
import { ContextualHint } from "../components/ContextualHint";

interface TooltipPayloadItem {
  name?: string;
  value?: number;
  color?: string;
  dataKey?: string;
}

function EditorialTooltip({
  active,
  payload,
  label,
  suffix = "",
  scaleToPercent = false,
}: {
  active?: boolean;
  payload?: TooltipPayloadItem[];
  label?: string;
  suffix?: string;
  scaleToPercent?: boolean;
}) {
  if (!active || !payload || payload.length === 0) return null;
  return (
    <div className="rounded-2xl border border-stone bg-surface/96 px-4 py-3 shadow-[0_12px_32px_rgba(24,23,21,0.10)] backdrop-blur-md">
      <p className="mb-2 border-b border-stone/70 pb-1.5 font-mono text-[10px] font-semibold uppercase tracking-widest text-secondary">
        {label}
      </p>
      <div className="space-y-1.5">
        {payload.map((entry, idx) => {
          const raw = typeof entry.value === "number" ? entry.value : 0;
          const formatted = scaleToPercent
            ? `${(raw * 100).toFixed(1)}%`
            : `${raw}${suffix}`;
          return (
            <div key={idx} className="flex items-center justify-between gap-5 text-xs">
              <span className="flex items-center gap-2 font-medium text-ink">
                <span
                  className="h-2 w-2 rounded-full"
                  style={{ backgroundColor: entry.color ?? "#9C5236" }}
                />
                {entry.name}
              </span>
              <span className="font-mono font-semibold tabular-nums text-ink">
                {formatted}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function formatCodecDisplay(raw: string): string {
  const lower = raw.trim().toLowerCase();
  if (lower.startsWith("wav")) return "WAV (Lossless)";
  if (lower.startsWith("png")) return "PNG (Lossless)";
  const jpegMatch = lower.match(/^jpeg-q(\d+)(?:-\d+)?$/);
  if (jpegMatch) return `JPEG Q${jpegMatch[1]}`;
  const mp3Match = lower.match(/^mp3-(\d+)$/);
  if (mp3Match) return `MP3 ${mp3Match[1]}k`;
  const opusMatch = lower.match(/^opus-(\d+)$/);
  if (opusMatch) return `Opus ${opusMatch[1]}k`;
  return raw;
}

export function BenchmarksPage() {
  const [data, setData] = useState<BenchmarkResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [usingSnapshot, setUsingSnapshot] = useState(false);

  useEffect(() => {
    let active = true;
    fetchBenchmarks()
      .then((res) => {
        if (active) {
          setData(res);
          setUsingSnapshot(false);
        }
      })
      .catch(() => {
        if (active) {
          setData(fallbackBenchmarks as unknown as BenchmarkResponse);
          setUsingSnapshot(true);
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  if (loading) {
    return (
      <div className="bento-card space-y-4 p-8 animate-pulse">
        <div className="h-6 w-56 rounded-full bg-recessed" />
        <div className="h-64 w-full rounded-2xl bg-canvas" />
      </div>
    );
  }

  if (!data) {
    return (
      <div className="rounded-2xl bg-recessed p-6 text-sm text-secondary ring-1 ring-stone">
        Benchmark results unavailable.
      </div>
    );
  }

  const audioRows = data.results.filter((r) => r.modality === "audio");
  const visualRows = data.results.filter((r) => r.modality === "visual");

  const baselineData = [
    {
      scenario: "1-Byte Tail Tamper",
      "C2PA-Only": Math.round(data.tamper_suite.c2pa_only_tamper_catch_rate * 100),
      "AI-Only": Math.round(data.tamper_suite.ai_only_tamper_catch_rate * 100),
      "Signet Hybrid": Math.round(data.tamper_suite.signet_hybrid_tamper_catch_rate * 100),
    },
    {
      scenario: "Stripped Metadata",
      "C2PA-Only": Math.round(data.tamper_suite.c2pa_only_stripped_catch_rate * 100),
      "AI-Only": Math.round(data.tamper_suite.ai_only_stripped_catch_rate * 100),
      "Signet Hybrid": Math.round(data.tamper_suite.signet_hybrid_stripped_catch_rate * 100),
    },
  ];

  return (
    <div className="space-y-8">
      {/* Editorial Data Poster Header (TULIP + THE EDGE inspired) */}
      <section className="poster-stage px-7 py-8 sm:px-11 sm:py-10">
        <div aria-hidden="true" className="poster-grain pointer-events-none absolute inset-0 opacity-65" />
        <div
          aria-hidden="true"
          className="vertical-label pointer-events-none absolute right-4 top-1/2 hidden -translate-y-1/2 font-mono text-[10px] font-semibold uppercase tracking-[0.28em] text-secondary/60 lg:block"
        >
          CODEC ROBUSTNESS · ROC-AUC · EER
        </div>

        <div className="relative z-10 flex flex-wrap items-center justify-between gap-3 border-b border-stone pb-3 font-mono text-[11px] font-semibold uppercase tracking-[0.2em] text-secondary">
          <span>03 / EMPIRICAL EVALUATION</span>
          <span className="text-bronze">EDITION 03</span>
        </div>

        <div className="relative z-10 mt-6 grid items-center gap-6 lg:grid-cols-12">
          <div className="lg:col-span-9">
            <div className="inline-flex items-center">
              <h1 className="type-h2 motion-rise text-ink">BENCHMARKS</h1>
              <ContextualHint
                title="Robustness Benchmarks"
                whatItDoes="Evaluates Signet across lossy social-media compression sweeps and single-byte tamper tests."
                whatToDo="Hover any data point on the charts below to inspect exact ROC-AUC and F1 metrics."
              />
            </div>
            <p className="type-body1 motion-rise-delay-1 mt-3 max-w-2xl text-secondary">
              Empirical reliability across lossy compression &amp; 1-byte tampering.
            </p>
          </div>

          {/* Kinetic Geometric Signal Block */}
          <div className="hidden justify-end lg:col-span-3 lg:flex" aria-hidden="true">
            <div className="poster-float relative flex h-32 w-40 items-end justify-center gap-2 rounded-2xl bg-bronze p-5 shadow-md">
              {[0.35, 0.75, 0.5, 0.95, 0.65, 0.85].map((h, idx) => (
                <span
                  key={idx}
                  className="motion-bar w-2.5 rounded-full bg-surface/90"
                  style={{ height: `${Math.round(h * 72)}px`, animationDelay: `${idx * 0.14}s` }}
                />
              ))}
              <span className="absolute -left-3 -top-3 rounded-md bg-slate px-2.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-wider text-surface shadow-sm">
                MP3 · OPUS · JPEG
              </span>
            </div>
          </div>
        </div>

        <div className="relative z-10 mt-7 flex flex-wrap items-center justify-between gap-4 border-t border-stone pt-4">
          <span className="font-mono text-[11px] font-semibold uppercase tracking-widest text-ink">
            AUDIO &amp; VISUAL SWEEP
          </span>
          <div className="poster-barcode hidden sm:block" aria-hidden="true" />
          <span className="font-mono text-[11px] uppercase tracking-widest text-secondary">
            MODE: {data.ml_mode}
          </span>
        </div>
      </section>

      {/* Static Snapshot Notice when API is Offline */}
      {usingSnapshot && (
        <div className="rounded-2xl border border-stone bg-canvas px-4 py-2.5 text-xs text-secondary">
          Showing committed benchmark snapshot (live FastAPI backend offline).
        </div>
      )}

      {/* 4-Tile Asymmetric KPI Bento Strip */}
      <section className="grid grid-cols-12 gap-5">
        {(data.dataset_summary || data.audio_model || data.visual_model) && (
          <div className="bento-card col-span-12 flex flex-wrap items-center justify-between gap-3 px-6 py-4 text-xs">
            <div className="flex flex-wrap items-center gap-3 font-mono text-[11px] text-secondary">
              <span className="rounded-full bg-recessed px-2.5 py-0.5 font-semibold text-ink">
                MODE: {data.ml_mode.toUpperCase()}
              </span>
              {data.audio_model && <span>Audio: {data.audio_model}</span>}
              {data.visual_model && <span>Visual: {data.visual_model}</span>}
            </div>
            <div className="flex items-center text-[11px] text-secondary">
              <span>{data.ml_mode === "light" ? "Synthetic demo sweep (24 samples)" : "External labeled dataset"}</span>
              {data.dataset_summary && (
                <ContextualHint
                  align="right"
                  title="Benchmark Provenance"
                  whatItDoes={data.dataset_summary}
                />
              )}
            </div>
          </div>
        )}
        <div className="bento-card col-span-6 p-6 lg:col-span-3">
          <div className="flex items-center text-xs font-medium text-secondary">
            <span>Mean ROC-AUC</span>
            <ContextualHint
              title="Mean ROC-AUC"
              whatItDoes="Average area under the ROC curve across all 8 audio & visual compression levels (100% / 1.000 = perfect ranking)."
            />
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-3xl font-semibold tracking-tight tabular-nums text-ink sm:text-4xl">
              {(data.summary.mean_auroc * 100).toFixed(1)}%
            </span>
            <span className="font-mono text-xs tabular-nums text-secondary">
              ({data.summary.mean_auroc.toFixed(3)})
            </span>
          </div>
        </div>
        <div className="bento-card col-span-6 p-6 lg:col-span-3">
          <div className="flex items-center text-xs font-medium text-secondary">
            <span>1-Byte Tamper Catch</span>
            <ContextualHint
              title="1-Byte Tamper Catch Rate"
              whatItDoes="Percentage of single-byte file modifications caught by Signet's SHA-256 + on-chain layer."
            />
          </div>
          <div className="mt-2 text-3xl font-semibold tracking-tight tabular-nums text-verified-text sm:text-4xl">
            {Math.round(data.summary.hybrid_tamper_catch_rate * 100)}%
          </div>
        </div>
        <div className="bento-card col-span-6 p-6 lg:col-span-4">
          <div className="text-xs font-medium text-secondary">Best / Worst Codec</div>
          <div className="mt-2 truncate font-mono text-lg font-semibold tabular-nums text-bronze sm:text-xl">
            {formatCodecDisplay(data.summary.best_codec)} / {formatCodecDisplay(data.summary.worst_codec)}
          </div>
        </div>
        <div className="bento-card col-span-6 p-6 lg:col-span-2">
          <div className="text-xs font-medium text-secondary">Benchmark Mode</div>
          <div className="mt-2 text-2xl font-semibold tracking-tight text-ink sm:text-3xl">
            {data.ml_mode.toUpperCase()}
          </div>
        </div>
      </section>

      {/* Audio & Visual Degradation Charts (Editorial Gradient Area Sweeps) */}
      <section className="grid gap-5 lg:grid-cols-2">
        {[
          {
            id: "audio",
            title: "Audio Compression Sweep",
            subtitle: "Lossless WAV through low-bitrate Opus 24k",
            rows: audioRows,
            what: "Tests detector stability as audio is compressed from lossless WAV down to Opus 24 kbps.",
            note: "Calibration note: ROC-AUC stays 100% when fake clips consistently rank above real clips, while fixed-0.5 F1 sits lower when the uncalibrated threshold admits false positives.",
          },
          {
            id: "visual",
            title: "Visual Compression Sweep",
            subtitle: "Lossless PNG through heavy JPEG Q25",
            rows: visualRows,
            what: "Tests detector stability as images are compressed from PNG down to JPEG Q25.",
            note: null as string | null,
          },
        ].map((panel) => (
          <div key={panel.title} className="bento-card p-6 sm:p-7">
            <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="flex items-center">
                  <h2 className="type-body1 font-semibold text-ink">{panel.title}</h2>
                  <ContextualHint title={panel.title} whatItDoes={panel.what} />
                </div>
                <p className="mt-0.5 text-xs text-secondary">{panel.subtitle}</p>
              </div>
              <div className="flex items-center gap-3 font-mono text-[11px] font-medium">
                <span className="inline-flex items-center gap-1.5 rounded-full bg-canvas px-2.5 py-1 text-bronze ring-1 ring-stone/80">
                  <span className="h-2 w-2 rounded-full bg-bronze" />
                  ROC-AUC
                </span>
                <span className="inline-flex items-center gap-1.5 rounded-full bg-canvas px-2.5 py-1 text-slate ring-1 ring-stone/80">
                  <span className="h-2 w-2 rounded-full bg-slate" />
                  F1-Score
                </span>
              </div>
            </div>
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={panel.rows} margin={{ top: 12, right: 20, left: -12, bottom: 4 }}>
                  <defs>
                    <linearGradient id={`rocGrad-${panel.id}`} x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#9C5236" stopOpacity={0.22} />
                      <stop offset="100%" stopColor="#9C5236" stopOpacity={0.01} />
                    </linearGradient>
                    <linearGradient id={`f1Grad-${panel.id}`} x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#284B5A" stopOpacity={0.16} />
                      <stop offset="100%" stopColor="#284B5A" stopOpacity={0.01} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke="#E6E0D5" strokeDasharray="3 3" vertical={false} />
                  <ReferenceLine
                    y={0.5}
                    stroke="#DCD5C8"
                    strokeDasharray="5 5"
                    label={{
                      value: "50% baseline",
                      position: "insideTopRight",
                      fill: "#8A8377",
                      fontSize: 10,
                    }}
                  />
                  <XAxis
                    dataKey="label"
                    axisLine={false}
                    tickLine={false}
                    dy={6}
                    tick={{ fill: "#5E5950", fontSize: 11, fontWeight: 500 }}
                  />
                  <YAxis
                    domain={[0, 1]}
                    ticks={[0, 0.25, 0.5, 0.75, 1]}
                    tickFormatter={(v: number) => `${Math.round(v * 100)}%`}
                    axisLine={false}
                    tickLine={false}
                    tick={{ fill: "#5E5950", fontSize: 11 }}
                  />
                  <Tooltip
                    content={<EditorialTooltip scaleToPercent />}
                    cursor={{ stroke: "#9C5236", strokeWidth: 1, strokeDasharray: "4 4" }}
                  />
                  <Area
                    type="monotone"
                    dataKey="roc_auc"
                    name="ROC-AUC"
                    stroke="#9C5236"
                    strokeWidth={2.75}
                    fill={`url(#rocGrad-${panel.id})`}
                    dot={{ r: 4.5, fill: "#FCFBF8", stroke: "#9C5236", strokeWidth: 2.5 }}
                    activeDot={{ r: 6.5, fill: "#9C5236", stroke: "#FCFBF8", strokeWidth: 2 }}
                  />
                  <Area
                    type="monotone"
                    dataKey="f1_score"
                    name="F1-Score"
                    stroke="#284B5A"
                    strokeWidth={2.25}
                    strokeDasharray="5 4"
                    fill={`url(#f1Grad-${panel.id})`}
                    dot={{ r: 4, fill: "#FCFBF8", stroke: "#284B5A", strokeWidth: 2 }}
                    activeDot={{ r: 6, fill: "#284B5A", stroke: "#FCFBF8", strokeWidth: 2 }}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
            {panel.note && (
              <p className="mt-3 border-t border-stone/60 pt-2.5 text-[11px] leading-relaxed text-secondary">
                {panel.note}
              </p>
            )}
          </div>
        ))}
      </section>

      {/* Baseline Comparison Bar Chart (Gradient Bars + Direct Value Labels) */}
      <section className="bento-card p-6 sm:p-7">
        <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center">
              <h2 className="type-body1 font-semibold text-ink">
                Baseline Comparison (%)
              </h2>
              <ContextualHint
                title="Baseline Comparison"
                whatItDoes="Compares standalone C2PA metadata, standalone AI detection, and Signet's combined hybrid architecture."
                whatToDo="Shows why combining AI + on-chain SHA-256 achieves 100% detection."
              />
            </div>
            <p className="mt-0.5 text-xs text-secondary">
              Catch rate across adversarial tampering and stripped metadata scenarios
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2 font-mono text-[11px] font-medium">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-canvas px-2.5 py-1 text-tamper-text ring-1 ring-stone/80">
              <span className="h-2 w-2 rounded-full bg-tamper-text" />
              C2PA-Only
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-full bg-canvas px-2.5 py-1 text-slate ring-1 ring-stone/80">
              <span className="h-2 w-2 rounded-full bg-slate" />
              AI-Only
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-full bg-canvas px-2.5 py-1 text-bronze ring-1 ring-stone/80">
              <span className="h-2 w-2 rounded-full bg-bronze" />
              Signet Hybrid
            </span>
          </div>
        </div>
        <div className="h-76 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={baselineData}
              margin={{ top: 24, right: 24, left: -8, bottom: 8 }}
              barGap={10}
              barCategoryGap="26%"
            >
              <defs>
                <linearGradient id="c2paBarGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#8F3434" stopOpacity={1} />
                  <stop offset="100%" stopColor="#8F3434" stopOpacity={0.78} />
                </linearGradient>
                <linearGradient id="aiBarGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#284B5A" stopOpacity={1} />
                  <stop offset="100%" stopColor="#284B5A" stopOpacity={0.8} />
                </linearGradient>
                <linearGradient id="hybridBarGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#9C5236" stopOpacity={1} />
                  <stop offset="100%" stopColor="#9C5236" stopOpacity={0.82} />
                </linearGradient>
              </defs>
              <CartesianGrid stroke="#E6E0D5" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="scenario"
                axisLine={false}
                tickLine={false}
                dy={6}
                tick={{ fill: "#181715", fontSize: 12, fontWeight: 600 }}
              />
              <YAxis
                domain={[0, 100]}
                ticks={[0, 25, 50, 75, 100]}
                unit="%"
                axisLine={false}
                tickLine={false}
                tick={{ fill: "#5E5950", fontSize: 11 }}
              />
              <Tooltip
                content={<EditorialTooltip suffix="%" />}
                cursor={{ fill: "rgba(24, 23, 21, 0.035)", radius: 12 }}
              />
              <Bar dataKey="C2PA-Only" fill="url(#c2paBarGrad)" maxBarSize={56} radius={[10, 10, 4, 4]}>
                <LabelList
                  dataKey="C2PA-Only"
                  position="top"
                  formatter={(v: unknown) => `${v ?? 0}%`}
                  style={{ fill: "#8F3434", fontSize: 11, fontWeight: 600, fontFamily: "var(--font-mono)" }}
                />
              </Bar>
              <Bar dataKey="AI-Only" fill="url(#aiBarGrad)" maxBarSize={56} radius={[10, 10, 4, 4]}>
                <LabelList
                  dataKey="AI-Only"
                  position="top"
                  formatter={(v: unknown) => `${v ?? 0}%`}
                  style={{ fill: "#284B5A", fontSize: 11, fontWeight: 600, fontFamily: "var(--font-mono)" }}
                />
              </Bar>
              <Bar dataKey="Signet Hybrid" fill="url(#hybridBarGrad)" maxBarSize={56} radius={[10, 10, 4, 4]}>
                <LabelList
                  dataKey="Signet Hybrid"
                  position="top"
                  formatter={(v: unknown) => `${v ?? 0}%`}
                  style={{ fill: "#9C5236", fontSize: 11, fontWeight: 700, fontFamily: "var(--font-mono)" }}
                />
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>

      {/* Out-of-Domain Holdout Evaluation (Real Mode, 5-Fold Stratified OOF CV) */}
      <section className="space-y-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2 px-1">
          <div>
            <span className="font-mono text-[10px] font-semibold uppercase tracking-[0.18em] text-bronze">
              Real-Mode Holdout · 5-Fold Stratified OOF CV
            </span>
            <h2 className="mt-1 font-display text-2xl font-normal tracking-tight text-ink">
              Out-of-Domain Evaluation
            </h2>
          </div>
          <span className="font-mono text-[11px] text-secondary">
            Audio {oodSummary.audio.samples} clips ({oodSummary.audio.license}) · Visual {oodSummary.visual.samples} images ({oodSummary.visual.license})
          </span>
        </div>

        {/* Audio OOD Table + Per-Engine Grouped Bar Chart */}
        <div className="grid gap-5 lg:grid-cols-12">
          <div className="bento-card overflow-x-auto p-6 lg:col-span-6">
            <div className="mb-4 flex items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-semibold text-ink">Audio Holdout (240 Paired Clips)</h3>
                <p className="mt-0.5 text-xs text-secondary">{oodSummary.audio.dataset}</p>
              </div>
              <span className="rounded-full bg-recessed px-2.5 py-0.5 font-mono text-[10px] font-semibold text-secondary">
                {oodSummary.audio.license}
              </span>
            </div>
            <table className="w-full min-w-[440px] border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-stone text-[10px] font-mono uppercase tracking-wider text-secondary">
                  <th className="py-2 pr-3">Model / Blend</th>
                  <th className="py-2 px-2 text-right">ROC-AUC</th>
                  <th className="py-2 px-2 text-right">EER</th>
                  <th className="py-2 px-2 text-right">Real FPR</th>
                  <th className="py-2 pl-2 text-right">OOF F1</th>
                </tr>
              </thead>
              <tbody>
                {oodSummary.audio.rows.map((r) => {
                  const isBest = r.id === "weighted_35_gustking_65_xlsr";
                  return (
                    <tr
                      key={r.id}
                      className={`border-b border-stone/50 last:border-0 ${isBest ? "bg-bronze/5 font-semibold" : ""}`}
                    >
                      <td className="py-2.5 pr-3 text-ink">{r.label}</td>
                      <td className="py-2.5 px-2 text-right font-mono tabular-nums text-ink">
                        {(r.roc_auc * 100).toFixed(1)}%
                      </td>
                      <td className="py-2.5 px-2 text-right font-mono tabular-nums text-secondary">
                        {(r.eer * 100).toFixed(1)}%
                      </td>
                      <td className="py-2.5 px-2 text-right font-mono tabular-nums text-secondary">
                        {(r.real_fpr * 100).toFixed(1)}%
                      </td>
                      <td className="py-2.5 pl-2 text-right font-mono tabular-nums text-bronze">
                        {(r.oof_f1 * 100).toFixed(1)}%
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <p className="mt-3 text-[11px] leading-relaxed text-secondary">
              {oodSummary.audio.caveat}
            </p>
          </div>

          <div className="bento-card p-6 lg:col-span-6">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-semibold text-ink">Per-Engine Accuracy (OOF, %)</h3>
                <p className="mt-0.5 text-xs text-secondary">n=20 per fake TTS engine · n=120 real YouTube</p>
              </div>
              <div className="flex items-center gap-2 font-mono text-[10px]">
                <span className="inline-flex items-center gap-1 text-slate"><span className="h-2 w-2 rounded-full bg-slate" />Gustking</span>
                <span className="inline-flex items-center gap-1 text-secondary"><span className="h-2 w-2 rounded-full bg-[#7A746A]" />xlsr_wild</span>
                <span className="inline-flex items-center gap-1 text-bronze"><span className="h-2 w-2 rounded-full bg-bronze" />35/65</span>
              </div>
            </div>
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={oodSummary.audio.per_engine_chart} margin={{ top: 8, right: 8, left: -12, bottom: 0 }} barGap={2}>
                  <CartesianGrid stroke="#E6E0D5" strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="engine" axisLine={false} tickLine={false} tick={{ fill: "#181715", fontSize: 10 }} />
                  <YAxis domain={[0, 100]} ticks={[0, 50, 100]} unit="%" axisLine={false} tickLine={false} tick={{ fill: "#5E5950", fontSize: 10 }} />
                  <Tooltip isAnimationActive={false} content={<EditorialTooltip suffix="%" />} cursor={{ fill: "rgba(24, 23, 21, 0.035)", radius: 8 }} />
                  <Bar dataKey="Gustking" fill="#284B5A" radius={[4, 4, 0, 0]} maxBarSize={14} />
                  <Bar dataKey="xlsr_wild" fill="#7A746A" radius={[4, 4, 0, 0]} maxBarSize={14} />
                  <Bar dataKey="Blend 35/65" fill="#9C5236" radius={[4, 4, 0, 0]} maxBarSize={14} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>

        {/* Visual OpenFake 120 Ablation Table */}
        <div className="bento-card overflow-x-auto p-6">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-ink">
                Visual Holdout — {oodSummary.visual.dataset} ({oodSummary.visual.generators} Unseen Generators)
              </h3>
              <p className="mt-0.5 text-xs text-secondary">
                dima806 exhibited severe OOD inversion; default promoted to CommunityForensics (MIT) + signet_vit_modern (logit-space fusion).
              </p>
            </div>
            <span className="rounded-full bg-recessed px-2.5 py-0.5 font-mono text-[10px] font-semibold text-secondary">
              {oodSummary.visual.license}
            </span>
          </div>
          <table className="w-full min-w-[600px] border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-stone text-[10px] font-mono uppercase tracking-wider text-secondary">
                <th className="py-2 pr-3">Detector / Ensemble</th>
                <th className="py-2 px-2 text-right">ROC-AUC</th>
                <th className="py-2 px-2 text-right">ECE</th>
                <th className="py-2 px-2 text-right">ImageNet FPR</th>
                <th className="py-2 px-2 text-right">DOCCI FPR</th>
                <th className="py-2 px-2 text-right">F1 @ 0.50</th>
                <th className="py-2 pl-2 text-right">OOF F1</th>
              </tr>
            </thead>
            <tbody>
              {oodSummary.visual.rows.map((r) => {
                const isBest = r.label === "CF + modern (logit)";
                return (
                  <tr
                    key={r.label}
                    className={`border-b border-stone/50 last:border-0 ${isBest ? "bg-bronze/5 font-semibold" : ""}`}
                  >
                    <td className="py-2.5 pr-3 text-ink">{r.label}</td>
                    <td className="py-2.5 px-2 text-right font-mono tabular-nums text-ink">
                      {(r.roc_auc * 100).toFixed(1)}%
                    </td>
                    <td className="py-2.5 px-2 text-right font-mono tabular-nums text-secondary">
                      {r.ece.toFixed(3)}
                    </td>
                    <td className="py-2.5 px-2 text-right font-mono tabular-nums text-secondary">
                      {(r.imagenet_fpr * 100).toFixed(1)}%
                    </td>
                    <td className="py-2.5 px-2 text-right font-mono tabular-nums text-secondary">
                      {(r.docci_fpr * 100).toFixed(1)}%
                    </td>
                    <td className="py-2.5 px-2 text-right font-mono tabular-nums text-secondary">
                      {(r.f1_050 * 100).toFixed(1)}%
                    </td>
                    <td className="py-2.5 pl-2 text-right font-mono tabular-nums text-bronze">
                      {r.oof_f1 != null ? `${(r.oof_f1 * 100).toFixed(1)}%` : "—"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <p className="mt-3 text-[11px] leading-relaxed text-secondary">
            {oodSummary.visual.caveat}
          </p>
        </div>
      </section>
    </div>
  );
}
