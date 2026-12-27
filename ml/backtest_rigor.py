"""
Honest Check #2 Recent-Average Baselines & Check #4 Multi-Post Policy Backtest with
Greedy Most-Followed Baseline + Creator-Clustered Bootstrap 95% Confidence Intervals.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def compute_recent_average_baselines(
    feat_df: pd.DataFrame,
    cal_end_utc: str,
    recent_k: int = 5,
) -> pd.DataFrame:
    """
    Computes strictly causal recent-K-post mean & median baselines per (creator, format)
    clamped at cal_end_utc, directly matching Live2.ai's "creator's own recent average" check.
    """
    cutoff_ts = pd.Timestamp(cal_end_utc)
    hist = feat_df[feat_df["published_at"] <= cutoff_ts].sort_values("published_at")
    stats: list[dict[str, Any]] = []

    for (cid, fmt), grp in hist.groupby(["creator_alias_id", "format_type"]):
        tail_views = grp["views"].tail(recent_k).to_numpy(dtype=float)
        tail_log = np.log1p(tail_views)
        stats.append(
            {
                "creator_alias_id": cid,
                "format_type": fmt,
                "recent5_mean_views": float(np.mean(tail_views)),
                "recent5_median_views": float(np.median(tail_views)),
                "recent5_mean_log_views": float(np.mean(tail_log)),
            }
        )
    return pd.DataFrame(stats)


def greedy_most_followed_allocation(
    creator_df: pd.DataFrame,
    cost_col: str,
    budget_inr: float = 1_000_000.0,
    max_creator_share: float = 0.30,
) -> list[dict[str, Any]]:
    """
    True Naive 'Most-Followed' Baseline: sorts creators strictly by current_subscribers DESC
    and buys 1 post from each largest creator sequentially until budget is exhausted.
    Zero knapsack tie distortion when price is proportional to subscribers.
    """
    ordered = creator_df.sort_values(
        ["current_subscribers", "creator_alias_id"], ascending=[False, True]
    )
    remaining = float(budget_inr)
    max_single = float(budget_inr) * max_creator_share
    picked: list[dict[str, Any]] = []

    for _, row in ordered.iterrows():
        fee = float(row[cost_col])
        if fee <= remaining and fee <= max_single:
            picked.append(
                {
                    "creator_alias_id": row["creator_alias_id"],
                    "posts": 1,
                    "unit_fee_inr": int(fee),
                    "total_fee_inr": int(fee),
                    "realized_views": float(row["realized_mean_views"]),
                }
            )
            remaining -= fee
    return picked


def bootstrap_lift_ci_by_creator(
    apriori_selected_views: np.ndarray,
    baseline_selected_views: np.ndarray,
    n_boot: int = 1000,
    seed: int = 42,
) -> dict[str, float]:
    """
    Creator-clustered bootstrap 95% confidence interval for percentage lift of Apriori's
    selected portfolio over the naive Most-Followed portfolio.
    """
    if len(apriori_selected_views) == 0 or len(baseline_selected_views) == 0:
        return {"lift_pct_point": 0.0, "ci95_low_pct": 0.0, "ci95_high_pct": 0.0}

    rng = np.random.default_rng(seed)
    n_a = len(apriori_selected_views)
    n_b = len(baseline_selected_views)

    point_a = float(np.sum(apriori_selected_views))
    point_b = max(1.0, float(np.sum(baseline_selected_views)))
    point_lift = ((point_a - point_b) / point_b) * 100.0

    lifts = np.empty(n_boot, dtype=float)
    for b in range(n_boot):
        a_sum = float(np.sum(rng.choice(apriori_selected_views, size=n_a, replace=True)))
        b_sum = max(1.0, float(np.sum(rng.choice(baseline_selected_views, size=n_b, replace=True))))
        lifts[b] = ((a_sum - b_sum) / b_sum) * 100.0

    lo, hi = np.quantile(lifts, [0.025, 0.975])
    return {
        "lift_pct_point": round(point_lift, 2),
        "ci95_low_pct": round(float(lo), 2),
        "ci95_high_pct": round(float(hi), 2),
    }
