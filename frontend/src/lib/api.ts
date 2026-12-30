import type {
  ApprovalResponse,
  BrandMemoryItem,
  PlanArtifact,
  PlanConstraints,
  RevealOutcomesResponse,
  StressTestResponse,
  SwapReceiptDiff,
  TraceEvent,
} from "../types/apriori";
import { isAbortError, nextAbortSignal } from "./requestGuard";

export { isAbortError };

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

function makeIdempotencyKey(prefix: string): string {
  const rand = Math.random().toString(36).slice(2, 10);
  return `${prefix}-${Date.now()}-${rand}`;
}

export function formatInr(amount: number): string {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(Math.round(amount));
}

export function formatViews(views: number): string {
  if (views >= 1_000_000) return `${(views / 1_000_000).toFixed(2)}M`;
  if (views >= 1_000) return `${(views / 1_000).toFixed(1)}K`;
  return `${Math.round(views)}`;
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const errBody = await res.json();
      if (errBody?.detail) detail = String(errBody.detail);
    } catch {
      // keep status text
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export async function createPlan(
  constraints: PlanConstraints,
  parentRevisionId: string | null = null,
  cancel?: AbortSignal
): Promise<{ plan: PlanArtifact; cacheHeader: string; modeHeader: string }> {
  const signal = cancel ?? nextAbortSignal("plan");
  const res = await fetch(`${API_BASE}/api/plan`, {
    method: "POST",
    signal,
    headers: {
      "Content-Type": "application/json",
      "Idempotency-Key": makeIdempotencyKey("plan"),
    },
    body: JSON.stringify({ constraints, parent_revision_id: parentRevisionId }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err?.detail || `HTTP ${res.status}`);
  }
  const plan = (await res.json()) as PlanArtifact;
  return {
    plan,
    cacheHeader: res.headers.get("X-Apriori-Cache") || "MISS",
    modeHeader: res.headers.get("X-Apriori-Mode") || plan.mode,
  };
}

export async function reoptimizePlan(
  planId: string,
  expectedVersion: number,
  payload: { command_text?: string; constraints_override?: PlanConstraints }
): Promise<PlanArtifact | { type: "counterfactual"; swap_receipt: SwapReceiptDiff }> {
  const signal = nextAbortSignal("plan");
  return apiFetch("/api/plan/reoptimize", {
    method: "POST",
    signal,
    headers: { "Idempotency-Key": makeIdempotencyKey("reopt") },
    body: JSON.stringify({
      plan_id: planId,
      expected_version: expectedVersion,
      ...payload,
    }),
  });
}

export async function runCounterfactual(
  candidateCreatorId: string,
  constraints: PlanConstraints,
  planId?: string
): Promise<SwapReceiptDiff> {
  return apiFetch("/api/plan/counterfactual", {
    method: "POST",
    body: JSON.stringify({
      plan_id: planId || null,
      candidate_creator_id: candidateCreatorId,
      constraints,
    }),
  });
}

export async function runStressTest(
  constraints: PlanConstraints,
  scenario: "cfo_cut_40pct" | "top_creator_cancels" | "agency_inflation_20pct"
): Promise<StressTestResponse> {
  return apiFetch("/api/plan/stress-test", {
    method: "POST",
    body: JSON.stringify({ constraints, scenario }),
  });
}

export async function approvePlan(
  planId: string,
  expectedVersion: number,
  budgetId: string
): Promise<ApprovalResponse> {
  return apiFetch("/api/plan/approve", {
    method: "POST",
    headers: { "Idempotency-Key": makeIdempotencyKey("approve") },
    body: JSON.stringify({
      plan_id: planId,
      expected_version: expectedVersion,
      budget_id: budgetId,
      approver_role: "Brand Manager",
    }),
  });
}

export async function undoPlan(planId: string): Promise<PlanArtifact> {
  return apiFetch(`/api/plan/undo?plan_id=${encodeURIComponent(planId)}`, {
    method: "POST",
  });
}

export async function revealOutcomes(planId: string): Promise<RevealOutcomesResponse> {
  return apiFetch(`/api/plan/reveal-outcomes/${encodeURIComponent(planId)}`);
}

export function getCsvExportUrl(planId: string): string {
  return `${API_BASE}/api/plan/export-csv/${encodeURIComponent(planId)}`;
}

export async function fetchBrandMemory(brandName = "Apriori Demo Brand"): Promise<BrandMemoryItem[]> {
  return apiFetch(`/api/brand-memory?brand_name=${encodeURIComponent(brandName)}`);
}

export async function saveBrandMemory(payload: {
  brand_name: string;
  rule_type: "rate_override" | "risk_posture" | "policy_cap" | "post_mortem_lesson";
  rule_key: string;
  rule_value_json: Record<string, unknown>;
}): Promise<{ memory_id: string; status: string }> {
  return apiFetch("/api/brand-memory", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function fetchEvalReport(): Promise<Record<string, unknown>> {
  return apiFetch("/api/eval-report");
}

export async function fetchModelCard(): Promise<Record<string, unknown>> {
  return apiFetch("/api/trust/model-card");
}

export async function fetchDriftReport(): Promise<Record<string, unknown>> {
  return apiFetch("/api/trust/drift");
}

export async function verifyReceipt(payload: {
  plan_hash: string;
  allocated_inr: number;
  budget_id: string;
  receipt_hmac: string;
}): Promise<{ valid: boolean; verdict: string }> {
  return apiFetch("/api/trust/verify-receipt", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function simulateErasure(creatorAliasId: string): Promise<Record<string, unknown>> {
  return apiFetch(`/api/trust/erasure-sim?creator_alias_id=${encodeURIComponent(creatorAliasId)}`, {
    method: "POST",
  });
}

export function subscribeTraceStream(
  requestId: string,
  onEvent: (ev: TraceEvent) => void
): () => void {
  const es = new EventSource(`${API_BASE}/api/stream/${encodeURIComponent(requestId)}`);
  es.onmessage = (msg) => {
    try {
      const parsed = JSON.parse(msg.data) as TraceEvent;
      if (parsed.stage === "DONE") {
        es.close();
        return;
      }
      onEvent(parsed);
    } catch {
      // ignore malformed SSE chunk
    }
  };
  es.onerror = () => {
    es.close();
  };
  return () => es.close();
}

export const DEFAULT_CONSTRAINTS: PlanConstraints = {
  brief_text:
    "We are launching a sunscreen for college students and we have INR 10,00,000. Prioritize predictable reach and avoid risky profiles.",
  budget_inr: 1_000_000,
  vertical: "skincare_beauty",
  verticals: [],
  target_format: "any",
  risk_posture: "balanced",
  max_creator_share: 0.3,
  pricing_regime: "sublinear_f075",
  reserve_rising_slot: false,
  pinned_creators: [],
  excluded_creators: [],
  pilot_approved_creators: [],
  price_overrides_inr: {},
  previous_slate: [],
  brand_name: "Apriori Demo Brand",
  budget_id: "BUDGET-DEMO-10L",
  agent_toggles: {
    enable_trend_scout: true,
    enable_influencer_intel: true,
    enable_campaign_auditor: true,
  },
  sabotage: {
    inject_viral_30x: false,
    inject_agency_inflation_pct: 0,
    force_degraded_llm: false,
    bypass_cache: false,
  },
};
