"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { api, type BuildSummary } from "@/lib/api";
import { pct, shortDate, stampFor } from "@/lib/format";
import { stationOfStage } from "@/lib/stations";
import { AssemblyLine } from "@/components/AssemblyLine";
import { Stamp } from "@/components/Stamp";

export default function Home() {
  const builds = useQuery({ queryKey: ["builds"], queryFn: () => api<BuildSummary[]>("/api/v1/builds"), refetchInterval: 10_000 });
  const live = builds.data?.find((b) => b.status === "running");
  return (
    <div className="space-y-10">
      <section className="grid gap-6 lg:grid-cols-12">
        <div className="lg:col-span-5">
          <p className="label">Work order system · v0.1</p>
          <h1 className="font-display mt-2 text-4xl font-extrabold uppercase leading-[0.95] md:text-5xl">
            Brief in.
            <br />
            Tested agent out.
          </h1>
          <p className="mt-4 max-w-md text-[15px] leading-relaxed text-ink-2">
            ForgeAI reads your brief and documents, writes a grounded agent, generates its own exam, grades it with checks that
            assume the model is lying, patches what fails, and hands back an honest report.
          </p>
          <div className="mt-6 flex flex-wrap gap-3">
            <Link href="/new" className="btn-primary">
              Start a work order
            </Link>
            <Link href="/agents" className="btn-ghost">
              Agent library
            </Link>
          </div>
        </div>
        <div className="sheet relative lg:col-span-7">
          <div className="flex items-center justify-between border-b border-rule px-3 py-2">
            <span className="label">{live ? `Live: ${live.serial}` : "The line"}</span>
            {live ? (
              <Link href={`/builds/${live.id}`} className="font-mono text-[11px] underline">
                watch {live.serial}
              </Link>
            ) : (
              <span className="font-mono text-[11px] text-ink-2">illustration · no build running</span>
            )}
          </div>
          <div className="px-2 pb-2">
            <AssemblyLine
              idle={!live}
              active={live ? stationOfStage(live.current_stage) : 0}
              docCount={live ? 3 : 3}
              tiles={[]}
              iterations={0}
              height={250}
              caption={live ? "Driven by the live build's stage events" : "Illustration of the 8 stations every work order passes through"}
            />
          </div>
        </div>
      </section>

      <section aria-labelledby="recent">
        <div className="rule-2 flex items-baseline justify-between pt-3">
          <h2 id="recent" className="font-display text-base font-extrabold uppercase tracking-label">
            Recent work orders
          </h2>
          <span className="font-mono text-[11px] text-ink-2">{builds.data ? `${builds.data.length} on file` : ""}</span>
        </div>
        {builds.isLoading && <p className="mt-4 font-mono text-sm text-ink-2">Loading work orders…</p>}
        {builds.isError && <p className="mt-4 font-mono text-sm text-fail">{(builds.error as Error).message}</p>}
        {builds.data && builds.data.length === 0 && (
          <div className="sheet mt-4 p-6">
            <p className="font-display text-lg font-bold uppercase">No work orders yet</p>
            <p className="mt-2 max-w-xl text-sm text-ink-2">
              Start one with your own brief and documents, or load one of the demo briefs (a staff policy assistant or a parts-ordering
              assistant) as a prefilled order.
            </p>
            <div className="mt-4 flex gap-3">
              <Link href="/new" className="btn-primary">
                Start a work order
              </Link>
              <Link href="/new?demo=1" className="btn-ghost">
                Load a demo brief
              </Link>
            </div>
          </div>
        )}
        {builds.data && builds.data.length > 0 && (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full border-collapse text-sm">
              <thead className="hidden md:table-header-group">
                <tr className="border-b-2 border-ink text-left">
                  {["Serial", "Agent", "Status", "Final score", "Date"].map((h) => (
                    <th key={h} className="label px-2 py-2 font-bold">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {builds.data.map((b) => {
                  const st = stampFor(b.status, b.readiness);
                  return (
                    <tr key={b.id} className="block border-b border-rule py-2 md:table-row md:py-0">
                      <td className="block px-2 py-1 md:table-cell md:py-3">
                        <Link href={`/builds/${b.id}`} className="font-mono font-bold underline decoration-rule underline-offset-4 hover:decoration-signal">
                          {b.serial}
                        </Link>
                        {b.is_demo && <span className="ml-2 font-mono text-[10px] text-ink-2">DEMO</span>}
                      </td>
                      <td className="block px-2 py-1 md:table-cell">
                        <div className="font-medium">{b.agent?.name || <span className="text-ink-2">not generated yet</span>}</div>
                        <div className="line-clamp-1 max-w-md text-xs text-ink-2">{b.brief}</div>
                      </td>
                      <td className="block px-2 py-1 md:table-cell">
                        <Stamp kind={st.kind} text={st.text} size="sm" />
                      </td>
                      <td className="block px-2 py-1 font-mono tabular md:table-cell">{b.final_score !== null ? pct(b.final_score, 1) : "-"}</td>
                      <td className="block px-2 py-1 font-mono text-xs text-ink-2 md:table-cell">{shortDate(b.created_at)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
