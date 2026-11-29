"use client";

import * as Dialog from "@radix-ui/react-dialog";
import * as Tabs from "@radix-ui/react-tabs";
import { motion } from "framer-motion";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { useBuild, useBuildEvents } from "@/lib/useBuild";
import { dateTime, duration, stampFor } from "@/lib/format";
import { stationOfStage, stationStates } from "@/lib/stations";
import { Stamp } from "@/components/Stamp";
import { StageLine } from "@/components/StageLine";
import { AssemblyLine } from "@/components/AssemblyLine";
import { IntakeTab } from "@/components/build/IntakeTab";
import { RequirementsTab } from "@/components/build/RequirementsTab";
import { GroundabilityTab } from "@/components/build/GroundabilityTab";
import { AgentTab } from "@/components/build/AgentTab";
import { EvaluationTab } from "@/components/build/EvaluationTab";
import { OptimisationTab } from "@/components/build/OptimisationTab";
import { ReportTab } from "@/components/build/ReportTab";
import type { BuildEvent } from "@/lib/api";

const TABS = [
  { key: "intake", label: "Intake", needs: ["intake"] },
  { key: "requirements", label: "Requirements", needs: ["requirements"] },
  { key: "groundability", label: "Groundability", needs: ["groundability"] },
  { key: "agent", label: "Agent", needs: ["validate_agent"] },
  { key: "evaluation", label: "Evaluation", needs: ["generate_evals"] },
  { key: "optimisation", label: "Optimisation", needs: ["optimize"] },
  { key: "report", label: "Report", needs: ["report"] },
] as const;

function LogList({ events }: { events: BuildEvent[] }) {
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => end.current?.scrollIntoView({ block: "end" }), [events.length]);
  return (
    <ol className="space-y-0.5 font-mono text-[11.5px]">
      {events.map((e) => (
        <li key={e.id} className={`grid grid-cols-[64px_120px_1fr] gap-2 ${e.level === "error" ? "text-fail" : e.level === "warning" ? "text-caution" : ""}`}>
          <span className="text-ink-2 tabular">{new Date(e.ts).toISOString().slice(11, 19)}</span>
          <span className="truncate text-ink-2">{e.stage}</span>
          <span className="break-words">{e.message}</span>
        </li>
      ))}
      <div ref={end} />
    </ol>
  );
}

export default function BuildPage() {
  const params = useParams<{ id: string }>();
  const build = useBuild(params.id);
  const b = build.data;
  const active = !!b && !["completed", "failed"].includes(b.status);
  const { events, connected } = useBuildEvents(params.id, active || !b);
  const [tab, setTab] = useState<string>("intake");
  const userPicked = useRef(false);
  const stations = stationStates(b?.stages);
  const stageStatus = new Map((b?.stages || []).map((s) => [s.name, s.status]));

  // Deep links: /builds/WO-0005#evaluation opens that tab
  useEffect(() => {
    const h = window.location.hash.replace("#", "");
    if (TABS.some((t) => t.key === h)) {
      userPicked.current = true;
      setTab(h);
    }
  }, []);

  // Follow the line: switch to the tab of the furthest reached stage unless the user picked one
  useEffect(() => {
    if (!b || userPicked.current) return;
    if (b.status === "needs_input") {
      setTab(b.checkpoint === "requirements" ? "requirements" : "intake");
      return;
    }
    const reached = [...TABS].reverse().find((t) => t.needs.some((n) => stageStatus.get(n) && stageStatus.get(n) !== "pending"));
    if (reached) setTab(reached.key);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [b?.status, b?.current_stage, b?.checkpoint]);

  const tiles = useMemo(() => {
    const m = new Map<string, boolean>();
    let label: string | null = null;
    for (const e of events) {
      if (e.kind !== "case_result") continue;
      const l = String(e.payload.label);
      if (l !== label) {
        label = l;
        m.clear();
      }
      m.set(String(e.payload.case_id), Boolean(e.payload.passed));
    }
    return Array.from(m.values());
  }, [events]);
  const iterations = events.filter((e) => e.kind === "iteration" && e.payload.phase === "decision").length;
  const lastMsg = [...events].reverse().find((e) => e.kind !== "case_result");

  if (build.isError) return <p className="font-mono text-sm text-fail">{(build.error as Error).message}</p>;
  if (!b) return <p className="font-mono text-sm text-ink-2">Loading work order…</p>;
  const st = stampFor(b.status, b.readiness);
  const failedAt = stations.findIndex((s) => s.status === "failed");
  const total = b.started_at ? ((b.finished_at ? new Date(b.finished_at).getTime() : Date.now()) - new Date(b.started_at).getTime()) / 1000 : null;

  return (
    <div className="space-y-6">
      <header className="grid gap-4 border-b-2 border-ink pb-5 lg:grid-cols-12">
        <div className="lg:col-span-8">
          <p className="label">Work order {b.is_demo && "· demo"}</p>
          <div className="mt-1 flex flex-wrap items-center gap-4">
            <h1 className="font-display text-5xl font-extrabold uppercase leading-none tabular md:text-6xl" style={{ fontVariationSettings: '"wdth" 125' }}>
              {b.serial}
            </h1>
            <Stamp kind={st.kind} text={st.text} size="lg" />
          </div>
          <p className="mt-3 line-clamp-3 max-w-3xl text-[15px] text-ink-2">{b.brief}</p>
        </div>
        <dl className="grid grid-cols-[auto_1fr] content-start gap-x-4 gap-y-1 font-mono text-[11.5px] lg:col-span-4">
          <dt className="text-ink-2">agent</dt>
          <dd>{b.agent ? `${b.agent.name} · v${b.agent.version}` : "-"}</dd>
          <dt className="text-ink-2">created</dt>
          <dd>{dateTime(b.created_at)}</dd>
          <dt className="text-ink-2">started</dt>
          <dd>{dateTime(b.started_at)}</dd>
          <dt className="text-ink-2">finished</dt>
          <dd>{dateTime(b.finished_at)}</dd>
          <dt className="text-ink-2">elapsed</dt>
          <dd className="tabular">{total !== null ? duration(total) : "-"}</dd>
          <dt className="text-ink-2">agent model</dt>
          <dd className="truncate">{b.models.agent_model}</dd>
          <dt className="text-ink-2">judge model</dt>
          <dd className="truncate">{b.models.judge_model}</dd>
          <dt className="text-ink-2">mode</dt>
          <dd>{b.unattended ? "unattended" : "attended"}</dd>
          {b.budget_final && (
            <>
              <dt className="text-ink-2">llm calls</dt>
              <dd className="tabular">
                {b.budget_final.calls} / {b.budget_final.max_calls}
              </dd>
            </>
          )}
        </dl>
      </header>

      {b.status === "failed" && b.error && (
        <div className="border-2 border-fail bg-sheet p-3 font-mono text-xs text-fail" role="alert">
          Line stopped: {b.error}
        </div>
      )}
      {b.status === "queued" && <p className="font-mono text-xs text-ink-2">Queued{b.queue_position ? ` (position ${b.queue_position})` : ""}. The line runs at most a few builds at a time.</p>}

      <section className="sheet px-3 pb-3">
        <AssemblyLine
          active={b.status === "completed" ? 7 : stationOfStage(b.current_stage)}
          failedAt={failedAt >= 0 ? failedAt : undefined}
          docCount={b.documents.filter((d) => d.status === "completed").length}
          tiles={tiles}
          iterations={iterations}
          height={200}
          caption={`${!active ? "finished" : connected ? "live" : "reconnecting"} · ${b.documents.length} document(s) · ${tiles.length} case result(s) on the belt`}
        />
        <div className="mt-3">
          <StageLine stations={stations} />
        </div>
        <p className="mt-3 truncate font-mono text-[11px] text-ink-2" aria-live="polite">
          {lastMsg ? `${lastMsg.stage ?? ""} · ${lastMsg.message}` : ""}
        </p>
      </section>

      <div className="flex flex-wrap items-center gap-3 font-mono text-[11px] text-ink-2">
        {b.documents.map((d) => (
          <span key={d.id} className={`border px-1.5 py-0.5 ${d.status === "failed" ? "border-fail text-fail" : "border-rule"}`} title={d.error || `${d.chunks} chunks`}>
            {d.filename} {d.status === "completed" ? `· ${d.chunks} chunks` : `· ${d.status}`}
          </span>
        ))}
        {b.rejected_uploads.map((r, i) => (
          <span key={i} className="border border-fail px-1.5 py-0.5 text-fail">
            rejected: {r}
          </span>
        ))}
      </div>

      <Tabs.Root
        value={tab}
        onValueChange={(v) => {
          userPicked.current = true;
          setTab(v);
        }}
      >
        <div className="flex items-center justify-between border-b-2 border-ink">
          <Tabs.List className="hidden flex-wrap md:flex" aria-label="Work order sections">
            {TABS.map((t) => {
              const reached = t.needs.some((n) => stageStatus.get(n) && stageStatus.get(n) !== "pending");
              return (
                <Tabs.Trigger key={t.key} value={t.key} className="tab" disabled={!reached} title={reached ? undefined : "stage not reached yet"}>
                  {t.label}
                </Tabs.Trigger>
              );
            })}
          </Tabs.List>
          <select className="input my-2 w-auto md:hidden" value={tab} onChange={(e) => setTab(e.target.value)} aria-label="Section">
            {TABS.map((t) => (
              <option key={t.key} value={t.key} disabled={!t.needs.some((n) => stageStatus.get(n) && stageStatus.get(n) !== "pending")}>
                {t.label}
              </option>
            ))}
          </select>
          <Dialog.Root>
            <Dialog.Trigger className="font-display text-xs font-bold uppercase tracking-label underline decoration-rule underline-offset-4">Log ({events.length})</Dialog.Trigger>
            <Dialog.Portal>
              <Dialog.Overlay className="fixed inset-0 z-40 bg-ink/30" />
              <Dialog.Content className="fixed bottom-0 left-0 right-0 z-50 max-h-[60vh] overflow-y-auto border-t-2 border-ink bg-paper p-4">
                <div className="mb-2 flex items-center justify-between">
                  <Dialog.Title className="label">Event log · {b.serial}</Dialog.Title>
                  <Dialog.Close className="font-mono text-xs underline">close</Dialog.Close>
                </div>
                <Dialog.Description className="sr-only">Every event the factory recorded for this build.</Dialog.Description>
                <LogList events={events} />
              </Dialog.Content>
            </Dialog.Portal>
          </Dialog.Root>
        </div>
        <motion.div key={tab} initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.18, ease: "easeOut" }} className="pt-5">
          <Tabs.Content value="intake">
            <IntakeTab build={b} />
          </Tabs.Content>
          <Tabs.Content value="requirements">
            <RequirementsTab build={b} />
          </Tabs.Content>
          <Tabs.Content value="groundability">
            <GroundabilityTab build={b} />
          </Tabs.Content>
          <Tabs.Content value="agent">
            <AgentTab build={b} />
          </Tabs.Content>
          <Tabs.Content value="evaluation">
            <EvaluationTab build={b} events={events} />
          </Tabs.Content>
          <Tabs.Content value="optimisation">
            <OptimisationTab build={b} events={events} />
          </Tabs.Content>
          <Tabs.Content value="report">
            <ReportTab build={b} />
          </Tabs.Content>
        </motion.div>
      </Tabs.Root>
      {b.status === "completed" && b.agent && (
        <div className="no-print flex justify-end">
          <Link href={`/agents/${b.agent.id}/chat`} className="btn-primary">
            Chat with {b.agent.name}
          </Link>
        </div>
      )}
    </div>
  );
}
