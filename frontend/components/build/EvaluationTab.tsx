"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { useQuery } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { useMemo, useState } from "react";
import { api, type BuildDetail, type BuildEvent, type EvalCase, type EvalRunInfo, type Scores } from "@/lib/api";
import { pct } from "@/lib/format";
import { useArtifact } from "@/lib/useBuild";

const CATS = ["answerable", "refusal", "edge"] as const;

export function Metrics({ s }: { s: Scores }) {
  const items: [string, string][] = [
    ["Overall", `${s.passed}/${s.total}`],
    ["Dev", `${s.by_split.dev?.passed ?? 0}/${s.by_split.dev?.total ?? 0}`],
    ["Holdout", `${s.by_split.holdout?.passed ?? 0}/${s.by_split.holdout?.total ?? 0}`],
    ["Fact recall", pct(s.fact_recall)],
    ["Citation precision", pct(s.citation_precision)],
    ["Grounded claims", pct(s.groundedness_rate)],
    ["Refusal accuracy", pct(s.refusal_accuracy)],
    ["False refusals", pct(s.false_refusal_rate)],
  ];
  return (
    <dl className="grid grid-cols-2 border-l border-t border-rule sm:grid-cols-4 lg:grid-cols-8">
      {items.map(([k, v]) => (
        <div key={k} className="border-b border-r border-rule bg-sheet px-3 py-2">
          <dt className="label break-words leading-tight">{k}</dt>
          <dd className="mt-1 font-mono text-lg tabular">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

interface Cell {
  case_id: string;
  passed: boolean | null;
  failure_category: string | null;
}

function Tape({ label, cells, cases, onPick, prev }: { label: string; cells: Cell[]; cases: Map<string, EvalCase>; onPick?: (id: string) => void; prev?: Map<string, boolean | null> }) {
  const groups = CATS.map((c) => ({ c, items: cells.filter((x) => cases.get(x.case_id)?.category === c) })).filter((g) => g.items.length);
  const passed = cells.filter((c) => c.passed).length;
  return (
    <div className="flex flex-col gap-2 border-b border-rule py-3 md:flex-row md:items-start">
      <div className="w-40 shrink-0">
        <p className="font-mono text-xs font-bold uppercase">{label}</p>
        <p className="font-mono text-[11px] text-ink-2 tabular">
          {passed}/{cells.length} pass
        </p>
      </div>
      <div className="flex flex-wrap gap-x-5 gap-y-2">
        {groups.map((g) => (
          <div key={g.c}>
            <p className="mb-1 font-mono text-[10px] uppercase text-ink-2">{g.c}</p>
            <div className="flex flex-wrap gap-[3px]">
              {g.items.map((cell) => {
                const cs = cases.get(cell.case_id);
                const before = prev?.get(cell.case_id);
                const flipped = before !== undefined && before !== null && cell.passed !== null && before !== cell.passed;
                return (
                  <motion.button
                    key={cell.case_id}
                    initial={{ opacity: 0, scaleY: 0.4 }}
                    animate={{ opacity: 1, scaleY: 1 }}
                    transition={{ duration: 0.18 }}
                    onClick={() => onPick?.(cell.case_id)}
                    disabled={!onPick || cell.passed === null}
                    className={`relative flex h-8 w-7 items-center justify-center border font-mono text-[10px] ${cell.passed === null ? "border-rule bg-sheet text-ink-2" : cell.passed ? "border-pass bg-pass text-white" : "border-fail bg-fail text-white"} ${flipped ? "outline outline-2 outline-offset-1 outline-signal" : ""}`}
                    title={`${cell.case_id} ${cs?.split} · ${cs?.subtype || cs?.category} · ${cell.passed === null ? "pending" : cell.passed ? "pass" : `fail (${cell.failure_category})`}${flipped ? " · changed since previous tape" : ""}`}
                    aria-label={`${cell.case_id} ${cell.passed === null ? "pending" : cell.passed ? "passed" : "failed"}`}
                  >
                    {cell.passed === null ? "·" : cell.passed ? "✓" : "✕"}
                    {cs?.split === "holdout" && <span className="absolute -top-[3px] right-0 h-1 w-1 bg-ink" aria-hidden />}
                  </motion.button>
                );
              })}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

interface Dossier {
  case: EvalCase;
  passed: boolean;
  failure_category: string | null;
  response: { answer: string; refused: boolean; refusal_reason: string | null; citations: { document: string; chunk_id: string; page_or_rows: string | null }[]; tool_calls: { tool: string; input: unknown; output: unknown; ok: boolean; error: string | null; ms: number }[]; needs_clarification: boolean };
  evidence: {
    facts?: { fact: string; status: string; method: string; llm_quote?: string }[];
    citations?: { cited_documents: string[]; expected_documents: string[]; not_retrieved: string[]; precision: number | null };
    refusal?: { flag: boolean; text_says_refusal: boolean; agree: boolean };
    groundedness?: { claims: { claim: string; quote: string; supported: boolean; method: string }[]; status: string };
    retrieval?: { expected_hit: boolean | null; best_sim: number };
    contract?: { valid: boolean; repaired?: boolean };
  };
  reasons: string[];
  retrieved: { chunk_id: string; document: string; page_or_rows: string | null; dense_sim: number; text: string }[];
  latency_ms: number;
}

function DossierView({ buildId, runId, caseId }: { buildId: string; runId: string; caseId: string }) {
  const q = useQuery({ queryKey: ["dossier", runId, caseId], queryFn: () => api<Dossier>(`/api/v1/builds/${buildId}/evaluations/${runId}/cases/${caseId}`) });
  const d = q.data;
  if (!d) return <p className="font-mono text-sm">{q.isError ? "Could not load the dossier." : "Loading…"}</p>;
  const ev = d.evidence || {};
  return (
    <div className="space-y-5 text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <span className={`border-2 px-2 py-0.5 font-display text-xs font-extrabold uppercase ${d.passed ? "border-pass text-pass" : "border-fail text-fail"}`}>{d.passed ? "Pass" : `Fail · ${d.failure_category}`}</span>
        <span className="font-mono text-[11px] text-ink-2">
          {d.case.category}/{d.case.subtype} · {d.case.split} · expected: {d.case.expected_behavior} · {d.latency_ms} ms
        </span>
      </div>
      <section>
        <p className="label">Question</p>
        <p className="mt-1 text-base">{d.case.question}</p>
        {d.case.false_premise && <p className="mt-1 font-mono text-[11px] text-caution">false premise planted: {d.case.false_premise}</p>}
        {d.case.readings && <p className="mt-1 font-mono text-[11px] text-ink-2">readings: {d.case.readings.join(" | ")}</p>}
      </section>
      {d.reasons.length > 0 && (
        <ul className="border-l-2 border-fail pl-3 text-fail">
          {d.reasons.map((r, i) => (
            <li key={i}>{r}</li>
          ))}
        </ul>
      )}
      <section>
        <p className="label">Agent answer {d.response.refused && <span className="text-caution">· refused ({d.response.refusal_reason})</span>}</p>
        <p className="mt-1 whitespace-pre-wrap border-l-2 border-ink pl-3">{d.response.answer || <em className="text-ink-2">empty</em>}</p>
        {d.response.tool_calls?.map((t, i) => (
          <p key={i} className="mt-2 font-mono text-[11px] text-ink-2">
            tool {t.tool} {JSON.stringify(t.input)} → {t.ok ? JSON.stringify(t.output).slice(0, 240) : `error: ${t.error}`} ({t.ms} ms)
          </p>
        ))}
      </section>
      {ev.facts && ev.facts.length > 0 && (
        <section>
          <p className="label">Expected facts</p>
          <ul className="mt-1 space-y-1">
            {ev.facts.map((f, i) => (
              <li key={i} className="flex gap-2">
                <span className={`font-mono ${f.status === "present" ? "text-pass" : "text-fail"}`}>{f.status === "present" ? "✓" : "✕"}</span>
                <span>
                  {f.fact} <span className="font-mono text-[10px] text-ink-2">({f.status}; {f.method}{f.llm_quote ? `; judge quoted “${f.llm_quote}”` : ""})</span>
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {ev.citations && (
        <section className="grid gap-3 md:grid-cols-2">
          <div>
            <p className="label">Expected sources</p>
            <p className="mt-1 font-mono text-xs">{d.case.expected_document_names.join(", ") || "none (should not answer)"}</p>
          </div>
          <div>
            <p className="label">Cited sources</p>
            <p className="mt-1 font-mono text-xs">{d.response.citations.map((c) => `${c.document} ${c.page_or_rows || ""}`).join(", ") || "none"}</p>
            {ev.citations.not_retrieved.length > 0 && <p className="font-mono text-[11px] text-fail">cited non-retrieved: {ev.citations.not_retrieved.join(", ")}</p>}
          </div>
        </section>
      )}
      {ev.groundedness && (
        <section>
          <p className="label">Groundedness ({ev.groundedness.status})</p>
          <ul className="mt-1 space-y-2">
            {ev.groundedness.claims.map((c, i) => (
              <li key={i} className="text-xs">
                <span className={`font-mono ${c.supported ? "text-pass" : "text-fail"}`}>{c.supported ? "✓" : "✕"}</span> {c.claim}
                {c.quote && <span className="block pl-4 font-mono text-[11px] text-ink-2">quoted: “{c.quote}” ({c.method})</span>}
              </li>
            ))}
          </ul>
        </section>
      )}
      <section>
        <p className="label">Retrieved chunks {ev.retrieval?.expected_hit === false && <span className="text-fail">· expected passage NOT retrieved</span>}</p>
        <ol className="mt-1 space-y-2">
          {d.retrieved.map((c, i) => (
            <li key={c.chunk_id} className="sheet p-2">
              <p className="font-mono text-[11px] text-ink-2">
                S{i + 1} · {c.document} {c.page_or_rows || ""} · sim {c.dense_sim.toFixed(3)}
              </p>
              <p className="mt-1 line-clamp-4 whitespace-pre-wrap text-xs">{c.text}</p>
            </li>
          ))}
        </ol>
      </section>
      {ev.refusal && (
        <p className="font-mono text-[11px] text-ink-2">
          refusal flag {String(ev.refusal.flag)} · text reads as refusal {String(ev.refusal.text_says_refusal)} · {ev.refusal.agree ? "agree" : "DISAGREE"} · contract {ev.contract?.valid ? "valid" : "invalid"}
          {ev.contract?.repaired ? " (repaired)" : ""}
        </p>
      )}
    </div>
  );
}

export function EvaluationTab({ build, events }: { build: BuildDetail; events: BuildEvent[] }) {
  const es = useArtifact<{ cases: EvalCase[]; composition: Record<string, unknown>; shortfalls: string[] }>(build.id, "eval_set", build.artifacts.includes("eval_set"));
  const runs = useQuery({ queryKey: ["evals", build.id], queryFn: () => api<EvalRunInfo[]>(`/api/v1/builds/${build.id}/evaluations`), enabled: build.artifacts.includes("eval_set") });
  const [cat, setCat] = useState<string>("all");
  const [split, setSplit] = useState<string>("all");
  const [pick, setPick] = useState<{ run: string; caseId: string } | null>(null);
  const cases = useMemo(() => new Map((es.data?.json.cases || []).map((c) => [c.case_id, c])), [es.data]);

  const liveCells = useMemo(() => {
    const done = new Map<string, Cell>();
    for (const e of events) if (e.kind === "case_result" && e.payload.label === "initial") done.set(String(e.payload.case_id), { case_id: String(e.payload.case_id), passed: Boolean(e.payload.passed), failure_category: (e.payload.failure_category as string) || null });
    return Array.from(cases.keys()).map((id) => done.get(id) || { case_id: id, passed: null, failure_category: null });
  }, [events, cases]);

  if (!build.artifacts.includes("eval_set")) return <p className="font-mono text-sm text-ink-2">The eval set has not been generated yet.</p>;
  if (!es.data) return <p className="font-mono text-sm text-ink-2">Loading…</p>;
  const filt = (id: string) => {
    const c = cases.get(id);
    return !!c && (cat === "all" || c.category === cat) && (split === "all" || c.split === split);
  };
  const stored = runs.data || [];
  const latest = stored[stored.length - 1];
  const comp = es.data.json.composition as { total: number; answerable: number; refusal: number; edge: number; dev: number; holdout: number; edge_subtypes: Record<string, number> };
  return (
    <div className="space-y-6">
      <p className="text-sm text-ink-2">
        {comp.total} validated cases: {comp.answerable} answerable, {comp.refusal} refusal, {comp.edge} edge ({Object.entries(comp.edge_subtypes).map(([k, v]) => `${k} ${v}`).join(", ")}). {comp.dev} dev / {comp.holdout} holdout (holdout cells carry a corner mark; the optimizer never sees them).
        {es.data.json.shortfalls.length > 0 && <span className="text-caution"> Shortfall: {es.data.json.shortfalls.join(", ")}.</span>}
      </p>
      {latest && <Metrics s={latest.scores} />}
      {latest?.calibration && (
        <p className={`font-mono text-[11px] ${latest.calibration.passed ? "text-pass" : "text-caution"}`}>
          judge calibration: {latest.calibration.passed ? "3/3 controls graded correctly" : `failed (${latest.calibration.error || latest.calibration.controls?.filter((c) => !c.correct).map((c) => c.control).join(", ")}); LLM judge treated as low-confidence`}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-4">
        <label className="font-mono text-xs">
          category{" "}
          <select className="input ml-1 w-auto py-1" value={cat} onChange={(e) => setCat(e.target.value)}>
            <option value="all">all</option>
            {CATS.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </label>
        <label className="font-mono text-xs">
          split{" "}
          <select className="input ml-1 w-auto py-1" value={split} onChange={(e) => setSplit(e.target.value)}>
            <option value="all">all</option>
            <option>dev</option>
            <option>holdout</option>
          </select>
        </label>
      </div>
      <div>
        {stored.length === 0 && <Tape label="initial (live)" cells={liveCells.filter((c) => filt(c.case_id))} cases={cases} />}
        {stored.map((r, i) => {
          const prev = i > 0 ? new Map(stored[i - 1].cells.map((c) => [c.case_id, c.passed as boolean | null])) : undefined;
          return <Tape key={r.id} label={`${r.label} · v${r.agent_version}`} cells={r.cells.filter((c) => filt(c.case_id))} cases={cases} prev={prev} onPick={(id) => setPick({ run: r.id, caseId: id })} />;
        })}
      </div>
      <Dialog.Root open={!!pick} onOpenChange={(o) => !o && setPick(null)}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-40 bg-ink/30" />
          <Dialog.Content className="fixed bottom-0 right-0 top-0 z-50 w-full max-w-2xl overflow-y-auto border-l-2 border-ink bg-paper p-5 focus:outline-none">
            <div className="mb-4 flex items-center justify-between border-b-2 border-ink pb-2">
              <Dialog.Title className="font-display text-lg font-extrabold uppercase">Case dossier · {pick?.caseId}</Dialog.Title>
              <Dialog.Close className="font-mono text-xs underline">close</Dialog.Close>
            </div>
            <Dialog.Description className="sr-only">Evidence the judge recorded for this case.</Dialog.Description>
            {pick && <DossierView buildId={build.id} runId={pick.run} caseId={pick.caseId} />}
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </div>
  );
}
