"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { api, API_URL, type AgentListItem } from "@/lib/api";
import { pct, shortDate, stampFor } from "@/lib/format";
import { Stamp } from "@/components/Stamp";

export default function Library() {
  const q = useQuery({ queryKey: ["agents"], queryFn: () => api<AgentListItem[]>("/api/v1/agents") });
  return (
    <div className="space-y-6">
      <div>
        <p className="label">Library</p>
        <h1 className="font-display mt-1 text-3xl font-extrabold uppercase">Agents on file</h1>
      </div>
      {q.isLoading && <p className="font-mono text-sm text-ink-2">Loading…</p>}
      {q.isError && <p className="font-mono text-sm text-fail">{(q.error as Error).message}</p>}
      {q.data && q.data.length === 0 && (
        <div className="sheet p-6 text-sm">
          No agents yet. <Link href="/new" className="underline">Start a work order</Link> to build one.
        </div>
      )}
      {q.data && q.data.length > 0 && (
        <table className="w-full border-collapse text-sm">
          <thead className="hidden md:table-header-group">
            <tr className="border-b-2 border-ink text-left">
              {["Agent", "Created", "Version", "Readiness", "Score", "Docs / tools", ""].map((h) => (
                <th key={h} className="label px-2 py-2">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {q.data.map((a) => {
              const st = stampFor(a.build_status, a.readiness);
              const done = a.build_status === "completed";
              return (
                <tr key={a.id} className="block border-b border-rule py-3 md:table-row md:py-0">
                  <td className="block px-2 py-1 md:table-cell md:py-3">
                    <p className="font-semibold">{a.name}</p>
                    <p className="line-clamp-2 max-w-md text-xs text-ink-2">{a.description}</p>
                    <p className="font-mono text-[10px] text-ink-2">
                      {a.serial}
                      {a.is_demo && " · DEMO"}
                    </p>
                  </td>
                  <td className="block px-2 py-1 font-mono text-xs md:table-cell">{shortDate(a.created_at)}</td>
                  <td className="block px-2 py-1 font-mono text-xs md:table-cell">v{a.version}</td>
                  <td className="block px-2 py-1 md:table-cell">
                    <Stamp kind={st.kind} text={st.text} size="sm" />
                  </td>
                  <td className="block px-2 py-1 font-mono tabular md:table-cell">{a.score !== null ? pct(a.score, 1) : "-"}</td>
                  <td className="block px-2 py-1 font-mono text-xs md:table-cell">
                    {a.documents} docs · {a.tools.length ? a.tools.join(", ") : "no tools"}
                  </td>
                  <td className="block space-x-3 whitespace-nowrap px-2 py-1 font-mono text-xs md:table-cell">
                    <Link href={`/builds/${a.build_id}`} className="underline">
                      open
                    </Link>
                    {done && (
                      <Link href={`/agents/${a.id}/chat`} className="underline">
                        chat
                      </Link>
                    )}
                    {done && (
                      <Link href={`/builds/${a.build_id}#report`} className="underline">
                        report
                      </Link>
                    )}
                    {done && (
                      <a href={`${API_URL}/api/v1/builds/${a.build_id}/export.zip`} className="underline">
                        download
                      </a>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </div>
  );
}
