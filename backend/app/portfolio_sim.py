"""
Monte Carlo Portfolio Simulation with Shared Topic/Vertical Shocks.

Replaces the mathematically invalid sum-of-quantiles portfolio range:
  sum_i q10_i != Quantile_0.10(sum_i Y_i)
Simulates N=2,000 correlated campaign outcomes in log-space combining:
  - Shared campaign/vertical shock (rho_shared = 0.25)
  - Idiosyncratic creator-level dispersion calibrated from each creator's Split-CQR [q10, q50, q90] band.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

Z_80 = 1.2815515655446004


def simulate_portfolio_reach_band(
    allocations: list[dict[str, Any]],
    n_sims: int = 2000,
    rho_shared: float = 0.25,
    seed: int = 20261001,
) -> dict[str, float]:
    """
    Runs a deterministic seeded Monte Carlo simulation over selected creator packages.
    Returns true portfolio empirical 10th, 50th, 90th percentiles and expected mean views.
    """
    if not allocations:
        return {
            "portfolio_views_q10": 0.0,
            "portfolio_views_q50": 0.0,
            "portfolio_views_q90": 0.0,
            "portfolio_views_mean": 0.0,
            "naive_sum_q10": 0.0,
            "naive_sum_q90": 0.0,
            "rho_shared": rho_shared,
            "n_sims": n_sims,
        }

    rng = np.random.default_rng(seed)
    rho = float(np.clip(rho_shared, 0.0, 0.99))
    w_shared = math.sqrt(rho)
    w_idio = math.sqrt(1.0 - rho)

    verticals = sorted({str(a.get("vertical", "general")) for a in allocations})
    vert_shocks = {v: rng.standard_normal(n_sims) for v in verticals}

    total_draws = np.zeros(n_sims, dtype=np.float64)
    naive_q10 = 0.0
    naive_q90 = 0.0

    for a in allocations:
        q10 = max(1.0, float(a.get("package_views_q10", a.get("pred_views_q10", 1.0))))
        q50 = max(q10, float(a.get("package_views_q50", a.get("pred_views_q50", q10))))
        q90 = max(q50, float(a.get("package_views_q90", a.get("pred_views_q90", q50))))

        naive_q10 += q10
        naive_q90 += q90

        mu_log = math.log(q50)
        sigma_lo = max(0.02, (math.log(q50) - math.log(q10)) / Z_80)
        sigma_hi = max(0.02, (math.log(q90) - math.log(q50)) / Z_80)

        v_shock = vert_shocks[str(a.get("vertical", "general"))]
        idio_shock = rng.standard_normal(n_sims)
        z = w_shared * v_shock + w_idio * idio_shock

        sigma = np.where(z < 0.0, sigma_lo, sigma_hi)
        draws = np.exp(mu_log + np.clip(z * sigma, -6.0, 5.0))
        total_draws += draws

    p10, p50, p90 = np.quantile(total_draws, [0.10, 0.50, 0.90])
    return {
        "portfolio_views_q10": round(float(p10), 1),
        "portfolio_views_q50": round(float(p50), 1),
        "portfolio_views_q90": round(float(p90), 1),
        "portfolio_views_mean": round(float(np.mean(total_draws)), 1),
        "naive_sum_q10": round(float(naive_q10), 1),
        "naive_sum_q90": round(float(naive_q90), 1),
        "rho_shared": rho,
        "n_sims": int(n_sims),
    }
