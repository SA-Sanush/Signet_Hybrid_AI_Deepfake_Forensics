import { useEffect, useState } from "react";
import type { FrameScore } from "../types/api";
import { ContextualHint } from "./ContextualHint";

interface VisualInspectorProps {
  file: File;
  mediaType: "image" | "video";
  frameScores: FrameScore[];
  visualFeatures: Record<string, number | string | null>;
}

export function VisualInspector({
  file,
  mediaType,
  frameScores,
  visualFeatures,
}: VisualInspectorProps) {
  const [previewUrl, setPreviewUrl] = useState<string>("");
  const [showHeatmap, setShowHeatmap] = useState<boolean>(false);
  const [wipePercent, setWipePercent] = useState<number>(50);
  const [heatmapOpacity, setHeatmapOpacity] = useState<number>(80);

  const heatmapSrc =
    typeof visualFeatures.saliency_heatmap_b64 === "string"
      ? visualFeatures.saliency_heatmap_b64
      : null;
  const temporalScore =
    typeof visualFeatures.temporal_consistency_score === "number"
      ? visualFeatures.temporal_consistency_score
      : null;

  useEffect(() => {
    const url = URL.createObjectURL(file);
    setPreviewUrl(url);
    return () => {
      URL.revokeObjectURL(url);
    };
  }, [file]);

  return (
    <div className="bento-card space-y-5 p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center">
            <h3 className="type-body1 font-semibold text-ink">Visual Key-Frame Inspector</h3>
            <ContextualHint
              title="Visual Key-Frame Inspector"
              whatItDoes="Samples up to 8 key-frames and runs dual Vision Transformer + Error Level Analysis."
              whatToDo="Toggle Saliency Heatmap and drag the wipe slider to compare original pixels against ELA/HF hotspots."
            />
          </div>
          <p className="mt-0.5 text-xs text-secondary">
            Error Level Analysis residuals and neural spoof probability per sampled frame.
          </p>
        </div>
        {heatmapSrc && mediaType === "image" && (
          <button
            type="button"
            onClick={() => setShowHeatmap((v) => !v)}
            className={`rounded-full px-3.5 py-1.5 text-xs font-semibold transition-all ${
              showHeatmap
                ? "bg-bronze text-surface shadow-2xs"
                : "bg-recessed text-ink hover:bg-stone/50"
            }`}
          >
            {showHeatmap ? "Hide Wipe Slider" : "Overlay Saliency Heatmap"}
          </button>
        )}
      </div>

      <div className="grid gap-5 md:grid-cols-2">
        <div className="flex flex-col items-center justify-center gap-3 overflow-hidden rounded-2xl bg-canvas p-3">
          {previewUrl && mediaType === "image" ? (
            <>
              <div className="relative inline-block select-none">
                <img
                  src={previewUrl}
                  alt={`Forensic preview of ${file.name}`}
                  className="max-h-64 w-auto rounded-xl object-contain"
                />
                {showHeatmap && heatmapSrc && (
                  <>
                    <div
                      className="pointer-events-none absolute inset-0 overflow-hidden rounded-xl"
                      style={{ clipPath: `inset(0 0 0 ${wipePercent}%)` }}
                    >
                      <img
                        src={heatmapSrc}
                        alt="Artifact saliency heatmap overlay"
                        className="h-full w-full object-fill mix-blend-multiply"
                        style={{ opacity: heatmapOpacity / 100 }}
                      />
                    </div>
                    <div
                      aria-hidden="true"
                      className="pointer-events-none absolute bottom-0 top-0 w-0.5 bg-surface shadow-[0_0_6px_rgba(24,23,21,0.45)]"
                      style={{ left: `${wipePercent}%` }}
                    >
                      <span className="absolute left-1/2 top-1/2 flex h-7 w-7 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border border-stone bg-surface text-[10px] font-bold text-ink shadow-sm">
                        ↔
                      </span>
                    </div>
                  </>
                )}
              </div>
              {showHeatmap && heatmapSrc && (
                <div className="flex w-full max-w-xs flex-col gap-1.5 px-1 text-[11px] text-secondary">
                  <label className="flex items-center justify-between gap-2">
                    <span>Wipe (Original ↔ Heatmap)</span>
                    <span className="font-mono tabular-nums text-ink">{wipePercent}%</span>
                  </label>
                  <input
                    type="range"
                    min={0}
                    max={100}
                    value={wipePercent}
                    aria-label="Before and after saliency heatmap wipe slider"
                    onChange={(e) => setWipePercent(Number(e.target.value))}
                    className="h-1.5 w-full cursor-pointer accent-bronze"
                  />
                  <label className="flex items-center justify-between gap-2 pt-1">
                    <span>Heatmap Opacity</span>
                    <span className="font-mono tabular-nums text-ink">{heatmapOpacity}%</span>
                  </label>
                  <input
                    type="range"
                    min={15}
                    max={100}
                    value={heatmapOpacity}
                    aria-label="Saliency heatmap opacity"
                    onChange={(e) => setHeatmapOpacity(Number(e.target.value))}
                    className="h-1.5 w-full cursor-pointer accent-slate"
                  />
                </div>
              )}
            </>
          ) : previewUrl ? (
            <video
              src={previewUrl}
              controls
              className="max-h-64 w-full rounded-xl bg-black/5"
            />
          ) : null}
        </div>

        <div className="flex flex-col justify-between space-y-4">
          <div className={`grid gap-2.5 ${temporalScore !== null ? "grid-cols-2 sm:grid-cols-4" : "grid-cols-3"}`}>
            <div className="rounded-2xl bg-recessed px-3 py-2.5">
              <div className="flex items-center text-[11px] font-medium text-secondary">
                <span>ELA</span>
                <ContextualHint
                  title="ELA Residual"
                  whatItDoes="Re-saves the image at JPEG Q90 and measures pixel error differences."
                  whatToDo="Spikes reveal spliced objects or edited regions."
                />
              </div>
              <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-ink">
                {visualFeatures.ela_residual_mean ?? 0}
              </div>
            </div>
            <div className="rounded-2xl bg-recessed px-3 py-2.5">
              <div className="flex items-center text-[11px] font-medium text-secondary">
                <span>HF Noise</span>
                <ContextualHint
                  title="High-Frequency Artifact"
                  whatItDoes="Measures Laplacian edge noise left by diffusion or GAN upsampling."
                  whatToDo="Used alongside the ViT neural classifiers."
                />
              </div>
              <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-ink">
                {visualFeatures.hf_artifact_score ?? 0}
              </div>
            </div>
            <div className="rounded-2xl bg-recessed px-3 py-2.5">
              <div className="text-[11px] font-medium text-secondary">Frames</div>
              <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-ink">
                {visualFeatures.frames_analyzed ?? frameScores.length}
              </div>
            </div>
            {temporalScore !== null && (
              <div className="rounded-2xl bg-recessed px-3 py-2.5">
                <div className="text-[11px] font-medium text-secondary">Temporal</div>
                <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-ink">
                  {Math.round(temporalScore * 100)}%
                </div>
              </div>
            )}
          </div>

          <div className="max-h-44 space-y-2.5 overflow-y-auto rounded-2xl bg-canvas p-3.5">
            {frameScores.map((f) => {
              const pct = Math.round(f.risk_score * 100);
              const barColor =
                pct >= 65
                  ? "bg-tamper-text"
                  : pct >= 35
                    ? "bg-synthetic-text"
                    : "bg-verified-text";
              return (
                <div key={f.frame_index} className="space-y-1.5">
                  <div className="flex justify-between font-mono text-xs tabular-nums text-ink">
                    <span className="text-secondary">
                      Frame #{f.frame_index} ({f.timestamp_sec.toFixed(2)}s)
                    </span>
                    <span className="font-medium">{pct}% risk</span>
                  </div>
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#E5E5EA]">
                    <div
                      className={`h-full rounded-full transition-all duration-300 ${barColor}`}
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
