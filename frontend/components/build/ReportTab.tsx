"use client";

import { API_URL, type BuildDetail } from "@/lib/api";
import { useArtifact } from "@/lib/useBuild";
import { Markdown } from "@/components/Markdown";

const DOWNLOADS: [string, string][] = [
  ["final_report_md", "final_report.md"],
  ["scorecard", "scorecard.json"],
  ["final_agent_definition", "agent_definition.json"],
  ["final_system_prompt_md", "system_prompt.md"],
  ["requirements", "requirements.json"],
  ["groundability_report", "groundability_report.json"],
  ["tool_config", "tool_config.json"],
  ["eval_set", "eval_set.json"],
  ["initial_evaluation", "initial_evaluation.json"],
  ["final_evaluation", "final_evaluation.json"],
  ["llm_usage", "llm_usage.json"],
];

async function download(buildId: string, kind: string, filename: string) {
  const r = await fetch(`${API_URL}/api/v1/builds/${buildId}/artifacts/${kind}`);
  if (!r.ok) return;
  const a = await r.json();
  const body = a.text ?? JSON.stringify(a.json, null, 2);
  const url = URL.createObjectURL(new Blob([body], { type: filename.endsWith(".md") ? "text/markdown" : "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

export function ReportTab({ build }: { build: BuildDetail }) {
  const has = build.artifacts.includes("final_report_md");
  const rep = useArtifact(build.id, "final_report_md", has);
  return (
    <div className="grid gap-6 lg:grid-cols-12">
      <article className="sheet p-5 md:p-8 lg:col-span-9">
        {!has ? <p className="font-mono text-sm text-ink-2">The report is written after the final evaluation.</p> : rep.data?.text ? <Markdown text={rep.data.text} /> : <p className="font-mono text-sm">Loading…</p>}
      </article>
      <aside className="no-print space-y-4 lg:col-span-3">
        <div className="sheet p-4">
          <p className="label">Downloads</p>
          <a href={`${API_URL}/api/v1/builds/${build.id}/export.zip`} className="btn-primary mt-3 w-full">
            All artifacts (.zip)
          </a>
          <ul className="mt-3 space-y-1">
            {DOWNLOADS.filter(([k]) => build.artifacts.includes(k)).map(([k, fn]) => (
              <li key={k}>
                <button className="font-mono text-xs underline decoration-rule underline-offset-2 hover:decoration-signal" onClick={() => download(build.id, k, fn)}>
                  {fn}
                </button>
              </li>
            ))}
          </ul>
        </div>
        {has && (
          <button className="btn-ghost w-full" onClick={() => window.print()}>
            Print / save as PDF
          </button>
        )}
      </aside>
    </div>
  );
}
