"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import * as Switch from "@radix-ui/react-switch";
import { useQuery } from "@tanstack/react-query";
import { api, API_URL, ApiError } from "@/lib/api";
import { bytes } from "@/lib/format";
import { AccessCodeField, useAccessCode } from "@/components/AccessCode";

const ALLOWED = [".pdf", ".txt", ".md", ".csv", ".docx"];
const MAX_FILE = 10 * 1024 * 1024;
const MAX_TOTAL = 30 * 1024 * 1024;
const MAX_FILES = 15;

interface Picked {
  file: File;
  error: string | null;
}

function check(file: File): string | null {
  const ext = "." + (file.name.split(".").pop() || "").toLowerCase();
  if (!ALLOWED.includes(ext)) return `unsupported type ${ext}`;
  if (file.size === 0) return "empty file";
  if (file.size > MAX_FILE) return `over 10 MB (${bytes(file.size)})`;
  return null;
}

interface Demo {
  name: string;
  title: string;
  brief: string;
  files: string[];
}

function NewOrder() {
  const router = useRouter();
  const params = useSearchParams();
  const { code } = useAccessCode();
  const [brief, setBrief] = useState("");
  const [files, setFiles] = useState<Picked[]>([]);
  const [unattended, setUnattended] = useState(true);
  const [checkpoint, setCheckpoint] = useState(false);
  const [budgetCalls, setBudgetCalls] = useState("");
  const [budgetMinutes, setBudgetMinutes] = useState("");
  const [drag, setDrag] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const demos = useQuery({ queryKey: ["demos"], queryFn: () => api<Demo[]>("/api/v1/demos"), retry: 0 });

  const add = useCallback((list: FileList | File[]) => {
    setFiles((cur) => {
      const names = new Set(cur.map((p) => p.file.name));
      const next = [...cur];
      for (const f of Array.from(list)) {
        if (names.has(f.name)) continue;
        next.push({ file: f, error: check(f) });
      }
      return next;
    });
  }, []);

  const loadDemo = useCallback(async (d: Demo) => {
    setError(null);
    setBrief(d.brief);
    const loaded: File[] = [];
    for (const fn of d.files) {
      const r = await fetch(`${API_URL}/api/v1/demos/${d.name}/files/${encodeURIComponent(fn)}`);
      if (r.ok) loaded.push(new File([await r.blob()], fn));
    }
    setFiles(loaded.map((f) => ({ file: f, error: check(f) })));
  }, []);

  useEffect(() => {
    const want = params.get("demo");
    if (want && demos.data && !brief) {
      const d = demos.data.find((x) => x.name === want) || demos.data[0];
      if (d) loadDemo(d);
    }
  }, [params, demos.data, brief, loadDemo]);

  const valid = files.filter((f) => !f.error);
  const total = valid.reduce((a, f) => a + f.file.size, 0);
  const problems = [
    brief.trim().length < 20 ? "brief needs at least 20 characters" : null,
    valid.length === 0 ? "add at least one valid document" : null,
    valid.length > MAX_FILES ? `at most ${MAX_FILES} files` : null,
    total > MAX_TOTAL ? "total upload over 30 MB" : null,
    !code ? "enter the access code" : null,
  ].filter(Boolean) as string[];

  async function submit() {
    setSubmitting(true);
    setError(null);
    const fd = new FormData();
    fd.set("brief", brief.trim());
    fd.set("unattended", String(unattended));
    fd.set("pause_for_requirements", String(checkpoint));
    if (budgetCalls) fd.set("budget_calls", budgetCalls);
    if (budgetMinutes) fd.set("budget_minutes", budgetMinutes);
    valid.forEach((f) => fd.append("files", f.file, f.file.name));
    try {
      const res = await api<{ id: string }>("/api/v1/builds", { method: "POST", body: fd, auth: true });
      router.push(`/builds/${res.id}`);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
      setSubmitting(false);
    }
  }

  return (
    <div className="grid gap-8 lg:grid-cols-12">
      <div className="lg:col-span-8">
        <p className="label">New work order</p>
        <h1 className="font-display mt-1 text-3xl font-extrabold uppercase">Specify the agent</h1>

        <section className="mt-6">
          <label htmlFor="brief" className="label">
            01 · Brief
          </label>
          <textarea
            id="brief"
            className="input mt-2 min-h-[180px] resize-y text-[15px] leading-relaxed"
            value={brief}
            maxLength={6000}
            onChange={(e) => setBrief(e.target.value)}
            placeholder="One paragraph: who the agent serves, what it must answer, what it must not do, and any calculations or lookups it needs."
          />
          <div className="mt-1 flex justify-between font-mono text-[11px] text-ink-2">
            <span>{brief.trim().length < 20 ? "at least 20 characters" : brief.length < 200 ? "short briefs work; more detail gives better requirements" : "good length"}</span>
            <span className="tabular">{brief.length} / 6000</span>
          </div>
        </section>

        <section className="mt-8">
          <span className="label">02 · Documents</span>
          <div
            className={`mt-2 flex min-h-[140px] cursor-pointer flex-col items-center justify-center border-2 border-dashed p-6 text-center transition-colors ${drag ? "border-signal bg-signal/5" : "border-rule bg-sheet hover:border-ink"}`}
            onDragOver={(e) => {
              e.preventDefault();
              setDrag(true);
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDrag(false);
              add(e.dataTransfer.files);
            }}
            onClick={() => inputRef.current?.click()}
            role="button"
            tabIndex={0}
            onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && inputRef.current?.click()}
            aria-label="Add documents"
          >
            <p className="font-display text-sm font-bold uppercase">Drop files or click to add</p>
            <p className="mt-1 font-mono text-[11px] text-ink-2">PDF · TXT · MD · CSV · DOCX — 10 MB each, 30 MB total, 15 files. Scanned PDFs need OCR, which is out of scope.</p>
            <input ref={inputRef} type="file" multiple accept={ALLOWED.join(",")} className="hidden" onChange={(e) => e.target.files && add(e.target.files)} />
          </div>
          {files.length > 0 && (
            <ul className="mt-3 divide-y divide-rule border border-rule bg-sheet">
              {files.map((p) => (
                <li key={p.file.name} className="flex items-center gap-3 px-3 py-2 text-sm">
                  <span className={`font-mono text-[11px] ${p.error ? "text-fail" : "text-pass"}`}>{p.error ? "✕" : "✓"}</span>
                  <span className="flex-1 truncate font-mono">{p.file.name}</span>
                  <span className="font-mono text-[11px] text-ink-2 tabular">{bytes(p.file.size)}</span>
                  {p.error && <span className="font-mono text-[11px] text-fail">{p.error}</span>}
                  <button className="font-mono text-[11px] underline" onClick={() => setFiles((c) => c.filter((x) => x.file.name !== p.file.name))} aria-label={`Remove ${p.file.name}`}>
                    remove
                  </button>
                </li>
              ))}
            </ul>
          )}
          <p className="mt-1 font-mono text-[11px] text-ink-2 tabular">
            {valid.length} valid · {bytes(total)} of 30 MB
          </p>
        </section>

        <section className="mt-8 space-y-4">
          <span className="label">03 · Run settings</span>
          <div className="flex items-start gap-3">
            <Switch.Root
              id="unattended"
              checked={unattended}
              onCheckedChange={setUnattended}
              className="relative mt-0.5 h-5 w-9 shrink-0 border border-ink bg-sheet data-[state=checked]:bg-signal"
            >
              <Switch.Thumb className="block h-3.5 w-3.5 translate-x-0.5 bg-ink transition-transform data-[state=checked]:translate-x-[18px]" />
            </Switch.Root>
            <label htmlFor="unattended" className="text-sm">
              <span className="font-semibold">Unattended</span>
              <span className="block text-ink-2">Apply default assumptions instead of pausing for clarifying questions. Turn off to answer the intake questions yourself.</span>
            </label>
          </div>
          <details className="border border-rule bg-sheet p-3">
            <summary className="cursor-pointer font-display text-xs font-bold uppercase tracking-label">Advanced</summary>
            <div className="mt-3 grid gap-4 sm:grid-cols-2">
              <label>
                <span className="label">Max LLM calls</span>
                <input className="input mt-1 font-mono" inputMode="numeric" value={budgetCalls} onChange={(e) => setBudgetCalls(e.target.value.replace(/\D/g, ""))} placeholder="server default" />
              </label>
              <label>
                <span className="label">Max minutes</span>
                <input className="input mt-1 font-mono" inputMode="decimal" value={budgetMinutes} onChange={(e) => setBudgetMinutes(e.target.value.replace(/[^\d.]/g, ""))} placeholder="server default" />
              </label>
              <label className="flex items-start gap-2 sm:col-span-2">
                <input type="checkbox" checked={checkpoint} onChange={(e) => setCheckpoint(e.target.checked)} className="mt-1 accent-[rgb(var(--signal))]" />
                <span className="text-sm">
                  <span className="font-semibold">Requirements checkpoint</span>
                  <span className="block text-ink-2">Pause after the groundability check so you can edit and approve the requirements before the agent is generated.</span>
                </span>
              </label>
            </div>
          </details>
        </section>

        <section className="mt-8 border-t-2 border-ink pt-4">
          <AccessCodeField />
          {error && (
            <p className="mt-3 border border-fail p-2 font-mono text-xs text-fail" role="alert">
              {error}
            </p>
          )}
          <div className="mt-4 flex flex-wrap items-center gap-4">
            <button className="btn-primary" disabled={problems.length > 0 || submitting} onClick={submit}>
              {submitting ? "Issuing order…" : "Start the line"}
            </button>
            {problems.length > 0 && <span className="font-mono text-[11px] text-ink-2">{problems.join(" · ")}</span>}
          </div>
        </section>
      </div>

      <aside className="lg:col-span-4">
        <div className="sheet p-4">
          <p className="label">Demo briefs</p>
          <p className="mt-2 text-sm text-ink-2">Prefill this form with a committed demo brief and its synthetic documents.</p>
          {demos.isError && <p className="mt-2 font-mono text-[11px] text-ink-2">demo files unavailable on this server</p>}
          <div className="mt-3 space-y-2">
            {demos.data?.map((d) => (
              <button key={d.name} className="btn-ghost w-full justify-between" onClick={() => loadDemo(d)}>
                <span>{d.title}</span>
                <span className="font-mono text-[10px] normal-case text-ink-2">{d.files.length} files</span>
              </button>
            ))}
          </div>
        </div>
        <div className="mt-4 border-l-2 border-signal pl-3 text-sm text-ink-2">
          <p className="font-semibold text-ink">What happens next</p>
          <p className="mt-1">Ingest → intake → requirements → groundability → generate → evals → optimise (≤3 iterations) → report. Every number you see comes from the run itself.</p>
        </div>
      </aside>
    </div>
  );
}

export default function Page() {
  return (
    <Suspense fallback={null}>
      <NewOrder />
    </Suspense>
  );
}
