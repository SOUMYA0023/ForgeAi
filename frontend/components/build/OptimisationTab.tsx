"use client";

import { useQuery } from "@tanstack/react-query";
import { api, type BuildDetail, type BuildEvent } from "@/lib/api";
import { Stamp } from "@/components/Stamp";

interface Patch {
  operator: string;
  category: string;
  targets: string[];
  reason: string;
  json_patch: { op: string; path: string; from: unknown; value: unknown; diff?: string[] }[];
}
interface ScoreLine {
  dev: { passed: number; total: number };
  holdout: { passed: number; total: number };
  overall: { passed: number; total: number };
}
interface IterationRec {
  number: number;
  version?: number;
  parent_version?: number;
  score_before: ScoreLine;
  score_after: ScoreLine | null;
  failed_cases: { case_id: string; category: string }[];
  diagnosis: { category: string; root_cause: string; operators: string[] }[];
  applied_patches: Patch[];
  targeted_flipped_to_pass?: string[];
  regressions?: string[];
  accepted: boolean;
  decision: string;
  remaining_failures?: string[];
}

function Redline({ p }: { p: Patch["json_patch"][number] }) {
  if (p.diff && p.diff.length) {
    return (
      <pre className="mt-1 overflow-x-auto whitespace-pre-wrap font-mono text-[11.5px] leading-relaxed">
        {p.diff.map((line, i) => {
          if (line.startsWith("@@")) return null;
          if (line.startsWith("-"))
            return (
              <div key={i} className="text-fail line-through decoration-fail">
                {line.slice(1)}
              </div>
            );
          if (line.startsWith("+"))
            return (
              <div key={i} className="border-l-[3px] border-signal pl-2">
                {line.slice(1)}
              </div>
            );
          return (
            <div key={i} className="text-ink-2">
              {line.slice(1)}
            </div>
          );
        })}
      </pre>
    );
  }
  return (
    <p className="mt-1 font-mono text-xs">
      <span className="text-fail line-through">{JSON.stringify(p.from)}</span> <span className="border-l-[3px] border-signal pl-1">{JSON.stringify(p.value)}</span>
    </p>
  );
}

const TRACK = ["Evaluate", "Diagnose", "Optimise", "Re-evaluate"];

export function OptimisationTab({ build, events }: { build: BuildDetail; events: BuildEvent[] }) {
  const q = useQuery({ queryKey: ["artifact", build.id, "iterations-view", build.status], queryFn: () => api<{ iterations: IterationRec[]; stop_reason: string | null; best_version: number | null }>(`/api/v1/builds/${build.id}/iterations`) });
  const its = q.data?.iterations || [];
  const optStage = build.stages.find((s) => s.name === "optimize");
  const phaseEv = [...events].reverse().find((e) => e.kind === "iteration" && e.payload.phase);
  const phase = phaseEv?.payload.phase === "diagnose" ? 1 : phaseEv?.payload.phase === "patch" ? 2 : phaseEv?.payload.phase === "decision" ? 3 : 0;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-2" aria-label="Optimisation loop">
        {TRACK.map((t, i) => (
          <div key={t} className="flex items-center gap-2">
            <span className={`border px-2 py-1 font-display text-[11px] font-bold uppercase ${optStage?.status === "running" && i === phase ? "border-signal bg-signal text-[#15161A]" : "border-rule text-ink-2"}`}>{t}</span>
            {i < TRACK.length - 1 && <span className="text-ink-2">→</span>}
          </div>
        ))}
        <span className="ml-auto font-mono text-[11px] text-ink-2">max 3 iterations · accept only if dev improves and holdout drops ≤ 1</span>
      </div>
      {q.data?.stop_reason && (
        <p className="border-l-2 border-ink pl-3 text-sm">
          Stopped: {q.data.stop_reason}. Final version: v{q.data.best_version}.
        </p>
      )}
      <div className="grid gap-4 lg:grid-cols-3">
        {[1, 2, 3].map((n) => {
          const it = its.find((x) => x.number === n);
          if (!it)
            return (
              <div key={n} className="flex min-h-[160px] items-center justify-center border border-dashed border-rule p-4 font-mono text-xs text-ink-2">
                Iteration {n}: {optStage?.status === "completed" || build.status === "completed" ? "not needed / not run" : "slot open"}
              </div>
            );
          return (
            <article key={n} className="sheet relative p-4 lg:col-span-3">
              <header className="flex flex-wrap items-start justify-between gap-3 border-b border-rule pb-2">
                <div>
                  <p className="font-display text-sm font-extrabold uppercase">
                    Revision {n} · v{it.parent_version} → v{it.version}
                  </p>
                  <p className="font-mono text-[11px] text-ink-2">
                    dev {it.score_before.dev.passed}/{it.score_before.dev.total} → {it.score_after ? `${it.score_after.dev.passed}/${it.score_after.dev.total}` : "not re-run"} · holdout {it.score_before.holdout.passed}/{it.score_before.holdout.total} →{" "}
                    {it.score_after ? `${it.score_after.holdout.passed}/${it.score_after.holdout.total}` : "not re-run"}
                  </p>
                </div>
                <Stamp kind={it.accepted ? "passed" : "rejected"} text={it.accepted ? "ACCEPTED" : "REVERTED"} size="md" />
              </header>
              <p className="mt-2 text-sm">{it.decision}</p>
              {it.diagnosis.map((d, i) => (
                <p key={i} className="mt-2 text-sm text-ink-2">
                  <span className="font-mono text-[11px] uppercase text-ink">{d.category}</span>: {d.root_cause}
                </p>
              ))}
              <div className="mt-3 space-y-4">
                {it.applied_patches.map((p, i) => (
                  <div key={i} className="border-t border-rule pt-2">
                    <p className="font-mono text-xs font-bold">
                      {p.operator} <span className="font-normal text-ink-2">for {p.category} · targets {p.targets.join(", ")}</span>
                    </p>
                    <p className="text-xs text-ink-2">{p.reason}</p>
                    {p.json_patch.map((jp, k) => (
                      <div key={k} className="mt-1">
                        <p className="font-mono text-[10px] text-ink-2">{jp.path}</p>
                        <Redline p={jp} />
                      </div>
                    ))}
                  </div>
                ))}
              </div>
              <footer className="mt-3 grid gap-2 border-t border-rule pt-2 font-mono text-[11px] text-ink-2 md:grid-cols-3">
                <span>targeted failures flipped: {it.targeted_flipped_to_pass?.join(", ") || "none"}</span>
                <span>regressions: {it.regressions?.join(", ") || "none"}</span>
                <span>remaining failures: {it.remaining_failures?.length ?? "-"}</span>
              </footer>
            </article>
          );
        })}
      </div>
    </div>
  );
}
