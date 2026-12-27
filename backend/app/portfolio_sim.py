"""Campaign-level 80% band by Monte Carlo. Adding per-creator q10s is not a portfolio q10."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

MANIFEST = Path(__file__).resolve().parents[2] / "ml" / "artifacts" / "model_manifest.json"
Z90 = 1.2815515655


def crc_eta() -> float:
    try:
        return float(json.loads(MANIFEST.read_text(encoding="utf-8"))["crc_eta"])
    except (OSError, KeyError, ValueError):
        return 1.0


def simulate_portfolio(
    allocs: list[dict[str, Any]], rho: float = 0.25, draws: int = 4000, seed: int = 7
) -> dict[str, float]:
    """Two-piece log-normal per post with a shared shock per vertical.

    ``rho`` (share of variance that is common within a vertical) is an assumption,
    not an estimate. It is stated in the report and can be changed here.
    """
    if not allocs:
        return {"q10": 0.0, "q50": 0.0, "q90": 0.0}
    rng = np.random.default_rng(seed)
    shared = {v: rng.standard_normal(draws) for v in sorted({a["vertical"] for a in allocs})}
    total = np.zeros(draws)
    for a in sorted(allocs, key=lambda x: x["creator_alias_id"]):
        lo, mid, hi = (np.log(max(a[k], 1.0)) for k in ("pred_views_q10", "pred_views_q50", "pred_views_q90"))
        posts = int(a["posts"])
        eff = a["package_views_q50"] / max(a["pred_views_q50"], 1.0)  # diminishing returns
        package = np.zeros(draws)
        for _ in range(posts):
            z = np.sqrt(rho) * shared[a["vertical"]] + np.sqrt(1 - rho) * rng.standard_normal(draws)
            sigma = np.where(z < 0, (mid - lo) / Z90, (hi - mid) / Z90)
            package += np.exp(mid + sigma * z)
        total += package * (eff / posts)
    q10, q50, q90 = np.quantile(total, [0.1, 0.5, 0.9])
    return {"q10": round(float(q10), 1), "q50": round(float(q50), 1), "q90": round(float(q90), 1)}
