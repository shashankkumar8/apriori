"""
Hypothetical Future Campaign Post Feature Synthesizer & Native TreeSHAP Reason Codes.

Fixes the live-scoring bug where rescoring a creator's last historical post carried over
that old post's duration, title embedding, publish day-of-week, and upload gap.
Instead constructs a clean hypothetical sponsored campaign post as of `simulated_today_utc`
using strictly matured history (<= cal_end_utc) and computes native LightGBM TreeSHAP
(`pred_contrib=True`) top-3 per-creator reason codes + Rising-Creator identification.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import numpy as np
import pandas as pd

FEATURE_LABELS: dict[str, str] = {
    "ewma3_delta": "Recent 3-post momentum vs. usual median",
    "ewma7_delta": "Recent 7-post momentum vs. usual median",
    "ewma15_delta": "15-post trend consistency",
    "fmt_median_log_views": "Historical format baseline scale",
    "fmt_mad_log_views": "View stability (low MAD dispersion)",
    "fmt_median_eng_rate": "Audience engagement rate",
    "is_sponsored_cue": "Expected sponsored-post decay adjustment",
    "sponsored_vs_organic_delta": "Creator historical sponsored vs. organic resilience",
    "sponsor_density_60d": "Recent 60-day sponsorship density (ad-fatigue)",
    "organic_niche_mentions_180d": "Unprompted organic category affinity (180d)",
    "n_format_posts_prior": "Format sample-size support",
    "vertical_trend_m": "Category trend momentum (Trend Scout)",
    "title_top_quartile_cos_sim": "Topic alignment with creator's top-performing posts",
    "days_since_prev_upload": "Upload cadence regularity",
}


def build_hypothetical_campaign_rows(
    feat_df: pd.DataFrame,
    cal_end_utc: str,
    trend_map: dict[str, float],
    feature_cols: list[str],
) -> pd.DataFrame:
    """
    Constructs one clean hypothetical next sponsored campaign post per (creator_alias_id, format_type)
    strictly from matured historical rows (published_at <= cal_end_utc).
    Zero stale single-post title/duration carry-over.
    """
    cutoff_ts = pd.Timestamp(cal_end_utc)
    hist = feat_df[feat_df["published_at"] <= cutoff_ts].copy()
    if hist.empty:
        raise ValueError("No matured historical rows found <= cal_end_utc.")

    svd_cols = [c for c in feature_cols if c.startswith("svd_")]
    rows: list[dict[str, Any]] = []

    for (cid, fmt), grp in hist.groupby(["creator_alias_id", "format_type"], sort=True):
        grp = grp.sort_values("published_at")
        vert = str(grp["vertical"].iloc[0])
        lvs = grp["log_views"].to_numpy(dtype=float)
        ers = grp["eng_rate"].to_numpy(dtype=float)
        med_lv = float(np.median(lvs))
        mad_lv = float(np.median(np.abs(lvs - med_lv)))

        ewma3 = float(pd.Series(lvs).ewm(span=3).mean().iloc[-1])
        ewma7 = float(pd.Series(lvs).ewm(span=7).mean().iloc[-1])
        ewma15 = float(pd.Series(lvs).ewm(span=15).mean().iloc[-1])

        c_all = hist[hist["creator_alias_id"] == cid].sort_values("published_at")
        gap_days = c_all["published_at"].diff().dt.total_seconds().dropna().to_numpy(dtype=float) / 86400.0
        med_gap = float(np.clip(np.median(gap_days), 0.5, 60.0)) if len(gap_days) > 0 else 14.0

        c_spons = c_all["is_sponsored_cue"].to_numpy(dtype=bool)
        c_lvs = c_all["log_views"].to_numpy(dtype=float)
        spon_delta = (
            float(np.median(c_lvs[c_spons]) - np.median(c_lvs[~c_spons]))
            if (np.any(c_spons) and np.any(~c_spons))
            else 0.0
        )

        win60 = c_all["published_at"] >= (cutoff_ts - timedelta(days=60))
        win180 = c_all["published_at"] >= (cutoff_ts - timedelta(days=180))
        spon_60d = float(c_all.loc[win60, "is_sponsored_cue"].mean()) if win60.any() else 0.0
        org_180d = (
            int(c_all.loc[win180, "is_organic_vertical_match"].sum())
            if "is_organic_vertical_match" in c_all.columns and win180.any()
            else int(grp["organic_niche_mentions_180d"].iloc[-1])
        )

        med_dur = float(np.median(grp["duration_sec"].to_numpy(dtype=float)))
        med_cos = float(np.median(grp["title_top_quartile_cos_sim"].to_numpy(dtype=float)))

        rec: dict[str, Any] = {
            "creator_alias_id": cid,
            "vertical": vert,
            "format_type": fmt,
            "is_short": 1 if fmt == "short" else 0,
            "duration_sec": med_dur,
            "log_duration_sec": float(np.log1p(max(0.0, med_dur))),
            "publish_dow": 3,
            "is_sponsored_cue": 1,
            "n_format_posts_prior": float(len(grp)),
            "n_creator_posts_prior": float(len(c_all)),
            "fmt_median_log_views": med_lv,
            "fmt_mad_log_views": mad_lv,
            "ewma3_log_views": ewma3,
            "ewma7_log_views": ewma7,
            "ewma15_log_views": ewma15,
            "ewma3_delta": ewma3 - med_lv,
            "ewma7_delta": ewma7 - med_lv,
            "ewma15_delta": ewma15 - med_lv,
            "fmt_median_eng_rate": float(np.median(ers)),
            "days_since_prev_upload": med_gap,
            "creator_sponsored_ratio": float(np.mean(c_spons)),
            "sponsored_vs_organic_delta": spon_delta,
            "sponsor_density_60d": spon_60d,
            "organic_niche_mentions_180d": float(org_180d),
            "title_top_quartile_cos_sim": med_cos,
            "vertical_trend_m": float(trend_map.get(vert, 1.0)),
            "is_rising_creator": bool((ewma3 - med_lv) >= 0.12 and len(grp) >= 5),
        }

        if svd_cols:
            centroid = grp[svd_cols].tail(10).mean(axis=0).to_numpy(dtype=float)
            for j, col in enumerate(svd_cols):
                rec[col] = float(centroid[j])

        rows.append(rec)

    out_df = pd.DataFrame(rows)
    for col in feature_cols:
        if col not in out_df.columns:
            out_df[col] = 0.0
    return out_df


def extract_treeshap_reason_codes(
    lgb_q50_model: Any,
    x_df: pd.DataFrame,
    feature_cols: list[str],
    top_k: int = 3,
) -> list[list[dict[str, Any]]]:
    """
    Computes exact native LightGBM TreeSHAP attributions (`pred_contrib=True`, zero extra deps)
    and returns the top-k human-readable positive/negative reason codes per candidate row.
    """
    contribs = np.asarray(lgb_q50_model.predict(x_df[feature_cols], pred_contrib=True), dtype=float)
    shap_vals = contribs[:, : len(feature_cols)]

    all_reasons: list[list[dict[str, Any]]] = []
    for i in range(shap_vals.shape[0]):
        row_s = shap_vals[i]
        grouped: dict[str, float] = {}
        svd_sum = 0.0
        for col, val in zip(feature_cols, row_s, strict=True):
            if col.startswith("svd_"):
                svd_sum += float(val)
            else:
                grouped[col] = float(val)
        if any(c.startswith("svd_") for c in feature_cols):
            grouped["title_top_quartile_cos_sim"] = grouped.get("title_top_quartile_cos_sim", 0.0) + svd_sum

        ranked = sorted(grouped.items(), key=lambda kv: abs(kv[1]), reverse=True)[:top_k]
        reasons = [
            {
                "feature": feat,
                "label": FEATURE_LABELS.get(feat, feat.replace("_", " ")),
                "shap_log_lift": round(val, 4),
                "direction": "positive" if val >= 0 else "negative",
            }
            for feat, val in ranked
        ]
        all_reasons.append(reasons)
    return all_reasons
