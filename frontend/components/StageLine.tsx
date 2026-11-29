"use client";

import { useState } from "react";
import { duration } from "@/lib/format";
import type { StationState } from "@/lib/stations";

const DOT: Record<string, string> = {
  completed: "bg-ink border-ink",
  running: "bg-signal border-signal",
  needs_input: "bg-caution border-caution",
  failed: "bg-fail border-fail",
  pending: "bg-sheet border-rule",
};

export function StageLine({ stations }: { stations: StationState[] }) {
  const [openErr, setOpenErr] = useState<string | null>(null);
  const active = stations.findIndex((s) => s.status === "running" || s.status === "needs_input");
  return (
    <div className="w-full">
      {/* horizontal ruler for md+ */}
      <ol className="relative hidden grid-cols-8 md:grid" aria-label="Assembly line stages">
        <div aria-hidden className="absolute left-0 right-0 top-[18px] h-px bg-ink" />
        {stations.map((s, i) => (
          <li key={s.key} className="relative flex flex-col items-start pr-2" aria-current={i === active ? "step" : undefined}>
            <div aria-hidden className="flex w-full items-end gap-[7px] pb-1">
              {Array.from({ length: 9 }).map((_, t) => (
                <span key={t} className={`w-px bg-ink-2/60 ${t === 0 ? "h-3 bg-ink" : "h-1.5"}`} />
              ))}
            </div>
            <span className={`mt-[-4px] h-3 w-3 border-2 ${DOT[s.status] || DOT.pending} ${s.status === "running" ? "animate-pulse" : ""}`} aria-hidden />
            <span className={`mt-2 font-display text-[11px] font-bold uppercase tracking-label ${i === active ? "text-ink" : "text-ink-2"}`}>
              <span className="font-mono text-[10px] text-ink-2">{String(i + 1).padStart(2, "0")} </span>
              {s.label}
            </span>
            <span className="font-mono text-[11px] text-ink-2 tabular">
              {s.status === "completed" ? duration(s.duration_s) : s.status === "running" ? "working" : s.status === "needs_input" ? "waiting" : s.status === "failed" ? "" : " "}
            </span>
            {s.status === "failed" && (
              <button className="mt-1 text-left font-mono text-[11px] text-fail underline" onClick={() => setOpenErr(openErr === s.key ? null : s.key)}>
                {openErr === s.key ? "hide error" : "show error"}
              </button>
            )}
          </li>
        ))}
      </ol>
      {/* vertical track for mobile */}
      <ol className="border-l-2 border-ink pl-4 md:hidden" aria-label="Assembly line stages">
        {stations.map((s, i) => (
          <li key={s.key} className="relative py-1.5">
            <span className={`absolute -left-[23px] top-[11px] h-3 w-3 border-2 ${DOT[s.status] || DOT.pending}`} aria-hidden />
            <div className="flex items-baseline justify-between gap-3">
              <span className={`font-display text-xs font-bold uppercase tracking-label ${i === active ? "text-ink" : "text-ink-2"}`}>
                {String(i + 1).padStart(2, "0")} {s.label}
              </span>
              <span className="font-mono text-[11px] text-ink-2">{s.status === "completed" ? duration(s.duration_s) : s.status.replace("_", " ")}</span>
            </div>
            {s.status === "failed" && s.error && <p className="mt-1 font-mono text-[11px] text-fail">{s.error}</p>}
          </li>
        ))}
      </ol>
      {openErr && (
        <div className="mt-3 hidden border border-fail bg-sheet p-3 font-mono text-xs text-fail md:block" role="alert">
          {stations.find((s) => s.key === openErr)?.failedStage}: {stations.find((s) => s.key === openErr)?.error}
        </div>
      )}
    </div>
  );
}
