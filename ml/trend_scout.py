"""
Apriori Agent 1 — Trend Scout (Pre-Cutoff Weekly Velocity & Damped Holt-Winters Forecaster).

Computes topic/vertical momentum strictly on posts matured before simulated_today_utc - 14d
and emits trend_state (Accelerating | Steady | Peaking) plus bounded multiplier m_trend in [0.85, 1.25].
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from statsmodels.tsa.holtwinters import ExponentialSmoothing

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS_DIR = ROOT / "ml" / "artifacts"
FEATURES_PATH = ARTIFACTS_DIR / "feature_snapshots.parquet"
OUT_PATH = ARTIFACTS_DIR / "trend_signals.json"


def fit_topic_trend(weekly_series: pd.Series) -> dict[str, Any]:
    """Fits damped Holt-Winters smoothing (with robust slope fallback for short series)."""
    vals = weekly_series.astype(float).to_numpy()
    if len(vals) < 6 or np.allclose(vals, vals[0]):
        return {
            "trend_state": "Steady",
            "velocity_4w_pct": 0.0,
            "forecast_4w_lift_pct": 0.0,
            "m_trend": 1.0,
            "weeks_observed": len(vals),
            "method": "fallback_insufficient_weeks",
        }

    recent_4w = float(np.mean(vals[-4:]))
    prior_4w = float(np.mean(vals[-8:-4])) if len(vals) >= 8 else float(np.mean(vals[:-4]))
    vel_pct = ((recent_4w - prior_4w) / max(prior_4w, 1e-6)) * 100.0

    try:
        model = ExponentialSmoothing(
            vals,
            trend="add",
            damped_trend=True,
            seasonal=None,
            initialization_method="estimated",
        ).fit(optimized=True)
        forecast_4w = float(np.mean(model.forecast(4)))
        fcst_lift_pct = ((forecast_4w - recent_4w) / max(recent_4w, 1e-6)) * 100.0
        method = "damped_holt_winters"
    except Exception:
        fcst_lift_pct = vel_pct * 0.5
        method = "linear_velocity_fallback"

    blended_signal = 0.65 * vel_pct + 0.35 * fcst_lift_pct
    if blended_signal >= 10.0:
        state = "Accelerating"
    elif blended_signal <= -8.0:
        state = "Peaking"
    else:
        state = "Steady"

    m_trend = float(np.clip(1.0 + (blended_signal / 100.0) * 0.55, 0.85, 1.25))

    return {
        "trend_state": state,
        "velocity_4w_pct": round(float(vel_pct), 2),
        "forecast_4w_lift_pct": round(float(fcst_lift_pct), 2),
        "m_trend": round(m_trend, 4),
        "weeks_observed": len(vals),
        "method": method,
    }


def run_trend_scout(feat_df: pd.DataFrame) -> dict[str, Any]:
    """Computes strictly pre-cutoff (train + cal) weekly topic trends."""
    pre_df = feat_df[feat_df["split"].isin(["train", "cal"])].copy()
    pre_df["week_start"] = pre_df["published_at"].dt.tz_convert(None).dt.to_period("W").apply(lambda p: p.start_time)

    weekly_total = pre_df.groupby("week_start")["views"].sum().sort_index()
    signals: dict[str, Any] = {}

    for vertical, grp in pre_df.groupby("vertical"):
        v_weekly = grp.groupby("week_start")["views"].sum().reindex(weekly_total.index, fill_value=0.0)
        v_share = v_weekly / np.maximum(weekly_total.to_numpy(), 1.0)
        signals[vertical] = fit_topic_trend(v_share)

    return {"vertical_trends": signals}


def main() -> None:
    if not FEATURES_PATH.exists():
        raise FileNotFoundError(f"Missing {FEATURES_PATH}. Run `python -m ml.feature_store` first.")
    df = pd.read_parquet(FEATURES_PATH)
    result = run_trend_scout(df)
    OUT_PATH.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"[OK] Trend Scout wrote {len(result['vertical_trends'])} vertical forecasts -> {OUT_PATH}")
    for vert, info in result["vertical_trends"].items():
        print(f"  - {vert:20s}: {info['trend_state']:12s} | 4w_vel={info['velocity_4w_pct']:+.1f}% | m_trend={info['m_trend']}")


if __name__ == "__main__":
    main()
