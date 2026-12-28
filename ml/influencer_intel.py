"""
Apriori Agent 2 — Influencer Intel (Trained ML Core).

- Predicts format-normalized within-creator log-relative lift via LightGBM Quantiles (q10, q50, q90).
- Applies Empirical-Bayes cold-start shrinkage (tau = 8) & data-support badges.
- Calibrates per-post 80% Apriori Bands via custom Split-CQR + Chernozhukov monotone rearrangement (0.0% crossing).
- Tunes portfolio downside shortfall factor eta via Conformal Risk Control (CRC).
- Runs a 2-row SPO leverage-weighting ablation (unweighted vs leverage-weighted).
"""

from __future__ import annotations

import hashlib
import json
import pickle
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd
import yaml

from ml.conformal import (
    ConformalRiskController,
    SplitCQRCalibrator,
    compute_empirical_bayes_shrinkage,
    quantile_crossing_rate,
    rearrange_quantiles,
)
from ml.lab.duan_cvar import apply_duan_smearing, fit_duan_smearing_factors
from ml.next_post_forecast import (
    build_hypothetical_campaign_rows,
    extract_treeshap_reason_codes,
)

ROOT = Path(__file__).resolve().parents[1]
TIME_CONFIG_PATH = ROOT / "config" / "time_windows.yaml"
ARTIFACTS_DIR = ROOT / "ml" / "artifacts"
FEATURES_PATH = ARTIFACTS_DIR / "feature_snapshots.parquet"
TREND_PATH = ARTIFACTS_DIR / "trend_signals.json"
BUNDLE_PATH = ARTIFACTS_DIR / "influencer_intel_bundle.pkl"
MANIFEST_PATH = ARTIFACTS_DIR / "model_manifest.json"
CREATOR_SCORES_PATH = ARTIFACTS_DIR / "creator_intel_scores.json"

BASE_FEATURE_COLS = [
    "is_short",
    "duration_sec",
    "log_duration_sec",
    "publish_dow",
    "is_sponsored_cue",
    "n_format_posts_prior",
    "n_creator_posts_prior",
    "fmt_median_log_views",
    "fmt_mad_log_views",
    "ewma3_log_views",
    "ewma7_log_views",
    "ewma15_log_views",
    "ewma3_delta",
    "ewma7_delta",
    "ewma15_delta",
    "fmt_median_eng_rate",
    "days_since_prev_upload",
    "creator_sponsored_ratio",
    "sponsored_vs_organic_delta",
    "sponsor_density_60d",
    "organic_niche_mentions_180d",
    "title_top_quartile_cos_sim",
    "vertical_trend_m",
]


def get_feature_columns(df: pd.DataFrame) -> list[str]:
    svd_cols = sorted(c for c in df.columns if c.startswith("svd_"))
    return BASE_FEATURE_COLS + svd_cols


def _train_quantile_ensemble(
    X_train: pd.DataFrame,
    y_train: np.ndarray,
    published_at: pd.Series,
    sample_weight: np.ndarray | None = None,
) -> dict[str, lgb.LGBMRegressor]:
    """
    Regularized LightGBM quantile ensemble with early stopping on the strict
    chronological last 15% of `train_df` — leaving `cal_df` and `test_df` untouched.
    """
    order = np.argsort(published_at.to_numpy())
    n_total = len(order)
    split_idx = max(1, int(n_total * 0.85))
    fit_idx = order[:split_idx]
    val_idx = order[split_idx:]

    X_fit = X_train.iloc[fit_idx]
    y_fit = y_train[fit_idx]
    w_fit = None if sample_weight is None else sample_weight[fit_idx]

    X_val = X_train.iloc[val_idx]
    y_val = y_train[val_idx]
    w_val = None if sample_weight is None else sample_weight[val_idx]

    models: dict[str, lgb.LGBMRegressor] = {}
    for label, alpha in [("q10", 0.10), ("q50", 0.50), ("q90", 0.90)]:
        reg = lgb.LGBMRegressor(
            objective="quantile",
            alpha=alpha,
            n_estimators=400,
            learning_rate=0.03,
            max_depth=5,
            num_leaves=15,
            min_child_samples=60,
            reg_alpha=1.5,
            reg_lambda=10.0,
            subsample=0.80,
            subsample_freq=1,
            colsample_bytree=0.75,
            random_state=42,
            verbosity=-1,
        )
        reg.fit(
            X_fit,
            y_fit,
            sample_weight=w_fit,
            eval_set=[(X_val, y_val)],
            eval_sample_weight=None if w_val is None else [w_val],
            callbacks=[lgb.early_stopping(30, verbose=False)],
        )
        models[label] = reg
    return models


def predict_raw_shrunk_quantiles(
    models: dict[str, lgb.LGBMRegressor],
    df_subset: pd.DataFrame,
    feature_cols: list[str],
    vertical_priors: dict[str, float],
    tau: float = 8.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Applies Empirical-Bayes cold-start shrinkage and sparse-sample width scaling
    BEFORE Split-CQR calibration so CQR calibrates the actual post-shrinkage quantiles.
    """
    X = df_subset[feature_cols]
    raw_lo = models["q10"].predict(X)
    raw_mid = models["q50"].predict(X)
    raw_hi = models["q90"].predict(X)
    raw_lo, raw_mid, raw_hi = rearrange_quantiles(raw_lo, raw_mid, raw_hi)

    n_fmt = df_subset["n_format_posts_prior"].to_numpy()
    verts = df_subset["vertical"].to_numpy()
    n = len(df_subset)
    shrunk_lo = np.empty(n, dtype=float)
    shrunk_mid = np.empty(n, dtype=float)
    shrunk_hi = np.empty(n, dtype=float)
    eb_weights = np.empty(n, dtype=float)
    support_badges: list[str] = []

    for i in range(n):
        prior_lift = float(vertical_priors.get(verts[i], 0.0))
        s_mid, w, infl, badge = compute_empirical_bayes_shrinkage(
            float(raw_mid[i]), prior_lift, int(n_fmt[i]), tau=tau
        )
        half_lo = max(0.05, float(raw_mid[i] - raw_lo[i])) * infl
        half_hi = max(0.05, float(raw_hi[i] - raw_mid[i])) * infl
        shrunk_mid[i] = s_mid
        shrunk_lo[i] = s_mid - half_lo
        shrunk_hi[i] = s_mid + half_hi
        eb_weights[i] = w
        support_badges.append(badge)

    shrunk_lo, shrunk_mid, shrunk_hi = rearrange_quantiles(shrunk_lo, shrunk_mid, shrunk_hi)
    return shrunk_lo, shrunk_mid, shrunk_hi, eb_weights, np.array(support_badges, dtype=object)


def predict_calibrated_views(
    models: dict[str, lgb.LGBMRegressor],
    cqr_by_format: dict[str, SplitCQRCalibrator] | SplitCQRCalibrator,
    df_subset: pd.DataFrame,
    feature_cols: list[str],
    vertical_priors: dict[str, float],
) -> dict[str, np.ndarray]:
    """
    Predicts EB-shrunk quantiles FIRST, then applies format-stratified Split-CQR
    calibration and Chernozhukov rearrangement (0.0% crossing).
    """
    shrunk_lo, shrunk_mid, shrunk_hi, eb_weights, support_badges = predict_raw_shrunk_quantiles(
        models, df_subset, feature_cols, vertical_priors, tau=8.0
    )

    n = len(df_subset)
    cal_lo = np.empty(n, dtype=float)
    cal_mid = np.empty(n, dtype=float)
    cal_hi = np.empty(n, dtype=float)

    if isinstance(cqr_by_format, dict):
        fmts = df_subset["format_type"].to_numpy()
        fallback_cqr = next(iter(cqr_by_format.values()))
        for fmt in np.unique(fmts):
            mask = fmts == fmt
            cal = cqr_by_format.get(str(fmt), fallback_cqr)
            lo_m, mid_m, hi_m = cal.predict(shrunk_lo[mask], shrunk_mid[mask], shrunk_hi[mask])
            cal_lo[mask], cal_mid[mask], cal_hi[mask] = lo_m, mid_m, hi_m
    else:
        cal_lo, cal_mid, cal_hi = cqr_by_format.predict(shrunk_lo, shrunk_mid, shrunk_hi)

    cal_lo, cal_mid, cal_hi = rearrange_quantiles(cal_lo, cal_mid, cal_hi)
    assert quantile_crossing_rate(cal_lo, cal_mid, cal_hi) == 0.0

    base_lv = df_subset["fmt_median_log_views"].to_numpy()
    pred_lo_views = np.maximum(np.expm1(cal_lo + base_lv), 1.0)
    pred_mid_views = np.maximum(np.expm1(cal_mid + base_lv), 1.0)
    pred_hi_views = np.maximum(np.expm1(cal_hi + base_lv), 1.0)
    pred_lo_views, pred_mid_views, pred_hi_views = rearrange_quantiles(
        pred_lo_views, pred_mid_views, pred_hi_views
    )

    return {
        "log_lift_q10": cal_lo,
        "log_lift_q50": cal_mid,
        "log_lift_q90": cal_hi,
        "views_q10": pred_lo_views,
        "views_q50": pred_mid_views,
        "views_q90": pred_hi_views,
        "eb_weight": eb_weights,
        "support_badge": support_badges,
    }


def train_and_persist() -> dict[str, Any]:
    if not FEATURES_PATH.exists():
        raise FileNotFoundError(f"Missing {FEATURES_PATH}. Run feature_store first.")
    if not TREND_PATH.exists():
        raise FileNotFoundError(f"Missing {TREND_PATH}. Run trend_scout first.")

    df = pd.read_parquet(FEATURES_PATH)
    trend_data = json.loads(TREND_PATH.read_text(encoding="utf-8"))["vertical_trends"]
    df["vertical_trend_m"] = df["vertical"].map(lambda v: trend_data.get(v, {}).get("m_trend", 1.0)).astype(float)

    feature_cols = get_feature_columns(df)
    train_df = df[df["split"] == "train"].copy()
    cal_df = df[df["split"] == "cal"].copy()

    if len(train_df) < 100 or len(cal_df) < 50:
        raise RuntimeError(f"Insufficient split sizes: train={len(train_df)}, cal={len(cal_df)}")

    vertical_priors = train_df.groupby("vertical")["target_log_lift"].median().to_dict()

    models = _train_quantile_ensemble(
        train_df[feature_cols],
        train_df["target_log_lift"].to_numpy(),
        published_at=train_df["published_at"],
    )

    spo_weights = np.log1p(np.expm1(train_df["fmt_median_log_views"].to_numpy()))
    spo_models = _train_quantile_ensemble(
        train_df[feature_cols],
        train_df["target_log_lift"].to_numpy(),
        published_at=train_df["published_at"],
        sample_weight=spo_weights,
    )

    # Apply EB shrinkage & width scaling FIRST, then fit Mondrian format-conditional Split-CQR on cal_df
    shrunk_lo_cal, shrunk_mid_cal, shrunk_hi_cal, _, _ = predict_raw_shrunk_quantiles(
        models, cal_df, feature_cols, vertical_priors, tau=8.0
    )
    y_cal = cal_df["target_log_lift"].to_numpy()
    cal_fmts = cal_df["format_type"].to_numpy()

    cqr = SplitCQRCalibrator(alpha=0.20).fit(
        y_cal, shrunk_lo_cal, shrunk_mid_cal, shrunk_hi_cal, groups=cal_fmts
    )
    cqr_by_format: dict[str, SplitCQRCalibrator] = {}
    for fmt in ("short", "long"):
        mask = cal_fmts == fmt
        if int(np.sum(mask)) >= 10:
            cqr_by_format[fmt] = SplitCQRCalibrator(alpha=0.20).fit(
                y_cal[mask],
                shrunk_lo_cal[mask],
                shrunk_mid_cal[mask],
                shrunk_hi_cal[mask],
            )
    for fmt in ("short", "long"):
        cqr_by_format.setdefault(fmt, cqr)

    cal_preds = predict_calibrated_views(models, cqr_by_format, cal_df, feature_cols, vertical_priors)
    duan_factors = fit_duan_smearing_factors(
        y_log_cal=cal_df["log_views"].to_numpy(dtype=float),
        pred_log_q50_cal=np.log1p(np.maximum(cal_preds["views_q50"], 1.0)),
        groups_cal=cal_fmts,
    )
    crc = ConformalRiskController(target_risk=0.12).fit(
        y_true_views=cal_df["views"].to_numpy(dtype=float),
        pred_floor_views=cal_preds["views_q10"],
        weights=np.log1p(cal_df["views"].to_numpy(dtype=float)),
    )

    bundle = {
        "feature_cols": feature_cols,
        "feature_schema_ver": str(df["feature_schema_ver"].iloc[0]),
        "models": models,
        "spo_models": spo_models,
        "cqr_by_format": cqr_by_format,
        "cqr": cqr,
        "crc": crc,
        "duan_smearing_factors_cal": duan_factors,
        "vertical_priors": vertical_priors,
    }
    raw_bytes = pickle.dumps(bundle)
    model_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    BUNDLE_PATH.write_bytes(raw_bytes)

    plan_df = df[df["split"] == "plan"].copy()
    if len(plan_df) > 0:
        hypo_df = plan_df.reset_index(drop=True)
        hypo_df["is_rising_creator"] = (
            (hypo_df["ewma3_delta"] >= 0.12) & (hypo_df["n_format_posts_prior"] >= 5)
        )
        scored_from = "plan_split_hypothetical_post"
    else:
        time_cfg = yaml.safe_load(TIME_CONFIG_PATH.read_text(encoding="utf-8"))
        cal_end_utc = str(time_cfg["splits"]["cal_end_utc"])
        trend_map = {v: float(info.get("m_trend", 1.0)) for v, info in trend_data.items()}
        hypo_df = build_hypothetical_campaign_rows(df, cal_end_utc, trend_map, feature_cols)
        scored_from = "hypothetical_campaign_post"

    scored = predict_calibrated_views(models, cqr_by_format, hypo_df, feature_cols, vertical_priors)
    duan_expected = apply_duan_smearing(
        np.log1p(np.maximum(scored["views_q50"], 1.0)),
        duan_factors,
        hypo_df["format_type"].to_numpy(),
    )
    reason_codes_list = extract_treeshap_reason_codes(models["q50"], hypo_df, feature_cols, top_k=3)

    creator_scores: list[dict[str, Any]] = []
    for i, (_, row) in enumerate(hypo_df.iterrows()):
        usual_views = float(np.expm1(row["fmt_median_log_views"]))
        pred_mid = float(scored["views_q50"][i])
        lift_pct = ((pred_mid - usual_views) / max(usual_views, 1.0)) * 100.0
        creator_scores.append({
            "creator_alias_id": row["creator_alias_id"],
            "vertical": row["vertical"],
            "format_type": row["format_type"],
            "usual_median_views": round(usual_views, 1),
            "pred_views_q10": round(float(scored["views_q10"][i]), 1),
            "pred_views_q50": round(pred_mid, 1),
            "pred_views_q90": round(float(scored["views_q90"][i]), 1),
            "pred_views_duan_mean": round(float(duan_expected[i]), 1),
            "crc_safe_floor_views": round(float(scored["views_q10"][i] * crc.eta), 1),
            "lift_vs_usual_pct": round(lift_pct, 2),
            "log_lift_q50": round(float(scored["log_lift_q50"][i]), 4),
            "eb_weight": round(float(scored["eb_weight"][i]), 4),
            "n_format_posts_prior": int(row["n_format_posts_prior"]),
            "support_badge": str(scored["support_badge"][i]),
            "sponsored_vs_organic_delta": round(float(row["sponsored_vs_organic_delta"]), 4),
            "sponsor_density_60d": round(float(row["sponsor_density_60d"]), 4),
            "organic_niche_mentions_180d": int(row["organic_niche_mentions_180d"]),
            "is_rising_creator": bool(row["is_rising_creator"]),
            "reason_codes": reason_codes_list[i],
            "shap_drivers": reason_codes_list[i],
            "scored_from": scored_from,
        })

    CREATOR_SCORES_PATH.write_text(json.dumps(creator_scores, indent=2), encoding="utf-8")

    manifest = {
        "model_artifact_sha256": model_sha256,
        "feature_schema_ver": bundle["feature_schema_ver"],
        "n_train_rows": len(train_df),
        "n_cal_rows": len(cal_df),
        "cqr_q_hat": round(cqr.q_hat, 5),
        "cqr_const_half_width": round(cqr.const_half_width, 5),
        "cqr_q_hat_short": round(cqr_by_format["short"].q_hat, 5),
        "cqr_q_hat_long": round(cqr_by_format["long"].q_hat, 5),
        "cqr_const_half_width_short": round(cqr_by_format["short"].const_half_width, 5),
        "cqr_const_half_width_long": round(cqr_by_format["long"].const_half_width, 5),
        "duan_smearing_factors_cal": duan_factors,
        "crc_eta": crc.eta,
        "crc_calibrated_risk_bound": crc.calibrated_empirical_risk,
        "cal_quantile_crossing_rate": quantile_crossing_rate(
            cal_preds["views_q10"], cal_preds["views_q50"], cal_preds["views_q90"]
        ),
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(
        f"[OK] Influencer Intel trained (sha256={model_sha256[:12]}...) | "
        f"CQR q_hat(short={cqr_by_format['short'].q_hat:.4f}, long={cqr_by_format['long'].q_hat:.4f}) | "
        f"CRC eta={crc.eta} | Crossing={manifest['cal_quantile_crossing_rate']:.1%}"
    )
    return manifest


if __name__ == "__main__":
    train_and_persist()
