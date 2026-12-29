"""Automated Gates for Action Loop: ASCI Pre-Flight, Whitelisting Briefs, Cancellation Rebalancer, Red-Team & 14d Reconciliation."""

from __future__ import annotations

from backend.app.action_loop import (
    build_executable_brief_pack,
    build_negotiation_moves,
    rebalance_creator_cancellation,
    reconcile_actual_views,
    run_asci_preflight,
    run_live_red_team_suite,
)
from backend.app.schemas import PlanConstraints


def _sample_candidates() -> list[dict]:
    return [
        {
            "creator_alias_id": "CR-001", "vertical": "skincare_beauty", "format_type": "short",
            "usual_median_views": 120_000, "pred_views_q10": 85_000, "pred_views_q50": 145_000, "pred_views_q90": 230_000,
            "simulated_rate_sublinear_inr": 180_000, "m_trend": 1.15, "trend_state": "Accelerating",
            "gamma_audit": 1.0, "conflict_codes": [], "support_badge": "high_support",
        },
        {
            "creator_alias_id": "CR-002", "vertical": "skincare_beauty", "format_type": "long",
            "usual_median_views": 95_000, "pred_views_q10": 70_000, "pred_views_q50": 120_000, "pred_views_q90": 185_000,
            "simulated_rate_sublinear_inr": 150_000, "m_trend": 1.10, "trend_state": "Accelerating",
            "gamma_audit": 1.0, "conflict_codes": [], "support_badge": "high_support",
        },
        {
            "creator_alias_id": "CR-003", "vertical": "skincare_beauty", "format_type": "short",
            "usual_median_views": 80_000, "pred_views_q10": 55_000, "pred_views_q50": 95_000, "pred_views_q90": 150_000,
            "simulated_rate_sublinear_inr": 120_000, "m_trend": 1.05, "trend_state": "Steady",
            "gamma_audit": 1.0, "conflict_codes": [], "support_badge": "high_support",
        },
        {
            "creator_alias_id": "CR-004", "vertical": "skincare_beauty", "format_type": "short",
            "usual_median_views": 70_000, "pred_views_q10": 48_000, "pred_views_q50": 82_000, "pred_views_q90": 130_000,
            "simulated_rate_sublinear_inr": 110_000, "m_trend": 1.02, "trend_state": "Steady",
            "gamma_audit": 1.0, "conflict_codes": [], "support_badge": "high_support",
        },
    ]


def _sample_plan() -> dict:
    return {
        "plan_id": "PLN-ACTION01",
        "allocated_inr": 450_000,
        "total_views_q10": 210_000.0,
        "total_views_q50": 360_000.0,
        "total_views_q90": 565_000.0,
        "dataset_sha256": "abc123",
        "model_artifact_sha256": "def456",
        "constraints": {
            "brief_text": "Sunscreen launch for college students",
            "budget_inr": 500_000,
            "vertical": "skincare_beauty",
            "verticals": ["skincare_beauty"],
            "risk_posture": "balanced",
            "budget_id": "BUDGET-DEMO-10L",
        },
        "tribunal_rulings": [],
        "allocations": [
            {
                "creator_alias_id": "CR-001", "vertical": "skincare_beauty", "format_type": "short",
                "posts": 1, "unit_fee_inr": 180_000, "total_fee_inr": 180_000, "walk_away_price_inr": 200_000,
                "pred_views_q10": 85_000.0, "pred_views_q50": 145_000.0, "pred_views_q90": 230_000.0,
                "package_views_q10": 85_000.0, "package_views_q50": 145_000.0, "package_views_q90": 230_000.0,
                "is_pilot_capped": False,
            },
            {
                "creator_alias_id": "CR-002", "vertical": "skincare_beauty", "format_type": "long",
                "posts": 2, "unit_fee_inr": 135_000, "total_fee_inr": 270_000, "walk_away_price_inr": 150_000,
                "pred_views_q10": 70_000.0, "pred_views_q50": 120_000.0, "pred_views_q90": 185_000.0,
                "package_views_q10": 129_500.0, "package_views_q50": 222_000.0, "package_views_q90": 342_250.0,
                "is_pilot_capped": True,
            },
        ],
    }


def test_asci_preflight_flags_gaming_superlatives_and_credentials() -> None:
    blocked = run_asci_preflight("Promote our real money gaming app with guaranteed returns!", ["tech_gadgets"])
    assert blocked["status"] == "BLOCKED"
    codes = {f["code"] for f in blocked["findings"]}
    assert "ONLINE_GAMING_ACT_SEC6" in codes
    assert "GUARANTEED_OUTCOME_CLAIM" in codes

    derm = run_asci_preflight("SPF 50 sunscreen that 100% cures acne using an AI avatar", ["skincare_beauty"])
    assert derm["status"] == "REVIEW_REQUIRED"
    d_codes = {f["code"] for f in derm["findings"]}
    assert "ASCI_CREDENTIAL_GATE" in d_codes and "ASCI_VIRTUAL_INFLUENCER" in d_codes


def test_executable_brief_whitelisting_and_three_move_negotiation() -> None:
    plan = _sample_plan()
    b0 = build_executable_brief_pack(plan, whitelisting_days=0)
    b90 = build_executable_brief_pack(plan, whitelisting_days=90)
    assert b90["creator_briefs"][0]["whitelisting_adjusted_walk_away_inr"] > b0["creator_briefs"][0]["whitelisting_adjusted_walk_away_inr"]
    assert "PILOT-CAP ACTIVE" in b90["markdown"]
    assert sum(t["amount_inr"] for t in b90["creator_briefs"][0]["tranches"]) == 180_000

    neg = build_negotiation_moves(plan["allocations"][0], quoted_fee_inr=290_000, whitelisting_days=30)
    assert neg["verdict"] == "OVER_WALK_AWAY_NEGOTIATE"
    assert len(neg["moves"]) == 3


def test_cancellation_rebalancer_accounts_for_sunk_cost() -> None:
    cands = _sample_candidates()
    c = PlanConstraints(brief_text="Sunscreen launch", budget_inr=450_000, vertical="skincare_beauty", max_creator_share=0.50)
    res = rebalance_creator_cancellation(cands, c, "CR-001", stage="post_script_lock")
    assert res["feasible"] is True
    assert res["sunk_cost_inr"] > 0 and res["recoverable_cash_inr"] > 0
    assert "CR-001" not in [r["creator_alias_id"] for r in res["rebalanced_allocations"]]


def test_live_red_team_suite_and_14d_reconciliation() -> None:
    plan = _sample_plan()
    rt = run_live_red_team_suite(plan)
    assert rt["all_defended"] is True and rt["checks_passed"] == 4

    rec = reconcile_actual_views(plan, {"CR-001": 160_000, "CR-002": 100_000})
    assert rec["creators_logged"] == 2
    assert rec["realized_80pct_hit_rate"] == 0.5  # CR-001 inside [85k,230k], CR-002 below 129.5k
