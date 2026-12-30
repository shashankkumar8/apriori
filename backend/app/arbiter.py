"""
Apriori L3 Exact Linearized MILP Arbitrator (`scipy.optimize.milp` / HiGHS).

Formulation (globally optimal for N~180 creators, k in {1,2,3}, |G|~30 sub-topic clusters):
  Variables:
    z_{i,k} in {0, 1}   : select k-post package for creator i (d_1=1.00, d_2=1.85, d_3=2.55)
    s_g >= 0            : continuous topic-concentration excess slack per cluster g

  Objective (maximize):
    sum_{i,k} u_{i,k} * z_{i,k} - rho * sum_g s_g      (rho > 0)

  Constraints:
    1. sum_k z_{i,k} <= 1                              (at most one package per creator)
    2. sum_{i,k} (k * c_i) * z_{i,k} <= B              (hard rupee budget)
    3. sum_k (k * c_i) * z_{i,k} <= theta_max * B      (single-creator exposure cap)
    4. sum_{i in g, k} (k * c_i) * z_{i,k} - s_g <= 0.35 * B   (exact piecewise-linear topic cap)
    5. Hard pins, exclusions, and Pilot-Cap (k <= 1, lambda=0, gamma=0.75) on TREND_VS_AUDIT_SPIKE.

Linearization Audit Note:
  Because rho > 0 and we maximize -rho * sum s_g, the piecewise-linear topic saturation penalty
  is convex/exact in MILP. Pairwise cross-creator audience overlap is intentionally not claimed
  as a quadratic MILP term.
"""

from __future__ import annotations

import copy
import math
from typing import Any

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from backend.app.schemas import (
    AllocationRow,
    EfficiencyKneePoint,
    PlanConstraints,
    SwapReceiptDiff,
    TribunalRuling,
)

DIMINISHING_RETURNS = {1: 1.00, 2: 1.85, 3: 2.55}
POSTURE_LAMBDA = {"protect_floor": 0.25, "balanced": 0.65, "chase_upside": 0.90}
SUPPORT_MULTIPLIER = {"high_support": 1.00, "shrunk_prior": 0.92, "extrapolated_format": 0.70}

CLINICAL_BRIEF_KEYWORDS = (
    "sunscreen",
    "spf",
    "dermat",
    "acne",
    "serum",
    "clinical",
    "protein",
    "supplement",
)


def _needs_educational_tone(brief_text: str) -> bool:
    low = (brief_text or "").lower()
    return any(kw in low for kw in CLINICAL_BRIEF_KEYWORDS)


def _select_unit_price(cand: dict[str, Any], constraints: PlanConstraints) -> tuple[int, str]:
    cid = cand["creator_alias_id"]
    if cid in constraints.price_overrides_inr:
        return max(1_000, int(constraints.price_overrides_inr[cid])), "user_override"

    col_map = {
        "linear_followers": "simulated_rate_linear_inr",
        "sublinear_f075": "simulated_rate_sublinear_inr",
        "views_cpm": "simulated_rate_cpm_inr",
    }
    base_price = int(
        cand.get(col_map[constraints.pricing_regime], cand.get("simulated_rate_sublinear_inr", 50_000))
    )
    infl = max(0.0, float(constraints.sabotage.inject_agency_inflation_pct))
    if infl > 0.0:
        base_price = int(round(base_price * (1.0 + infl / 100.0), -2))
    return max(1_000, base_price), "simulated_price"


def _safe_positive(value: Any, fallback: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return fallback
    return v if math.isfinite(v) and v > 0.0 else fallback


def _effective_candidate_signals(
    cand: dict[str, Any],
    constraints: PlanConstraints,
    force_unit_price: int | None = None,
) -> dict[str, Any]:
    """Computes effective utility components respecting Agent Ablation toggles & Sabotage flags."""
    toggles = constraints.agent_toggles
    cid = cand["creator_alias_id"]

    unit_fee, fee_prov = _select_unit_price(cand, constraints)
    base_col_map = {
        "linear_followers": "simulated_rate_linear_inr",
        "sublinear_f075": "simulated_rate_sublinear_inr",
        "views_cpm": "simulated_rate_cpm_inr",
    }
    base_simulated_fee = max(
        1_000,
        int(cand.get(base_col_map[constraints.pricing_regime], cand.get("simulated_rate_sublinear_inr", 50_000))),
    )
    if force_unit_price is not None:
        unit_fee = max(1_000, int(force_unit_price))

    usual = _safe_positive(cand.get("usual_median_views"), 10_000.0)
    if toggles.enable_influencer_intel:
        q10 = _safe_positive(cand.get("pred_views_q10"), usual * 0.6)
        q50 = max(q10, _safe_positive(cand.get("pred_views_q50"), usual))
        q90 = max(q50, _safe_positive(cand.get("pred_views_q90"), usual * 1.5))
        support_badge = str(cand.get("support_badge", "high_support"))
    else:
        q10, q50, q90 = usual * 0.55, usual, usual * 1.65
        support_badge = "high_support"

    if constraints.sabotage.inject_viral_30x and cid == "CR-001":
        q90 = min(q90 * 30.0, usual * 12.0)

    if toggles.enable_trend_scout:
        m_trend = _safe_positive(cand.get("m_trend"), 1.0)
        trend_state = str(cand.get("trend_state", "Steady"))
    else:
        m_trend = 1.0
        trend_state = "Ablated (Off)"

    lift_val = round(float(cand.get("lift_vs_usual_pct", 0.0)), 1)
    if toggles.enable_campaign_auditor:
        gamma_audit = _safe_positive(cand.get("gamma_audit"), 1.0)
        audit_state = str(cand.get("audit_state", "Consistent Pattern"))
        raw_conflict_codes = list(cand.get("conflict_codes", []))
    else:
        gamma_audit = 1.0
        audit_state = "Ablated (Off)"
        raw_conflict_codes = []

    conflict_codes: list[str] = []
    positive_momentum = trend_state == "Accelerating"
    for code in raw_conflict_codes:
        if code in ("ENGAGEMENT_RATIO_SHIFT", "TREND_VS_AUDIT_SPIKE"):
            mapped = "TREND_VS_AUDIT_SPIKE" if positive_momentum else "AUDIT_RATIO_REVIEW"
            if mapped not in conflict_codes:
                conflict_codes.append(mapped)
        elif code not in conflict_codes:
            conflict_codes.append(code)

    if (
        toggles.enable_campaign_auditor
        and _needs_educational_tone(constraints.brief_text)
        and cand.get("dominant_tone") == "entertainment_skit"
        and "CREATIVE_FIT_MISMATCH" not in conflict_codes
    ):
        conflict_codes.append("CREATIVE_FIT_MISMATCH")
        gamma_audit = min(gamma_audit, 0.85)

    is_pilot_conflict = (
        toggles.enable_campaign_auditor
        and "TREND_VS_AUDIT_SPIKE" in conflict_codes
        and cid not in constraints.pilot_approved_creators
    )
    lam = 0.0 if is_pilot_conflict else POSTURE_LAMBDA[constraints.risk_posture]
    if is_pilot_conflict or ("AUDIT_RATIO_REVIEW" in conflict_codes):
        gamma_audit = min(gamma_audit, 0.75)

    phi_support = SUPPORT_MULTIPLIER.get(support_badge, 0.92)
    risk_adj_views = (lam * q50 + (1.0 - lam) * q10) * m_trend * gamma_audit * phi_support
    if not math.isfinite(risk_adj_views) or risk_adj_views < 0.0:
        risk_adj_views = 0.0

    max_k = 1 if is_pilot_conflict else 3
    return {
        "creator_alias_id": cid,
        "vertical": cand["vertical"],
        "format_type": cand["format_type"],
        "cluster_id": f"{cand['vertical']}:{cand['format_type']}",
        "unit_fee_inr": unit_fee,
        "base_simulated_fee": base_simulated_fee,
        "fee_provenance": fee_prov,
        "usual_median_views": usual,
        "q10": q10,
        "q50": q50,
        "q90": q90,
        "crc_safe_floor_views": _safe_positive(cand.get("crc_safe_floor_views"), q10 * 0.95),
        "risk_adj_views": risk_adj_views,
        "m_trend": m_trend,
        "trend_state": trend_state,
        "gamma_audit": gamma_audit,
        "audit_state": audit_state,
        "conflict_codes": conflict_codes,
        "is_pilot_capped": is_pilot_conflict,
        "max_k": max_k,
        "support_badge": support_badge,
        "n_format_posts_prior": int(cand.get("n_format_posts_prior", 0)),
        "eb_weight": float(cand.get("eb_weight", 0.5)),
        "lift_vs_usual_pct": lift_val,
        "likes_per_comment_mad_z": float(cand.get("likes_per_comment_mad_z", 0.0)),
        "sponsor_density_60d": float(cand.get("sponsor_density_60d", 0.0)),
        "organic_niche_mentions_180d": int(cand.get("organic_niche_mentions_180d", 0)),
        "is_rising_creator": bool(cand.get("is_rising_creator", False)),
        "reason_codes": list(cand.get("reason_codes", [])),
        "triggers": list(cand.get("triggers", [])),
        "verification_step": str(
            cand.get("verification_step", "Standard pre-publish ASCI checklist.")
        ),
        "dominant_tone": str(cand.get("dominant_tone", "educational_review")),
    }


def solve_milp_core(
    candidates: list[dict[str, Any]],
    constraints: PlanConstraints,
    force_include_id: str | None = None,
    override_prices: dict[str, int] | None = None,
) -> dict[str, Any]:
    """
    Runs the exact linearized MILP via scipy.optimize.milp (HiGHS).
    Returns selected packages, objective value, and infeasibility diagnostics cleanly.
    """
    budget = float(constraints.budget_inr)
    if budget <= 0 or not candidates:
        return {
            "feasible": False,
            "reason": "Budget is zero or no eligible creators matched filters.",
            "selected": [],
        }

    allowed_verticals = set(constraints.verticals) if constraints.verticals else None
    filtered = []
    for raw in candidates:
        if allowed_verticals is not None:
            if raw["vertical"] not in allowed_verticals:
                continue
        elif constraints.vertical and raw["vertical"] != constraints.vertical:
            continue
        if constraints.target_format != "any" and raw["format_type"] != constraints.target_format:
            continue
        cid = raw["creator_alias_id"]
        if constraints.quotes_only and cid not in constraints.price_overrides_inr:
            continue
        if cid in constraints.excluded_creators and cid != force_include_id:
            continue
        forced_p = override_prices.get(cid) if override_prices else None
        filtered.append(_effective_candidate_signals(raw, constraints, force_unit_price=forced_p))

    if not filtered:
        return {
            "feasible": False,
            "reason": "No quoted creators match. Check aliases and campaign filters." if constraints.quotes_only else "No creators remain after vertical/format/exclusion filters.",
            "selected": [],
        }

    min_fee = min(c["unit_fee_inr"] for c in filtered)
    if budget < min_fee:
        return {
            "feasible": False,
            "reason": (
                f"Budget INR {int(budget):,} is below the lowest single-post creator fee "
                f"(INR {min_fee:,})."
            ),
            "selected": [],
        }

    best_by_creator: dict[str, dict[str, Any]] = {}
    for eff in filtered:
        cid = eff["creator_alias_id"]
        ratio = eff["risk_adj_views"] / max(eff["unit_fee_inr"], 1)
        prev = best_by_creator.get(cid)
        if prev is None or ratio > (prev["risk_adj_views"] / max(prev["unit_fee_inr"], 1)):
            best_by_creator[cid] = eff

    pool = sorted(best_by_creator.values(), key=lambda x: x["creator_alias_id"])
    n = len(pool)
    clusters = sorted({c["cluster_id"] for c in pool})
    g_count = len(clusters)
    cluster_idx = {g: idx for idx, g in enumerate(clusters)}

    num_z = 3 * n
    total_vars = num_z + g_count

    prev_set = set(constraints.previous_slate)
    pin_set = set(constraints.pinned_creators)
    if force_include_id:
        pin_set.add(force_include_id)

    c_vec = np.zeros(total_vars, dtype=float)
    lb = np.zeros(total_vars, dtype=float)
    ub = np.zeros(total_vars, dtype=float)
    integrality = np.zeros(total_vars, dtype=int)

    vpr = [x["risk_adj_views"] / max(x["unit_fee_inr"], 1) for x in pool if x["risk_adj_views"] > 0]
    med_vpr = float(np.median(vpr)) if vpr else 0.1
    rho = 0.25 * med_vpr
    eps_keep = 0.015 * float(np.median([x["risk_adj_views"] for x in pool])) if pool else 0.0

    max_creator_budget = constraints.max_creator_share * budget

    for i, cand in enumerate(pool):
        fee = float(cand["unit_fee_inr"])
        for k_idx, k in enumerate((1, 2, 3)):
            var_i = 3 * i + k_idx
            integrality[var_i] = 1
            pkg_cost = k * fee
            allowed = (
                (k <= cand["max_k"])
                and (pkg_cost <= max_creator_budget or cand["creator_alias_id"] in pin_set)
                and (pkg_cost <= budget)
            )
            ub[var_i] = 1.0 if allowed else 0.0
            keep_bonus = eps_keep if cand["creator_alias_id"] in prev_set else 0.0
            utility = DIMINISHING_RETURNS[k] * cand["risk_adj_views"] + keep_bonus
            c_vec[var_i] = -utility

    for g_i in range(g_count):
        var_i = num_z + g_i
        integrality[var_i] = 0
        lb[var_i] = 0.0
        ub[var_i] = np.inf
        c_vec[var_i] = rho

    rows_a: list[np.ndarray] = []
    rows_lb: list[float] = []
    rows_ub: list[float] = []

    # 1. Single package per creator (and equality=1 if pinned)
    for i, cand in enumerate(pool):
        row = np.zeros(total_vars, dtype=float)
        row[3 * i : 3 * i + 3] = 1.0
        rows_a.append(row)
        if cand["creator_alias_id"] in pin_set:
            rows_lb.append(1.0)
            rows_ub.append(1.0)
        else:
            rows_lb.append(0.0)
            rows_ub.append(1.0)

    # 2. Hard total rupee budget
    b_row = np.zeros(total_vars, dtype=float)
    for i, cand in enumerate(pool):
        fee = float(cand["unit_fee_inr"])
        for k_idx, k in enumerate((1, 2, 3)):
            b_row[3 * i + k_idx] = k * fee
    rows_a.append(b_row)
    rows_lb.append(-np.inf)
    rows_ub.append(budget)

    # 3. Piecewise-linear topic saturation soft cap: sum_{i in g} k*c_i*z_{i,k} - s_g <= 0.35 * B
    if g_count >= 2:
        topic_cap = 0.35 * budget
        for g_name, g_i in cluster_idx.items():
            t_row = np.zeros(total_vars, dtype=float)
            for i, cand in enumerate(pool):
                if cand["cluster_id"] == g_name:
                    fee = float(cand["unit_fee_inr"])
                    for k_idx, k in enumerate((1, 2, 3)):
                        t_row[3 * i + k_idx] = k * fee
            t_row[num_z + g_i] = -1.0
            rows_a.append(t_row)
            rows_lb.append(-np.inf)
            rows_ub.append(topic_cap)

    # 4. Optional Rising-Creator Portfolio Slot: require >= 1 selected creator with is_rising_creator
    if constraints.reserve_rising_slot:
        rising_row = np.zeros(total_vars, dtype=float)
        has_eligible_rising = False
        for i, cand in enumerate(pool):
            if cand.get("is_rising_creator", False):
                for k_idx in range(3):
                    if ub[3 * i + k_idx] > 0.5:
                        rising_row[3 * i + k_idx] = 1.0
                        has_eligible_rising = True
        if has_eligible_rising:
            rows_a.append(rising_row)
            rows_lb.append(1.0)
            rows_ub.append(np.inf)

    a_mat = np.vstack(rows_a)
    lc = LinearConstraint(a_mat, lb=np.array(rows_lb), ub=np.array(rows_ub))
    res = milp(
        c=c_vec,
        integrality=integrality,
        bounds=Bounds(lb=lb, ub=ub),
        constraints=lc,
        options={"time_limit": 4.0, "mip_rel_gap": 0.005},
    )

    if res.x is None:
        return {
            "feasible": False,
            "reason": (
                f"Infeasible constraint combination (HiGHS status={res.status}: {res.message}). "
                "Try relaxing pins or increasing budget."
            ),
            "selected": [],
        }

    x_sol = res.x
    selected: list[dict[str, Any]] = []
    for i, cand in enumerate(pool):
        for k_idx, k in enumerate((1, 2, 3)):
            if x_sol[3 * i + k_idx] > 0.5:
                item = dict(cand)
                item["posts"] = k
                item["total_fee_inr"] = k * cand["unit_fee_inr"]
                item["package_views_q10"] = round(DIMINISHING_RETURNS[k] * cand["q10"], 1)
                item["package_views_q50"] = round(DIMINISHING_RETURNS[k] * cand["q50"], 1)
                item["package_views_q90"] = round(DIMINISHING_RETURNS[k] * cand["q90"], 1)
                item["is_pinned"] = cand["creator_alias_id"] in pin_set
                selected.append(item)
                break

    selected.sort(key=lambda r: r["total_fee_inr"], reverse=True)
    return {
        "feasible": True,
        "objective": float(-res.fun) if res.fun is not None else 0.0,
        "selected": selected,
        "pool": pool,
    }


def compute_walk_away_price(
    candidates: list[dict[str, Any]],
    constraints: PlanConstraints,
    creator_id: str,
    current_unit_fee: int,
    base_simulated_fee: int | None = None,
) -> int:
    """
    10-iteration binary search (~INR 500 precision) finding the true economic price ceiling
    before MILP drops creator_id — searching downward below current_unit_fee and stripping pins.
    """
    search_c = copy.deepcopy(constraints)
    search_c.pinned_creators = [c for c in search_c.pinned_creators if c != creator_id]

    lo = max(1_000.0, min(float(current_unit_fee) * 0.20, 15_000.0))
    ref_fee = max(current_unit_fee, base_simulated_fee or current_unit_fee)
    hi = min(
        float(search_c.budget_inr * search_c.max_creator_share),
        float(ref_fee) * 2.5,
    )
    if hi <= lo:
        return int(round(lo, -2))

    best_feasible_price = int(round(lo, -2))
    for _ in range(10):
        if hi - lo <= 500:
            break
        mid = round((lo + hi) / 2.0, -2)
        test_sol = solve_milp_core(candidates, search_c, override_prices={creator_id: int(mid)})
        still_in = test_sol["feasible"] and any(
            r["creator_alias_id"] == creator_id for r in test_sol["selected"]
        )
        if still_in:
            best_feasible_price = int(mid)
            lo = mid
        else:
            hi = mid

    return best_feasible_price


def compute_efficiency_knee(
    candidates: list[dict[str, Any]],
    constraints: PlanConstraints,
) -> tuple[list[EfficiencyKneePoint], str | None]:
    """6-point budget sweep (40%..120%) identifying where marginal reach per lakh sharply flattens."""
    base_b = constraints.budget_inr
    if base_b < 50_000:
        return [], None

    multipliers = [0.40, 0.60, 0.80, 0.90, 1.00, 1.20]
    points: list[EfficiencyKneePoint] = []
    prev_views = 0.0
    prev_spend = 0.0

    for mult in multipliers:
        c_copy = copy.deepcopy(constraints)
        c_copy.budget_inr = int(round(base_b * mult, -3))
        c_copy.previous_slate = []
        sol = solve_milp_core(candidates, c_copy)
        if not sol["feasible"]:
            continue
        alloc = sum(r["total_fee_inr"] for r in sol["selected"])
        v50 = sum(r["package_views_q50"] for r in sol["selected"])
        v10 = sum(r["package_views_q10"] for r in sol["selected"])
        delta_lakhs = max((alloc - prev_spend) / 100_000.0, 0.1)
        marginal = (
            max(0.0, (v50 - prev_views) / delta_lakhs)
            if prev_spend > 0
            else (v50 / max(alloc / 100_000.0, 0.1))
        )
        points.append(
            EfficiencyKneePoint(
                budget_inr=c_copy.budget_inr,
                allocated_inr=alloc,
                expected_views_q50=round(v50, 1),
                floor_views_q10=round(v10, 1),
                creators_backed=len(sol["selected"]),
                marginal_views_per_lakh=round(marginal, 1),
            )
        )
        prev_views = v50
        prev_spend = alloc

    base_pt = next((p for p in points if p.budget_inr == int(round(base_b, -3))), None)
    rec: str | None = None
    if base_pt and base_pt.expected_views_q50 > 0:
        for pt in points:
            if pt.budget_inr < base_pt.budget_inr:
                share = pt.expected_views_q50 / base_pt.expected_views_q50
                if share >= 0.88:
                    pt.is_knee = True
                    reserve = base_pt.budget_inr - pt.allocated_inr
                    rec = (
                        f"INR {pt.allocated_inr:,} captures {share * 100:.1f}% of your full-budget "
                        f"expected reach — consider holding INR {reserve:,} in reserve for a "
                        "mid-campaign winner double-down."
                    )
                    break

    return points, rec


def solve_counterfactual(
    candidates: list[dict[str, Any]],
    constraints: PlanConstraints,
    candidate_creator_id: str,
) -> SwapReceiptDiff:
    """Live shadow MILP answering 'Why not CR-019?' with exact 1-line Swap Receipt Diff."""
    base_sol = solve_milp_core(candidates, constraints)
    forced_sol = solve_milp_core(candidates, constraints, force_include_id=candidate_creator_id)

    if not base_sol["feasible"] or not forced_sol["feasible"]:
        return SwapReceiptDiff(
            candidate_creator_id=candidate_creator_id,
            feasible=False,
            summary_line=(
                f"Cannot include {candidate_creator_id}: "
                f"{forced_sol.get('reason', 'budget/cap infeasible')}."
            ),
            delta_median_views=0.0,
            delta_floor_views_pct=0.0,
            delta_spend_inr=0,
            displaced_creators=[],
            binding_constraint=forced_sol.get("reason", "infeasible"),
        )

    base_ids = {r["creator_alias_id"] for r in base_sol["selected"]}
    forced_ids = {r["creator_alias_id"] for r in forced_sol["selected"]}
    displaced = sorted(base_ids - forced_ids)

    base_v50 = sum(r["package_views_q50"] for r in base_sol["selected"])
    forced_v50 = sum(r["package_views_q50"] for r in forced_sol["selected"])
    base_v10 = max(1.0, sum(r["package_views_q10"] for r in base_sol["selected"]))
    forced_v10 = sum(r["package_views_q10"] for r in forced_sol["selected"])
    base_spend = sum(r["total_fee_inr"] for r in base_sol["selected"])
    forced_spend = sum(r["total_fee_inr"] for r in forced_sol["selected"])

    d_v50 = round(forced_v50 - base_v50, 1)
    d_floor_pct = round(((forced_v10 - base_v10) / base_v10) * 100.0, 2)
    d_spend = int(forced_spend - base_spend)

    if candidate_creator_id in base_ids:
        summary = f"{candidate_creator_id} is already in the optimal slate."
        binding = "already_selected"
    else:
        disp_str = ", ".join(displaced) if displaced else "unspent buffer"
        summary = (
            f"Forcing {candidate_creator_id} shifts median reach by {d_v50:+,.0f} views, "
            f"moves 80% floor by {d_floor_pct:+.1f}%, changes spend by INR {d_spend:+,} before GST, "
            f"and displaces {disp_str}."
        )
        binding = "marginal_risk_adjusted_roi_and_budget_cap"

    return SwapReceiptDiff(
        candidate_creator_id=candidate_creator_id,
        feasible=True,
        summary_line=summary,
        delta_median_views=d_v50,
        delta_floor_views_pct=d_floor_pct,
        delta_spend_inr=d_spend,
        displaced_creators=displaced,
        binding_constraint=binding,
    )


def build_allocation_bundle(
    candidates: list[dict[str, Any]],
    constraints: PlanConstraints,
) -> dict[str, Any]:
    """High-level orchestrator returning AllocationRows, TribunalRulings, Knee, Opportunity Cost & Falsification."""
    sol = solve_milp_core(candidates, constraints)
    if not sol["feasible"]:
        return {
            "feasible": False,
            "infeasible_reason": sol["reason"],
            "allocations": [],
            "tribunal_rulings": [],
            "efficiency_knee": [],
            "knee_recommendation": None,
            "opportunity_cost": [],
            "falsification_triggers": [],
        }

    selected = sol["selected"]
    pool = sol["pool"]
    selected_ids = {r["creator_alias_id"] for r in selected}

    alloc_rows: list[AllocationRow] = []
    tribunal_rulings: list[TribunalRuling] = []

    eligible_for_search = [
        raw
        for raw in candidates
        if (
            (not constraints.verticals or raw["vertical"] in constraints.verticals)
            and (constraints.verticals or not constraints.vertical or raw["vertical"] == constraints.vertical)
            and (constraints.target_format == "any" or raw["format_type"] == constraints.target_format)
        )
    ]

    for r in selected:
        cid = r["creator_alias_id"]
        walk_away = compute_walk_away_price(
            eligible_for_search,
            constraints,
            cid,
            r["unit_fee_inr"],
            base_simulated_fee=r.get("base_simulated_fee"),
        )
        breached = r["unit_fee_inr"] > walk_away

        rationale_parts = [
            f"Forecast {r['lift_vs_usual_pct']:+.1f}% vs. own {r['format_type']} median ({r['usual_median_views']:,.0f} views)",
            f"based on {r['n_format_posts_prior']} prior {r['format_type']} posts ({r['support_badge'].replace('_', ' ')})",
        ]
        if r["organic_niche_mentions_180d"] > 0:
            m_count = r["organic_niche_mentions_180d"]
            m_word = "mention" if m_count == 1 else "mentions"
            rationale_parts.append(
                f"{m_count} unprompted organic niche {m_word} in 180d"
            )
        if r["is_pilot_capped"]:
            rationale_parts.append(
                "capped to 1-post pilot at conservative q10 floor pending ratio verification"
            )

        counter_offer = (
            f"Counter-Offer Brief ({cid}): Target {r['posts']} {r['format_type']} deliverable(s). "
            f"Walk-Away ceiling: INR {walk_away:,}/post (current quote INR {r['unit_fee_inr']:,}). "
            f"Mandatory: upfront ASCI #Ad/#Sponsored label + 30d usage whitelisting + "
            f"promo code APRIORI_{cid.replace('-', '')}."
        )

        alloc_rows.append(
            AllocationRow(
                creator_alias_id=cid,
                vertical=r["vertical"],
                format_type=r["format_type"],
                posts=r["posts"],
                unit_fee_inr=r["unit_fee_inr"],
                total_fee_inr=r["total_fee_inr"],
                fee_provenance=r["fee_provenance"],
                walk_away_price_inr=walk_away,
                walk_away_breached=breached,
                usual_median_views=r["usual_median_views"],
                pred_views_q10=r["q10"],
                pred_views_q50=r["q50"],
                pred_views_q90=r["q90"],
                package_views_q10=r["package_views_q10"],
                package_views_q50=r["package_views_q50"],
                package_views_q90=r["package_views_q90"],
                lift_vs_usual_pct=r["lift_vs_usual_pct"],
                support_badge=r["support_badge"],
                n_format_posts_prior=r["n_format_posts_prior"],
                eb_weight=r["eb_weight"],
                trend_state=r["trend_state"],
                m_trend=r["m_trend"],
                audit_state=r["audit_state"],
                gamma_audit=r["gamma_audit"],
                likes_per_comment_mad_z=r["likes_per_comment_mad_z"],
                sponsor_density_60d=r["sponsor_density_60d"],
                organic_niche_mentions_180d=r["organic_niche_mentions_180d"],
                is_pilot_capped=r["is_pilot_capped"],
                is_pinned=r["is_pinned"],
                is_rising_creator=bool(r.get("is_rising_creator", False)),
                reason_codes=list(r.get("reason_codes", [])),
                causal_rationale="; ".join(rationale_parts) + ".",
                counter_offer_brief=counter_offer,
            )
        )

        for code in r["conflict_codes"]:
            if code not in (
                "TREND_VS_AUDIT_SPIKE",
                "AUDIT_RATIO_REVIEW",
                "AD_SATURATION_CAUTION",
                "CREATIVE_FIT_MISMATCH",
            ):
                continue
            swap_c = copy.deepcopy(constraints)
            if cid not in swap_c.excluded_creators:
                swap_c.excluded_creators.append(cid)
            swap_sol = solve_milp_core(candidates, swap_c)
            runner_id = None
            d_views = None
            d_inr = None
            if swap_sol["feasible"]:
                new_ids = [
                    x["creator_alias_id"]
                    for x in swap_sol["selected"]
                    if x["creator_alias_id"] not in selected_ids
                ]
                runner_id = new_ids[0] if new_ids else None
                base_v50 = sum(x["package_views_q50"] for x in selected)
                swap_v50 = sum(x["package_views_q50"] for x in swap_sol["selected"])
                base_spend = sum(x["total_fee_inr"] for x in selected)
                swap_spend = sum(x["total_fee_inr"] for x in swap_sol["selected"])
                d_views = round(swap_v50 - base_v50, 1)
                d_inr = int(swap_spend - base_spend)

            policy_desc = {
                "TREND_VS_AUDIT_SPIKE": "Pilot-Cap enforced: max 1 post, valued strictly at q10 floor, gamma=0.75.",
                "AUDIT_RATIO_REVIEW": "Auditor caution only (no positive-momentum disagreement): discounted gamma=0.75 pending verification.",
                "AD_SATURATION_CAUTION": "Audit weight discounted (gamma=0.85); verify 14-30d category exclusivity.",
                "CREATIVE_FIT_MISMATCH": "Educational brief matched to skit/entertainment tone; script review required.",
            }[code]

            pilot_threshold = (
                "Start with 1 pilot post valued at q10 floor; scale to 2-3 posts only if post #1 "
                "exceeds q50 views and maintains normal comments-per-like ratio."
                if code == "TREND_VS_AUDIT_SPIKE"
                else None
            )

            tribunal_rulings.append(
                TribunalRuling(
                    creator_alias_id=cid,
                    conflict_code=code,
                    severity="high" if code == "TREND_VS_AUDIT_SPIKE" else "medium",
                    trend_signal=f"{r['trend_state']} (m_trend={r['m_trend']:.2f})",
                    auditor_signal=(
                        r["triggers"][0]
                        if r["triggers"]
                        else f"{r['audit_state']} ({r['dominant_tone']})"
                    ),
                    arbiter_policy=policy_desc,
                    pilot_scale_threshold=pilot_threshold,
                    runner_up_creator_id=runner_id,
                    runner_up_delta_views=d_views,
                    runner_up_delta_inr=d_inr,
                    human_verification_step=r["verification_step"],
                )
            )

    unselected = [p for p in pool if p["creator_alias_id"] not in selected_ids]
    unselected.sort(key=lambda x: x["risk_adj_views"] / max(x["unit_fee_inr"], 1), reverse=True)
    opp_cost = [
        f"{u['creator_alias_id']} ({u['vertical']}, INR {u['unit_fee_inr']:,}/post): "
        f"projected {u['q50']:,.0f} median views — excluded under budget/exposure/risk constraints."
        for u in unselected[:3]
    ]
    if not opp_cost:
        opp_cost = ["All eligible candidates in the filtered vertical were included."]

    total_q10 = sum(r.package_views_q10 for r in alloc_rows)
    falsification = [
        f"Portfolio Downside Breach: If realized campaign views fall below the calibrated 80% floor ({total_q10:,.0f} views), re-calibrate Split-CQR on newer posts.",
        "Agency Quote Inflation: If any creator's agency quote exceeds their Walk-Away Price, swap immediately to the MILP runner-up.",
        "Sponsored Decay Drift: If paid integrations drop >25% below organic format medians across the first 2 live posts, shift remaining spend to higher organic-affinity creators.",
    ]

    knee_points, knee_rec = compute_efficiency_knee(eligible_for_search, constraints)

    return {
        "feasible": True,
        "infeasible_reason": None,
        "allocations": alloc_rows,
        "tribunal_rulings": tribunal_rulings,
        "efficiency_knee": knee_points,
        "knee_recommendation": knee_rec,
        "opportunity_cost": opp_cost,
        "falsification_triggers": falsification,
    }
