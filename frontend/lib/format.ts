export function pct(x: number | null | undefined, digits = 0): string {
  if (x === null || x === undefined) return "n/a";
  return `${(x * 100).toFixed(digits)}%`;
}

export function dateTime(s: string | null | undefined): string {
  if (!s) return "-";
  const d = new Date(s);
  return d.toISOString().replace("T", " ").slice(0, 16) + "Z";
}

export function shortDate(s: string | null | undefined): string {
  if (!s) return "-";
  return new Date(s).toISOString().slice(0, 10);
}

export function duration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "";
  if (seconds < 60) return `${seconds.toFixed(seconds < 10 ? 1 : 0)}s`;
  const m = Math.floor(seconds / 60);
  return `${m}m${String(Math.round(seconds % 60)).padStart(2, "0")}s`;
}

export function bytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export type StampKind = "production" | "input" | "passed" | "limited" | "rejected" | "queued" | "failed";

export function stampFor(status: string, readiness: string | null): { kind: StampKind; text: string } {
  if (status === "completed") {
    if (readiness === "ready") return { kind: "passed", text: "PASSED QA" };
    if (readiness === "ready_with_limitations") return { kind: "limited", text: "READY WITH LIMITATIONS" };
    return { kind: "rejected", text: "REJECTED" };
  }
  if (status === "needs_input") return { kind: "input", text: "NEEDS INPUT" };
  if (status === "failed") return { kind: "failed", text: "LINE STOPPED" };
  if (status === "queued") return { kind: "queued", text: "QUEUED" };
  return { kind: "production", text: "IN PRODUCTION" };
}
