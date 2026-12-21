import { useEffect, useState } from "react";
import { NavLink } from "react-router-dom";
import { ShieldCheck } from "lucide-react";
import { fetchHealth } from "../lib/api";
import type { HealthResponse } from "../types/api";
import { ContextualHint } from "./ContextualHint";

const NAV_ITEMS = [
  { to: "/", label: "Studio" },
  { to: "/verify", label: "Verify" },
  { to: "/benchmarks", label: "Benchmarks" },
  { to: "/history", label: "History" },
];

export function Navbar() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [offline, setOffline] = useState(false);

  useEffect(() => {
    let active = true;
    fetchHealth()
      .then((res) => {
        if (active) {
          setHealth(res);
          setOffline(false);
        }
      })
      .catch(() => {
        if (active) setOffline(true);
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <header className="sticky top-0 z-50 h-14 border-b border-stone/80 bg-[#F4EFE6]/95 backdrop-blur-md">
      <div className="mx-auto flex h-full max-w-6xl items-center justify-between px-4 sm:px-6">
        <NavLink to="/" className="flex shrink-0 items-center gap-2.5 group">
          <span className="flex h-8 w-8 items-center justify-center rounded-full bg-bronze text-surface transition-transform duration-200 group-hover:scale-105">
            <ShieldCheck className="h-4 w-4" aria-hidden="true" />
          </span>
          <span className="font-display text-lg font-bold tracking-tight text-ink">Signet</span>
        </NavLink>

        <nav
          aria-label="Primary Navigation"
          className="flex items-center gap-1 rounded-full bg-recessed p-1 ring-1 ring-stone/70"
        >
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/"}
              className={({ isActive }) =>
                `rounded-full px-3.5 py-1 text-[13px] font-medium transition-all duration-200 apple-ease ${
                  isActive
                    ? "bg-surface text-ink shadow-sm"
                    : "text-secondary hover:text-ink"
                }`
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>

        <div className="hidden items-center gap-1.5 text-xs md:flex">
          <span className="relative flex h-2 w-2" aria-hidden="true">
            {!offline && health && (
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-verified-text opacity-60" />
            )}
            <span
              className={`relative inline-flex h-2 w-2 rounded-full ${
                offline ? "bg-tamper-text" : health ? "bg-verified-text" : "bg-secondary"
              }`}
            />
          </span>
          <span className="font-mono text-[11px] font-medium text-secondary">
            {offline
              ? "API Offline"
              : health
                ? `${health.ml_mode.toUpperCase()} · ${health.chain_connected ? "Chain Live" : "Fallback"}`
                : "Checking..."}
          </span>
          <ContextualHint
            align="right"
            title="Live System Status"
            whatItDoes={
              offline
                ? "The FastAPI backend is not reachable right now."
                : `Running ${health?.ml_mode.toUpperCase() ?? "ML"} neural detectors with ${health?.chain_connected ? "live EVM blockchain anchoring" : "offline fallback mode"}.`
            }
            whatToDo="Green dot means your scans and blockchain seals are live."
          />
        </div>
      </div>
    </header>
  );
}
