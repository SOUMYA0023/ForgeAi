export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  code: string;
  details: unknown;
  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

const ACCESS_KEY = "forge.access_code";

export function getAccessCode(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.sessionStorage.getItem(ACCESS_KEY);
  } catch {
    return null;
  }
}

export function setAccessCode(code: string | null) {
  try {
    if (code) window.sessionStorage.setItem(ACCESS_KEY, code);
    else window.sessionStorage.removeItem(ACCESS_KEY);
  } catch {
    /* storage unavailable: code lives only for this page */
  }
}

export async function api<T = unknown>(path: string, init: RequestInit & { auth?: boolean } = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.auth) {
    const code = getAccessCode();
    if (code) headers.set("X-Forge-Access-Code", code);
  }
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { ...init, headers, cache: "no-store" });
  } catch {
    throw new ApiError(0, "network", "Cannot reach the ForgeAI backend. It may be waking up; try again in a few seconds.");
  }
  if (!res.ok) {
    let body: { error?: { code?: string; message?: string; details?: unknown } } = {};
    try {
      body = await res.json();
    } catch {
      /* non-JSON error */
    }
    throw new ApiError(res.status, body.error?.code || "http_error", body.error?.message || `Request failed (${res.status})`, body.error?.details);
  }
  return (await res.json()) as T;
}

// ---- Types mirrored from the backend ----
export type Status = "queued" | "running" | "needs_input" | "completed" | "failed" | "skipped" | "pending" | "retrying";

export interface StageInfo {
  name: string;
  label: string;
  status: Status;
  attempt: number;
  started_at: string | null;
  finished_at: string | null;
  duration_s: number | null;
  error: string | null;
}

export interface BuildSummary {
  id: string;
  serial: string;
  status: Status;
  current_stage: string | null;
  brief: string;
  unattended: boolean;
  readiness: string | null;
  final_score: number | null;
  is_demo: boolean;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  agent: { id: string; name: string; version: number } | null;
  models: { agent_model?: string; judge_model?: string; llm_base_url?: string };
}

export interface BuildDetail extends BuildSummary {
  stages: StageInfo[];
  documents: { id: string; filename: string; bytes: number; status: string; error: string | null; pages: number | null; title: string; chunks: number }[];
  artifacts: string[];
  queue_position: number | null;
  intake_deadline: string | null;
  checkpoint: string | null;
  budget_final: { calls: number; max_calls: number; tokens: number; minutes: number; exhausted_reason: string | null } | null;
  rejected_uploads: string[];
}

export interface BuildEvent {
  id: number;
  ts: string;
  stage: string | null;
  level: "info" | "warning" | "error";
  kind: string;
  message: string;
  payload: Record<string, unknown>;
}

export interface Scores {
  total: number;
  passed: number;
  pass_rate: number | null;
  not_run: number;
  by_category: Record<string, { total: number; passed: number; pass_rate: number | null }>;
  by_split: Record<string, { total: number; passed: number; pass_rate: number | null }>;
  by_subtype: Record<string, { total: number; passed: number }>;
  fact_recall: number | null;
  citation_precision: number | null;
  groundedness_rate: number | null;
  refusal_accuracy: number | null;
  false_refusal_rate: number | null;
  failure_categories: Record<string, number>;
}

export interface EvalRunInfo {
  id: string;
  label: string;
  agent_version: number;
  scores: Scores;
  calibration: { passed?: boolean; low_confidence?: boolean; controls?: { control: string; correct: boolean; judge_status: string }[]; error?: string };
  created_at: string;
  cells: { case_id: string; passed: boolean; failure_category: string | null }[];
}

export interface EvalCase {
  case_id: string;
  category: "answerable" | "refusal" | "edge";
  subtype: string | null;
  split: "dev" | "holdout";
  question: string;
  expected_behavior: string;
  key_facts: string[];
  expected_document_names: string[];
  supporting_quotes: { document_id: string; chunk_id: string; quote: string }[];
  readings?: string[];
  false_premise?: string;
}

export interface Citation {
  document: string;
  chunk_id: string;
  page_or_rows: string | null;
  source?: string | null;
}

export interface ToolCall {
  tool: string;
  ok: boolean;
  input: Record<string, unknown>;
  output: unknown;
  error: string | null;
  ms: number;
}

export interface AgentResponse {
  answer: string;
  citations: Citation[];
  refused: boolean;
  refusal_reason: string | null;
  needs_clarification: boolean;
  tool_calls: ToolCall[];
}

export interface AgentListItem {
  id: string;
  name: string;
  description: string;
  created_at: string;
  version: number;
  readiness: string | null;
  score: number | null;
  build_id: string;
  serial: string;
  build_status: Status;
  is_demo: boolean;
  documents: number;
  tools: string[];
}

export interface ArtifactResp<T = unknown> {
  kind: string;
  version: number;
  json: T;
  text: string | null;
}
