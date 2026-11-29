import type { StageInfo, Status } from "./api";

export const STATIONS = [
  { key: "ingest", label: "Ingest", stages: ["ingest"] },
  { key: "intake", label: "Intake", stages: ["intake"] },
  { key: "requirements", label: "Requirements", stages: ["requirements"] },
  { key: "groundability", label: "Groundability", stages: ["groundability"] },
  { key: "generate", label: "Generate", stages: ["generate_agent", "validate_agent"] },
  { key: "evals", label: "Evals", stages: ["generate_evals", "validate_evals", "evaluate_initial"] },
  { key: "optimise", label: "Optimise", stages: ["optimize", "evaluate_final"] },
  { key: "report", label: "Report", stages: ["runtime_smoke", "report"] },
] as const;

export type StationKey = (typeof STATIONS)[number]["key"];

export interface StationState {
  key: StationKey;
  label: string;
  status: Status;
  duration_s: number | null;
  error: string | null;
  failedStage: string | null;
}

export function stationStates(stages: StageInfo[] | undefined): StationState[] {
  const by = new Map((stages || []).map((s) => [s.name, s]));
  return STATIONS.map((st) => {
    const ss = st.stages.map((n) => by.get(n)).filter(Boolean) as StageInfo[];
    const statuses = ss.map((s) => s.status);
    let status: Status = "pending";
    if (statuses.includes("failed")) status = "failed";
    else if (statuses.includes("needs_input")) status = "needs_input";
    else if (statuses.includes("running") || statuses.includes("retrying")) status = "running";
    else if (ss.length === st.stages.length && statuses.every((x) => x === "completed")) status = "completed";
    else if (statuses.some((x) => x === "completed")) status = "running";
    const dur = ss.reduce((a, s) => a + (s.duration_s || 0), 0);
    const failed = ss.find((s) => s.status === "failed");
    return { key: st.key, label: st.label, status, duration_s: dur > 0 ? dur : null, error: failed?.error || null, failedStage: failed?.name || null };
  });
}

export function stationOfStage(stage: string | null | undefined): number {
  if (!stage) return -1;
  return STATIONS.findIndex((s) => (s.stages as readonly string[]).includes(stage));
}
