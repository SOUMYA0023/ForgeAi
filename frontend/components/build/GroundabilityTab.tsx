"use client";

import type { BuildDetail } from "@/lib/api";
import { useArtifact } from "@/lib/useBuild";

interface Ground {
  documents: { id: string; title: string }[];
  matrix: { id: string; topic: string; verdict: string; cells: Record<string, "supported" | "partial"> }[];
  topics: { id: string; topic: string; verdict: string; quote: string | null; document: string | null; note?: string }[];
  unsupported: { topic: string; reason: string }[];
  contradictions: { topic: string; document_a: string; document_b: string; quote_a: string; quote_b: string; explanation: string; verified: boolean }[];
  capabilities: { id: string; capability: string; status: string; detail: string }[];
  live_data: { id: string; need: string; status: string; detail: string }[];
  injection_flags: { document: string; matches: string[] }[];
  changes: string[];
}

function Cell({ v }: { v?: string }) {
  const label = v === "supported" ? "verified quote" : v === "partial" ? "relevant, not verified as full answer" : "nothing relevant";
  return (
    <span className="inline-flex h-5 w-5 items-center justify-center border border-ink" title={label} aria-label={label}>
      {v === "supported" && <span className="h-full w-full bg-ink" />}
      {v === "partial" && <span className="h-full w-1/2 self-stretch bg-ink" style={{ marginRight: "auto" }} />}
    </span>
  );
}

export function GroundabilityTab({ build }: { build: BuildDetail }) {
  const g = useArtifact<Ground>(build.id, "groundability_report", build.artifacts.includes("groundability_report"));
  if (!build.artifacts.includes("groundability_report")) return <p className="font-mono text-sm text-ink-2">The groundability guard has not run yet.</p>;
  const d = g.data?.json;
  if (!d) return <p className="font-mono text-sm text-ink-2">Loading…</p>;
  const verified = d.contradictions.filter((c) => c.verified);
  return (
    <div className="space-y-8">
      <section className={`border-2 p-4 ${d.unsupported.length ? "border-fail" : "border-rule"} bg-sheet`} aria-labelledby="excl">
        <h3 id="excl" className={`font-display text-sm font-extrabold uppercase tracking-label ${d.unsupported.length ? "text-fail" : ""}`}>
          Exclusions · {d.unsupported.length}
        </h3>
        {d.unsupported.length === 0 ? (
          <p className="mt-1 text-sm text-ink-2">Every requested topic has some support in the documents.</p>
        ) : (
          <ul className="mt-2 space-y-1">
            {d.unsupported.map((u) => (
              <li key={u.topic} className="text-sm">
                <span className="font-semibold">{u.topic}</span> <span className="text-ink-2">— {u.reason}. Moved to refusal.</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section>
        <h3 className="label mb-2">Coverage matrix · topic × document</h3>
        <div className="overflow-x-auto">
          <table className="border-collapse text-sm">
            <thead>
              <tr className="border-b-2 border-ink">
                <th className="label px-2 py-2 text-left">Topic</th>
                {d.documents.map((doc) => (
                  <th key={doc.id} className="px-2 py-2 text-left font-mono text-[11px] font-normal text-ink-2">
                    <span className="block max-w-[140px] truncate" title={doc.title}>
                      {doc.title}
                    </span>
                  </th>
                ))}
                <th className="label px-2 py-2 text-left">Verdict</th>
              </tr>
            </thead>
            <tbody>
              {d.matrix.map((row) => (
                <tr key={row.id} className="border-b border-rule">
                  <td className="max-w-[280px] px-2 py-2">
                    <span className="mr-2 font-mono text-[10px] text-ink-2">{row.id}</span>
                    {row.topic}
                  </td>
                  {d.documents.map((doc) => (
                    <td key={doc.id} className="px-2 py-2">
                      <Cell v={row.cells[doc.id]} />
                    </td>
                  ))}
                  <td className={`px-2 py-2 font-mono text-xs uppercase ${row.verdict === "supported" ? "text-pass" : row.verdict === "partial" ? "text-caution" : "text-fail"}`}>{row.verdict}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-2 font-mono text-[11px] text-ink-2">■ quote verified in this document by code · ◧ relevant passage retrieved · □ nothing relevant</p>
      </section>

      <section>
        <h3 className="label mb-2">Contradictions · {verified.length} verified</h3>
        {verified.length === 0 && (
          <p className="text-sm text-ink-2">
            None verified.{d.contradictions.length > 0 && ` ${d.contradictions.length} model claim(s) were discarded because their quotes did not appear in the documents.`}
          </p>
        )}
        {verified.map((c, i) => (
          <div key={i} className="mb-4">
            <p className="font-semibold">{c.topic}</p>
            <div className="mt-2 grid gap-3 md:grid-cols-2">
              {[
                [c.document_a, c.quote_a],
                [c.document_b, c.quote_b],
              ].map(([doc, q]) => (
                <blockquote key={doc} className="sheet border-l-4 border-l-caution p-3 text-sm">
                  <p>&ldquo;{q}&rdquo;</p>
                  <footer className="mt-2 font-mono text-[11px] text-ink-2">— {doc}</footer>
                </blockquote>
              ))}
            </div>
            <p className="mt-1 text-sm text-ink-2">{c.explanation}</p>
          </div>
        ))}
      </section>

      {(d.capabilities.length > 0 || d.live_data.length > 0) && (
        <section>
          <h3 className="label mb-2">Capabilities and live data</h3>
          <ul className="space-y-1 text-sm">
            {[...d.capabilities.map((c) => ({ id: c.id, t: c.capability, s: c.status, d: c.detail })), ...d.live_data.map((l) => ({ id: l.id, t: l.need, s: l.status, d: l.detail }))].map((x) => (
              <li key={x.id}>
                <span className="font-mono text-[11px] text-ink-2">{x.id}</span> {x.t}: <span className="font-mono text-xs uppercase">{x.s}</span> <span className="text-ink-2">({x.d})</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="grid gap-6 md:grid-cols-2">
        <div>
          <h3 className="label mb-2">Risks</h3>
          {d.injection_flags.length === 0 ? (
            <p className="text-sm text-ink-2">No instruction-like text detected in the documents.</p>
          ) : (
            <ul className="space-y-1 text-sm">
              {d.injection_flags.map((f, i) => (
                <li key={i}>
                  Instruction-like text in <span className="font-semibold">{f.document}</span>: <span className="font-mono text-xs">{f.matches.join(", ")}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div>
          <h3 className="label mb-2">Changes made to requirements</h3>
          {d.changes.length === 0 ? <p className="text-sm text-ink-2">None.</p> : <ul className="list-disc space-y-1 pl-4 text-sm">{d.changes.map((c, i) => <li key={i}>{c}</li>)}</ul>}
        </div>
      </section>
    </div>
  );
}
