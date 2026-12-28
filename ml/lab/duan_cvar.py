"""
Duan (1983) Non-Parametric Retransformation Smearing + Rockafellar-Uryasev CVaR MILP.

Why this fixes the portfolio optimization gap:
  Exponentiating a log-scale median prediction exp(q_50) - 1 estimates the conditional MEDIAN
  (typical post), which systematically underestimates the conditional MEAN E[Y|X] on right-skewed
  video view distributions (Jensen's inequality). Because campaign total reach is an arithmetic
  SUM of realized views, optimizing medians loses to arithmetic recent-average baselines.

  Duan (1983) non-parametric smearing estimates the multiplicative mean factor strictly on the
  calibration split (per format group, winsorized at the 98th percentile to stay robust to single
  viral outliers):
      phi_g = mean_{i in cal_g} exp(clip(y_i - y_hat_50_i, -inf, p98_g))
      E_hat[Y | X] = phi_g * exp(y_hat_50) - 1

  We then optimize Rockafellar-Uryasev (2000) linearized CVaR over correlated scenarios whose
  marginal means are anchored to the Duan-corrected expectation while preserving Split-CQR /
  Adaptive Conformal downside quantiles. All hyperparameter choices happen strictly on `cal`.
"""

from __future__ import annotations

import math

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csr_matrix, hstack, identity, vstack

Z90 = 1.2815515655


def fit_duan_smearing_factors(
    y_log_cal: np.ndarray,
    pred_log_q50_cal: np.ndarray,
    groups_cal: np.ndarray | None = None,
    trim_quantile: float = 0.98,
) -> dict[str, float]:
    """
    Fits non-parametric Duan (1983) smearing multipliers strictly on calibration residuals.
    Winsorizes extreme upper residuals at `trim_quantile` so one black-swan viral post does not
    destabilize the mean correction.
    """
    res = np.asarray(y_log_cal, dtype=float) - np.asarray(pred_log_q50_cal, dtype=float)
    res = res[np.isfinite(res)]
    if len(res) < 10:
        return {"__global__": 1.0}

    cap_g = float(np.quantile(res, trim_quantile))
    global_phi = float(np.mean(np.exp(np.minimum(res, cap_g))))
    factors: dict[str, float] = {"__global__": round(max(1.0, min(global_phi, 6.0)), 4)}

    if groups_cal is not None:
        raw_res = np.asarray(y_log_cal, dtype=float) - np.asarray(pred_log_q50_cal, dtype=float)
        grp_arr = np.asarray(groups_cal)
        for g in np.unique(grp_arr):
            r_g = raw_res[grp_arr == g]
            r_g = r_g[np.isfinite(r_g)]
            if len(r_g) >= 30:
                c_g = float(np.quantile(r_g, trim_quantile))
                phi_g = float(np.mean(np.exp(np.minimum(r_g, c_g))))
                factors[str(g)] = round(max(1.0, min(phi_g, 6.0)), 4)
    return factors


def apply_duan_smearing(
    pred_log_q50: np.ndarray,
    factors: dict[str, float],
    groups: np.ndarray | None = None,
) -> np.ndarray:
    """Maps log-scale conditional medians to Duan-corrected expected views on the linear scale."""
    base_med = np.maximum(np.expm1(np.asarray(pred_log_q50, dtype=float)), 1.0)
    g_default = float(factors.get("__global__", 1.0))
    if groups is None:
        return base_med * g_default
    mult = np.array([float(factors.get(str(g), g_default)) for g in groups], dtype=float)
    return base_med * mult


def generate_mean_anchored_scenarios(
    q_log: np.ndarray,
    duan_expected_views: np.ndarray,
    n_scenarios: int = 250,
    rho: float = 0.20,
    seed: int = 5,
) -> np.ndarray:
    """
    Generates correlated scenarios whose downside tail follows the calibrated [q10, q50, q90]
    quantiles while rescaling each creator's draws so E[scenario_i] == duan_expected_views_i
    (preventing unclipped Monte Carlo tail noise from corrupting CVaR optimization).
    """
    n = len(q_log)
    rng = np.random.default_rng(seed)
    z = math.sqrt(rho) * rng.standard_normal((n_scenarios, 1)) + math.sqrt(1.0 - rho) * rng.standard_normal(
        (n_scenarios, n)
    )
    sigma_lo = np.maximum((q_log[:, 1] - q_log[:, 0]) / Z90, 0.05)
    sigma_hi = np.maximum((q_log[:, 2] - q_log[:, 1]) / Z90, 0.05)
    sigma = np.where(z < 0.0, sigma_lo, sigma_hi)
    raw_draws = np.expm1(q_log[:, 1] + np.clip(sigma * z, -5.0, 3.5))
    raw_draws = np.maximum(raw_draws, 1.0)

    # Anchor sample mean to calibration-validated Duan expected views
    emp_mean = np.maximum(raw_draws.mean(axis=0), 1.0)
    scale = np.asarray(duan_expected_views, dtype=float) / emp_mean
    return raw_draws * scale[None, :]


def solve_rockafellar_uryasev_cvar(
    scenario_views: np.ndarray,
    costs: np.ndarray,
    budget: float,
    lam: float = 0.35,
    alpha: float = 0.20,
    max_share: float = 0.30,
) -> np.ndarray:
    """
    Exact Rockafellar-Uryasev (2000) CVaR MILP linearization:
        max_{x, zeta, u}  (1 - lam) * E[V(x)] + lam * (zeta - (1 / (alpha * S)) * sum_s u_s)
        s.t.  u_s >= zeta - v_s^T x,  u_s >= 0,  cost^T x <= budget,  x_i in {0, 1}.
    """
    s, n = scenario_views.shape
    if n == 0 or budget <= 0:
        return np.array([], dtype=int)

    scale = max(float(scenario_views.mean()), 1.0)
    v = scenario_views / scale
    c_obj = -np.concatenate([(1.0 - lam) * v.mean(axis=0), [lam], (-lam / (alpha * s)) * np.ones(s)])
    shortfall = hstack([csr_matrix(-v), csr_matrix(np.ones((s, 1))), -identity(s, format="csr")])
    spend = hstack([csr_matrix(costs / budget), csr_matrix((1, 1 + s))])
    a_mat = vstack([shortfall, spend]).tocsr()

    ub = np.concatenate([np.zeros(s), [1.0]])
    lower = np.concatenate([np.zeros(n), [-np.inf], np.zeros(s)])
    upper = np.concatenate([(costs <= max_share * budget).astype(float), [np.inf], np.full(s, np.inf)])
    integrality = np.concatenate([np.ones(n), np.zeros(1 + s)])

    res = milp(
        c_obj,
        constraints=LinearConstraint(a_mat, -np.inf, ub),
        bounds=Bounds(lower, upper),
        integrality=integrality,
        options={"time_limit": 5.0, "mip_rel_gap": 0.01},
    )
    if not res.success or res.x is None:
        return np.array([], dtype=int)
    return np.flatnonzero(res.x[:n] > 0.5)
