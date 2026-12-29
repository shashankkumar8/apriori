"""Verification Gates for Google SRE Multi-Window Burn-Rate Alerts & Eval Summary Claim Hygiene."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.app.slo_burn import RollingSLOBurnTracker
from scripts.export_eval_summary import build_eval_summary


def test_google_sre_multi_window_burn_escalation_and_reset() -> None:
    tracker = RollingSLOBurnTracker(slo_target=0.999)
    t0 = 1_700_000_000.0

    # Healthy baseline: 40 requests with 0 errors -> HEALTHY
    for i in range(40):
        tracker.record(200, now=t0 + i)
    assert tracker.evaluate(now=t0 + 40)["alert_state"] == "HEALTHY"

    # Inject 2 errors in 90 total requests (2.22% -> 22.2x burn >= 14.4x) -> PAGE_FAST_BURN
    for i in range(50):
        tracker.record(500 if i < 2 else 200, now=t0 + 100 + i)
    res_fast = tracker.evaluate(now=t0 + 150)
    assert res_fast["windows"]["5m"]["burn_rate"] >= 14.4
    assert res_fast["alert_state"] == "PAGE_FAST_BURN"

    # 6 minutes later: 5m window clears (fast burn stops), 30m medium window still catches recent spike
    for i in range(30):
        tracker.record(200, now=t0 + 500 + i)
    res_med = tracker.evaluate(now=t0 + 530)
    assert res_med["windows"]["5m"]["burn_rate"] == 0.0
    assert res_med["alert_state"] == "PAGE_MEDIUM_BURN"

    # 32 minutes after burst: 30m window clears -> resets cleanly to HEALTHY despite 6h long window
    for i in range(30):
        tracker.record(200, now=t0 + 2100 + i)
    res_clear = tracker.evaluate(now=t0 + 2130)
    assert res_clear["windows"]["30m"]["burn_rate"] == 0.0
    assert res_clear["alert_state"] == "HEALTHY"


def test_export_eval_summary_enforces_claim_hygiene(tmp_path: Path) -> None:
    art = tmp_path / "artifacts"
    art.mkdir()
    ev = {
        "corpus": {"corpus_source": "smoke_seed", "dataset_sha256": "abc", "post_count": 100, "creator_count": 10},
        "is_smoke_seed_only": True,
        "check_1_temporal_split": {},
        "check_2_dual_baselines": {},
        "check_3_calibration": {"quantile_crossing_rate": 0.0},
        "check_4_policy_backtest": {},
    }
    (art / "eval_report.json").write_text(json.dumps(ev), encoding="utf-8")
    out = tmp_path / "reports" / "eval_summary.json"

    s = build_eval_summary(artifacts_dir=art, lab_path=tmp_path / "missing.json", out_path=out, require_real=False)
    assert out.exists() and s["claim_hygiene"]["is_smoke_seed_only"] is True

    with pytest.raises(RuntimeError):
        build_eval_summary(artifacts_dir=art, lab_path=tmp_path / "missing.json", out_path=out, require_real=True)
