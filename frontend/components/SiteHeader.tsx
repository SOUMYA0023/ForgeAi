"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { API_URL } from "@/lib/api";
import { ThemeToggle } from "./ThemeToggle";

interface Ready {
  ok: boolean;
  checks: Record<string, { ok: boolean; detail: string }>;
  models: { agent: string; judge: string; provider: string };
}

export function useReadiness() {
  // /health/ready answers 503 with the same JSON body when a check fails; read it either way
  return useQuery({
    queryKey: ["ready"],
    queryFn: async () => {
      const r = await fetch(`${API_URL}/health/ready`, { cache: "no-store" });
      return (await r.json()) as Ready;
    },
    refetchInterval: 30_000,
    retry: 0,
  });
}

const NAV = [
  { href: "/", label: "Line" },
  { href: "/new", label: "New order" },
  { href: "/agents", label: "Library" },
];

export function SiteHeader() {
  const path = usePathname();
  const ready = useReadiness();
  const ok = ready.data?.ok;
  const dbOk = ready.data?.checks?.database?.ok;
  return (
    <header className="no-print border-b-2 border-ink bg-paper/95">
      <div className="mx-auto flex max-w-page flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3 md:px-8">
        <Link href="/" className="flex items-baseline gap-2" aria-label="ForgeAI home">
          <span className="font-display text-xl font-extrabold uppercase leading-none tracking-tight">Forge</span>
          <span className="font-mono text-xs text-ink-2">AI / agent works</span>
        </Link>
        <nav aria-label="Primary" className="flex items-center gap-1">
          {NAV.map((n) => {
            const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
            return (
              <Link
                key={n.href}
                href={n.href}
                aria-current={active ? "page" : undefined}
                className={`px-2 py-1 font-display text-xs font-bold uppercase tracking-label ${active ? "text-ink underline decoration-signal decoration-[3px] underline-offset-[6px]" : "text-ink-2 hover:text-ink"}`}
              >
                {n.label}
              </Link>
            );
          })}
        </nav>
        <div className="ml-auto flex items-center gap-4">
          <div className="flex items-center gap-2 font-mono text-[11px] text-ink-2" title={ready.data ? Object.entries(ready.data.checks).map(([k, v]) => `${k}: ${v.detail}`).join("\n") : "checking backend"}>
            <span
              aria-hidden
              className={`inline-block h-2 w-2 ${ready.isLoading ? "bg-rule" : ok ? "bg-pass" : dbOk ? "bg-caution" : "bg-fail"}`}
            />
            <span>
              {ready.isLoading
                ? "checking backend"
                : ready.isError
                  ? "backend unreachable"
                  : ok
                    ? `line ready · ${ready.data?.models.agent}`
                    : `degraded: ${Object.entries(ready.data?.checks || {})
                        .filter(([, v]) => !v.ok)
                        .map(([k]) => k)
                        .join(", ")}`}
            </span>
          </div>
          <ThemeToggle />
        </div>
      </div>
    </header>
  );
}
