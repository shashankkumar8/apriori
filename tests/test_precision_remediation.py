"""
Automated Regression Proof Suite for Every Flaw Caught in the External Principal-Engineer Review.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

import ml.feature_store as fs
from backend.app.arbiter import (
    build_allocation_bundle,
    compute_walk_away_price,
    solve_milp_core,
)
from backend.app.brief import split_negations, understand_brief
from backend.app.brief_parser import (
    generate_shadow_verified_clarifying_pills,
    parse_brief_deterministic_negation_aware,
)
from backend.app.llm_gateway import parse_deterministic_command
from backend.app.money import parse_inr
from backend.app.portfolio_sim import simulate_portfolio
from backend.app.schemas import PlanConstraints
from ml.backtest_rigor import (
    bootstrap_lift_ci_by_creator,
    compute_recent_average_baselines,
    greedy_most_followed_allocation,
)
from ml.next_post_forecast import build_hypothetical_campaign_rows


def test_brief_parser_handles_negation_and_multi_vertical() -> None:
    base = {
        "brief_text": "",
        "budget_inr": 1_000_000,
        "vertical": None,
        "verticals": [],
        "risk_posture": "balanced",
        "target_format": "any",
        "max_creator_share": 0.30,
        "reserve_rising_slot": False,
        "pinned_creators": [],
        "excluded_creators": [],
    }
    res = parse_brief_deterministic_negation_aware(
        "We are launching a sunscreen for college students with 10 lakh budget. We don't want viral stuff; include a rising creator.",
        base,
    )
    c = res["constraints"]
    assert c["risk_posture"] == "protect_floor"
    assert "skincare_beauty" in c["verticals"]
    assert "college_lifestyle" in c["verticals"]
    assert c["budget_inr"] == 1_000_000
    assert c["reserve_rising_slot"] is True


def test_shadow_verified_clarifying_pills_ask_only_when_plan_changes() -> None:
    base_c = {
        "risk_posture": "balanced",
        "verticals": ["skincare_beauty", "college_lifestyle"],
        "max_creator_share": 0.30,
        "reserve_rising_slot": False,
    }
    base_ids = {"CR-001", "CR-002", "CR-003"}

    pills_none = generate_shadow_verified_clarifying_pills(base_c, base_ids, lambda _c: set(base_ids))
    assert pills_none == []

    def _mock_solve(c: dict) -> set[str]:
        if c["risk_posture"] == "protect_floor":
            return {"CR-001", "CR-004", "CR-005"}
        return set(base_ids)

    pills_one = generate_shadow_verified_clarifying_pills(base_c, base_ids, _mock_solve)
    assert len(pills_one) == 1
    assert pills_one[0]["patch"] == {"risk_posture": "protect_floor"}


def test_monte_carlo_portfolio_band_narrower_than_naive_quantile_sum() -> None:
    allocs = [
        {
            "creator_alias_id": f"CR-00{i}",
            "vertical": "skincare_beauty" if i <= 3 else "college_lifestyle",
            "posts": 1,
            "pred_views_q10": 50_000.0,
            "pred_views_q50": 100_000.0,
            "pred_views_q90": 200_000.0,
            "package_views_q50": 100_000.0,
        }
        for i in range(1, 7)
    ]
    sim_corr = simulate_portfolio(allocs, rho=0.25, draws=4000, seed=7)
    sim_indep = simulate_portfolio(allocs, rho=0.0, draws=4000, seed=7)

    naive_width = 6 * 200_000.0 - 6 * 50_000.0
    corr_width = sim_corr["q90"] - sim_corr["q10"]
    indep_width = sim_indep["q90"] - sim_indep["q10"]

    assert sim_corr["q10"] < sim_corr["q50"] < sim_corr["q90"]
    assert corr_width < naive_width * 0.85
    assert corr_width > indep_width


def test_greedy_most_followed_and_bootstrap_ci() -> None:
    df = pd.DataFrame(
        [
            {"creator_alias_id": "CR-BIG1", "current_subscribers": 900_000, "cost": 250_000, "realized_mean_views": 40_000},
            {"creator_alias_id": "CR-BIG2", "current_subscribers": 800_000, "cost": 250_000, "realized_mean_views": 45_000},
            {"creator_alias_id": "CR-MID1", "current_subscribers": 300_000, "cost": 150_000, "realized_mean_views": 180_000},
            {"creator_alias_id": "CR-MID2", "current_subscribers": 200_000, "cost": 150_000, "realized_mean_views": 160_000},
        ]
    )
    picked = greedy_most_followed_allocation(df, cost_col="cost", budget_inr=500_000, max_creator_share=0.60)
    assert [p["creator_alias_id"] for p in picked] == ["CR-BIG1", "CR-BIG2"]

    ci = bootstrap_lift_ci_by_creator(np.array([180_000, 160_000, 170_000]), np.array([40_000, 45_000, 42_000]))
    assert ci["ci95_low_pct"] > 0.0
    assert ci["ci95_low_pct"] <= ci["lift_pct_point"] <= ci["ci95_high_pct"]


def test_hypothetical_campaign_row_avoids_stale_single_post_duration() -> None:
    dates = pd.date_range("2026-03-01", periods=10, freq="15D", tz="UTC")
    df = pd.DataFrame(
        {
            "creator_alias_id": ["CR-001"] * 10,
            "vertical": ["skincare_beauty"] * 10,
            "format_type": ["long"] * 10,
            "published_at": dates,
            "views": [50_000] * 10,
            "log_views": [float(np.log1p(50_000))] * 10,
            "eng_rate": [0.05] * 10,
            "duration_sec": [600] * 9 + [3600],
            "is_sponsored_cue": [False] * 10,
            "is_organic_vertical_match": [True] * 10,
            "organic_niche_mentions_180d": [5] * 10,
            "title_top_quartile_cos_sim": [0.6] * 10,
            "svd_00": [0.2] * 9 + [9.9],
        }
    )
    hypo = build_hypothetical_campaign_rows(
        df, cal_end_utc="2026-09-16T23:59:59Z", trend_map={"skincare_beauty": 1.1}, feature_cols=["duration_sec", "svd_00"]
    )
    assert len(hypo) == 1
    assert hypo["duration_sec"].iloc[0] == 600.0
    assert hypo["is_sponsored_cue"].iloc[0] == 1

    recent = compute_recent_average_baselines(df, cal_end_utc="2026-09-16T23:59:59Z", recent_k=5)
    assert recent["recent5_mean_views"].iloc[0] == 50_000.0


def _synthetic_pool() -> list[dict]:
    return [
        {
            "creator_alias_id": "CR-STEADY-AUDIT",
            "vertical": "skincare_beauty",
            "format_type": "short",
            "usual_median_views": 80_000.0,
            "pred_views_q10": 55_000.0,
            "pred_views_q50": 81_000.0,
            "pred_views_q90": 115_000.0,
            "lift_vs_usual_pct": 1.2,
            "support_badge": "high_support",
            "n_format_posts_prior": 25,
            "eb_weight": 0.8,
            "trend_state": "Steady",
            "m_trend": 1.00,
            "audit_state": "Verification Suggested",
            "gamma_audit": 0.75,
            "conflict_codes": ["ENGAGEMENT_RATIO_SHIFT"],
            "triggers": ["Ratio shift detected"],
            "verification_step": "Review retention screenshot.",
            "simulated_rate_sublinear_inr": 60_000,
            "simulated_rate_linear_inr": 60_000,
            "simulated_rate_cpm_inr": 60_000,
            "is_rising_creator": False,
        },
        {
            "creator_alias_id": "CR-ACCEL-AUDIT",
            "vertical": "skincare_beauty",
            "format_type": "short",
            "usual_median_views": 80_000.0,
            "pred_views_q10": 58_000.0,
            "pred_views_q50": 95_000.0,
            "pred_views_q90": 140_000.0,
            "lift_vs_usual_pct": 12.5,
            "support_badge": "high_support",
            "n_format_posts_prior": 25,
            "eb_weight": 0.8,
            "trend_state": "Accelerating",
            "m_trend": 1.12,
            "audit_state": "Verification Suggested",
            "gamma_audit": 0.75,
            "conflict_codes": ["ENGAGEMENT_RATIO_SHIFT"],
            "triggers": ["Ratio shift detected"],
            "verification_step": "Pilot 1 post first.",
            "simulated_rate_sublinear_inr": 60_000,
            "simulated_rate_linear_inr": 60_000,
            "simulated_rate_cpm_inr": 60_000,
            "is_rising_creator": False,
        },
        {
            "creator_alias_id": "CR-RISING",
            "vertical": "skincare_beauty",
            "format_type": "short",
            "usual_median_views": 50_000.0,
            "pred_views_q10": 35_000.0,
            "pred_views_q50": 52_000.0,
            "pred_views_q90": 80_000.0,
            "lift_vs_usual_pct": 4.0,
            "support_badge": "high_support",
            "n_format_posts_prior": 12,
            "eb_weight": 0.65,
            "trend_state": "Steady",
            "m_trend": 1.01,
            "audit_state": "Consistent Pattern",
            "gamma_audit": 1.0,
            "conflict_codes": [],
            "triggers": [],
            "verification_step": "Standard ASCI checklist.",
            "simulated_rate_sublinear_inr": 95_000,
            "simulated_rate_linear_inr": 95_000,
            "simulated_rate_cpm_inr": 95_000,
            "is_rising_creator": True,
        },
        {
            "creator_alias_id": "CR-VALUE",
            "vertical": "skincare_beauty",
            "format_type": "long",
            "usual_median_views": 160_000.0,
            "pred_views_q10": 120_000.0,
            "pred_views_q50": 170_000.0,
            "pred_views_q90": 230_000.0,
            "lift_vs_usual_pct": 6.2,
            "support_badge": "high_support",
            "n_format_posts_prior": 30,
            "eb_weight": 0.85,
            "trend_state": "Steady",
            "m_trend": 1.00,
            "audit_state": "Consistent Pattern",
            "gamma_audit": 1.0,
            "conflict_codes": [],
            "triggers": [],
            "verification_step": "Standard ASCI checklist.",
            "simulated_rate_sublinear_inr": 50_000,
            "simulated_rate_linear_inr": 50_000,
            "simulated_rate_cpm_inr": 50_000,
            "is_rising_creator": False,
        },
    ]


def test_walk_away_price_searches_downward_even_when_pinned() -> None:
    pool = [
        *_synthetic_pool(),
        {
            "creator_alias_id": "CR-VALUE-COMPETITOR",
            "vertical": "skincare_beauty",
            "format_type": "long",
            "usual_median_views": 155_000.0,
            "pred_views_q10": 115_000.0,
            "pred_views_q50": 165_000.0,
            "pred_views_q90": 225_000.0,
            "lift_vs_usual_pct": 6.0,
            "support_badge": "high_support",
            "n_format_posts_prior": 30,
            "eb_weight": 0.85,
            "trend_state": "Steady",
            "m_trend": 1.00,
            "audit_state": "Consistent Pattern",
            "gamma_audit": 1.0,
            "conflict_codes": [],
            "triggers": [],
            "verification_step": "Standard ASCI checklist.",
            "simulated_rate_sublinear_inr": 65_000,
            "simulated_rate_linear_inr": 65_000,
            "simulated_rate_cpm_inr": 65_000,
            "is_rising_creator": False,
        },
    ]
    inflated_fee = 150_000  # +200% over base 50,000
    constraints = PlanConstraints(
        brief_text="Sunscreen campaign",
        budget_inr=200_000,
        vertical="skincare_beauty",
        max_creator_share=0.90,
        pinned_creators=["CR-VALUE"],
        price_overrides_inr={"CR-VALUE": inflated_fee},
    )
    walk_away = compute_walk_away_price(
        pool, constraints, "CR-VALUE", inflated_fee, base_simulated_fee=50_000
    )
    assert walk_away < inflated_fee
    bundle = build_allocation_bundle(pool, constraints)
    val_row = next(a for a in bundle["allocations"] if a.creator_alias_id == "CR-VALUE")
    assert val_row.walk_away_breached is True
    assert val_row.walk_away_price_inr < val_row.unit_fee_inr


def test_true_tribunal_disagreement_distinguishes_steady_vs_accelerating() -> None:
    pool = _synthetic_pool()
    constraints = PlanConstraints(
        brief_text="Sunscreen campaign",
        budget_inr=260_000,
        vertical="skincare_beauty",
        max_creator_share=0.80,
        pinned_creators=["CR-STEADY-AUDIT", "CR-ACCEL-AUDIT"],
    )
    bundle = build_allocation_bundle(pool, constraints)
    by_id: dict[str, list[str]] = {}
    pilot_thresholds: dict[str, str | None] = {}
    for r in bundle["tribunal_rulings"]:
        by_id.setdefault(r.creator_alias_id, []).append(r.conflict_code)
        if r.conflict_code == "TREND_VS_AUDIT_SPIKE":
            pilot_thresholds[r.creator_alias_id] = r.pilot_scale_threshold

    assert "TREND_VS_AUDIT_SPIKE" not in by_id.get("CR-STEADY-AUDIT", [])
    assert "AUDIT_RATIO_REVIEW" in by_id.get("CR-STEADY-AUDIT", [])
    assert "TREND_VS_AUDIT_SPIKE" in by_id.get("CR-ACCEL-AUDIT", [])
    assert pilot_thresholds["CR-ACCEL-AUDIT"] and "pilot" in pilot_thresholds["CR-ACCEL-AUDIT"].lower()


def test_reserve_rising_slot_milp_constraint() -> None:
    pool = _synthetic_pool()
    constraints = PlanConstraints(
        brief_text="Sunscreen campaign with rising creator",
        budget_inr=160_000,
        vertical="skincare_beauty",
        max_creator_share=0.80,
        reserve_rising_slot=True,
    )
    sol = solve_milp_core(pool, constraints)
    assert sol["feasible"] is True
    assert any(r["is_rising_creator"] for r in sol["selected"])


def _synthetic_posts_for_plan() -> pd.DataFrame:
    dates = pd.date_range("2026-01-01", "2026-12-15", freq="5D", tz="UTC")
    rng = np.random.default_rng(0)
    return pd.DataFrame({
        "post_id_hash": [str(i) for i in range(len(dates))],
        "creator_alias_id": "CR-001",
        "vertical": "tech_gadgets",
        "published_at": dates,
        "format_type": "long",
        "duration_sec": 300,
        "title_clean": [f"phone review {i % 7}" for i in range(len(dates))],
        "tags_text": "tech",
        "views": rng.integers(1000, 9000, len(dates)),
        "likes": 100,
        "comments": 5,
        "is_sponsored_cue": False,
        "has_asci_disclosure": False,
        "has_restricted_cue": False,
        "corpus_version": "test",
    })


def test_plan_rows_ignore_future_views(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APRIORI_USE_MINILM", "false")
    cfg = fs.load_time_config()
    base = _synthetic_posts_for_plan()
    shocked = base.copy()
    shocked.loc[shocked.published_at >= pd.Timestamp("2026-10-01", tz="UTC"), "views"] *= 1_000_000
    a = fs.build_causal_post_features(base, cfg)
    b = fs.build_causal_post_features(shocked, cfg)
    cols = [c for c in a.columns if c.startswith(("fmt_", "ewma", "recent5", "title_top", "sponsor"))]
    rows = a["split"].isin(["test", "plan"])
    assert (a["split"] == "plan").any()
    np.testing.assert_allclose(a.loc[rows, cols], b.loc[rows, cols])


@pytest.mark.parametrize(("text", "budget"), [
    ("budget 10L for sunscreen", 1_000_000),
    ("we have 1 crore for a phone", 10_000_000),
    ("50k for a snack brand", 50_000),
    ("₹6,00,000 gym protein", 600_000),
    ("Rs. 250000 skincare", 250_000),
    ("humara budget 5 lakh hai", 500_000),
    ("don't cut the budget, sunscreen 8 lakh", 800_000),
])
def test_indian_budget_formats(text: str, budget: int, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert understand_brief(PlanConstraints(brief_text=text))[0].budget_inr == budget


def test_hinglish_negation_and_creator_ids_are_safe(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    base = PlanConstraints(brief_text="x y z")
    assert parse_deterministic_command("viral nahi chahiye", base)["constraints"].risk_posture == "balanced"
    assert parse_deterministic_command("we don't want viral stuff", base)["constraints"].risk_posture == "balanced"
    assert "gaming" not in split_negations("sunscreen launch, no gaming, please")[0]
    assert parse_inr("why not CR-019") is None


@pytest.mark.parametrize("budget", [0, 1_000, 500_000_000])
def test_extreme_budgets_never_overspend(budget: int) -> None:
    pool = [_synthetic_pool()[3] | {"creator_alias_id": f"CR-{i:03d}", "simulated_rate_sublinear_inr": 20_000} for i in range(1, 9)]
    sol = solve_milp_core(pool, PlanConstraints(brief_text="test", budget_inr=budget))
    spent = sum(r["total_fee_inr"] for r in sol.get("selected", []))
    assert spent <= budget
