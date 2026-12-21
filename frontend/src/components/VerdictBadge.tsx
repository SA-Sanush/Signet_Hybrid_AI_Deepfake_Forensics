import { AlertTriangle, CheckCircle2, HelpCircle, ShieldAlert } from "lucide-react";
import type { VerdictType } from "../types/api";

interface VerdictBadgeProps {
  verdict: VerdictType | string;
  verdictDetail?: string | null;
  tamperAlert?: boolean;
  size?: "sm" | "lg";
}

const VERDICT_CONFIG: Record<
  string,
  { label: string; classes: string; Icon: typeof CheckCircle2 }
> = {
  VERIFIED_AUTHENTIC: {
    label: "VERIFIED AUTHENTIC",
    classes: "bg-verified-bg text-verified-text",
    Icon: CheckCircle2,
  },
  TAMPERED: {
    label: "TAMPERED · INTEGRITY ALERT",
    classes: "bg-tamper-bg text-tamper-text",
    Icon: ShieldAlert,
  },
  TAMPERED_ONE_BYTE: {
    label: "TAMPERED · 1-BYTE ALERT",
    classes: "bg-tamper-bg text-tamper-text",
    Icon: ShieldAlert,
  },
  AI_GENERATED_DISCLOSED: {
    label: "AI-GENERATED (DISCLOSED)",
    classes: "bg-slate/12 text-slate",
    Icon: HelpCircle,
  },
  SYNTHETIC_DEEPFAKE: {
    label: "SYNTHETIC / DEEPFAKE",
    classes: "bg-synthetic-bg text-synthetic-text",
    Icon: AlertTriangle,
  },
  UNVERIFIED_LIKELY_GENUINE: {
    label: "UNVERIFIED — LIKELY GENUINE",
    classes: "bg-caution-bg text-caution-text",
    Icon: HelpCircle,
  },
};

export function VerdictBadge({
  verdict,
  verdictDetail,
  tamperAlert,
  size = "sm",
}: VerdictBadgeProps) {
  const key = tamperAlert
    ? "TAMPERED_ONE_BYTE"
    : verdictDetail === "AI_GENERATED_DISCLOSED"
      ? "AI_GENERATED_DISCLOSED"
      : verdict;
  const cfg = VERDICT_CONFIG[key] ?? {
    label: verdict,
    classes: "bg-recessed text-ink",
    Icon: HelpCircle,
  };
  const { Icon } = cfg;

  const sizeClasses =
    size === "lg" ? "px-4 py-1.5 text-xs gap-2" : "px-3 py-1 text-[11px] gap-1.5";

  return (
    <span
      className={`inline-flex shrink-0 items-center whitespace-nowrap rounded-full font-semibold tracking-wide ${sizeClasses} ${cfg.classes}`}
    >
      <Icon className={size === "lg" ? "h-4 w-4 shrink-0" : "h-3.5 w-3.5 shrink-0"} aria-hidden="true" />
      {cfg.label}
    </span>
  );
}
