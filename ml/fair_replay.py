"""Paired retrospective evaluation on the frozen local corpus."""
import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor

from ml.eval_four_checks import (
    BUNDLE_PATH,
    FEATURES_PATH,
    LLM_CACHE_PATH,
    TREND_PATH,
    fetch_leaky_audit_and_corpus_meta,
    predict_calibrated_views,
    solve_backtest_knapsack,
)


def main():
    data = pd.read_parquet(FEATURES_PATH)
    rates, meta = fetch_leaky_audit_and_corpus_meta()
    bundle = pickle.loads(BUNDLE_PATH.read_bytes())
    trends = json.loads(TREND_PATH.read_text())["vertical_trends"]
    data["vertical_trend_m"] = data.vertical.map(lambda key: trends.get(key, {}).get("m_trend", 1.0))
    test = data[data.split == "test"].copy()
    train = data[data.split == "train"]
    predictions = predict_calibrated_views(
        bundle["models"], bundle["cqr_by_format"], test, bundle["feature_cols"], bundle["vertical_priors"]
    )
    test["Intel"] = predictions["views_q50"]
    test["Recent five"] = np.expm1(test.recent5_mean_log_views.astype(float))
    test["Format median"] = np.expm1(test.fmt_median_log_views.astype(float))
    # Sensitivity check excludes historical engagement, duration and text edits.
    x = pd.get_dummies(data[["vertical", "format_type"]], dtype=float)
    x["weekday"] = pd.to_datetime(data.published_at, utc=True).dt.dayofweek
    model = LGBMRegressor(n_estimators=60, random_state=42, verbosity=-1, n_jobs=2)
    model.fit(x.loc[train.index], np.log1p(train.views))
    test["Metadata only"] = np.expm1(model.predict(x.loc[test.index]))
    methods = ["Intel", "Recent five", "Format median", "Metadata only"]
    cached = pd.DataFrame(json.loads(LLM_CACHE_PATH.read_text())["records"])
    paired = test.merge(cached[["post_id_hash", "pred_views", "true_views"]], on="post_id_hash", validate="1:1")
    assert len(paired) == len(cached) == 200 and np.allclose(paired.views, paired.true_views)

    def errors(frame, names):
        return {name: round(float(np.abs(np.log1p(frame.views) - np.log1p(frame[name])).mean()), 4)
                for name in names}

    results = dict(dataset=meta["dataset_sha256"], n=len(test), errors=errors(test, methods),
                   paired=errors(paired, [*methods, "pred_views"]), markets=[])
    test["month"] = pd.to_datetime(test.published_at, utc=True).dt.month
    for month, window in test.groupby("month"):
        pool = window.groupby("creator_alias_id")[[*methods, "views"]].mean().join(
            rates.set_index("creator_alias_id"), validate="1:1")
        for regime in ["linear", "sublinear", "cpm"]:
            cost = pool[f"simulated_rate_{regime}_inr"].to_numpy(float)
            assert np.isfinite(cost).all() and (cost > 0).all()
            for name in [*methods, "Followers"]:
                if name == "Followers":
                    chosen = np.zeros(len(cost), dtype=int)
                    for i in np.argsort(-pool.current_subscribers.to_numpy(float), kind="stable"):
                        if cost[i] <= min(300000, 1000000 - chosen @ cost):
                            chosen[i] = 1
                else:
                    chosen = solve_backtest_knapsack(pool[name].to_numpy(float), cost)
                assert 0 < chosen @ cost <= 1000000 and max(cost * chosen) <= 300000
                results["markets"].append(dict(month=int(month), regime=regime, method=name,
                    spend=int(chosen @ cost), creators=int(chosen.sum()), views=round(float(chosen @ pool.views))))
    print(results["errors"], results["paired"])
    print(pd.DataFrame(results["markets"]).pivot_table(index="regime", columns="method", values="views", aggfunc="sum"))
    Path("reports/fair_replay.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
