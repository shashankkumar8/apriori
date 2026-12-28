import numpy as np
import pandas as pd

from ml.lab.bench import features


def test_history_uses_only_results_visible_before_upload():
    n = 120
    pub = pd.date_range("2018-01-01", periods=n, freq="D")
    d = pd.DataFrame({"creator": "IN-a", "pub": pub, "seen": pub + pd.Timedelta(days=2), "title": [f"video number {i % 9}" for i in range(n)],
                      "tags": "a|b", "description": "x", "category_id": 1, "y": np.linspace(8, 12, n)})
    end = pd.Timestamp("2018-03-01")
    changed = d.copy()
    changed.loc[60:, "y"] += 5
    a, b = features(d, end), features(changed, end)
    early = a["pub"] <= d["pub"].iloc[62]  # results from row 60 on are not visible until two days later
    for col in ("med5", "mean5", "med_all", "last"):
        np.testing.assert_allclose(a.loc[early, col], b.loc[early, col])
