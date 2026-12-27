"""
Apriori Unified MLOps Data & Covariate Drift Monitor (PSI + Two-Sample Kolmogorov-Smirnov).

Computes both `train -> test` and `cal -> test` Population Stability Index (PSI) plus
two-sample KS statistics and per-vertical target shift, persisting `ml/artifacts/drift_report.json`
for live visibility on `GET /api/trust/drift` and `/trust`.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import ks_2samp

ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
FEATURES = [
    "fmt_median_log_views",
    "fmt_mad_log_views",
    "ewma3_delta",
    "duration_sec",
    "log_duration_sec",
    "sponsor_density_60d",
    "days_since_prev_upload",
    "target_log_lift",
]


def psi(expected: np.ndarray, actual: np.ndarray, bins: int = 10) -> float:
    """Population Stability Index (PSI) with quantile binning and epsilon smoothing."""
    exp = np.asarray(expected, dtype=float)
    act = np.asarray(actual, dtype=float)
    exp = exp[np.isfinite(exp)]
    act = act[np.isfinite(act)]
    if len(exp) < 10 or len(act) < 10:
        return 0.0
    edges = np.unique(np.quantile(exp, np.linspace(0.0, 1.0, bins + 1)))
    if len(edges) < 3:
        return 0.0
    edges[0], edges[-1] = -np.inf, np.inf
    e = np.clip(np.histogram(exp, edges)[0] / len(exp), 1e-4, None)
    a = np.clip(np.histogram(act, edges)[0] / len(act), 1e-4, None)
    return float(max(0.0, np.sum((a - e) * np.log(a / e))))


def classify_psi(val: float) -> str:
    if val > 0.25:
        return "retrain"
    if val > 0.10:
        return "watch"
    return "stable"


def report(frame: pd.DataFrame) -> dict[str, Any]:
    """Computes PSI + KS drift diagnostics across train->test and cal->test splits."""
    train = frame[frame["split"] == "train"]
    cal = frame[frame["split"] == "cal"]
    recent = frame[frame["split"] == "test"]
    ref = cal if len(cal) >= 30 else train

    scores: dict[str, float] = {}
    status: dict[str, str] = {}
    details: list[dict[str, Any]] = []

    for col in FEATURES:
        if col not in frame.columns:
            continue
        tr_vals = train[col].dropna().to_numpy(dtype=float)
        ref_vals = ref[col].dropna().to_numpy(dtype=float)
        te_vals = recent[col].dropna().to_numpy(dtype=float)
        if len(tr_vals) < 10 or len(te_vals) < 10:
            continue

        val_train = round(psi(tr_vals, te_vals), 4)
        val_cal = round(psi(ref_vals, te_vals), 4) if len(ref_vals) >= 10 else val_train
        ks_stat, ks_p = ks_2samp(ref_vals, te_vals) if len(ref_vals) >= 10 else (0.0, 1.0)

        scores[col] = val_train
        status[col] = classify_psi(val_train)
        details.append({
            "feature": col,
            "psi_train_to_test": val_train,
            "psi_cal_to_test": val_cal,
            "status": status[col],
            "ks_statistic": round(float(ks_stat), 4),
            "ks_p_value": round(float(ks_p), 6),
            "cal_median": round(float(np.median(ref_vals)), 4) if len(ref_vals) else None,
            "test_median": round(float(np.median(te_vals)), 4) if len(te_vals) else None,
        })

    vertical_shift: list[dict[str, Any]] = []
    if "vertical" in frame.columns and "log_views" in frame.columns:
        for vert, v_te in recent.groupby("vertical"):
            v_ref = ref[ref["vertical"] == vert]
            if len(v_ref) < 20 or len(v_te) < 20:
                continue
            v_psi = round(psi(v_ref["log_views"].to_numpy(float), v_te["log_views"].to_numpy(float)), 4)
            vertical_shift.append({
                "vertical": str(vert),
                "n_ref": len(v_ref),
                "n_test": len(v_te),
                "log_views_psi": v_psi,
                "status": classify_psi(v_psi),
            })

    max_psi = max(scores.values(), default=0.0)
    return {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "psi": scores,
        "status": status,
        "max_feature_psi": round(float(max_psi), 4),
        "overall_status": classify_psi(max_psi),
        "retrain_recommended": max_psi > 0.25,
        "feature_details": details,
        "vertical_target_drift": vertical_shift,
        "note": "0.10 (watch) and 0.25 (retrain) are customary rule-of-thumb PSI thresholds paired with two-sample KS statistics.",
    }


if __name__ == "__main__":
    out = report(pd.read_parquet(ARTIFACTS / "feature_snapshots.parquet"))
    (ARTIFACTS / "drift_report.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps({"overall_status": out["overall_status"], "status": out["status"]}, indent=2))
