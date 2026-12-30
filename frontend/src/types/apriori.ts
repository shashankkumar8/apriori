export type ProvenanceTag =
  | "real_post_data"
  | "trained_model_pred"
  | "simulated_price"
  | "user_override"
  | "statutory_estimate";

export type RiskPosture = "protect_floor" | "balanced" | "chase_upside";
export type PricingRegime = "linear_followers" | "sublinear_f075" | "views_cpm";
export type FirewallVerdict = "PASS" | "REJECTED_FALLBACK" | "BYPASSED";

export interface AgentToggles {
  enable_trend_scout: boolean;
  enable_influencer_intel: boolean;
  enable_campaign_auditor: boolean;
}

export interface SabotageConfig {
  inject_viral_30x: boolean;
  inject_agency_inflation_pct: number;
  force_degraded_llm: boolean;
  bypass_cache: boolean;
}

export interface ReasonCode {
  feature: string;
  label: string;
  shap_log_lift: number;
  direction: "positive" | "negative";
}

export interface AssumptionPill {
  question?: string;
  label: string;
  patch: Partial<PlanConstraints>;
  plan_impact?: string;
}

export interface PortfolioSimulation {
  portfolio_views_q10?: number;
  portfolio_views_q50?: number;
  portfolio_views_q90?: number;
  portfolio_views_mean?: number;
  naive_sum_q10?: number;
  naive_sum_q90?: number;
  rho_shared?: number;
  n_sims?: number;
}

export interface PlanConstraints {
  brief_text: string;
  budget_inr: number;
  vertical: string | null;
  verticals: string[];
  target_format: "any" | "short" | "long";
  risk_posture: RiskPosture;
  max_creator_share: number;
  pricing_regime: PricingRegime;
  reserve_rising_slot: boolean;
  pinned_creators: string[];
  excluded_creators: string[];
  pilot_approved_creators: string[];
  quotes_only?: boolean;
  price_overrides_inr: Record<string, number>;
  previous_slate: string[];
  brand_name: string;
  budget_id: string;
  agent_toggles: AgentToggles;
  sabotage: SabotageConfig;
}

export interface AllocationRow {
  creator_alias_id: string;
  vertical: string;
  format_type: string;
  posts: number;
  unit_fee_inr: number;
  total_fee_inr: number;
  fee_provenance: ProvenanceTag;
  walk_away_price_inr: number;
  walk_away_breached: boolean;
  usual_median_views: number;
  pred_views_q10: number;
  pred_views_q50: number;
  pred_views_q90: number;
  package_views_q10: number;
  package_views_q50: number;
  package_views_q90: number;
  lift_vs_usual_pct: number;
  support_badge: "high_support" | "shrunk_prior" | "extrapolated_format";
  n_format_posts_prior: number;
  eb_weight: number;
  trend_state: string;
  m_trend: number;
  audit_state: string;
  gamma_audit: number;
  likes_per_comment_mad_z: number;
  sponsor_density_60d: number;
  organic_niche_mentions_180d: number;
  is_pilot_capped: boolean;
  is_pinned: boolean;
  is_rising_creator?: boolean;
  reason_codes?: ReasonCode[];
  causal_rationale: string;
  counter_offer_brief: string;
}

export interface TribunalRuling {
  creator_alias_id: string;
  conflict_code:
    | "TREND_VS_AUDIT_SPIKE"
    | "AUDIT_RATIO_REVIEW"
    | "AD_SATURATION_CAUTION"
    | "CREATIVE_FIT_MISMATCH";
  severity: "high" | "medium";
  trend_signal: string;
  auditor_signal: string;
  arbiter_policy: string;
  pilot_scale_threshold?: string | null;
  runner_up_creator_id: string | null;
  runner_up_delta_views: number | null;
  runner_up_delta_inr: number | null;
  human_verification_step: string;
}

export interface EfficiencyKneePoint {
  budget_inr: number;
  allocated_inr: number;
  expected_views_q50: number;
  floor_views_q10: number;
  creators_backed: number;
  marginal_views_per_lakh: number;
  is_knee: boolean;
}

export interface SwapReceiptDiff {
  candidate_creator_id: string;
  feasible: boolean;
  summary_line: string;
  delta_median_views: number;
  delta_floor_views_pct: number;
  delta_spend_inr: number;
  displaced_creators: string[];
  binding_constraint: string;
}

export interface CfoLineItem {
  creator_alias_id: string;
  base_fee_inr: number;
  gst_18_inr: number;
  gross_invoice_inr: number;
  tds_rate_pct: number;
  tds_deducted_inr: number;
  net_bank_payout_inr: number;
  statutory_clause: string;
}

export interface CfoCashflow {
  fiscal_year: string;
  tds_category: string;
  gst_registered: boolean;
  total_base_creator_fees_inr: number;
  total_gst_18_inr: number;
  total_gross_invoices_inr: number;
  total_tds_payable_govt_inr: number;
  total_net_creator_bank_transfer_inr: number;
  contingency_reserve_pct: number;
  contingency_reserve_inr: number;
  total_cfo_cashflow_requirement_inr: number;
  disclaimer: string;
  line_items: CfoLineItem[];
}

export interface AttributionLock {
  creator_alias_id: string;
  promo_code: string;
  utm_template: string;
  whitelisting_window_days: number;
  disclosure_mandate: string;
}

export interface AsciPreflightFinding {
  code: string;
  severity: "pass" | "info" | "warn" | "block";
  title: string;
  action: string;
}

export interface AsciPreflight {
  status: "CLEAR" | "REVIEW_REQUIRED" | "BLOCKED";
  findings: AsciPreflightFinding[];
  disclaimer: string;
  provenance?: string;
}

export interface ComplianceAddendum {
  asci_required_labels: string[];
  claim_guardrails: string[];
  attribution_locks: AttributionLock[];
  asci_preflight?: AsciPreflight;
}

export interface PlanDiff {
  added: string[];
  removed: string[];
  resized: Array<{
    creator_alias_id: string;
    prev_posts: number;
    new_posts: number;
    delta_inr: number;
  }>;
}

export interface BriefUnderstanding {
  source: string;
  assumptions: string[];
  avoid: string[];
  risk_stated?: boolean;
  question: null | {
    text: string;
    why: string;
    options: Array<{ label: string; patch: Partial<PlanConstraints> }>;
  };
}

export interface PlanArtifact {
  plan_id: string;
  parent_revision_id: string | null;
  version: number;
  understanding?: BriefUnderstanding | null;
  status: string;
  request_id: string;
  mode: "LIVE" | "REPLAY" | "DEGRADED_MODE";
  infeasible_reason: string | null;
  constraints: PlanConstraints;
  allocated_inr: number;
  unspent_inr: number;
  total_views_q10: number;
  total_views_q50: number;
  total_views_q90: number;
  crc_safe_floor_views: number;
  allocations: AllocationRow[];
  tribunal_rulings: TribunalRuling[];
  efficiency_knee: EfficiencyKneePoint[];
  knee_recommendation: string | null;
  stated_assumptions?: string[];
  parser_source?: string;
  assumption_pills: AssumptionPill[];
  portfolio_simulation?: PortfolioSimulation;
  regret_certificate_pct?: number | null;
  opportunity_cost: string[];
  falsification_triggers: string[];
  cfo_cashflow: CfoCashflow;
  compliance_addendum: ComplianceAddendum;
  executive_narration: string;
  diff_from_parent: PlanDiff | null;
  dataset_sha256: string;
  feature_schema_ver: string;
  model_artifact_sha256: string;
  plan_hash: string;
  receipt_hmac: string | null;
  prompt_hash: string | null;
  model_id: string | null;
  firewall_verdict: FirewallVerdict;
  fallback_reason: string | null;
  timings_ms: Record<string, number>;
}

export interface StressTestResponse {
  scenario: string;
  label: string;
  feasible: boolean;
  infeasible_reason: string | null;
  shocked_allocated_inr: number;
  shocked_expected_views_q50: number;
  delta_views_pct: number;
  creators_backed: number;
  allocations: AllocationRow[];
}

export interface ApprovalResponse {
  plan_id: string;
  version: number;
  status: string;
  allocated_inr: number;
  remaining_inr: number;
  plan_hash: string;
  receipt_hmac: string;
  outbox_event_id: string;
}

export interface RevealOutcomesResponse {
  plan_id: string;
  test_window: string;
  creators_graded: number;
  band_hit_rate: number;
  total_predicted_median_views: number;
  total_realized_views: number;
  check_4_benchmark_regimes: Record<
    string,
    {
      budget_inr: number;
      oracle_hindsight_views: number;
      apriori_realized_views: number;
      most_followed_realized_views: number;
      apriori_lift_vs_most_followed_pct: number;
      apriori_decision_regret_pct: number;
      most_followed_decision_regret_pct: number;
    }
  >;
  graded_creators: Array<{
    creator_alias_id: string;
    posts: number;
    pred_q10: number;
    pred_q50: number;
    pred_q90: number;
    realized_mean_views: number;
    n_unseen_test_posts: number;
    inside_80pct_band: boolean;
    provenance: string;
  }>;
}

export interface BrandMemoryItem {
  memory_id: string;
  rule_type: "rate_override" | "risk_posture" | "policy_cap" | "post_mortem_lesson";
  rule_key: string;
  rule_value_json: Record<string, unknown>;
  created_at: string;
}

export interface TraceEvent {
  request_id: string;
  stage: string;
  ms?: number;
  detail?: string;
}
