"""Typed Pydantic v2 contracts and Universal Provenance Envelopes for Apriori API."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

ProvenanceTag = Literal[
    "real_post_data",
    "trained_model_pred",
    "simulated_price",
    "user_override",
    "statutory_estimate",
]

RiskPosture = Literal["protect_floor", "balanced", "chase_upside"]
PricingRegime = Literal["linear_followers", "sublinear_f075", "views_cpm"]
FirewallVerdict = Literal["PASS", "REJECTED_FALLBACK", "BYPASSED"]


class ProvenanceNumber(BaseModel):
    value: float
    unit: str = ""
    provenance: ProvenanceTag
    note: str | None = None


class AgentToggles(BaseModel):
    enable_trend_scout: bool = True
    enable_influencer_intel: bool = True
    enable_campaign_auditor: bool = True


class SabotageConfig(BaseModel):
    inject_viral_30x: bool = False
    inject_agency_inflation_pct: float = 0.0
    force_degraded_llm: bool = False
    bypass_cache: bool = False


class PlanConstraints(BaseModel):
    brief_text: str = Field(..., min_length=3, max_length=2000)
    budget_inr: int = Field(1_000_000, ge=0, le=500_000_000)
    vertical: str | None = None
    verticals: list[str] = Field(default_factory=list)
    target_format: Literal["any", "short", "long"] = "any"
    risk_posture: RiskPosture = "balanced"
    max_creator_share: float = Field(0.30, ge=0.05, le=1.0)
    pricing_regime: PricingRegime = "sublinear_f075"
    reserve_rising_slot: bool = False
    pinned_creators: list[str] = Field(default_factory=list)
    excluded_creators: list[str] = Field(default_factory=list)
    pilot_approved_creators: list[str] = Field(default_factory=list)
    quotes_only: bool = False
    price_overrides_inr: dict[str, Annotated[int, Field(ge=1000, le=100000000, strict=True)]] = Field(default_factory=dict, max_length=500)
    previous_slate: list[str] = Field(default_factory=list)
    brand_name: str = "Apriori Demo Brand"
    budget_id: str = "BUDGET-DEMO-10L"
    agent_toggles: AgentToggles = Field(default_factory=AgentToggles)
    sabotage: SabotageConfig = Field(default_factory=SabotageConfig)


class PlanRequest(BaseModel):
    constraints: PlanConstraints
    parent_revision_id: str | None = None


class ReoptimizeRequest(BaseModel):
    plan_id: str
    expected_version: int = 1
    command_text: str | None = None
    constraints_override: PlanConstraints | None = None


class CounterfactualRequest(BaseModel):
    plan_id: str | None = None
    candidate_creator_id: str
    constraints: PlanConstraints


class StressTestRequest(BaseModel):
    constraints: PlanConstraints
    scenario: Literal["cfo_cut_40pct", "top_creator_cancels", "agency_inflation_20pct"]


class ApproveRequest(BaseModel):
    plan_id: str
    expected_version: int
    budget_id: str = "BUDGET-DEMO-10L"
    approver_role: str = "Brand Manager"
    webhook_url: str | None = None
    whatsapp_recipient: str | None = None


class VerifyReceiptRequest(BaseModel):
    plan_hash: str
    allocated_inr: int
    budget_id: str
    receipt_hmac: str


class BrandMemoryCreate(BaseModel):
    brand_name: str = "Apriori Demo Brand"
    rule_type: Literal["rate_override", "risk_posture", "policy_cap", "post_mortem_lesson"]
    rule_key: str
    rule_value_json: dict[str, Any]


class AllocationRow(BaseModel):
    creator_alias_id: str
    vertical: str
    format_type: str
    posts: int
    unit_fee_inr: int
    total_fee_inr: int
    fee_provenance: ProvenanceTag
    walk_away_price_inr: int
    walk_away_breached: bool
    usual_median_views: float
    pred_views_q10: float
    pred_views_q50: float
    pred_views_q90: float
    package_views_q10: float
    package_views_q50: float
    package_views_q90: float
    lift_vs_usual_pct: float
    support_badge: Literal["high_support", "shrunk_prior", "extrapolated_format"]
    n_format_posts_prior: int
    eb_weight: float
    trend_state: str
    m_trend: float
    audit_state: str
    gamma_audit: float
    likes_per_comment_mad_z: float
    sponsor_density_60d: float
    organic_niche_mentions_180d: int
    is_pilot_capped: bool
    is_pinned: bool
    is_rising_creator: bool = False
    reason_codes: list[dict[str, Any]] = Field(default_factory=list)
    causal_rationale: str
    counter_offer_brief: str


class TribunalRuling(BaseModel):
    creator_alias_id: str
    conflict_code: Literal[
        "TREND_VS_AUDIT_SPIKE",
        "AUDIT_RATIO_REVIEW",
        "AD_SATURATION_CAUTION",
        "CREATIVE_FIT_MISMATCH",
    ]
    severity: Literal["high", "medium"]
    trend_signal: str
    auditor_signal: str
    arbiter_policy: str
    pilot_scale_threshold: str | None = None
    runner_up_creator_id: str | None = None
    runner_up_delta_views: float | None = None
    runner_up_delta_inr: int | None = None
    human_verification_step: str


class EfficiencyKneePoint(BaseModel):
    budget_inr: int
    allocated_inr: int
    expected_views_q50: float
    floor_views_q10: float
    creators_backed: int
    marginal_views_per_lakh: float
    is_knee: bool = False


class SwapReceiptDiff(BaseModel):
    candidate_creator_id: str
    feasible: bool
    summary_line: str
    delta_median_views: float
    delta_floor_views_pct: float
    delta_spend_inr: int
    displaced_creators: list[str]
    binding_constraint: str


class PlanArtifact(BaseModel):
    plan_id: str
    parent_revision_id: str | None = None
    version: int = 1
    status: str = "DRAFT"
    request_id: str
    mode: Literal["LIVE", "REPLAY", "DEGRADED_MODE"]
    infeasible_reason: str | None = None
    constraints: PlanConstraints
    allocated_inr: int
    unspent_inr: int
    total_views_q10: float
    total_views_q50: float
    total_views_q90: float
    crc_safe_floor_views: float
    allocations: list[AllocationRow]
    tribunal_rulings: list[TribunalRuling]
    efficiency_knee: list[EfficiencyKneePoint]
    knee_recommendation: str | None = None
    understanding: dict[str, Any] | None = None
    stated_assumptions: list[str] = Field(default_factory=list)
    parser_source: str = "explicit_form"
    assumption_pills: list[dict[str, Any]] = Field(default_factory=list)
    portfolio_simulation: dict[str, Any] = Field(default_factory=dict)
    regret_certificate_pct: float | None = None
    opportunity_cost: list[str]
    falsification_triggers: list[str]
    cfo_cashflow: dict[str, Any]
    compliance_addendum: dict[str, Any]
    executive_narration: str
    diff_from_parent: dict[str, Any] | None = None
    # Cryptographic & MLOps Audit Lineage
    dataset_sha256: str
    feature_schema_ver: str
    model_artifact_sha256: str
    plan_hash: str
    receipt_hmac: str | None = None
    prompt_hash: str | None = None
    model_id: str | None = None
    firewall_verdict: FirewallVerdict = "BYPASSED"
    fallback_reason: str | None = None
    timings_ms: dict[str, float] = Field(default_factory=dict)
