"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, ApiError, type BuildDetail } from "@/lib/api";
import { AccessCodeField, useAccessCode } from "@/components/AccessCode";

interface Q {
  id: string;
  question: string;
  why_it_matters: string;
  default_assumption: string;
  topic: string;
  answer?: string | null;
  assumed?: boolean;
}
interface IntakeResp {
  status: string;
  unattended: boolean;
  deadline: string | null;
  questions: { questions: Q[]; dropped: { question: string; reason: string }[]; proposed: number } | null;
  final: { questions: Q[]; assumptions: string[]; answered: number; mode: string } | null;
}

function Countdown({ deadline }: { deadline: string }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const left = Math.max(0, Math.floor((new Date(deadline).getTime() - now) / 1000));
  if (left > 10 ** 7) return null;
  return (
    <span className="font-mono text-xs text-caution tabular" aria-live="polite">
      auto-proceeds with defaults in {Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")}
    </span>
  );
}

export function IntakeTab({ build }: { build: BuildDetail }) {
  const qc = useQueryClient();
  const { code } = useAccessCode();
  const intake = useQuery({ queryKey: ["artifact", build.id, "intake-view"], queryFn: () => api<IntakeResp>(`/api/v1/builds/${build.id}/intake`) });
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [skipped, setSkipped] = useState<Record<string, boolean>>({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const data = intake.data;
  if (!data) return <p className="font-mono text-sm text-ink-2">{intake.isError ? "Intake not available yet." : "Loading…"}</p>;
  const waiting = build.status === "needs_input" && !data.final && !build.checkpoint;
  const qs: Q[] = data.final?.questions || data.questions?.questions || [];

  async function send(proceed: boolean) {
    setBusy(true);
    setErr(null);
    try {
      if (proceed) await api(`/api/v1/builds/${build.id}/intake/proceed`, { method: "POST", auth: true });
      else {
        const body = Object.fromEntries(Object.entries(answers).filter(([k, v]) => v.trim() && !skipped[k]));
        await api(`/api/v1/builds/${build.id}/intake/answers`, { method: "POST", body: JSON.stringify({ answers: body }), auth: true });
      }
      qc.invalidateQueries({ queryKey: ["build", build.id] });
      qc.invalidateQueries({ queryKey: ["artifact", build.id] });
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <p className="text-sm text-ink-2">
          {data.final
            ? `${data.final.mode === "unattended" ? "Unattended run" : "Attended run"}: ${data.final.answered} answered, ${data.final.assumptions.length} default assumption(s) applied.`
            : waiting
              ? "The line is paused for optional clarifications. Answer, skip, or proceed with the default assumptions."
              : "Intake is in progress."}
          {data.questions && ` The model proposed ${data.questions.proposed}; code kept ${data.questions.questions.length} (max 5).`}
        </p>
        {waiting && build.intake_deadline && <Countdown deadline={build.intake_deadline} />}
      </div>
      {qs.length === 0 && <p className="sheet p-4 text-sm">No genuine ambiguities were found, so no questions were asked.</p>}
      <ol className="space-y-3">
        {qs.map((q) => (
          <li key={q.id} className="sheet p-4">
            <div className="flex items-baseline gap-3">
              <span className="font-mono text-xs text-ink-2">{q.id}</span>
              <p className="font-medium">{q.question}</p>
            </div>
            <p className="mt-1 pl-8 text-sm text-ink-2">Why it matters: {q.why_it_matters}</p>
            <p className="mt-1 pl-8 text-sm">
              <span className="label">Default</span> {q.default_assumption}
            </p>
            {data.final && (
              <p className="mt-2 pl-8 font-mono text-xs">
                {q.assumed ? <span className="text-caution">ASSUMED: default applied</span> : <span className="text-pass">ANSWERED: {q.answer}</span>}
              </p>
            )}
            {waiting && (
              <div className="mt-3 flex flex-wrap items-center gap-2 pl-8">
                <input
                  className="input flex-1"
                  disabled={skipped[q.id]}
                  value={answers[q.id] || ""}
                  onChange={(e) => setAnswers((a) => ({ ...a, [q.id]: e.target.value }))}
                  placeholder="Your answer (optional)"
                  aria-label={`Answer to ${q.id}`}
                />
                <label className="flex items-center gap-1 font-mono text-[11px]">
                  <input type="checkbox" checked={!!skipped[q.id]} onChange={(e) => setSkipped((s) => ({ ...s, [q.id]: e.target.checked }))} /> skip
                </label>
              </div>
            )}
          </li>
        ))}
      </ol>
      {waiting && (
        <div className="space-y-3 border-t-2 border-ink pt-4">
          {!code && <AccessCodeField />}
          <div className="flex flex-wrap gap-3">
            <button className="btn-primary" disabled={busy || !code} onClick={() => send(false)}>
              Submit answers
            </button>
            <button className="btn-ghost" disabled={busy || !code} onClick={() => send(true)}>
              Proceed with assumptions
            </button>
          </div>
          {err && <p className="font-mono text-xs text-fail">{err}</p>}
        </div>
      )}
      {data.questions && data.questions.dropped.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer font-mono text-xs text-ink-2">{data.questions.dropped.length} question(s) dropped by code filters</summary>
          <ul className="mt-2 space-y-1 pl-4 text-ink-2">
            {data.questions.dropped.map((d, i) => (
              <li key={i}>
                {d.question} <span className="font-mono text-[11px]">({d.reason})</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
