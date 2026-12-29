"""Mathematical Verification Gates for 2026 Frontier Methods: ConfRS, Decision-Regret Certificate & tau-DACI."""

from __future__ import annotations

import numpy as np

from ml.conformal_frontier import (
    calibrate_decision_regret_certificate,
    estimate_delay_to_memory_diagnostic,
    run_tau_daci_phase_decomposed,
    solve_conformal_robust_satisficing,
)


def test_confrs_prefers_low_fragility_creator_and_monotone_in_tau() -> None:
    # Creator SAFE: 100k median, tight 85k q10 (radius = 15k)
    # Creator RISKY: 110k median, wide 40k q10 (radius = 70k)
    cands = [
        {
            "creator_alias_id": "CR-SAFE", "vertical": "skincare_beauty",
            "simulated_rate_sublinear_inr": 100_000, "pred_views_q10": 85_000, "pred_views_q50": 100_000,
        },
        {
            "creator_alias_id": "CR-RISKY", "vertical": "skincare_beauty",
            "simulated_rate_sublinear_inr": 100_000, "pred_views_q10": 40_000, "pred_views_q50": 110_000,
        },
    ]

    # Target tau = 80k: CR-SAFE survives k = (100-80)/15 = 1.33x downside shock; CR-RISKY only 0.43x!
    r_easy = solve_conformal_robust_satisficing(cands, target_views_tau=80_000, budget_inr=100_000, max_creator_share=1.0)
    assert r_easy["feasible_at_nominal"] is True
    assert r_easy["selected_creators"] == ["CR-SAFE"]
    assert r_easy["conformal_safety_margin_k"] > 1.2
    assert r_easy["status"] == "ROBUST"

    # Higher target tau = 95k -> smaller safety margin k (monotone!)
    r_tight = solve_conformal_robust_satisficing(cands, target_views_tau=95_000, budget_inr=100_000, max_creator_share=1.0)
    assert r_tight["conformal_safety_margin_k"] < r_easy["conformal_safety_margin_k"]

    # Unreachable target tau = 250k -> clean infeasible diagnostic
    r_high = solve_conformal_robust_satisficing(cands, target_views_tau=250_000, budget_inr=100_000, max_creator_share=1.0)
    assert r_high["feasible_at_nominal"] is False
    assert r_high["status"] == "TARGET_EXCEEDS_NOMINAL_BUDGET"


def test_decision_regret_conformal_certificate_empirical_validity() -> None:
    rng = np.random.default_rng(10)
    n = 120
    true_v = np.exp(rng.normal(11.0, 0.6, n))
    pred_v = true_v * np.exp(rng.normal(0.0, 0.35, n))
    costs = rng.uniform(50_000, 220_000, n)

    cert = calibrate_decision_regret_certificate(pred_v, true_v, costs, alpha=0.20, n_markets=100, seed=42)
    assert cert["confidence_level"] == 0.80
    assert 0.0 <= cert["median_cal_regret_pct"] <= cert["certified_regret_upper_bound_pct"] <= 100.0


def test_tau_daci_and_delay_to_memory_diagnostic() -> None:
    rng = np.random.default_rng(7)
    # High-persistence AR(1) residuals (phi ~= 0.94 -> L ~= 16 days -> r = 14/16 < 1.0)
    e = np.zeros(400)
    for t in range(1, 400):
        e[t] = 0.94 * e[t - 1] + rng.normal(0, 0.2)
    diag_hi = estimate_delay_to_memory_diagnostic(e, delay_steps_tau=14)
    assert diag_hi["ar1_phi"] > 0.80 and diag_hi["delay_to_memory_r"] < 1.5

    # White noise residuals (phi ~= 0 -> r >> 2.0)
    diag_wn = estimate_delay_to_memory_diagnostic(rng.normal(0, 1.0, 400), delay_steps_tau=14)
    assert diag_wn["delay_to_memory_r"] > 2.0

    # Phase-decomposed tau-DACI maintains near-80% coverage under 14-step delay
    cal_s = np.abs(rng.normal(0, 1.0, 300))
    test_s = np.abs(rng.normal(0, 1.05, 500))
    res = run_tau_daci_phase_decomposed(cal_s, test_s, np.zeros(500), np.zeros(500), delay_tau=14, target_alpha=0.20)
    assert 0.74 <= res["empirical_coverage"] <= 0.86
