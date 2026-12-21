import { useEffect, useRef, useState } from "react";
import { Pause, Play } from "lucide-react";
import WaveSurfer from "wavesurfer.js";
import RegionsPlugin from "wavesurfer.js/dist/plugins/regions.esm.js";
import type { SegmentScore } from "../types/api";
import { ContextualHint } from "./ContextualHint";

interface AudioInspectorProps {
  file: File;
  segments: SegmentScore[];
  spectralFeatures: Record<string, number>;
}

export function AudioInspector({ file, segments, spectralFeatures }: AudioInspectorProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const wsRef = useRef<WaveSurfer | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const objectUrl = URL.createObjectURL(file);
    const regions = RegionsPlugin.create();

    const ws = WaveSurfer.create({
      container,
      waveColor: "#181715",
      progressColor: "#9C5236",
      cursorColor: "#284B5A",
      barWidth: 2,
      barGap: 2,
      barRadius: 2,
      height: 88,
      plugins: [regions],
    });

    wsRef.current = ws;

    ws.on("ready", () => {
      setDuration(ws.getDuration());
      for (const seg of segments) {
        const color =
          seg.label === "synthetic"
            ? "rgba(215, 0, 21, 0.16)"
            : seg.label === "suspicious"
              ? "rgba(201, 52, 0, 0.14)"
              : "rgba(29, 131, 72, 0.08)";
        regions.addRegion({
          start: seg.start_sec,
          end: seg.end_sec,
          color,
          drag: false,
          resize: false,
        });
      }
    });

    ws.on("play", () => setIsPlaying(true));
    ws.on("pause", () => setIsPlaying(false));
    ws.on("finish", () => setIsPlaying(false));
    ws.on("timeupdate", (t) => setCurrentTime(t));

    ws.load(objectUrl).catch(() => {
      // Ignore abort errors on unmount
    });

    return () => {
      ws.destroy();
      wsRef.current = null;
      URL.revokeObjectURL(objectUrl);
    };
  }, [file, segments]);

  const togglePlay = () => {
    wsRef.current?.playPause();
  };

  return (
    <div className="bento-card flex flex-col justify-between space-y-5 p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center">
            <h3 className="type-body1 font-semibold text-ink">Acoustic Waveform</h3>
            <ContextualHint
              title="Acoustic Waveform & Risk Zones"
              whatItDoes="Splits your audio into 2-second sliding windows and highlights synthetic voice segments."
              whatToDo="Press Play or click anywhere on the waveform to listen to flagged regions."
            />
          </div>
          <p className="mt-0.5 text-xs text-secondary">
            Shaded bands highlight authentic vs. synthetic voice segments.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <span className="font-mono text-xs font-medium tabular-nums text-secondary">
            {currentTime.toFixed(2)}s / {duration.toFixed(2)}s
          </span>
          <button
            type="button"
            onClick={togglePlay}
            aria-label={isPlaying ? "Pause audio" : "Play audio"}
            className="inline-flex h-10 w-10 items-center justify-center rounded-full bg-ink text-surface transition-all hover:bg-bronze active:scale-95"
          >
            {isPlaying ? <Pause className="h-4 w-4" /> : <Play className="ml-0.5 h-4 w-4" />}
          </button>
        </div>
      </div>

      <div ref={containerRef} className="w-full rounded-2xl bg-canvas p-3" />

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[
          {
            label: "Spectral Centroid",
            value: `${spectralFeatures.spectral_centroid_hz ?? 0} Hz`,
            what: "Measures the average tonal brightness of the recording.",
            todo: "Unusually narrow values can indicate neural voice synthesis.",
          },
          {
            label: "85% HF Roll-Off",
            value: `${spectralFeatures.high_freq_rolloff_hz ?? 0} Hz`,
            what: "Shows the upper frequency cutoff of the audio signal.",
            todo: "AI vocoders often truncate high frequencies above 4–6 kHz.",
          },
          {
            label: "Spectral Flatness",
            value: String(spectralFeatures.spectral_flatness ?? 0),
            what: "Measures how noise-like vs. harmonic the voice is.",
            todo: "Compare across segments to spot robotic artifacts.",
          },
          {
            label: "Zero-Crossing",
            value: String(spectralFeatures.zero_crossing_rate ?? 0),
            what: "Counts how often the waveform crosses the zero baseline.",
            todo: "Helps detect unnatural periodicity in cloned speech.",
          },
        ].map((metric) => (
          <div key={metric.label} className="rounded-2xl bg-recessed px-3.5 py-3">
            <div className="flex items-center text-[11px] font-medium text-secondary">
              <span>{metric.label}</span>
              <ContextualHint
                title={metric.label}
                whatItDoes={metric.what}
                whatToDo={metric.todo}
              />
            </div>
            <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-ink">
              {metric.value}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
