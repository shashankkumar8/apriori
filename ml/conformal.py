"""
Transparent Conformal Uncertainty & Evaluation Module for Apriori.

Implements without black-box wrapper bugs (avoiding MAPIE quantile crossing):
  1. Split Conformalized Quantile Regression (Romano, Patterson & Candes, NeurIPS 2019)
  2. Row-wise Monotone Rearrangement (Chernozhukov, Fernandez-Val & Galichon, Econometrica 2010)
  3. Conformal Risk Control (Angelopoulos et al., ICLR 2024) for budget-weighted downside shortfall
  4. Proper Scoring & Slice Diagnostics: Coverage, MWI (Winkler), PFVA, Pinball Loss, WAPE, WCovGap
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np


def rearrange_quantiles(
    q_lo: np.ndarray,
    q_mid: np.ndarray,
    q_hi: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Chernozhukov et al. (2010) row-wise monotone rearrangement.
    Guarantees q_lo <= q_mid <= q_hi on 100% of rows (0.0% quantile crossing).
    """
    stacked = np.vstack([q_lo, q_mid, q_hi])
    sorted_q = np.sort(stacked, axis=0)
    return sorted_q[0], sorted_q[1], sorted_q[2]


def quantile_crossing_rate(
    q_lo: np.ndarray,
    q_mid: np.ndarray,
    q_hi: np.ndarray,
) -> float:
    crossed = (q_lo > q_mid) | (q_mid > q_hi) | (q_lo > q_hi)
    return float(np.mean(crossed)) if len(crossed) else 0.0


def pinball_loss(y_true: np.ndarray, y_pred: np.ndarray, alpha: float) -> float:
    diff = y_true - y_pred
    return float(np.mean(np.maximum(alpha * diff, (alpha - 1.0) * diff)))


def winkler_interval_score(
    y_true: np.ndarray,
    lo: np.ndarray,
    hi: np.ndarray,
    alpha: float = 0.20,
) -> float:
    """Mean Winkler Interval Score (lower is better; penalizes both width and miscoverage)."""
    width = hi - lo
    below = np.maximum(lo - y_true, 0.0)
    above = np.maximum(y_true - hi, 0.0)
    score = width + (2.0 / alpha) * (below + above)
    return float(np.mean(score))


@dataclass
class SplitCQRCalibrator:
    """Split-CQR calibrator in log-relative-lift space with optional Mondrian group offsets."""

    alpha: float = 0.20
    q_hat: float = 0.0
    const_half_width: float = 0.0
    group_q_hat: dict[str, float] = field(default_factory=dict)

    def fit(
        self,
        y_cal: np.ndarray,
        q_lo_cal: np.ndarray,
        q_mid_cal: np.ndarray,
        q_hi_cal: np.ndarray,
        groups: np.ndarray | None = None,
    ) -> SplitCQRCalibrator:
        n = len(y_cal)
        if n < 10:
            raise ValueError(f"Split-CQR requires >= 10 calibration rows, got {n}.")

        q_lo, q_mid, q_hi = rearrange_quantiles(q_lo_cal, q_mid_cal, q_hi_cal)

        # Romano et al. (2019) finite-sample conformity score
        scores = np.maximum(q_lo - y_cal, y_cal - q_hi)
        level = min(1.0, np.ceil((n + 1) * (1.0 - self.alpha)) / n)
        self.q_hat = float(np.quantile(scores, level, method="higher"))

        self.group_q_hat = {}
        if groups is not None:
            for g in np.unique(groups):
                sel = scores[groups == g]
                if len(sel) >= 30:
                    lv = min(1.0, np.ceil((len(sel) + 1) * (1.0 - self.alpha)) / len(sel))
                    self.group_q_hat[str(g)] = float(np.quantile(sel, lv, method="higher"))

        # Constant-width residual conformal baseline for PFVA comparison
        abs_res = np.abs(y_cal - q_mid)
        self.const_half_width = float(np.quantile(abs_res, level, method="higher"))
        return self

    def predict(
        self,
        q_lo_raw: np.ndarray,
        q_mid_raw: np.ndarray,
        q_hi_raw: np.ndarray,
        groups: np.ndarray | None = None,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        q_lo, q_mid, q_hi = rearrange_quantiles(q_lo_raw, q_mid_raw, q_hi_raw)
        offset = np.full(len(q_lo), self.q_hat)
        if groups is not None and self.group_q_hat:
            offset = np.array([self.group_q_hat.get(str(g), self.q_hat) for g in groups])
        cal_lo = np.minimum(q_lo - offset, q_mid)
        cal_hi = np.maximum(q_hi + offset, q_mid)
        return rearrange_quantiles(cal_lo, q_mid, cal_hi)

    def predict_constant_baseline(
        self,
        q_mid_raw: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray]:
        return q_mid_raw - self.const_half_width, q_mid_raw + self.const_half_width


@dataclass
class ConformalRiskController:
    """
    Conformal Risk Control (Angelopoulos et al., ICLR 2024) tuning a conservative
    portfolio floor multiplier eta in [0.50, 1.00] to bound expected budget-weighted
    relative shortfall below target_risk (default 0.12).
    """

    target_risk: float = 0.12
    eta: float = 1.0
    calibrated_empirical_risk: float = 0.0

    def fit(
        self,
        y_true_views: np.ndarray,
        pred_floor_views: np.ndarray,
        weights: np.ndarray | None = None,
    ) -> ConformalRiskController:
        n = len(y_true_views)
        if n < 10:
            raise ValueError(f"CRC requires >= 10 calibration rows, got {n}.")

        w = np.ones(n, dtype=float) if weights is None else np.asarray(weights, dtype=float)
        w = w / np.sum(w)

        grid = np.linspace(1.00, 0.50, 101)
        chosen_eta = 0.50
        chosen_risk = 1.0

        for cand_eta in grid:
            scaled_floor = np.maximum(pred_floor_views * cand_eta, 1.0)
            losses = np.clip((scaled_floor - y_true_views) / scaled_floor, 0.0, 1.0)
            crc_bound = (n / (n + 1.0)) * float(np.sum(w * losses)) + (1.0 / (n + 1.0))
            if crc_bound <= self.target_risk:
                chosen_eta = float(cand_eta)
                chosen_risk = crc_bound
                break
            chosen_risk = crc_bound

        self.eta = round(chosen_eta, 4)
        self.calibrated_empirical_risk = round(chosen_risk, 4)
        return self


def compute_empirical_bayes_shrinkage(
    raw_lift: float,
    vertical_prior_lift: float,
    n_format_posts: int,
    tau: float = 8.0,
) -> tuple[float, float, float, str]:
    """
    Shrinks sparse creator format lift toward the vertical prior and returns:
      (shrunk_lift, eb_weight, variance_inflation_factor, data_support_badge)
    """
    n = max(int(n_format_posts), 0)
    weight = n / (n + tau)
    shrunk = weight * raw_lift + (1.0 - weight) * vertical_prior_lift
    inflation = float(np.sqrt(1.0 + tau / max(n, 1)))

    if n >= 8:
        badge = "high_support"
    elif n >= 2:
        badge = "shrunk_prior"
    else:
        badge = "extrapolated_format"

    return float(shrunk), float(weight), inflation, badge


def evaluate_slice_coverage(
    y_true: np.ndarray,
    lo: np.ndarray,
    hi: np.ndarray,
    slice_keys: list[str],
    target_coverage: float = 0.80,
    min_slice_posts: int = 30,
) -> dict[str, Any]:
    """Computes per-slice empirical coverage, Mean CovGap, and Worst-Slice WCovGap."""
    covered = (y_true >= lo) & (y_true <= hi)
    unique_slices = sorted(set(slice_keys))
    slice_reports: list[dict[str, Any]] = []
    valid_gaps: list[float] = []

    for key in unique_slices:
        mask = np.array([k == key for k in slice_keys], dtype=bool)
        count = int(np.sum(mask))
        cov = float(np.mean(covered[mask])) if count else 0.0
        gap = abs(cov - target_coverage)
        low_sample = count < min_slice_posts
        if not low_sample:
            valid_gaps.append(gap)
        slice_reports.append({
            "slice": key,
            "n_posts": count,
            "empirical_coverage": round(cov, 4),
            "abs_gap": round(gap, 4),
            "status": "LOW_SAMPLE_SLICE" if low_sample else "OK",
        })

    worst_slice = max(
        (s for s in slice_reports if s["status"] == "OK"),
        key=lambda s: s["abs_gap"],
        default=None,
    )
    return {
        "slices": slice_reports,
        "mean_cov_gap": round(float(np.mean(valid_gaps)), 4) if valid_gaps else None,
        "worst_cov_gap": worst_slice["abs_gap"] if worst_slice else None,
        "worst_slice": worst_slice,
    }
