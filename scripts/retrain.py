"""Refit the planner on the bundled anonymous features, without DB or API calls."""
import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd

from ml import influencer_intel as intel


def main():
    data = pd.read_parquet(Path("reports/training_features.pq"))
    data["feature_schema_ver"] = json.loads(intel.MANIFEST_PATH.read_text())["feature_schema_ver"]
    # Preserve datetime sorting for tied chronological ranks in early stopping.
    data["published_at"] = pd.to_datetime(data["published_at"], unit="s", utc=True)
    out = Path("retrained")
    out.mkdir(exist_ok=True)
    intel.FEATURES_PATH = out / "features.parquet"
    intel.MANIFEST_PATH = out / "manifest.json"
    intel.BUNDLE_PATH = out / "bundle.pkl"
    intel.CREATOR_SCORES_PATH = out / "creator_intel_scores.json"
    data.to_parquet(intel.FEATURES_PATH, index=False)
    intel.train_and_persist()
    bundle = pickle.loads(intel.BUNDLE_PATH.read_bytes())
    test = data.loc[data.split == "test"].copy()
    trends = json.loads(intel.TREND_PATH.read_text())["vertical_trends"]
    test["vertical_trend_m"] = test.vertical.map(lambda key: trends[key]["m_trend"])
    pred = intel.predict_calibrated_views(
        bundle["models"], bundle["cqr_by_format"], test, bundle["feature_cols"], bundle["vertical_priors"]
    )
    actual = test.views.to_numpy(float)
    metrics = {
        "test_posts": len(actual),
        "log_mae": float(np.abs(np.log1p(actual) - np.log1p(pred["views_q50"])).mean()),
        "coverage": float(((actual >= pred["views_q10"]) & (actual <= pred["views_q90"])).mean()),
    }
    # Age is audit metadata only. Never expose it to model fitting or prediction.
    ages = pd.read_parquet("reports/observation_age.pq")
    assert len(ages) == len(data)
    age = ages.hours.to_numpy()[data.split.to_numpy() == "test"]
    assert (age >= 0).all()
    metrics["by_observation_age"] = {}
    for label, left, right in [("before_day14",0,336), ("day14_to_15",336,360),
                               ("days15_to_30",360,720), ("day30_plus",720,np.inf)]:
        mask = (age >= left) & (age < right)
        if mask.any():
            metrics["by_observation_age"][label] = {
                "posts": int(mask.sum()),
                "log_mae": float(np.abs(np.log1p(actual) - np.log1p(np.asarray(pred["views_q50"])))[mask].mean()),
                "coverage": float(((actual >= np.asarray(pred["views_q10"])) &
                                   (actual <= np.asarray(pred["views_q90"])))[mask].mean()),
            }
    print(metrics)
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
