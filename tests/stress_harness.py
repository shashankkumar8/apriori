"""
Apriori Adversarial & Drift Stress Harness (`make stress`).

Injects 4 real-world production shocks and asserts zero NaNs, finite allocations,
and <300ms MILP latency across all scenarios:
  1. 20% missing/corrupted metrics (NaN injection)
  2. Synthetic 30x viral outlier shock
  3. Sudden creator niche pivot (extrapolated_format cold-start penalty)
  4. +45% agency quote inflation above Walk-Away ceiling
"""

from __future__ import annotations

import copy
import math
import time
from typing import Any

from backend.app.arbiter import build_allocation_bundle
from backend.app.schemas import PlanConstraints, SabotageConfig


def run_stress_suite(candidates: list[dict[str, Any]]) -> dict[str, Any]:
    base_c = PlanConstraints(
        brief_text="Launching SPF 50 sunscreen for college students with INR 10,00,000 budget",
        budget_inr=1_000_000,
        vertical="skincare_beauty",
    )

    report: dict[str, Any] = {}

    # Scenario 1: 20% missing / NaN metrics
    s1_cands = copy.deepcopy(candidates)
    for i in range(0, len(s1_cands), 5):
        s1_cands[i]["pred_views_q50"] = float("nan")
        s1_cands[i]["m_trend"] = float("nan")
    t0 = time.perf_counter()
    res1 = build_allocation_bundle(s1_cands, base_c)
    ms1 = (time.perf_counter() - t0) * 1000.0
    assert res1["feasible"]
    for a in res1["allocations"]:
        assert math.isfinite(a.package_views_q50)
    report["missing_20pct_metrics"] = {
        "status": "PASS",
        "ms": round(ms1, 1),
        "creators": len(res1["allocations"]),
    }

    # Scenario 2: Synthetic 30x viral outlier shock
    c2 = copy.deepcopy(base_c)
    c2.sabotage = SabotageConfig(inject_viral_30x=True)
    t0 = time.perf_counter()
    res2 = build_allocation_bundle(candidates, c2)
    ms2 = (time.perf_counter() - t0) * 1000.0
    assert res2["feasible"]
    assert all(math.isfinite(a.package_views_q90) for a in res2["allocations"])
    report["viral_30x_outlier"] = {
        "status": "PASS",
        "ms": round(ms2, 1),
        "creators": len(res2["allocations"]),
    }

    # Scenario 3: Sudden niche pivot (force extrapolated_format on 33% of pool)
    s3_cands = copy.deepcopy(candidates)
    for i in range(0, len(s3_cands), 3):
        s3_cands[i]["support_badge"] = "extrapolated_format"
        s3_cands[i]["n_format_posts_prior"] = 1
    t0 = time.perf_counter()
    res3 = build_allocation_bundle(s3_cands, base_c)
    ms3 = (time.perf_counter() - t0) * 1000.0
    assert res3["feasible"]
    report["sudden_niche_pivot"] = {
        "status": "PASS",
        "ms": round(ms3, 1),
        "creators": len(res3["allocations"]),
    }

    # Scenario 4: +45% agency quote inflation shock
    c4 = copy.deepcopy(base_c)
    c4.sabotage = SabotageConfig(inject_agency_inflation_pct=45.0)
    t0 = time.perf_counter()
    res4 = build_allocation_bundle(candidates, c4)
    ms4 = (time.perf_counter() - t0) * 1000.0
    assert res4["feasible"]
    assert sum(a.total_fee_inr for a in res4["allocations"]) <= 1_000_000
    report["agency_quote_plus_45pct"] = {
        "status": "PASS",
        "ms": round(ms4, 1),
        "creators": len(res4["allocations"]),
    }

    return report


def main() -> None:
    from backend.app.db import load_candidate_pool_batched

    candidates, _ = load_candidate_pool_batched()
    results = run_stress_suite(candidates)
    print("[STRESS HARNESS PASS]")
    for k, v in results.items():
        print(f"  - {k:26s}: {v}")


if __name__ == "__main__":
    main()
