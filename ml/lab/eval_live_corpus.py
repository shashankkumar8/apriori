"""
Unified 2026 Real-Corpus Evidence Lab Generator (`frontend/public/lab_results.json`).

Replaces the disconnected 2017-18 Kaggle Trending CSV with our ACTUAL 26,557-post 2026
`youtube_api_v3` corpus (`ml/artifacts/feature_snapshots.parquet` + `audit_leaky.leaky_audit_only`),
so the Landing Page (`/`), Evidence Lab (`/lab`), Live Planner (`/plan`), Trust Center (`/trust`),
and 5-page PDF ALL report from one single, legally clean, real 2026 dataset!

Computes & writes `frontend/public/lab_results.json`:
  1. Model Ablation Ladder (Recent Average -> Recent Median -> Ridge -> LightGBM History / +Context / +Text)
  2. 3-Fold Rolling-Origin Temporal Evaluation
  3. Calibration Trio: Raw Quantiles vs. Format-Stratified Split CQR vs. Delayed-Feedback Adaptive Conformal (Gibbs & Candes 2021)
  4. Fortnightly Portfolio Backtest comparing:
       - `cvar_duan` (Rockafellar-Uryasev CVaR MILP with Duan 1983 calibration-fit mean correction)
       - `mean_only_duan` (Duan-corrected expected views MILP, lambda=0)
       - `cvar_median` (uncorrected median-centered CVaR — honestly showing why Duan smearing matters!)
       - `recent_average` (arithmetic trailing-5 mean MILP)
       - `biggest_creators` (greedy most-followed baseline)
  5. Empirical-Bayes Pilot-Post Update Curve (reported honestly, win or lose)
  6. 6 Real Anonymized Creator Forecast-vs-Reality Examples for `/` and `/lab` "Reveal real views".

Usage:
    python -m ml.lab.eval_live_corpus
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd
import psycopg
import yaml
from dotenv import load_dotenv
from sklearn.linear_model import Ridge

from ml.conformal_frontier import (
    estimate_delay_to_memory_diagnostic,
    run_tau_daci_phase_decomposed,
)
from ml.lab.duan_cvar import (
    apply_duan_smearing,
    fit_duan_smearing_factors,
    generate_mean_anchored_scenarios,
    solve_rockafellar_uryasev_cvar,
)

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

ARTIFACTS = ROOT / "ml" / "artifacts"
FEATURES_PATH = ARTIFACTS / "feature_snapshots.parquet"
TIME_CONFIG_PATH = ROOT / "config" / "time_windows.yaml"
OUT_PATH = ROOT / "frontend" / "public" / "lab_results.json"

HISTORY_COLS = [
    "n_format_posts_prior",
    "fmt_median_log_views",
    "fmt_mad_log_views",
    "ewma3_log_views",
    "ewma7_log_views",
    "ewma15_log_views",
    "recent5_mean_log_views",
    "recent5_median_log_views",
    "fmt_median_eng_rate",
    "days_since_prev_upload",
]
CONTEXT_COLS = [
    "is_short",
    "duration_sec",
    "is_sponsored_cue",
    "creator_sponsored_ratio",
    "sponsored_vs_organic_delta",
    "sponsor_density_60d",
    "organic_niche_mentions_180d",
]
QUANTILES = (0.10, 0.50, 0.90)


def _mae(y: np.ndarray, p: np.ndarray) -> float:
    return float(np.mean(np.abs(y - p)))


def _cluster_ci(gain: np.ndarray, groups: np.ndarray, n_boot: int = 2000) -> list[float]:
    g = pd.DataFrame({"g": groups, "v": gain}).groupby("g")["v"].agg(["sum", "count"]).to_numpy()
    rng = np.random.default_rng(3)
    stats = [
        s[:, 0].sum() / max(s[:, 1].sum(), 1.0)
        for s in (g[rng.integers(0, len(g), len(g))] for _ in range(n_boot))
    ]
    return [round(float(v), 4) for v in np.quantile(stats, [0.025, 0.975])]


def _fit_lgb(train: pd.DataFrame, cols: list[str]) -> dict[float, lgb.Booster]:
    target = train["log_views"].to_numpy(float) - train["fmt_median_log_views"].to_numpy(float)
    return {
        q: lgb.train(
            {
                "objective": "quantile",
                "alpha": q,
                "learning_rate": 0.025,
                "max_depth": 5,
                "num_leaves": 15,
                "min_data_in_leaf": 50,
                "lambda_l1": 1.0,
                "lambda_l2": 8.0,
                "feature_fraction": 0.8,
                "verbose": -1,
                "seed": 42,
                "deterministic": True,
                "num_threads": 1,
            },
            lgb.Dataset(train[cols], target),
            num_boost_round=320,
        )
        for q in QUANTILES
    }


def _predict_q(models: dict[float, lgb.Booster], frame: pd.DataFrame, cols: list[str]) -> np.ndarray:
    base = frame["fmt_median_log_views"].to_numpy(float)
    out = np.stack([models[q].predict(frame[cols]) + base for q in QUANTILES], axis=1)
    return np.sort(out, axis=1)


def _cqr_offset(scores: np.ndarray, alpha: float) -> float:
    n = len(scores)
    if n == 0:
        return 0.0
    return float(np.quantile(scores, min(1.0, np.ceil((n + 1) * (1.0 - alpha)) / n), method="higher"))


def _delayed_adaptive_conformal(
    cal_scores: np.ndarray,
    test: pd.DataFrame,
    q: np.ndarray,
    embargo_days: int = 14,
    gamma: float = 0.02,
    target: float = 0.20,
) -> tuple[np.ndarray, np.ndarray]:
    """Gibbs & Candes (2021) ACI with 14-day delayed-feedback maturation embargo."""
    lo, hi = np.zeros(len(test)), np.zeros(len(test))
    alpha = target
    pool = list(cal_scores)
    y = test["log_views"].to_numpy(float)
    pub_days = test["published_at"].dt.tz_convert(None).dt.normalize().to_numpy()
    matured_days = (test["published_at"].dt.tz_convert(None) + pd.Timedelta(days=embargo_days)).dt.normalize().to_numpy()

    pending: list[int] = []
    for day in np.unique(pub_days):
        ready = [i for i in pending if matured_days[i] <= day]
        if ready:
            ready_set = set(ready)
            for i in ready:
                score = max(q[i, 0] - y[i], y[i] - q[i, 2])
                miss = float(not (lo[i] <= y[i] <= hi[i]))
                alpha = float(np.clip(alpha + gamma * (target - miss), 0.02, 0.55))
                pool.append(score)
            pending = [i for i in pending if i not in ready_set]
        off = _cqr_offset(np.asarray(pool[-1000:]), alpha)
        for i in np.flatnonzero(pub_days == day):
            lo[i], hi[i] = q[i, 0] - off, q[i, 2] + off
            pending.append(int(i))
    return lo, hi


def _fetch_rates_and_meta() -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    dsn = os.getenv("DB_APP_DSN", "postgresql://apriori_app:apriori_app_dev@localhost:6432/apriori")
    with psycopg.connect(dsn, prepare_threshold=None) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT creator_alias_id, current_subscribers, simulated_rate_sublinear_inr "
            "FROM audit_leaky.leaky_audit_only;"
        )
        rates = {
            r[0]: {"subs": int(r[1]), "fee": int(r[2])}
            for r in cur.fetchall()
        }
        cur.execute(
            "SELECT corpus_source, creator_count, post_count, dataset_sha256 "
            "FROM public.corpus_metadata ORDER BY fetched_at DESC LIMIT 1;"
        )
        m = cur.fetchone()
        meta = (
            {"corpus_source": m[0], "creator_count": int(m[1]), "post_count": int(m[2]), "sha256": m[3]}
            if m
            else {"corpus_source": "unknown", "creator_count": 0, "post_count": 0, "sha256": ""}
        )
    return rates, meta


def _expected_views_gamma_blend(train: pd.DataFrame, frame: pd.DataFrame, cols: list[str]) -> np.ndarray:
    """Gamma-loss expected ratio model blended 50/50 with causal trailing-5 arithmetic mean."""
    params = {
        "objective": "gamma",
        "learning_rate": 0.02,
        "num_leaves": 7,
        "min_data_in_leaf": 200,
        "lambda_l2": 10.0,
        "verbose": -1,
        "seed": 42,
        "num_threads": 1,
        "deterministic": True,
    }
    recent_tr = np.maximum(np.expm1(train["recent5_mean_log_views"].to_numpy(float)), 1.0)
    ratio = np.clip(train["views"].to_numpy(float) / recent_tr, 0.05, 8.0)
    model = lgb.train(params, lgb.Dataset(train[cols], ratio), num_boost_round=300)
    recent_fr = np.maximum(np.expm1(frame["recent5_mean_log_views"].to_numpy(float)), 1.0)
    return recent_fr * (1.0 + np.clip(model.predict(frame[cols]), 0.05, 8.0)) / 2.0


def _load_completed_llm_baseline(y_test: np.ndarray, our_pred_log: np.ndarray) -> dict[str, Any]:
    """Reuses the completed cached 200-post real-corpus Gemini baseline from eval_report.json (zero extra spend)."""
    eval_path = ARTIFACTS / "eval_report.json"
    if not eval_path.exists():
        return {"status": "NOT_RUN", "n": 0}
    ev = json.loads(eval_path.read_text(encoding="utf-8"))
    llm = ev.get("check_2_dual_baselines", {}).get("baseline_zero_shot_llm", {})
    if llm.get("status") != "COMPLETED":
        return {"status": str(llm.get("status", "NOT_RUN")), "n": int(llm.get("n_completed", 0) or 0)}
    replay_file = ARTIFACTS.parents[1] / "reports" / "fair_replay.json"
    replay = json.loads(replay_file.read_text()) if replay_file.exists() else {}
    matched = replay.get("dataset") == ev.get("corpus", {}).get("dataset_sha256")
    paired = replay.get("paired", {}) if matched else {}
    return {
        "status": "COMPLETED",
        "model": str(llm.get("model_id", "gemini-2.5-flash")),
        "temperature": float(llm.get("temperature", 0.0)),
        "n": int(llm.get("n_completed", 200)),
        "log_mae": round(float(llm["log_mae"]), 4),
        "wape": round(float(llm["wape"]), 4) if llm.get("wape") is not None else None,
        "lift_direction_accuracy": (
            round(float(llm["lift_direction_accuracy"]), 4)
            if llm.get("lift_direction_accuracy") is not None
            else None
        ),
        "our_log_mae_same_videos": paired.get("Intel"),
    }


def _portfolio_backtest_with_duan(
    cal: pd.DataFrame,
    q_cal: np.ndarray,
    test: pd.DataFrame,
    q_test: np.ndarray,
    rates: dict[str, dict[str, Any]],
    gamma_blend_test: np.ndarray | None = None,
) -> dict[str, Any]:
    """
    Fortnightly portfolio backtest comparing Duan-corrected expected views CVaR vs. median-only CVaR
    vs. recent-average MILP vs. greedy biggest-creators. Smearing factors fit STRICTLY on `cal`.
    """
    duan_factors = fit_duan_smearing_factors(
        cal["log_views"].to_numpy(float),
        q_cal[:, 1],
        groups_cal=cal["format_type"].to_numpy(),
    )

    budget = 1_000_000.0
    keys = ("blend", "cvar_duan", "mean_only_duan", "cvar_median", "recent_average", "biggest_creators")
    rows: dict[str, list[float]] = {k: [] for k in keys}

    frame = test.copy()
    frame["q0"] = q_test[:, 0]
    frame["q1"] = q_test[:, 1]
    frame["q2"] = q_test[:, 2]
    frame["duan_mean"] = apply_duan_smearing(q_test[:, 1], duan_factors, frame["format_type"].to_numpy())
    frame["gamma_blend"] = (
        np.asarray(gamma_blend_test, dtype=float)
        if gamma_blend_test is not None
        else frame["duan_mean"].to_numpy(dtype=float)
    )
    frame["pub_naive"] = frame["published_at"].dt.tz_convert(None)

    for _, win in frame.groupby(pd.Grouper(key="pub_naive", freq="14D")):
        pool = win.drop_duplicates("creator_alias_id").copy()
        pool = pool[pool["creator_alias_id"].isin(rates)]
        if len(pool) < 25:
            continue

        cids = pool["creator_alias_id"].tolist()
        price = np.array([rates[c]["fee"] for c in cids], dtype=float)
        subs = np.array([rates[c]["subs"] for c in cids], dtype=float)
        truth = pool["views"].to_numpy(dtype=float)
        qq = pool[["q0", "q1", "q2"]].to_numpy(dtype=float)
        duan_exp = pool["duan_mean"].to_numpy(dtype=float)
        med_exp = np.maximum(np.expm1(qq[:, 1]), 1.0)
        recent_avg = np.maximum(np.expm1(pool["recent5_mean_log_views"].to_numpy(dtype=float)), 1.0)

        sim_duan = generate_mean_anchored_scenarios(qq, duan_exp, n_scenarios=250, rho=0.20, seed=5)
        sim_med = generate_mean_anchored_scenarios(qq, med_exp, n_scenarios=250, rho=0.20, seed=5)

        # Greedy Most-Followed baseline (strictly subscribers DESC)
        rem, greedy_idx = budget, []
        for idx in np.argsort(-subs):
            if price[idx] <= rem and price[idx] <= 0.30 * budget:
                greedy_idx.append(int(idx))
                rem -= price[idx]

        picks = {
            "blend": solve_rockafellar_uryasev_cvar(
                pool["gamma_blend"].to_numpy(dtype=float)[None, :], price, budget, lam=0.0
            ),
            "cvar_duan": solve_rockafellar_uryasev_cvar(sim_duan, price, budget, lam=0.35),
            "mean_only_duan": solve_rockafellar_uryasev_cvar(duan_exp[None, :], price, budget, lam=0.0),
            "cvar_median": solve_rockafellar_uryasev_cvar(sim_med, price, budget, lam=0.35),
            "recent_average": solve_rockafellar_uryasev_cvar(recent_avg[None, :], price, budget, lam=0.0),
            "biggest_creators": np.array(greedy_idx, dtype=int),
        }
        for name, p_idx in picks.items():
            rows[name].append(float(truth[p_idx].sum()) if len(p_idx) else 0.0)

    return {
        "windows": len(rows["cvar_duan"]),
        "budget_inr_simulated": int(budget),
        "duan_smearing_factors_cal": duan_factors,
        "total_real_views": {k: round(sum(v)) for k, v in rows.items()},
        "worst_window_views": {k: round(min(v)) for k, v in rows.items() if v},
        "per_window": {k: [round(x) for x in v] for k, v in rows.items()},
    }


def _pilot_update(cal: pd.DataFrame, q_cal: np.ndarray, test: pd.DataFrame, q_test: np.ndarray) -> dict[str, Any]:
    cal_r = pd.DataFrame({"c": cal["creator_alias_id"], "r": cal["log_views"].to_numpy(float) - q_cal[:, 1]})
    between = float(cal_r.groupby("c")["r"].mean().var())
    within = float(cal_r.groupby("c")["r"].var().mean())
    k_shrink = float(within / max(between, 1e-6))

    resid = test["log_views"].to_numpy(float) - q_test[:, 1]
    groups = [g.index.to_numpy() for _, g in test.groupby("creator_alias_id") if len(g) >= 6]
    curve = []
    for k in range(0, 5):
        errs = []
        for idx in groups:
            r = resid[idx]
            shift = float(r[:k].sum() / (k + k_shrink)) if k else 0.0
            errs.extend(np.abs(r[5:] - shift))
        curve.append({"pilots": k, "log_mae": round(float(np.mean(errs)), 4) if errs else 0.0})
    return {"creators": len(groups), "shrinkage_k": round(k_shrink, 2), "curve": curve}


def main() -> None:
    if not FEATURES_PATH.exists():
        raise FileNotFoundError(f"Missing {FEATURES_PATH}. Run `python -m ml.feature_store` first.")

    cfg = yaml.safe_load(TIME_CONFIG_PATH.read_text(encoding="utf-8"))
    df = pd.read_parquet(FEATURES_PATH)
    df = df[df["split"].isin(["train", "cal", "test"])].copy()
    rates, meta = _fetch_rates_and_meta()

    svd_cols = sorted(c for c in df.columns if c.startswith("svd_"))
    text_cols = ["title_top_quartile_cos_sim", *svd_cols]
    hist_cols = [c for c in HISTORY_COLS if c in df.columns]
    ctx_cols = [c for c in CONTEXT_COLS if c in df.columns]

    train = df[df["split"] == "train"].reset_index(drop=True)
    cal = df[df["split"] == "cal"].reset_index(drop=True)
    test = df[df["split"] == "test"].reset_index(drop=True)
    y_test = test["log_views"].to_numpy(float)

    col_sets = {
        "history only": hist_cols,
        "+ context": hist_cols + ctx_cols,
        "+ title and text": hist_cols + ctx_cols + text_cols,
    }
    fitted = {}
    for name, cols in col_sets.items():
        m = _fit_lgb(train, cols)
        fitted[name] = (m, _predict_q(m, cal, cols), _predict_q(m, test, cols), cols)

    # Strictly select best model on calibration split (never on test!)
    best_name = min(fitted, key=lambda k: _mae(cal["log_views"].to_numpy(float), fitted[k][1][:, 1]))
    _models, q_cal, q_test, cols = fitted[best_name]

    ridge = Ridge(alpha=10.0).fit(
        train[hist_cols + ctx_cols].fillna(0),
        train["log_views"].to_numpy(float) - train["fmt_median_log_views"].to_numpy(float),
    )
    point: dict[str, np.ndarray] = {
        "Creator's recent average": test["recent5_mean_log_views"].to_numpy(float),
        "Creator's recent median": test["recent5_median_log_views"].to_numpy(float),
        "All-history format median": test["fmt_median_log_views"].to_numpy(float),
        "Ridge regression": ridge.predict(test[hist_cols + ctx_cols].fillna(0))
        + test["fmt_median_log_views"].to_numpy(float),
    }
    for name, (_, _, p_te, _) in fitted.items():
        point[f"LightGBM, {name}"] = p_te[:, 1]

    ablation = [
        {
            "model": k,
            "log_mae": round(_mae(y_test, v), 4),
            "within_2x": round(float(np.mean(np.abs(y_test - v) <= np.log(2.0))), 4),
        }
        for k, v in point.items()
    ]

    chosen_mid = q_test[:, 1]
    simple_keys = ["Creator's recent average", "Creator's recent median", "All-history format median"]
    strongest = min(simple_keys, key=lambda k: _mae(y_test, point[k]))
    gain_pct = round((_mae(y_test, point[strongest]) - _mae(y_test, chosen_mid)) / max(_mae(y_test, point[strongest]), 1e-6) * 100.0, 2)
    gain_ci = _cluster_ci(
        np.abs(y_test - point[strongest]) - np.abs(y_test - chosen_mid),
        test["creator_alias_id"].to_numpy(),
    )

    # Calibration trio: Raw Quantile vs Format-Stratified Split CQR vs Delayed Adaptive Conformal
    # Plus 2026 frontier: Delay-to-Memory ratio r = tau / L and Phase-Decomposed tau-DACI
    cal_sorted = cal.sort_values("published_at").reset_index(drop=True)
    cal_res_ordered = cal_sorted["log_views"].to_numpy(float) - _predict_q(_models, cal_sorted, cols)[:, 1]
    embargo_days = int(cfg["corpus"]["maturation_embargo_days"])
    d2m_diag = estimate_delay_to_memory_diagnostic(cal_res_ordered, delay_steps_tau=embargo_days)

    cal_scores = np.maximum(q_cal[:, 0] - cal["log_views"].to_numpy(float), cal["log_views"].to_numpy(float) - q_cal[:, 2])
    test_scores = np.maximum(q_test[:, 0] - y_test, y_test - q_test[:, 2])
    tau_daci_res = run_tau_daci_phase_decomposed(
        cal_scores,
        test_scores,
        q_test[:, 0],
        q_test[:, 2],
        delay_tau=embargo_days,
        target_alpha=0.20,
    )

    fmt_cal = cal["format_type"].to_numpy()
    fmt_test = test["format_type"].to_numpy()
    global_off = _cqr_offset(cal_scores, 0.20)
    fmt_offs = {
        str(f): _cqr_offset(cal_scores[fmt_cal == f], 0.20) if np.sum(fmt_cal == f) >= 30 else global_off
        for f in np.unique(fmt_cal)
    }
    test_offs = np.array([fmt_offs.get(str(f), global_off) for f in fmt_test])

    bands = {
        "Raw quantile model": (q_test[:, 0], q_test[:, 2]),
        "Format-stratified Split CQR": (q_test[:, 0] - test_offs, q_test[:, 2] + test_offs),
        "Delayed Adaptive Conformal": _delayed_adaptive_conformal(
            cal_scores, test, q_test, embargo_days=embargo_days
        ),
        "Phase-Decomposed tau-DACI": (tau_daci_res["lo"], tau_daci_res["hi"]),
    }

    week_s = test["published_at"].dt.tz_convert(None).dt.to_period("W").dt.start_time.dt.strftime("%d %b")
    week_order = test.groupby(week_s)["published_at"].min().sort_values().index.tolist()
    calibration: dict[str, Any] = {}
    for bname, (lo, hi) in bands.items():
        hit = (y_test >= lo) & (y_test <= hi)
        by_w = pd.Series(hit).groupby(week_s.to_numpy()).mean()
        calibration[bname] = {
            "coverage": round(float(hit.mean()), 4),
            "median_width_ratio": round(float(np.exp(np.median(hi - lo))), 2),
            "weekly": [{"week": w, "coverage": round(float(by_w[w]), 3)} for w in week_order if w in by_w],
        }

    # 3-Fold Rolling-Origin Evaluation on the real 2026 corpus
    folds = []
    for cut in ("2026-06-01", "2026-08-01", "2026-10-01"):
        s = pd.Timestamp(cut, tz="UTC")
        e = s + pd.Timedelta(days=60)
        emb = s - pd.Timedelta(days=int(cfg["corpus"]["maturation_embargo_days"]))
        tr_f = df[df["published_at"] <= emb]
        te_f = df[(df["published_at"] >= s) & (df["published_at"] < e)]
        if len(tr_f) < 200 or len(te_f) < 100:
            continue
        m_f = _fit_lgb(tr_f, cols)
        p_f = _predict_q(m_f, te_f, cols)[:, 1]
        y_f = te_f["log_views"].to_numpy(float)
        folds.append({
            "test_from": cut,
            "n": len(te_f),
            "model": round(_mae(y_f, p_f), 4),
            "recent_median": round(_mae(y_f, te_f["recent5_median_log_views"].to_numpy(float)), 4),
            "recent_average": round(_mae(y_f, te_f["recent5_mean_log_views"].to_numpy(float)), 4),
        })

    # 6 Real Anonymized Creator Examples for Landing & /lab "Reveal real views"
    cqr_lo, cqr_hi = bands["Format-stratified Split CQR"]
    examples = []
    for cid, g in test.groupby("creator_alias_id", sort=True):
        if len(g) >= 10 and len(examples) < 6:
            idxs = g.sort_values("published_at").index[:12]
            examples.append({
                "creator": str(cid),
                "posts": [
                    {
                        "date": test.at[i, "published_at"].strftime("%d %b"),
                        "low": int(max(1, round(np.expm1(cqr_lo[i])))),
                        "mid": int(max(1, round(np.expm1(q_test[i, 1])))),
                        "high": int(max(1, round(np.expm1(cqr_hi[i])))),
                        "actual": int(test.at[i, "views"]),
                    }
                    for i in idxs
                ],
            })

    gamma_blend_test = _expected_views_gamma_blend(train, test, cols)
    portfolio = _portfolio_backtest_with_duan(
        cal,
        q_cal,
        test,
        np.stack([cqr_lo, q_test[:, 1], cqr_hi], axis=1),
        rates,
        gamma_blend_test=gamma_blend_test,
    )
    llm_baseline = _load_completed_llm_baseline(y_test, q_test[:, 1])
    pilot = _pilot_update(cal, q_cal, test, q_test)

    result = {
        "data": {
            "source": f"Public YouTube Creator Corpus 2026 ({meta['corpus_source']})",
            "videos": int(meta["post_count"] or len(df)),
            "eligible": len(df),
            "creators": int(df["creator_alias_id"].nunique()),
            "train": len(train),
            "cal": len(cal),
            "test": len(test),
            "train_until": cfg["splits"]["train_end_utc"][:10],
            "test_from": cfg["splits"]["test_start_utc"][:10],
            "caveat": "Real 2026 anonymized public YouTube channels (ordinary + viral uploads, Shorts & Long). Creator fees are simulated.",
        },
        "chosen_model": f"LightGBM, {best_name}",
        "ablation": ablation,
        "gain_vs_best_simple": {"baseline": strongest, "pct": gain_pct, "ci95": gain_ci},
        "calibration": calibration,
        "delay_to_memory_diagnostic": d2m_diag,
        "tau_daci_summary": {
            "delay_tau": tau_daci_res["delay_tau"],
            "empirical_coverage": tau_daci_res["empirical_coverage"],
            "final_mean_alpha": tau_daci_res["final_mean_alpha"],
        },
        "rolling_origin": folds,
        "portfolio": portfolio,
        "llm_baseline": llm_baseline,
        "pilot": pilot,
        "examples": examples,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"[OK] Wrote unified 2026 real-corpus lab evidence -> {OUT_PATH}")
    print(f"  Gain vs {strongest}: {gain_pct:+.2f}% (95% CI {gain_ci})")
    print(f"  Portfolio total real views ({portfolio['windows']} fortnights): {portfolio['total_real_views']}")
    print(
        f"  Delay-to-Memory: ar1_phi={d2m_diag['ar1_phi']} | L={d2m_diag['memory_length_L_days']}d | "
        f"r={d2m_diag['delay_to_memory_r']} ({d2m_diag['recommended_calibration']})"
    )
    print(
        f"  Phase-Decomposed tau-DACI: cov={tau_daci_res['empirical_coverage']:.4f} | "
        f"final_mean_alpha={tau_daci_res['final_mean_alpha']:.4f}"
    )


if __name__ == "__main__":
    main()
