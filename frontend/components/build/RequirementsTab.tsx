"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, ApiError, type BuildDetail } from "@/lib/api";
import { useArtifact } from "@/lib/useBuild";
import { Markdown } from "@/components/Markdown";
import { AccessCodeField, useAccessCode } from "@/components/AccessCode";

interface Req {
  agent_name: string;
  purpose: string;
  audience: string;
  tone: string;
  must_answer: { id: string; topic: string }[];
  must_refuse: { id: string; topic: string; reason?: string }[];
  assumptions: string[];
}

export function RequirementsTab({ build }: { build: BuildDetail }) {
  const has = build.artifacts.includes("requirements_md") || build.artifacts.includes("requirements_draft");
  const md = useArtifact(build.id, "requirements_md", build.artifacts.includes("requirements_md"));
  const req = useArtifact<Req>(build.id, "requirements", build.artifacts.includes("requirements"));
  const paused = build.status === "needs_input" && build.checkpoint === "requirements";
  const { code } = useAccessCode();
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<{ purpose: string; must_answer: string; must_refuse: string }>({ purpose: "", must_answer: "", must_refuse: "" });
  const [err, setErr] = useState<string | null>(null);

  if (!has) return <p className="font-mono text-sm text-ink-2">Requirements have not been drafted yet.</p>;
  if (!build.artifacts.includes("requirements_md")) return <p className="font-mono text-sm text-ink-2">Draft written; the groundability guard is checking it against the documents before it is finalised.</p>;

  async function save() {
    setErr(null);
    try {
      await api(`/api/v1/builds/${build.id}/requirements`, {
        method: "PATCH",
        auth: true,
        body: JSON.stringify({
          requirements: {
            purpose: draft.purpose,
            must_answer: draft.must_answer.split("\n").map((s) => s.trim()).filter(Boolean),
            must_refuse: draft.must_refuse.split("\n").map((s) => s.trim()).filter(Boolean),
          },
        }),
      });
      setEditing(false);
      qc.invalidateQueries({ queryKey: ["artifact", build.id] });
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.message} ${JSON.stringify(e.details)}` : String(e));
    }
  }
  async function approve() {
    setErr(null);
    try {
      await api(`/api/v1/builds/${build.id}/requirements/approve`, { method: "POST", auth: true });
      qc.invalidateQueries({ queryKey: ["build", build.id] });
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : String(e));
    }
  }

  return (
    <div className="grid gap-6 lg:grid-cols-12">
      <div className="sheet p-5 lg:col-span-8">{md.data?.text ? <Markdown text={md.data.text} /> : <p className="font-mono text-sm">Loading…</p>}</div>
      <aside className="space-y-4 lg:col-span-4">
        {paused ? (
          <div className="border-2 border-caution bg-sheet p-4">
            <p className="font-display text-sm font-extrabold uppercase text-caution">Checkpoint: review requirements</p>
            <p className="mt-1 text-sm text-ink-2">Edit if needed, then approve to generate the agent.</p>
            {!code && <div className="mt-3"><AccessCodeField /></div>}
            {!editing ? (
              <div className="mt-3 flex gap-2">
                <button
                  className="btn-ghost"
                  disabled={!code || !req.data}
                  onClick={() => {
                    const r = req.data!.json;
                    setDraft({ purpose: r.purpose, must_answer: r.must_answer.map((m) => m.topic).join("\n"), must_refuse: r.must_refuse.map((m) => m.topic).join("\n") });
                    setEditing(true);
                  }}
                >
                  Edit
                </button>
                <button className="btn-primary" disabled={!code} onClick={approve}>
                  Approve
                </button>
              </div>
            ) : (
              <div className="mt-3 space-y-3">
                <label className="block">
                  <span className="label">Purpose</span>
                  <textarea className="input mt-1" value={draft.purpose} onChange={(e) => setDraft({ ...draft, purpose: e.target.value })} />
                </label>
                <label className="block">
                  <span className="label">Must answer (one per line)</span>
                  <textarea className="input mt-1 min-h-[100px] font-mono text-xs" value={draft.must_answer} onChange={(e) => setDraft({ ...draft, must_answer: e.target.value })} />
                </label>
                <label className="block">
                  <span className="label">Must refuse (one per line)</span>
                  <textarea className="input mt-1 min-h-[80px] font-mono text-xs" value={draft.must_refuse} onChange={(e) => setDraft({ ...draft, must_refuse: e.target.value })} />
                </label>
                <div className="flex gap-2">
                  <button className="btn-primary" onClick={save}>
                    Save
                  </button>
                  <button className="btn-ghost" onClick={() => setEditing(false)}>
                    Cancel
                  </button>
                </div>
              </div>
            )}
            {err && <p className="mt-2 font-mono text-xs text-fail">{err}</p>}
          </div>
        ) : (
          <p className="border-l-2 border-rule pl-3 text-sm text-ink-2">These are the final requirements after the groundability guard folded its findings back in. Edits are possible only while a build is paused at the requirements checkpoint.</p>
        )}
      </aside>
    </div>
  );
}
