"use client";

import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import { STATIONS } from "@/lib/stations";
import type { SceneProps } from "./AssemblyScene";

const Scene = dynamic(() => import("./AssemblyScene"), { ssr: false, loading: () => <div className="h-full w-full" /> });

function webglAvailable(): boolean {
  try {
    const c = document.createElement("canvas");
    return !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch {
    return false;
  }
}

export function AssemblyLineSvg({ active, failedAt, docCount = 0 }: { active: number; failedAt?: number; docCount?: number }) {
  const w = 880;
  const step = w / STATIONS.length;
  return (
    <svg viewBox={`0 0 ${w} 150`} className="h-full w-full" role="img" aria-label={`Assembly line, active station: ${STATIONS[active]?.label ?? "none"}`}>
      <rect x="10" y="98" width={w - 20} height="10" className="fill-rule" />
      {STATIONS.map((s, i) => {
        const x = i * step + step / 2;
        const h = 40 + (i % 3) * 10;
        const cls = i === failedAt ? "fill-fail" : i === active ? "fill-signal" : "fill-sheet";
        return (
          <g key={s.key}>
            <rect x={x - 34} y={96 - h} width="68" height={h} className={`${cls} stroke-ink`} strokeWidth="1.5" />
            <rect x={x - 37} y={92 - h} width="74" height="5" className="fill-ink" />
            <text x={x} y="130" textAnchor="middle" className="fill-ink-2 font-mono" fontSize="11">
              {String(i + 1).padStart(2, "0")} {s.label}
            </text>
          </g>
        );
      })}
      {active >= 0 && <rect x={active * step + step / 2 - 14} y="84" width="28" height="14" className="fill-ink" />}
      {Array.from({ length: Math.min(docCount, 8) }).map((_, k) => (
        <rect key={k} x={14 + k * 3} y={86 - k * 2} width="22" height="3" className="fill-sheet stroke-ink" strokeWidth="0.5" />
      ))}
    </svg>
  );
}

export function useThreeEnabled() {
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [canUse, setCanUse] = useState(false);
  useEffect(() => {
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const wide = window.matchMedia("(min-width: 768px)");
    const ok = !reduced && webglAvailable();
    const update = () => setCanUse(ok && wide.matches);
    update();
    wide.addEventListener("change", update);
    let pref = "on";
    try {
      pref = localStorage.getItem("forge.3d") || "on";
    } catch {
      /* ignore */
    }
    setEnabled(pref === "on");
    return () => wide.removeEventListener("change", update);
  }, []);
  const toggle = () => {
    const next = !enabled;
    setEnabled(next);
    try {
      localStorage.setItem("forge.3d", next ? "on" : "off");
    } catch {
      /* ignore */
    }
  };
  return { show3d: !!enabled && canUse, enabled: !!enabled, canUse, toggle };
}

export function AssemblyLine(props: SceneProps & { idle?: boolean; height?: number; caption?: string }) {
  const { show3d, enabled, canUse, toggle } = useThreeEnabled();
  return (
    <figure className="relative">
      <div style={{ height: props.height ?? 260 }} className="w-full">
        {show3d ? <Scene {...props} /> : <AssemblyLineSvg active={props.idle ? 2 : props.active} failedAt={props.failedAt} docCount={props.docCount} />}
      </div>
      <figcaption className="no-print mt-1 flex items-center justify-between gap-3 font-mono text-[11px] text-ink-2">
        <span>{props.caption}</span>
        {canUse && (
          <button onClick={toggle} className="underline decoration-rule underline-offset-2 hover:text-ink" aria-pressed={enabled}>
            3D {enabled ? "on" : "off"}
          </button>
        )}
      </figcaption>
    </figure>
  );
}
