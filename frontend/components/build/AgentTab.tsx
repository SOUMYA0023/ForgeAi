"use client";

import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, ApiError, type BuildDetail } from "@/lib/api";
import { AccessCodeField, useAccessCode } from "@/components/AccessCode";

interface AgentResp {
  id: string;
  name: string;
  current_version: number;
  definition: {
    agent: { name: string; description: string; version: number };
    system_prompt: { sections: Record<string, string> };
    retrieval: Record<string, unknown>;
    knowledge: { chunking: Record<string, unknown>; documents: { title: string; filename: string }[] };
    tools: { name: string; justification: string; requirement_ref: string }[];
    output_contract: { fields: Record<string, string> };
    scope: { must_answer: string[]; must_refuse: string[] };
    model: { model: string; temperature: number };
  };
  versions: { version: number; parent_version: number | null; change_log: { note?: string; operator?: string; reason?: string; iteration?: number }[]; created_at: string }[];
  tool_config: { selected: { name: string; justification: string; requirement_ref: string; requirement?: string; proposed_by: string }[]; rejected: { name: string; reason: string; proposed_by: string | null }[] } | null;
}

const ORDER = ["role", "scope_rules", "grounding_rules", "citation_rules", "refusal_rules", "conflict_rules", "clarification_rules", "format_rules", "safety_rules"];

function KV({ obj }: { obj: Record<string, unknown> }) {
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 font-mono text-xs">
      {Object.entries(obj).map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-ink-2">{k}</dt>
          <dd className="tabular">{String(v)}</dd>
        </div>
      ))}
    </dl>
  );
}

export function AgentTab({ build }: { build: BuildDetail }) {
  const agentId = build.agent?.id;
  const qc = useQueryClient();
  const { code } = useAccessCode();
  const agent = useQuery({ queryKey: ["agent", agentId, build.status], queryFn: () => api<AgentResp>(`/api/v1/agents/${agentId}`), enabled: !!agentId });
  const [view, setView] = useState<"sections" | "json" | "edit">("sections");
  const [draft, setDraft] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  if (!agentId) return <p className="font-mono text-sm text-ink-2">The agent has not been generated yet.</p>;
  const a = agent.data;
  if (!a) return <p className="font-mono text-sm text-ink-2">Loading…</p>;
  const d = a.definition;

  async function saveEdit() {
    setMsg(null);
    try {
      const parsed = JSON.parse(draft);
      const r = await api<{ version: number }>(`/api/v1/agents/${agentId}/definition`, { method: "PATCH", auth: true, body: JSON.stringify({ definition: parsed, note: "edited in the work order view" }) });
      setMsg(`Saved as v${r.version}. Note: manual versions are not re-evaluated automatically.`);
      setView("sections");
      qc.invalidateQueries({ queryKey: ["agent", agentId] });
    } catch (e) {
      setMsg(e instanceof ApiError ? `${e.message} ${JSON.stringify(e.details).slice(0, 600)}` : e instanceof SyntaxError ? "Invalid JSON" : String(e));
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <div>
          <p className="font-display text-xl font-extrabold uppercase">{a.name}</p>
          <p className="text-sm text-ink-2">{d.agent.description}</p>
        </div>
        <div className="flex items-center gap-3">
          <span className="font-mono text-xs">v{a.current_version} current · {a.versions.length} version(s)</span>
          {build.status === "completed" && (
            <Link href={`/agents/${agentId}/chat`} className="btn-primary">
              Open playground
            </Link>
          )}
        </div>
      </div>
      <div role="tablist" className="flex gap-1 border-b border-rule">
        {(["sections", "json", "edit"] as const).map((v) => (
          <button key={v} role="tab" aria-selected={view === v} data-state={view === v ? "active" : "inactive"} className="tab" onClick={() => {
            setView(v);
            if (v === "edit") setDraft(JSON.stringify(d, null, 2));
          }}>
            {v === "sections" ? "Definition" : v === "json" ? "Raw JSON" : "Edit"}
          </button>
        ))}
      </div>
      {msg && <p className="font-mono text-xs text-ink-2">{msg}</p>}
      {view === "sections" && (
        <div className="grid gap-6 lg:grid-cols-12">
          <section className="space-y-3 lg:col-span-7">
            <h3 className="label">System prompt · sectioned</h3>
            {ORDER.map((k) => (
              <div key={k} className="sheet p-3">
                <p className="font-mono text-[11px] uppercase text-ink-2">{k.replace("_", " ")}</p>
                <p className="mt-1 whitespace-pre-wrap text-sm">{d.system_prompt.sections[k]}</p>
              </div>
            ))}
          </section>
          <section className="space-y-5 lg:col-span-5">
            <div>
              <h3 className="label mb-2">Tools</h3>
              {a.tool_config?.selected.length ? (
                <ul className="space-y-2">
                  {a.tool_config.selected.map((t) => (
                    <li key={t.name} className="sheet p-3 text-sm">
                      <p className="font-mono font-bold">{t.name}</p>
                      <p className="mt-1">{t.justification}</p>
                      <p className="mt-1 font-mono text-[11px] text-ink-2">
                        serves {t.requirement_ref} · proposed by {t.proposed_by.replace("_", " ")}
                      </p>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-ink-2">No tools attached. The default is zero tools unless a requirement justifies one.</p>
              )}
              {a.tool_config && (
                <ul className="mt-3 space-y-1 text-sm">
                  {a.tool_config.rejected.map((t) => (
                    <li key={t.name} className="text-ink-2">
                      <span className="font-mono text-ink line-through decoration-fail">{t.name}</span> — {t.reason}
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div>
              <h3 className="label mb-2">Retrieval</h3>
              <KV obj={d.retrieval} />
            </div>
            <div>
              <h3 className="label mb-2">Chunking</h3>
              <KV obj={d.knowledge.chunking} />
            </div>
            <div>
              <h3 className="label mb-2">Output contract</h3>
              <KV obj={d.output_contract.fields} />
            </div>
            <div>
              <h3 className="label mb-2">Model</h3>
              <KV obj={{ model: d.model.model, temperature: d.model.temperature }} />
            </div>
            <div>
              <h3 className="label mb-2">Version history</h3>
              <ol className="space-y-1 font-mono text-xs">
                {a.versions.map((v) => (
                  <li key={v.version}>
                    v{v.version}
                    {v.parent_version ? ` ← v${v.parent_version}` : ""}: {v.change_log.map((c) => c.operator || c.note).join(", ")}
                    {v.version === a.current_version && <span className="ml-2 text-signal">current</span>}
                  </li>
                ))}
              </ol>
            </div>
          </section>
        </div>
      )}
      {view === "json" && <pre className="sheet max-h-[600px] overflow-auto p-3 font-mono text-xs">{JSON.stringify(d, null, 2)}</pre>}
      {view === "edit" && (
        <div className="space-y-3">
          <p className="text-sm text-ink-2">Edits are validated against the schema and policy checks (documents, tools, refusal coverage) and saved as a new version.</p>
          {!code && <AccessCodeField />}
          <textarea className="input min-h-[480px] font-mono text-xs" value={draft} onChange={(e) => setDraft(e.target.value)} spellCheck={false} aria-label="Agent definition JSON" />
          <button className="btn-primary" disabled={!code} onClick={saveEdit}>
            Validate and save as new version
          </button>
        </div>
      )}
    </div>
  );
}
