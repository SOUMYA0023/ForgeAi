"use client";

import * as Dialog from "@radix-ui/react-dialog";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api, ApiError, type AgentResponse, type Citation } from "@/lib/api";
import { pct } from "@/lib/format";

interface AgentInfo {
  id: string;
  name: string;
  description: string;
  current_version: number;
  definition: { knowledge: { documents: { title: string; filename: string }[] }; tools: { name: string }[] };
  build: { id: string; serial: string; readiness: string | null; final_score: number | null };
}

interface Turn {
  n: number;
  question: string;
  response?: AgentResponse;
  latency_ms?: number;
  error?: string;
  version?: number;
}

interface ChunkResp {
  id: string;
  document: string;
  page: number | null;
  row_start: number | null;
  row_end: number | null;
  heading: string | null;
  text: string;
}

function SourceDrawer({ citation, onClose }: { citation: Citation | null; onClose: () => void }) {
  const q = useQuery({ queryKey: ["chunk", citation?.chunk_id], queryFn: () => api<ChunkResp>(`/api/v1/chunks/${citation!.chunk_id}`), enabled: !!citation });
  return (
    <Dialog.Root open={!!citation} onOpenChange={(o) => !o && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-ink/30" />
        <Dialog.Content className="fixed bottom-0 right-0 top-0 z-50 w-full max-w-xl overflow-y-auto border-l-2 border-ink bg-paper p-5">
          <div className="mb-3 flex items-center justify-between border-b-2 border-ink pb-2">
            <Dialog.Title className="font-display text-base font-extrabold uppercase">Source</Dialog.Title>
            <Dialog.Close className="font-mono text-xs underline">close</Dialog.Close>
          </div>
          <Dialog.Description className="font-mono text-xs text-ink-2">
            {q.data ? `${q.data.document}${q.data.page ? ` · page ${q.data.page}` : ""}${q.data.row_start ? ` · rows ${q.data.row_start}-${q.data.row_end}` : ""}${q.data.heading ? ` · ${q.data.heading}` : ""}` : "Loading…"}
          </Dialog.Description>
          {q.data && <pre className="sheet mt-3 whitespace-pre-wrap p-3 font-sans text-sm leading-relaxed">{q.data.text}</pre>}
          {q.data && <p className="mt-2 font-mono text-[10px] text-ink-2">chunk {q.data.id}</p>}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function Answer({ r, onCite }: { r: AgentResponse; onCite: (c: Citation) => void }) {
  return (
    <div>
      <p className={`whitespace-pre-wrap leading-relaxed ${r.refused ? "text-caution" : ""}`}>
        {r.answer.replace(/\s*\[S\d+(?:,\s*S\d+)*\]/g, "")}
        {r.citations.map((c, i) => (
          <button key={c.chunk_id} onClick={() => onCite(c)} className="ml-0.5 align-super font-mono text-[10px] text-signal underline" aria-label={`Source ${i + 1}: ${c.document}`}>
            {i + 1}
          </button>
        ))}
      </p>
      {r.refused && <p className="mt-1 font-mono text-[11px] text-caution">refused · {r.refusal_reason}</p>}
      {r.needs_clarification && <p className="mt-1 font-mono text-[11px] text-ink-2">asking for clarification</p>}
      {r.citations.length > 0 && (
        <ol className="mt-2 space-y-0.5 font-mono text-[11px] text-ink-2">
          {r.citations.map((c, i) => (
            <li key={c.chunk_id}>
              <button className="text-left hover:text-ink" onClick={() => onCite(c)}>
                [{i + 1}] {c.document} {c.page_or_rows || ""}
              </button>
            </li>
          ))}
        </ol>
      )}
      {r.tool_calls.map((t, i) => (
        <div key={i} className="mt-2 inline-block border border-dashed border-ink-2 bg-sheet px-2 py-1 font-mono text-[11px]">
          <span className="font-bold">{t.tool}</span> · {t.ms} ms
          <div className="text-ink-2">in {JSON.stringify(t.input)}</div>
          <div className={t.ok ? "" : "text-fail"}>out {t.ok ? JSON.stringify(t.output).slice(0, 300) : t.error}</div>
        </div>
      ))}
    </div>
  );
}

export default function Playground() {
  const params = useParams<{ id: string }>();
  const agent = useQuery({ queryKey: ["agent-card", params.id], queryFn: () => api<AgentInfo>(`/api/v1/agents/${params.id}`) });
  const [turns, setTurns] = useState<Turn[]>([]);
  const [session, setSession] = useState<string | null>(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [cite, setCite] = useState<Citation | null>(null);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => end.current?.scrollIntoView({ block: "end", behavior: "smooth" }), [turns.length, busy]);

  async function send() {
    const text = msg.trim();
    if (!text || busy) return;
    const n = turns.length + 1;
    setTurns((t) => [...t, { n, question: text }]);
    setMsg("");
    setBusy(true);
    try {
      const r = await api<{ session_id: string; response: AgentResponse; latency_ms: number; agent_version: number }>(`/api/v1/agents/${params.id}/chat`, {
        method: "POST",
        body: JSON.stringify({ message: text, session_id: session }),
      });
      setSession(r.session_id);
      setTurns((t) => t.map((x) => (x.n === n ? { ...x, response: r.response, latency_ms: r.latency_ms, version: r.agent_version } : x)));
    } catch (e) {
      setTurns((t) => t.map((x) => (x.n === n ? { ...x, error: e instanceof ApiError ? e.message : String(e) } : x)));
    } finally {
      setBusy(false);
    }
  }

  async function reset() {
    if (session) await api(`/api/v1/agents/${params.id}/chat/${session}`, { method: "DELETE" }).catch(() => undefined);
    setSession(null);
    setTurns([]);
  }

  const a = agent.data;
  return (
    <div className="grid gap-6 lg:grid-cols-12">
      <aside className="lg:col-span-3">
        {agent.isError && <p className="font-mono text-sm text-fail">{(agent.error as Error).message}</p>}
        {a && (
          <div className="sheet p-4 lg:sticky lg:top-4">
            <p className="label">Agent card</p>
            <p className="font-display mt-1 text-lg font-extrabold uppercase leading-tight">{a.name}</p>
            <p className="mt-1 text-sm text-ink-2">{a.description}</p>
            <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 font-mono text-[11px]">
              <dt className="text-ink-2">version</dt>
              <dd>v{a.current_version}</dd>
              <dt className="text-ink-2">score</dt>
              <dd>{a.build.final_score !== null ? pct(a.build.final_score, 1) : "-"}</dd>
              <dt className="text-ink-2">readiness</dt>
              <dd>{a.build.readiness || "-"}</dd>
              <dt className="text-ink-2">tools</dt>
              <dd>{a.definition.tools.map((t) => t.name).join(", ") || "none"}</dd>
            </dl>
            <p className="label mt-3">Documents</p>
            <ul className="mt-1 space-y-0.5 font-mono text-[11px]">
              {a.definition.knowledge.documents.map((d) => (
                <li key={d.filename} className="truncate" title={d.filename}>
                  {d.title}
                </li>
              ))}
            </ul>
            <div className="mt-4 flex gap-3 font-mono text-xs">
              <Link href={`/builds/${a.build.id}`} className="underline">
                {a.build.serial}
              </Link>
              <button onClick={reset} className="underline">
                reset chat
              </button>
            </div>
          </div>
        )}
      </aside>
      <section className="lg:col-span-9">
        <div className="border-b-2 border-ink pb-2">
          <p className="label">Ledger</p>
        </div>
        {turns.length === 0 && <p className="py-8 text-sm text-ink-2">Ask a question. Each answer is grounded in the agent&apos;s documents; superscript numbers open the exact source passage.</p>}
        <ol>
          {turns.map((t) => (
            <li key={t.n} className="grid gap-3 border-b border-rule py-4 md:grid-cols-[48px_1fr_1.6fr]">
              <span className="font-mono text-xs text-ink-2 tabular">{String(t.n).padStart(3, "0")}</span>
              <p className="font-medium">{t.question}</p>
              <div className="text-sm">
                {t.response ? <Answer r={t.response} onCite={setCite} /> : t.error ? <p className="font-mono text-xs text-fail">{t.error}</p> : <p className="font-mono text-xs text-ink-2">working…</p>}
                {t.latency_ms !== undefined && <p className="mt-2 font-mono text-[10px] text-ink-2">{t.latency_ms} ms · v{t.version}</p>}
              </div>
            </li>
          ))}
        </ol>
        <div ref={end} />
        <form
          className="sticky bottom-0 mt-4 flex gap-2 border-t-2 border-ink bg-paper py-3"
          onSubmit={(e) => {
            e.preventDefault();
            send();
          }}
        >
          <label htmlFor="msg" className="sr-only">
            Question
          </label>
          <input id="msg" className="input flex-1" value={msg} onChange={(e) => setMsg(e.target.value)} maxLength={2000} placeholder="Type a question" disabled={busy || !a} />
          <button className="btn-primary" disabled={busy || !msg.trim() || !a}>
            {busy ? "…" : "Ask"}
          </button>
        </form>
      </section>
      <SourceDrawer citation={cite} onClose={() => setCite(null)} />
    </div>
  );
}
