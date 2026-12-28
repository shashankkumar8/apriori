"""Verification Gates for Duan (1983) Retransformation Smearing + Rockafellar-Uryasev CVaR MILP."""

from __future__ import annotations

import numpy as np

from ml.lab.duan_cvar import (
    apply_duan_smearing,
    fit_duan_smearing_factors,
    generate_mean_anchored_scenarios,
    solve_rockafellar_uryasev_cvar,
)


def test_duan_smearing_corrects_lognormal_median_to_mean_bias() -> None:
    rng = np.random.default_rng(123)
    # Right-skewed lognormal views: median = exp(10), true mean = exp(10 + 0.5 * 0.8^2) = exp(10) * 1.377
    sigma = 0.8
    mu = np.full(2000, 10.0)
    y_log = mu + rng.normal(0.0, sigma, size=2000)
    groups = np.array(["short"] * 1000 + ["long"] * 1000)

    factors = fit_duan_smearing_factors(y_log, mu, groups_cal=groups, trim_quantile=0.99)
    assert factors["__global__"] > 1.25  # Theoretical exp(0.32) ~= 1.377

    true_mean = float(np.mean(np.expm1(y_log)))
    raw_med_pred = float(np.mean(np.expm1(mu)))
    duan_pred = float(np.mean(apply_duan_smearing(mu, factors, groups)))

    # Duan-corrected expectation must be substantially closer to true arithmetic mean than raw median
    assert abs(duan_pred - true_mean) < abs(raw_med_pred - true_mean) * 0.35


def test_mean_anchored_cvar_milp_respects_budget_and_beats_naive() -> None:
    q_log = np.array([
        [9.5, 10.5, 11.5],  # Strong high-value creator
        [9.4, 10.4, 11.4],  # Strong high-value creator
        [7.5, 8.5, 9.5],    # Weak expensive creator
        [7.4, 8.4, 9.4],    # Weak expensive creator
    ])
    duan_exp = np.expm1(q_log[:, 1]) * 1.30
    costs = np.array([150_000.0, 150_000.0, 280_000.0, 280_000.0])
    sim = generate_mean_anchored_scenarios(q_log, duan_exp, n_scenarios=250, rho=0.20, seed=5)

    # Sample mean of scenarios matches Duan expected views cleanly
    np.testing.assert_allclose(sim.mean(axis=0), duan_exp, rtol=1e-6)

    picks = solve_rockafellar_uryasev_cvar(sim, costs, budget=350_000.0, lam=0.35, max_share=0.50)
    assert set(picks.tolist()) == {0, 1}
    assert float(costs[picks].sum()) <= 350_000.0
