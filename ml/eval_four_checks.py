"""
Apriori Four Mandatory Live2.ai Validation Checks & Model Card Generator.

Produces frozen:
  - ml/artifacts/eval_report.json
  - ml/artifacts/model_card.json

Checks implemented honestly:
  1. Strict temporal split (Oct-Dec unseen test posts) + Lag-Only vs +Static Subscribers leakage ablation
  2. Fair dual baselines: (a) creator format rolling median, (b) temperature=0 LLM (runs live if LLM_API_KEY set; never faked)
  3. 80% Confidence Calibration: Empirical Coverage, 0.0% Crossing, MWI (Winkler), PFVA, Worst-Slice WCovGap (MIN_SLICE_POSTS=30)
  4. INR 10,00,000 Policy Backtest & Decision Regret (vs Hindsight Oracle) across 3 simulated pricing regimes + SPO ablation
"""

from __future__ import annotations

import argparse
import json
import os
import pickle
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import lightgbm as lgb
import numpy as np
import pandas as pd
import psycopg
import yaml
from dotenv import load_dotenv
from scipy.optimize import Bounds, LinearConstraint, milp
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter

from backend.app.arbiter import (
    DIMINISHING_RETURNS,
    POSTURE_LAMBDA,
    SUPPORT_MULTIPLIER,
    solve_milp_core,
)
from backend.app.schemas import PlanConstraints
from ml.backtest_rigor import (
    bootstrap_lift_ci_by_creator,
    compute_recent_average_baselines,
    greedy_most_followed_allocation,
)
from ml.conformal import (
    evaluate_slice_coverage,
    pinball_loss,
    quantile_crossing_rate,
    winkler_interval_score,
)
from ml.conformal_frontier import calibrate_decision_regret_certificate
from ml.influencer_intel import predict_calibrated_views

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
TIME_CONFIG_PATH = ROOT / "config" / "time_windows.yaml"
ARTIFACTS_DIR = ROOT / "ml" / "artifacts"
FEATURES_PATH = ARTIFACTS_DIR / "feature_snapshots.parquet"
TREND_PATH = ARTIFACTS_DIR / "trend_signals.json"
BUNDLE_PATH = ARTIFACTS_DIR / "influencer_intel_bundle.pkl"
MANIFEST_PATH = ARTIFACTS_DIR / "model_manifest.json"
AUDITOR_PATH = ARTIFACTS_DIR / "auditor_signals.json"
EVAL_REPORT_PATH = ARTIFACTS_DIR / "eval_report.json"
MODEL_CARD_PATH = ARTIFACTS_DIR / "model_card.json"
LLM_CACHE_PATH = ARTIFACTS_DIR / "llm_baseline_200.json"


def get_app_dsn() -> str:
    return os.getenv(
        "DB_APP_DSN",
        "postgresql://apriori_app:apriori_app_dev@localhost:6432/apriori",
    )


def fetch_leaky_audit_and_corpus_meta() -> tuple[pd.DataFrame, dict[str, Any]]:
    """Reads quarantined static subscriber snapshot strictly for Check #1 ablation & Check #4 backtest."""
    with psycopg.connect(get_app_dsn(), prepare_threshold=None) as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM audit_leaky.leaky_audit_only;")
        cols = [d.name for d in cur.description]
        leaky_df = pd.DataFrame(cur.fetchall(), columns=cols)

        cur.execute(
            """
            SELECT corpus_version, corpus_source, dataset_sha256, creator_count, post_count, fetched_at
            FROM public.corpus_metadata
            ORDER BY fetched_at DESC LIMIT 1;
            """
        )
        m_row = cur.fetchone()
        meta = {
            "corpus_version": m_row[0],
            "corpus_source": m_row[1],
            "dataset_sha256": m_row[2],
            "creator_count": int(m_row[3]),
            "post_count": int(m_row[4]),
            "fetched_at": m_row[5].isoformat(),
        } if m_row else {}
    return leaky_df, meta


def solve_backtest_knapsack(
    scores: np.ndarray,
    costs: np.ndarray,
    budget: float = 1_000_000.0,
    max_share: float = 0.30,
) -> np.ndarray:
    """Exact 1-post-per-creator integer knapsack (scipy.optimize.milp) for fair Check #4 policy comparison."""
    n = len(scores)
    c = -scores.astype(float)
    integrality = np.ones(n, dtype=int)
    ub = np.where(costs <= budget * max_share, 1.0, 0.0)
    bounds = Bounds(lb=np.zeros(n), ub=ub)
    constraints = LinearConstraint(costs.reshape(1, -1), lb=-np.inf, ub=budget)
    res = milp(c=c, integrality=integrality, bounds=bounds, constraints=constraints)
    if not res.success or res.x is None:
        return np.zeros(n, dtype=int)
    return np.round(res.x).astype(int)


def run_check1_leakage_ablation(
    df: pd.DataFrame,
    leaky_df: pd.DataFrame,
    feature_cols: list[str],
    lag_only_log_mae: float,
) -> dict[str, Any]:
    """Explicitly measures how adding post-hoc scraped subscribers shifts test MAE (disclosure)."""
    merged = df.merge(
        leaky_df[["creator_alias_id", "current_subscribers"]],
        on="creator_alias_id",
        how="left",
    )
    merged["log_subs_leaky"] = np.log1p(merged["current_subscribers"].fillna(0).astype(float))
    tr = merged[merged["split"] == "train"]
    te = merged[merged["split"] == "test"]
    cols_leaky = [*feature_cols, "log_subs_leaky"]

    reg = lgb.LGBMRegressor(
        objective="quantile", alpha=0.50, n_estimators=220, learning_rate=0.04,
        num_leaves=31, min_child_samples=25, random_state=42, verbosity=-1,
    )
    reg.fit(tr[cols_leaky], tr["target_log_lift"].to_numpy())
    pred_leaky = reg.predict(te[cols_leaky])
    leaky_log_mae = float(np.mean(np.abs(te["target_log_lift"].to_numpy() - pred_leaky)))

    return {
        "lag_only_log_mae": round(lag_only_log_mae, 4),
        "plus_static_subscribers_log_mae": round(leaky_log_mae, 4),
        "snapshot_scraped_at": str(leaky_df["snapshot_scraped_at"].iloc[0]) if len(leaky_df) else "unknown",
        "disclosure": (
            "Primary Influencer Intel excludes current_subscribers completely via DB role quarantine "
            "(apriori_ml_ro REVOKE on audit_leaky). Static subscriber counts are reported here solely "
            "as a transparent post-hoc snapshot ablation."
        ),
    }


@retry(
    retry=retry_if_exception_type((httpx.RequestError, httpx.HTTPStatusError)),
    wait=wait_exponential_jitter(initial=1.0, max=12.0),
    stop=stop_after_attempt(3),
)
def _call_gemini_predict(client: httpx.Client, api_key: str, model_id: str, prompt: str) -> dict[str, Any]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
        },
    }
    resp = client.post(url, headers={"x-goog-api-key": api_key}, json=payload)
    resp.raise_for_status()
    return resp.json()


def run_llm_baseline_200(
    test_df: pd.DataFrame,
    trend_data: dict[str, Any],
    n_total: int = 200,
    execute_live: bool = False,
) -> dict[str, Any]:
    """
    Runs or loads cached temperature=0 Gemini LLM baseline over 200 deterministically
    stratified test posts (20 per vertical x format slice) using strictly pre-publish stats.
    Never fabricates numbers.
    """
    api_key = os.getenv("LLM_API_KEY", "").strip()
    model_id = os.getenv("LLM_MODEL_ID", "gemini-2.5-flash").strip() or "gemini-2.5-flash"

    cache: dict[str, Any] = {}
    if LLM_CACHE_PATH.exists():
        cache = json.loads(LLM_CACHE_PATH.read_text(encoding="utf-8"))

    # Deterministically sample 20 posts per (vertical, format_type) slice
    rng = np.random.default_rng(42)
    sample_indices: list[int] = []
    slice_groups = list(test_df.groupby(["vertical", "format_type"]))
    per_slice = max(1, n_total // max(1, len(slice_groups)))
    for _, grp in sorted(slice_groups, key=lambda kv: kv[0]):
        idx_arr = grp.index.to_numpy()
        take = min(per_slice, len(idx_arr))
        chosen = rng.choice(idx_arr, size=take, replace=False)
        sample_indices.extend(chosen.tolist())

    sample_df = test_df.loc[sample_indices].copy()
    records: list[dict[str, Any]] = cache.get("records", [])
    done_ids = {r["post_id_hash"] for r in records if "pred_views" in r}

    if execute_live and api_key and not api_key.startswith("replace-with"):
        pending = [row for _, row in sample_df.iterrows() if row["post_id_hash"] not in done_ids]
        print(f"[INFO] Running live temperature=0 LLM baseline ({model_id}) on {len(pending)}/{len(sample_df)} posts (cached={len(done_ids)})...")
        with httpx.Client(timeout=httpx.Timeout(connect=5.0, read=25.0, write=5.0, pool=5.0)) as client:
            for row in pending:
                pid = str(row["post_id_hash"])
                usual_views = float(np.expm1(row["fmt_median_log_views"]))
                trend_state = trend_data.get(row["vertical"], {}).get("trend_state", "Steady")
                prompt = (
                    "Predict the YouTube views for this upcoming video using ONLY the pre-publish JSON below. "
                    "Return strict JSON: {\"predicted_views\": <positive integer>}.\n"
                    + json.dumps({
                        "vertical": row["vertical"],
                        "format": row["format_type"],
                        "duration_sec": int(row["duration_sec"]),
                        "is_sponsored_cue": bool(row["is_sponsored_cue"]),
                        "prior_format_posts": int(row["n_format_posts_prior"]),
                        "prior_format_median_views": round(usual_views, 1),
                        "ewma3_views": round(float(np.expm1(row["ewma3_log_views"])), 1),
                        "ewma7_views": round(float(np.expm1(row["ewma7_log_views"])), 1),
                        "days_since_prev_upload": round(float(row["days_since_prev_upload"]), 1),
                        "vertical_trend_state": trend_state,
                        "title_clean": str(row["title_clean"])[:160],
                    })
                )
                try:
                    raw = _call_gemini_predict(client, api_key, model_id, prompt)
                    parts = raw["candidates"][0]["content"]["parts"]
                    text = "".join(p.get("text", "") for p in parts).strip()
                    parsed = json.loads(text)
                    pred_v = max(1.0, float(parsed["predicted_views"]))
                    records.append({
                        "post_id_hash": pid,
                        "vertical": row["vertical"],
                        "format_type": row["format_type"],
                        "true_views": float(row["views"]),
                        "true_log_lift": float(row["target_log_lift"]),
                        "fmt_median_log_views": float(row["fmt_median_log_views"]),
                        "pred_views": pred_v,
                        "model_id": model_id,
                    })
                    if len(records) % 10 == 0:
                        LLM_CACHE_PATH.write_text(
                            json.dumps({"model_id": model_id, "temperature": 0.0, "records": records}, indent=2),
                            encoding="utf-8",
                        )
                    time.sleep(1.5)
                except Exception as exc:
                    print(f"[WARN] LLM call failed for {pid[:8]}: {exc}")
                    time.sleep(3.0)
                    continue

        LLM_CACHE_PATH.write_text(
            json.dumps({"model_id": model_id, "temperature": 0.0, "records": records}, indent=2),
            encoding="utf-8",
        )

    valid = [r for r in records if "pred_views" in r and r["pred_views"] > 0]
    if len(valid) < 20:
        return {
            "status": "PENDING_LLM_API_KEY" if (not api_key or api_key.startswith("replace-with")) else "READY_TO_RUN",
            "model_id": model_id,
            "n_stratified_posts": len(sample_df),
            "n_completed": len(valid),
            "note": (
                "Pass `--run-llm-baseline` to execute the live 200-post temperature=0 LLM baseline "
                "using identical pre-publish JSON context (cached in ml/artifacts/llm_baseline_200.json)."
            ),
        }

    y_true_v = np.array([r["true_views"] for r in valid], dtype=float)
    y_pred_v = np.array([r["pred_views"] for r in valid], dtype=float)
    y_true_lift = np.array([r["true_log_lift"] for r in valid], dtype=float)
    y_pred_lift = np.log1p(y_pred_v) - np.array([r["fmt_median_log_views"] for r in valid], dtype=float)

    return {
        "status": "COMPLETED",
        "model_id": model_id,
        "temperature": 0.0,
        "n_completed": len(valid),
        "log_mae": round(float(np.mean(np.abs(y_true_lift - y_pred_lift))), 4),
        "wape": round(float(np.sum(np.abs(y_true_v - y_pred_v)) / max(np.sum(y_true_v), 1.0)), 4),
        "lift_direction_accuracy": round(float(np.mean(np.sign(y_pred_lift) == np.sign(y_true_lift))), 4),
        "cache_path": str(LLM_CACHE_PATH),
    }


def run_four_checks(run_llm_baseline: bool = False) -> dict[str, Any]:
    cfg = yaml.safe_load(TIME_CONFIG_PATH.read_text(encoding="utf-8"))
    df = pd.read_parquet(FEATURES_PATH)
    trend_data = json.loads(TREND_PATH.read_text(encoding="utf-8"))["vertical_trends"]
    auditor_data = json.loads(AUDITOR_PATH.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    bundle = pickle.loads(BUNDLE_PATH.read_bytes())
    leaky_df, corpus_meta = fetch_leaky_audit_and_corpus_meta()

    df["vertical_trend_m"] = df["vertical"].map(lambda v: trend_data.get(v, {}).get("m_trend", 1.0)).astype(float)
    feature_cols: list[str] = bundle["feature_cols"]
    test_df = df[df["split"] == "test"].copy()
    if len(test_df) < 50:
        raise RuntimeError(f"Insufficient test rows: {len(test_df)}")

    cqr_obj = bundle.get("cqr_by_format", bundle["cqr"])
    preds = predict_calibrated_views(
        bundle["models"], cqr_obj, test_df, feature_cols, bundle["vertical_priors"]
    )
    spo_preds = predict_calibrated_views(
        bundle["spo_models"], cqr_obj, test_df, feature_cols, bundle["vertical_priors"]
    )

    y_true_lift = test_df["target_log_lift"].to_numpy(dtype=float)
    y_true_views = test_df["views"].to_numpy(dtype=float)
    rolling_base_views = np.expm1(test_df["fmt_median_log_views"].to_numpy(dtype=float))
    rolling_base_lift = np.zeros_like(y_true_lift)

    base_lv_arr = test_df["fmt_median_log_views"].to_numpy(dtype=float)
    if "recent5_mean_log_views" in test_df.columns and "recent5_median_log_views" in test_df.columns:
        r5_mean_lv = test_df["recent5_mean_log_views"].to_numpy(dtype=float)
        r5_med_lv = test_df["recent5_median_log_views"].to_numpy(dtype=float)
        r5_mean_v = np.expm1(r5_mean_lv)
        r5_med_v = np.expm1(r5_med_lv)
        r5_mean_lift = r5_mean_lv - base_lv_arr
        r5_med_lift = r5_med_lv - base_lv_arr
    else:
        cal_end_utc = str(cfg["splits"]["cal_end_utc"])
        recent_df = compute_recent_average_baselines(df, cal_end_utc=cal_end_utc, recent_k=5)
        test_with_recent = test_df[["creator_alias_id", "format_type", "fmt_median_log_views"]].merge(
            recent_df, on=["creator_alias_id", "format_type"], how="left"
        )
        fallback_v = rolling_base_views
        r5_mean_v = test_with_recent["recent5_mean_views"].fillna(pd.Series(fallback_v)).to_numpy(dtype=float)
        r5_med_v = test_with_recent["recent5_median_views"].fillna(pd.Series(fallback_v)).to_numpy(dtype=float)
        r5_mean_lift = np.log1p(np.maximum(0.0, r5_mean_v)) - base_lv_arr
        r5_med_lift = np.log1p(np.maximum(0.0, r5_med_v)) - base_lv_arr

    r5_mean_log_mae = float(np.mean(np.abs(y_true_lift - r5_mean_lift)))
    r5_mean_wape = float(np.sum(np.abs(y_true_views - r5_mean_v)) / np.sum(y_true_views))
    r5_mean_dir = float(np.mean(np.sign(r5_mean_lift) == np.sign(y_true_lift)))
    r5_med_log_mae = float(np.mean(np.abs(y_true_lift - r5_med_lift)))
    r5_med_wape = float(np.sum(np.abs(y_true_views - r5_med_v)) / np.sum(y_true_views))
    r5_med_dir = float(np.mean(np.sign(r5_med_lift) == np.sign(y_true_lift)))

    ml_log_mae = float(np.mean(np.abs(y_true_lift - preds["log_lift_q50"])))
    base_log_mae = float(np.mean(np.abs(y_true_lift - rolling_base_lift)))
    ml_wape = float(np.sum(np.abs(y_true_views - preds["views_q50"])) / np.sum(y_true_views))
    base_wape = float(np.sum(np.abs(y_true_views - rolling_base_views)) / np.sum(y_true_views))

    # Creator-clustered 2,000-resample bootstrap of MAE gain vs strongest simple baseline
    base_lift_map = {
        "baseline_rolling_median": rolling_base_lift,
        "baseline_recent5_mean": r5_mean_lift,
        "baseline_recent5_median": r5_med_lift,
    }
    base_mae_map = {
        "baseline_rolling_median": base_log_mae,
        "baseline_recent5_mean": r5_mean_log_mae,
        "baseline_recent5_median": r5_med_log_mae,
    }
    strongest_baseline = min(base_mae_map, key=lambda k: base_mae_map[k])
    err_df = (
        pd.DataFrame(
            {
                "c": test_df["creator_alias_id"].to_numpy(),
                "gain": np.abs(y_true_lift - base_lift_map[strongest_baseline])
                - np.abs(y_true_lift - preds["log_lift_q50"]),
            }
        )
        .groupby("c")["gain"]
        .agg(["sum", "count"])
        .to_numpy()
    )
    rng_mae = np.random.default_rng(5)
    boot_mae = [
        s_[:, 0].sum() / max(s_[:, 1].sum(), 1.0)
        for s_ in (err_df[rng_mae.integers(0, len(err_df), len(err_df))] for _ in range(2000))
    ]
    gain_ci95 = [round(float(v), 4) for v in np.quantile(boot_mae, [0.025, 0.975])]

    ml_lift_dir_acc = float(np.mean(np.sign(preds["log_lift_q50"]) == np.sign(y_true_lift)))
    pinball_q10 = pinball_loss(y_true_lift, preds["log_lift_q10"], 0.10)
    pinball_q50 = pinball_loss(y_true_lift, preds["log_lift_q50"], 0.50)
    pinball_q90 = pinball_loss(y_true_lift, preds["log_lift_q90"], 0.90)

    check1 = {
        "train_window": f"{cfg['splits']['train_start_utc']} .. {cfg['splits']['train_end_utc']}",
        "cal_window": f"{cfg['splits']['cal_start_utc']} .. {cfg['splits']['cal_end_utc']}",
        "test_window": f"{cfg['splits']['test_start_utc']} .. {cfg['splits']['test_end_utc']}",
        "maturation_embargo_days": int(cfg["corpus"]["maturation_embargo_days"]),
        "history_frozen_at": cfg["splits"]["cal_end_utc"],
        "n_test_posts": len(test_df),
        "leakage_ablation": run_check1_leakage_ablation(df, leaky_df, feature_cols, ml_log_mae),
    }

    check2 = {
        "influencer_intel": {
            "log_mae": round(ml_log_mae, 4),
            "wape": round(ml_wape, 4),
            "lift_direction_accuracy": round(ml_lift_dir_acc, 4),
            "pinball_q10": round(pinball_q10, 4),
            "pinball_q50": round(pinball_q50, 4),
            "pinball_q90": round(pinball_q90, 4),
        },
        "baseline_recent5_mean": {
            "log_mae": round(r5_mean_log_mae, 4),
            "wape": round(r5_mean_wape, 4),
            "lift_direction_accuracy": round(r5_mean_dir, 4),
            "mae_improvement_pct": round(((r5_mean_log_mae - ml_log_mae) / max(r5_mean_log_mae, 1e-6)) * 100.0, 2),
        },
        "baseline_recent5_median": {
            "log_mae": round(r5_med_log_mae, 4),
            "wape": round(r5_med_wape, 4),
            "lift_direction_accuracy": round(r5_med_dir, 4),
            "mae_improvement_pct": round(((r5_med_log_mae - ml_log_mae) / max(r5_med_log_mae, 1e-6)) * 100.0, 2),
        },
        "baseline_rolling_median": {
            "log_mae": round(base_log_mae, 4),
            "wape": round(base_wape, 4),
            "mae_improvement_pct": round(((base_log_mae - ml_log_mae) / max(base_log_mae, 1e-6)) * 100.0, 2),
        },
        "strongest_baseline": strongest_baseline,
        "gain_vs_strongest_log_mae_ci95": gain_ci95,
        "baseline_zero_shot_llm": run_llm_baseline_200(
            test_df=test_df,
            trend_data=trend_data,
            n_total=200,
            execute_live=run_llm_baseline,
        ),
    }

    emp_cov = float(np.mean((y_true_views >= preds["views_q10"]) & (y_true_views <= preds["views_q90"])))
    crossing_rate = quantile_crossing_rate(preds["views_q10"], preds["views_q50"], preds["views_q90"])
    mwi_cqr = winkler_interval_score(y_true_lift, preds["log_lift_q10"], preds["log_lift_q90"], alpha=0.20)
    if isinstance(cqr_obj, dict):
        const_lo = np.empty_like(preds["log_lift_q50"])
        const_hi = np.empty_like(preds["log_lift_q50"])
        test_fmts = test_df["format_type"].to_numpy()
        fallback_cqr = next(iter(cqr_obj.values()))
        for fmt in np.unique(test_fmts):
            mask = test_fmts == fmt
            c_lo, c_hi = cqr_obj.get(str(fmt), fallback_cqr).predict_constant_baseline(preds["log_lift_q50"][mask])
            const_lo[mask], const_hi[mask] = c_lo, c_hi
    else:
        const_lo, const_hi = cqr_obj.predict_constant_baseline(preds["log_lift_q50"])
    mwi_const = winkler_interval_score(y_true_lift, const_lo, const_hi, alpha=0.20)
    pfva = 1.0 - (mwi_cqr / max(mwi_const, 1e-9))

    slice_keys = [f"{v}|{f}" for v, f in zip(test_df["vertical"], test_df["format_type"], strict=True)]
    slice_diag = evaluate_slice_coverage(
        y_true_views,
        preds["views_q10"],
        preds["views_q90"],
        slice_keys=slice_keys,
        target_coverage=0.80,
        min_slice_posts=int(cfg["quality_gates"]["min_slice_posts"]),
    )

    check3 = {
        "nominal_target_coverage": 0.80,
        "empirical_coverage": round(emp_cov, 4),
        "quantile_crossing_rate": round(crossing_rate, 6),
        "mean_winkler_score_log": round(mwi_cqr, 4),
        "constant_conformal_winkler_log": round(mwi_const, 4),
        "pfva_vs_constant_conformal": round(float(pfva), 4),
        "crc_portfolio_eta": bundle["crc"].eta,
        "slice_diagnostics": slice_diag,
    }

    test_df["pred_q50"] = preds["views_q50"]
    test_df["pred_q10"] = preds["views_q10"]
    test_df["spo_q50"] = spo_preds["views_q50"]
    test_df["spo_q10"] = spo_preds["views_q10"]
    test_df["rolling_views"] = rolling_base_views

    creator_test = (
        test_df.groupby("creator_alias_id")
        .agg(
            vertical=("vertical", "first"),
            realized_mean_views=("views", "mean"),
            pred_q50=("pred_q50", "mean"),
            pred_q10=("pred_q10", "mean"),
            spo_q50=("spo_q50", "mean"),
            spo_q10=("spo_q10", "mean"),
            rolling_views=("rolling_views", "mean"),
            n_test_posts=("views", "count"),
        )
        .reset_index()
        .merge(leaky_df, on=["creator_alias_id", "vertical"], how="inner")
    )

    creator_test["m_trend"] = creator_test["vertical"].map(lambda v: trend_data.get(v, {}).get("m_trend", 1.0))
    creator_test["gamma_audit"] = creator_test["creator_alias_id"].map(
        lambda cid: auditor_data.get(cid, {}).get("gamma_audit", 1.0)
    )

    apriori_score = (0.65 * creator_test["pred_q50"] + 0.35 * creator_test["pred_q10"]) * creator_test["m_trend"] * creator_test["gamma_audit"]
    spo_score = (0.65 * creator_test["spo_q50"] + 0.35 * creator_test["spo_q10"]) * creator_test["m_trend"] * creator_test["gamma_audit"]
    realized = creator_test["realized_mean_views"].to_numpy(dtype=float)

    # Build candidate pool matching backend arbiter.py schema for real multi-post MILP backtest
    creator_scores_path = ARTIFACTS_DIR / "creator_intel_scores.json"
    scores_list = json.loads(creator_scores_path.read_text(encoding="utf-8"))
    realized_map = dict(
        zip(
            creator_test["creator_alias_id"].tolist(),
            creator_test["realized_mean_views"].tolist(),
            strict=True,
        )
    )
    leaky_map = {
        r["creator_alias_id"]: r.to_dict() for _, r in leaky_df.iterrows()
    }
    bt_candidates: list[dict[str, Any]] = []
    for row in scores_list:
        cid = row["creator_alias_id"]
        if cid not in realized_map or cid not in leaky_map:
            continue
        t_info = trend_data.get(row["vertical"], {})
        a_info = auditor_data.get(cid, {})
        bt_candidates.append(
            {
                **row,
                **leaky_map[cid],
                "trend_state": t_info.get("trend_state", "Steady"),
                "m_trend": float(t_info.get("m_trend", 1.0)),
                "audit_state": a_info.get("audit_state", "Consistent Pattern"),
                "gamma_audit": float(a_info.get("gamma_audit", 1.0)),
                "conflict_codes": list(a_info.get("conflict_codes", [])),
                "triggers": list(a_info.get("triggers", [])),
                "dominant_tone": str(a_info.get("dominant_tone", "educational_review")),
            }
        )

    regimes = {
        "linear_followers": "simulated_rate_linear_inr",
        "sublinear_f075": "simulated_rate_sublinear_inr",
        "views_cpm": "simulated_rate_cpm_inr",
    }
    regime_results: dict[str, Any] = {}
    for regime_name, cost_col in regimes.items():
        costs = creator_test[cost_col].to_numpy(dtype=float)
        oracle_x = solve_backtest_knapsack(realized, costs)
        spo_x = solve_backtest_knapsack(spo_score.to_numpy(dtype=float), costs)
        rolling_x = solve_backtest_knapsack(creator_test["rolling_views"].to_numpy(dtype=float), costs)
        apriori_1p_x = solve_backtest_knapsack(apriori_score.to_numpy(dtype=float), costs)

        # True naive Most-Followed greedy baseline (strictly current_subscribers DESC)
        greedy_picked = greedy_most_followed_allocation(
            creator_test, cost_col=cost_col, budget_inr=1_000_000.0, max_creator_share=0.30
        )
        top_sub_views_arr = np.array([p["realized_views"] for p in greedy_picked], dtype=float)
        top_sub_v = float(np.sum(top_sub_views_arr))

        # True product multi-post MILP backtest (k in {1, 2, 3} with DIMINISHING_RETURNS)
        bt_constraints = PlanConstraints(
            brief_text="Multi-post backtest policy evaluation",
            budget_inr=1_000_000,
            pricing_regime=regime_name,
        )
        milp_sol = solve_milp_core(bt_candidates, bt_constraints)
        milp_selected = milp_sol["selected"] if milp_sol["feasible"] else []
        milp_views_arr = np.array(
            [
                DIMINISHING_RETURNS[s["posts"]] * float(realized_map[s["creator_alias_id"]])
                for s in milp_selected
            ],
            dtype=float,
        )
        apriori_v = float(np.sum(milp_views_arr))

        apriori_1p_views_arr = realized[apriori_1p_x == 1]
        apriori_1p_v = float(np.sum(apriori_1p_views_arr))

        oracle_v = float(np.dot(oracle_x, realized))
        spo_v = float(np.dot(spo_x, realized))
        rolling_v = float(np.dot(rolling_x, realized))

        ci_milp = bootstrap_lift_ci_by_creator(milp_views_arr, top_sub_views_arr, n_boot=1000, seed=42)
        ci_1p = bootstrap_lift_ci_by_creator(apriori_1p_views_arr, top_sub_views_arr, n_boot=1000, seed=42)

        regime_results[regime_name] = {
            "budget_inr": 1_000_000,
            "oracle_hindsight_views": round(oracle_v, 1),
            "apriori_realized_views": round(apriori_v, 1),
            "apriori_1post_knapsack_views": round(apriori_1p_v, 1),
            "spo_weighted_realized_views": round(spo_v, 1),
            "rolling_baseline_realized_views": round(rolling_v, 1),
            "most_followed_realized_views": round(top_sub_v, 1),
            "most_followed_policy": "greedy_current_subscribers_desc",
            "apriori_lift_vs_most_followed_pct": ci_milp["lift_pct_point"],
            "apriori_lift_ci95_low_pct": ci_milp["ci95_low_pct"],
            "apriori_lift_ci95_high_pct": ci_milp["ci95_high_pct"],
            "apriori_1post_lift_vs_most_followed_pct": ci_1p["lift_pct_point"],
            "apriori_1post_ci95_low_pct": ci_1p["ci95_low_pct"],
            "apriori_1post_ci95_high_pct": ci_1p["ci95_high_pct"],
            "apriori_decision_regret_pct": round(((oracle_v - apriori_1p_v) / max(oracle_v, 1.0)) * 100.0, 2),
            "spo_decision_regret_pct": round(((oracle_v - spo_v) / max(oracle_v, 1.0)) * 100.0, 2),
            "most_followed_decision_regret_pct": round(((oracle_v - top_sub_v) / max(oracle_v, 1.0)) * 100.0, 2),
            "apriori_creators_backed": len(milp_selected),
            "apriori_total_posts": int(sum(s["posts"] for s in milp_selected)),
            "most_followed_creators_backed": len(greedy_picked),
        }

    # Reflected Fenchel-Young / Decision-Regret Split Conformal Certificate on held-out calibration creator markets
    cal_df = df[df["split"] == "cal"].reset_index(drop=True)
    if len(cal_df) >= 20:
        cal_preds_cert = predict_calibrated_views(
            bundle["models"], cqr_obj, cal_df, feature_cols, bundle["vertical_priors"]
        )
        cal_c = cal_df[["creator_alias_id", "views"]].copy()
        cal_c["pred_views"] = cal_preds_cert["views_q50"]
        cal_by_creator = (
            cal_c.groupby("creator_alias_id", as_index=False)
            .agg(pred_views=("pred_views", "mean"), true_views=("views", "mean"))
        )
        cal_by_creator["cost"] = cal_by_creator["creator_alias_id"].map(
            lambda c: float(leaky_map.get(c, {}).get("simulated_rate_sublinear_inr", 50_000.0))
        )
        m_size = min(28, len(cal_by_creator))
        # Ensure sub-budget can afford multiple real creators under the 30% single-creator exposure cap
        median_cost = float(np.median(cal_by_creator["cost"]))
        scaled_budget = max(1_000_000.0, median_cost * 12.0)
        regret_cert = calibrate_decision_regret_certificate(
            cal_pred_views=cal_by_creator["pred_views"].to_numpy(dtype=float),
            cal_true_views=cal_by_creator["true_views"].to_numpy(dtype=float),
            cal_costs=cal_by_creator["cost"].to_numpy(dtype=float),
            budget_inr=scaled_budget,
            alpha=0.20,
            n_markets=120,
            market_size=m_size,
            seed=42,
        )
    else:
        regret_cert = {"confidence_level": 0.80, "n_cal_markets": 0, "certified_regret_upper_bound_pct": 0.0}

    check4 = {
        "pricing_provenance": "simulated_price",
        "decision_regret_conformal_cert": regret_cert,
        "prior_assumptions_disclosure": {
            "diminishing_returns": DIMINISHING_RETURNS,
            "posture_lambda": POSTURE_LAMBDA,
            "support_multiplier": SUPPORT_MULTIPLIER,
            "note": (
                "Diminishing-returns factors, risk-posture weights, and audit gamma penalties are "
                "configurable prior policy assumptions — not empirically fitted from private revenue data. "
                "Decision Regret vs 1-post Oracle compares apples-to-apples 1-post knapsack portfolios."
            ),
        },
        "regimes": regime_results,
    }

    report = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "corpus": corpus_meta,
        "is_smoke_seed_only": corpus_meta.get("corpus_source") != "youtube_api_v3",
        "model_manifest": manifest,
        "check_1_temporal_split": check1,
        "check_2_dual_baselines": check2,
        "check_3_calibration": check3,
        "check_4_policy_backtest": check4,
    }
    EVAL_REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")

    model_card = {
        "model_name": "Apriori Influencer Intel (Format-Normalized Log-Lift Quantile Ensemble + Split-CQR)",
        "version": manifest["feature_schema_ver"],
        "model_artifact_sha256": manifest["model_artifact_sha256"],
        "intended_use": "Pre-spend creator reach forecasting with calibrated 80% confidence intervals for campaign capital allocation.",
        "out_of_scope": "Automated defamation/bot verdicts, private individual profiling, or guaranteeing viral black-swan shocks.",
        "data_provenance": corpus_meta,
        "evaluation_summary": {
            "empirical_80pct_coverage": check3["empirical_coverage"],
            "quantile_crossing_rate": check3["quantile_crossing_rate"],
            "pfva_vs_constant_conformal": check3["pfva_vs_constant_conformal"],
            "worst_calibrated_slice": slice_diag["worst_slice"],
            "log_mae_vs_rolling_improvement_pct": check2["baseline_rolling_median"]["mae_improvement_pct"],
            "sublinear_10L_lift_vs_most_followed_pct": regime_results["sublinear_f075"]["apriori_lift_vs_most_followed_pct"],
        },
        "configurable_prior_assumptions": check4["prior_assumptions_disclosure"],
        "known_limitations": [
            "Algorithmic black swans (15x-50x sudden feed shocks) cannot be predicted from pre-publish history.",
            "Creators with <8 posts in target format are shrunk toward vertical priors with intentionally wider bands.",
            "Creator prices are simulated across 3 transparent pricing regimes unless overridden inline by the brand manager.",
            "Multi-post diminishing-returns factors and audit gamma weights are configurable prior assumptions.",
        ],
    }
    MODEL_CARD_PATH.write_text(json.dumps(model_card, indent=2), encoding="utf-8")

    print(f"[OK] Four-Check Evaluation frozen -> {EVAL_REPORT_PATH}")
    print(
        f"  Check 2 Log-MAE: ML={ml_log_mae:.4f} | Recent5Mean={r5_mean_log_mae:.4f} | "
        f"Recent5Med={r5_med_log_mae:.4f} | AllHistMed={base_log_mae:.4f} ({check2['baseline_rolling_median']['mae_improvement_pct']:+.2f}%)"
    )
    print(f"  Check 3 Coverage={emp_cov:.3f} (target 0.80) | Crossing={crossing_rate:.1%} | MWI={mwi_cqr:.4f} | PFVA={pfva:+.4f}")
    for rname, rvals in regime_results.items():
        print(
            f"  Check 4 [{rname:16s}]: MILP lift vs Greedy TopSub = {rvals['apriori_lift_vs_most_followed_pct']:+.2f}% "
            f"(95% CI [{rvals['apriori_lift_ci95_low_pct']:+.1f}%, {rvals['apriori_lift_ci95_high_pct']:+.1f}%]) | "
            f"1-post Regret: Apriori={rvals['apriori_decision_regret_pct']:.1f}% vs TopSub={rvals['most_followed_decision_regret_pct']:.1f}%"
        )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Apriori 4-Check Evaluation & Model Card Generator")
    parser.add_argument(
        "--run-llm-baseline",
        action="store_true",
        help="Execute the live 200-post temperature=0 LLM baseline and cache raw predictions.",
    )
    args = parser.parse_args()
    run_four_checks(run_llm_baseline=args.run_llm_baseline)
