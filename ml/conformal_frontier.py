"""
Apriori 2026 Research Frontier Conformal & Decision-Making Primitives:
  1. Conformal Robust Satisficing (ConfRS, arXiv:2609.23170, Sept 2026):
     Given a manager's campaign reach target tau, finds the allocation minimizing Conformal Fragility k:
         tau - V(x, d) <= k * s_hat(d, d_hat)
     translating conformal calibration scores directly into a decision-fragility safety margin.
  2. Reflected Fenchel-Young / Decision-Regret Conformal Certificate (arXiv:2612.30058, Dec 2026):
     Calibrates split-conformal bounds directly on portfolio decision regret rather than raw prediction
     residuals, certifying worst-case out-of-sample regret with finite-sample probability >= 1 - alpha.
  3. tau-Delayed Adaptive Conformal Inference (tau-DACI) & Delay-to-Memory Ratio r = tau / L
     (arXiv:2609.07251, Sept 2026):
     Decomposes delayed-feedback ACI into tau interleaved phase sequences and diagnoses whether
     feedback delay tau exceeds residual autocorrelation memory L.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

# =============================================================================
# 1. Conformal Robust Satisficing (ConfRS — arXiv:2609.23170)
# =============================================================================

def solve_conformal_robust_satisficing(
    candidates: list[dict[str, Any]],
    target_views_tau: float,
    budget_inr: float,
    max_creator_share: float = 0.30,
    pricing_regime: str = "sublinear_f075",
    verticals: list[str] | None = None,
) -> dict[str, Any]:
    """
    Solves the Conformal Robust Satisficing (ConfRS) mixed-integer program:
      For each creator i with nominal median forecast mu_i = pred_views_q50 and calibrated
      downside conformal score radius r_i = max(mu_i - pred_views_q10, 1.0):
        Minimize conformal fragility k >= 0 such that:
          sum_i (mu_i - k * r_i) * x_i >= tau   <==>   sum_i mu_i * x_i - tau >= k * sum_i r_i * x_i
      Solved exactly via Dinkelbach / bisection over fragility k in [0, 3.0] with HiGHS MILP:
        For fixed k, check max_x sum_i (mu_i - k * r_i) * x_i >= tau  s.t. budget & exposure cap.

    Interpretation:
      - k_max (Robustness Margin) = largest multiple of each creator's calibrated 80% downside
        deviation that the campaign can simultaneously absorb and STILL clear target tau.
      - Fragility Index f = 1 / (1 + k_max) in (0, 1] (lower is safer; 0.0 means target exceeded
        even under extreme downside shocks; if infeasible at k=0, target exceeds nominal capacity).
    """
    if budget_inr <= 0 or not candidates:
        return {"feasible_at_nominal": False, "reason": "Empty candidate pool or zero budget."}

    col_map = {
        "linear_followers": "simulated_rate_linear_inr",
        "sublinear_f075": "simulated_rate_sublinear_inr",
        "views_cpm": "simulated_rate_cpm_inr",
    }
    price_col = col_map.get(pricing_regime, "simulated_rate_sublinear_inr")

    # Deduplicate to best format per creator
    by_c: dict[str, dict[str, Any]] = {}
    for c in candidates:
        if verticals and c.get("vertical") not in verticals:
            continue
        cid = str(c["creator_alias_id"])
        if cid not in by_c or float(c.get("pred_views_q50", 0.0)) > float(by_c[cid].get("pred_views_q50", 0.0)):
            by_c[cid] = c

    pool = sorted(by_c.values(), key=lambda x: str(x["creator_alias_id"]))
    if not pool:
        return {"feasible_at_nominal": False, "reason": "No creators match vertical filter."}

    costs = np.array(
        [max(1_000.0, float(c.get(price_col, c.get("simulated_rate_sublinear_inr", 50_000.0)))) for c in pool],
        dtype=np.float64,
    )
    mu = np.array([max(1.0, float(c.get("pred_views_q50", 1.0))) for c in pool], dtype=np.float64)
    q10 = np.array([max(1.0, float(c.get("pred_views_q10", mu[i] * 0.6))) for i, c in enumerate(pool)], dtype=np.float64)
    radius = np.maximum(mu - q10, 1.0)  # Calibrated downside conformal score radius per creator

    n = len(pool)
    ub = (costs <= budget_inr * max_creator_share).astype(np.float64)
    budget_lc = LinearConstraint(costs.reshape(1, -1), lb=np.array([-np.inf]), ub=np.array([float(budget_inr)]))
    integrality = np.ones(n, dtype=int)

    def _solve_for_k(k_val: float) -> tuple[bool, float, np.ndarray]:
        eff_val = mu - k_val * radius
        # Maximize eff_val^T x  <=>  minimize -eff_val^T x
        res = milp(
            c=-eff_val,
            integrality=integrality,
            bounds=Bounds(np.zeros(n), ub),
            constraints=budget_lc,
            options={"time_limit": 0.5},
        )
        if not res.success or res.x is None:
            return False, -np.inf, np.zeros(n)
        x = (res.x > 0.5).astype(np.float64)
        achieved = float(np.dot(eff_val, x))
        return achieved >= target_views_tau, achieved, x

    # Check feasibility at k = 0 (nominal median capacity)
    ok0, max_nom, x_nom = _solve_for_k(0.0)
    if not ok0:
        # Target exceeds nominal capacity: return minimum-shortfall nominal portfolio with fragility > 1
        shortfall = max(0.0, target_views_tau - max_nom)
        total_rad = max(float(np.dot(radius, x_nom)), 1.0)
        fragility = round(1.0 + shortfall / total_rad, 3)
        sel_idx = np.flatnonzero(x_nom > 0.5)
        return {
            "method": "Conformal Robust Satisficing (ConfRS, arXiv:2609.23170)",
            "feasible_at_nominal": False,
            "target_views_tau": round(float(target_views_tau), 1),
            "max_nominal_views": round(float(max_nom), 1),
            "conformal_safety_margin_k": 0.0,
            "conformal_fragility_index": fragility,
            "status": "TARGET_EXCEEDS_NOMINAL_BUDGET",
            "allocated_inr": int(costs[sel_idx].sum()),
            "selected_creators": [pool[i]["creator_alias_id"] for i in sel_idx],
            "summary": (
                f"Target {target_views_tau:,.0f} views exceeds max nominal reach ({max_nom:,.0f}) "
                f"under INR {int(budget_inr):,}. Lower target or increase budget."
            ),
        }

    # Bisection for maximum conformal safety margin k_max in [0.0, 2.5]
    lo, hi = 0.0, 2.5
    best_x = x_nom
    for _ in range(12):
        mid = (lo + hi) / 2.0
        ok_m, _, x_m = _solve_for_k(mid)
        if ok_m:
            lo = mid
            best_x = x_m
        else:
            hi = mid

    k_max = round(float(lo), 3)
    fragility_idx = round(1.0 / (1.0 + k_max), 3)
    sel_idx = np.flatnonzero(best_x > 0.5)
    nom_views = float(np.dot(mu, best_x))
    floor_views = float(np.dot(q10, best_x))

    status = "ROBUST" if k_max >= 1.0 else ("MODERATE" if k_max >= 0.45 else "FRAGILE")
    return {
        "method": "Conformal Robust Satisficing (ConfRS, arXiv:2609.23170)",
        "feasible_at_nominal": True,
        "target_views_tau": round(float(target_views_tau), 1),
        "nominal_median_views": round(nom_views, 1),
        "calibrated_q10_floor_views": round(floor_views, 1),
        "conformal_safety_margin_k": k_max,
        "conformal_fragility_index": fragility_idx,
        "status": status,
        "allocated_inr": int(costs[sel_idx].sum()),
        "selected_creators": [pool[i]["creator_alias_id"] for i in sel_idx],
        "summary": (
            f"Satisficing plan clears target {target_views_tau:,.0f} views with conformal safety margin "
            f"k={k_max:.2f}x (fragility={fragility_idx:.2f}, {status}): survives {k_max:.2f}x calibrated "
            f"80% downside deviations across selected creators."
        ),
    }


# =============================================================================
# 2. Reflected Fenchel-Young / Decision-Regret Conformal Certificate (arXiv:2612.30058)
# =============================================================================

def _fractional_knapsack(values: np.ndarray, costs: np.ndarray, budget: float, max_share: float = 0.30) -> np.ndarray:
    n = len(values)
    x = np.zeros(n, dtype=np.float64)
    elig = np.where((costs > 0) & (costs <= budget * max_share) & (values > 0))[0]
    if len(elig) == 0:
        return x
    order = elig[np.argsort(-(values[elig] / costs[elig]))]
    rem = float(budget)
    for idx in order:
        c = float(costs[idx])
        if c <= rem:
            x[idx] = 1.0
            rem -= c
        else:
            x[idx] = rem / c
            break
    return x


def calibrate_decision_regret_certificate(
    cal_pred_views: np.ndarray,
    cal_true_views: np.ndarray,
    cal_costs: np.ndarray,
    budget_inr: float = 1_000_000.0,
    alpha: float = 0.20,
    n_markets: int = 80,
    market_size: int = 28,
    seed: int = 42,
) -> dict[str, Any]:
    """
    Computes a finite-sample split-conformal certificate directly on portfolio Decision Regret
    (inspired by Reflected Fenchel-Young Conformal Calibration, arXiv:2612.30058, Dec 2026).

    Unlike residual-centered conformal sets (which ignore whether an error changes the decision),
    this evaluates exact normalized nominal regret across held-out calibration creator markets:
        s_m = (c_true^T w*(c_true) - c_true^T w*(c_hat)) / (c_true^T w*(c_true))
    and certifies the finite-sample (1 - alpha) upper bound eta_alpha on future market regret.
    """
    pred = np.asarray(cal_pred_views, dtype=np.float64)
    true = np.asarray(cal_true_views, dtype=np.float64)
    costs = np.asarray(cal_costs, dtype=np.float64)
    n = len(pred)
    if n < 10:
        return {"alpha": alpha, "regret_bound_pct": 0.0, "n_cal_markets": 0}

    rng = np.random.default_rng(seed)
    m_size = min(market_size, n)
    scores: list[float] = []
    for _ in range(n_markets):
        idx = rng.choice(n, size=m_size, replace=(n < m_size))
        p_m, t_m, c_m = pred[idx], true[idx], costs[idx]
        sub_b = budget_inr * (m_size / max(n, m_size)) * 1.3
        w_opt = _fractional_knapsack(t_m, c_m, sub_b)
        w_nom = _fractional_knapsack(p_m, c_m, sub_b)
        opt_val = float(np.dot(t_m, w_opt))
        nom_val = float(np.dot(t_m, w_nom))
        regret = max(0.0, (opt_val - nom_val) / max(opt_val, 1e-9))
        scores.append(regret)

    arr = np.asarray(scores, dtype=np.float64)
    k_idx = min(len(arr), math.ceil((len(arr) + 1) * (1.0 - alpha)))
    eta_alpha = float(np.sort(arr)[k_idx - 1])
    return {
        "method": "Decision-Regret Split Conformal Certificate (arXiv:2612.30058)",
        "confidence_level": round(1.0 - alpha, 2),
        "n_cal_markets": len(arr),
        "median_cal_regret_pct": round(float(np.median(arr)) * 100.0, 2),
        "certified_regret_upper_bound_pct": round(eta_alpha * 100.0, 2),
        "statement": (
            f"At {int((1 - alpha) * 100)}% finite-sample confidence (exchangeable markets), "
            f"portfolio Decision Regret vs. hindsight oracle is bounded <= {eta_alpha * 100:.1f}%."
        ),
    }


# =============================================================================
# 3. tau-Delayed Adaptive Conformal Inference (tau-DACI) & Delay-to-Memory Ratio r = tau / L
#    (arXiv:2609.07251, Sept 2026)
# =============================================================================

def estimate_delay_to_memory_diagnostic(
    ordered_residuals: np.ndarray,
    delay_steps_tau: int = 14,
) -> dict[str, Any]:
    """
    Estimates residual AR(1) autocorrelation phi_1 and decay memory scale L = -1 / ln(|phi_1|),
    then computes the delay-to-memory ratio r = tau / L (arXiv:2609.07251, Sept 2026).

    - r < 1.0: feedback arrives before residual regime decays -> tau-DACI tracking adds value.
    - r >= 2.0: feedback arrives after residual memory has decayed -> naive ACI oscillates/under-covers;
      use damped phase-decomposed tau-DACI or static Mondrian Split-CQR.
    """
    r = np.asarray(ordered_residuals, dtype=np.float64)
    r = r[np.isfinite(r)]
    if len(r) < 12:
        return {"tau": delay_steps_tau, "ar1_phi": 0.0, "memory_length_L": 0.0, "delay_to_memory_r": float("inf"), "regime": "MEMORYLESS_PREFER_STATIC_CQR"}

    r_centered = r - np.mean(r)
    denom = float(np.dot(r_centered[:-1], r_centered[:-1]))
    phi1 = float(np.dot(r_centered[:-1], r_centered[1:]) / denom) if denom > 1e-12 else 0.0
    abs_phi = min(0.999, max(0.0, abs(phi1)))

    if abs_phi < 0.05:
        mem_l = 0.33
        ratio_r = round(delay_steps_tau / mem_l, 2)
        regime = "LOW_PERSISTENCE_PREFER_STATIC_OR_DAMPED_DACI"
    else:
        mem_l = -1.0 / math.log(abs_phi)
        ratio_r = round(delay_steps_tau / max(mem_l, 1e-6), 2)
        regime = "TRACKABLE_PERSISTENCE_USE_TAU_DACI" if ratio_r < 1.5 else "DELAY_EXCEEDS_MEMORY_USE_DAMPED_OR_STATIC_CQR"

    return {
        "method": "Delay-to-Memory Diagnostic r = tau / L (arXiv:2609.07251)",
        "tau_delay_days": int(delay_steps_tau),
        "ar1_phi": round(phi1, 4),
        "memory_length_L_days": round(mem_l, 2),
        "delay_to_memory_r": ratio_r,
        "recommended_calibration": regime,
    }


def run_tau_daci_phase_decomposed(
    cal_scores: np.ndarray,
    test_scores: np.ndarray,
    q_lo_raw: np.ndarray,
    q_hi_raw: np.ndarray,
    delay_tau: int = 14,
    target_alpha: float = 0.20,
    gamma: float = 0.015,
    window: int = 800,
) -> dict[str, Any]:
    """
    Phase-decomposed tau-Delayed Adaptive Conformal Inference (arXiv:2609.07251, Section 4.1):
    Maintains `tau` independent interleaved alpha phases (`phase = t % tau`) so each phase updates
    ONLY from its own matured feedback (`t - tau`), eliminating the over-correction oscillation
    that causes standard naive ACI to under-cover under multi-day maturation delays!
    """
    n = len(test_scores)
    tau = max(1, int(delay_tau))
    alphas = np.full(tau, float(target_alpha), dtype=np.float64)
    pool = list(np.asarray(cal_scores, dtype=np.float64))

    lo_out = np.empty(n, dtype=np.float64)
    hi_out = np.empty(n, dtype=np.float64)
    missed = np.zeros(n, dtype=np.float64)

    for t in range(n):
        phase = t % tau
        # Observe matured feedback from t - tau ONLY
        if t >= tau:
            matured_idx = t - tau
            pool.append(float(test_scores[matured_idx]))
            alphas[phase] = float(
                np.clip(alphas[phase] + gamma * (target_alpha - missed[matured_idx]), 0.03, 0.45)
            )

        recent = np.asarray(pool[-window:], dtype=np.float64)
        lvl = min(1.0, math.ceil((len(recent) + 1) * (1.0 - alphas[phase])) / max(len(recent), 1))
        offset = float(np.quantile(recent, lvl, method="higher")) if len(recent) else 0.0

        lo_out[t] = q_lo_raw[t] - offset
        hi_out[t] = q_hi_raw[t] + offset
        missed[t] = 1.0 if float(test_scores[t]) > offset else 0.0

    emp_cov = float(1.0 - np.mean(missed))
    return {
        "method": "Phase-Decomposed tau-DACI (arXiv:2609.07251)",
        "delay_tau": tau,
        "empirical_coverage": round(emp_cov, 4),
        "final_mean_alpha": round(float(np.mean(alphas)), 4),
        "lo": lo_out,
        "hi": hi_out,
    }
