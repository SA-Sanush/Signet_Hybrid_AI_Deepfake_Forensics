import { useEffect, useRef, useState } from "react";
import { Info } from "lucide-react";

interface ContextualHintProps {
  title: string;
  whatItDoes: string;
  whatToDo?: string;
  align?: "center" | "left" | "right";
}

export function ContextualHint({
  title,
  whatItDoes,
  whatToDo,
  align = "center",
}: ContextualHintProps) {
  const [open, setOpen] = useState(false);
  const wrapperRef = useRef<HTMLSpanElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (wrapperRef.current && !wrapperRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const alignClass =
    align === "left"
      ? "left-0"
      : align === "right"
        ? "right-0"
        : "left-1/2 -translate-x-1/2";

  return (
    <span
      ref={wrapperRef}
      className="relative inline-flex items-center"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
    >
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          setOpen((v) => !v);
        }}
        aria-label={`About ${title}`}
        aria-expanded={open}
        className="ml-1.5 inline-flex h-5 w-5 items-center justify-center rounded-full text-secondary/80 transition-colors hover:bg-black/6 hover:text-ink"
      >
        <Info className="h-3.5 w-3.5" aria-hidden="true" />
      </button>

      {open && (
        <span
          role="dialog"
          aria-label={title}
          className={`absolute bottom-full z-50 mb-2.5 w-64 rounded-2xl border border-stone bg-surface/96 p-3.5 text-left shadow-[0_12px_36px_rgba(24,23,21,0.12)] backdrop-blur-xl ${alignClass}`}
        >
          <span className="block text-xs font-semibold tracking-tight text-ink">{title}</span>
          <span className="mt-1 block text-[11px] leading-relaxed text-secondary">
            {whatItDoes}
          </span>
          {whatToDo && (
            <span className="mt-2 block border-t border-stone pt-2 text-[11px] font-medium leading-relaxed text-bronze">
              {whatToDo}
            </span>
          )}
        </span>
      )}
    </span>
  );
}
