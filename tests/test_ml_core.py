"""Day 2-3 ML Core CI Gates: Conformal Monotonicity, Coverage, CRC, EB Shrinkage & Copy Ethics."""

import json
from pathlib import Path

import numpy as np
import pytest

from ml.campaign_auditor import BANNED_ACCUSATORY_RE, assert_non_accusatory
from ml.conformal import (
    ConformalRiskController,
    SplitCQRCalibrator,
    compute_empirical_bayes_shrinkage,
    quantile_crossing_rate,
    rearrange_quantiles,
)

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS_DIR = ROOT / "ml" / "artifacts"


def test_zero_quantile_crossing_after_rearrangement() -> None:
    rng = np.random.default_rng(7)
    q_lo = rng.normal(0.5, 1.0, size=500)
    q_mid = rng.normal(0.0, 1.0, size=500)
    q_hi = rng.normal(-0.5, 1.0, size=500)
    assert quantile_crossing_rate(q_lo, q_mid, q_hi) > 0.50

    lo, mid, hi = rearrange_quantiles(q_lo, q_mid, q_hi)
    assert quantile_crossing_rate(lo, mid, hi) == 0.0


def test_split_cqr_achieves_nominal_coverage_on_synthetic_check() -> None:
    rng = np.random.default_rng(123)
    n_cal, n_test = 1000, 1000
    y_cal = rng.normal(0.0, 1.0, size=n_cal)
    y_test = rng.normal(0.0, 1.0, size=n_test)

    cqr = SplitCQRCalibrator(alpha=0.20).fit(
        y_cal,
        np.full(n_cal, -0.5),
        np.zeros(n_cal),
        np.full(n_cal, 0.5),
    )
    lo, mid, hi = cqr.predict(
        np.full(n_test, -0.5),
        np.zeros(n_test),
        np.full(n_test, 0.5),
    )
    assert quantile_crossing_rate(lo, mid, hi) == 0.0
    cov = float(np.mean((y_test >= lo) & (y_test <= hi)))
    assert 0.76 <= cov <= 0.84, f"Expected ~80% CQR coverage, got {cov:.3f}"


def test_crc_controls_budget_weighted_shortfall() -> None:
    rng = np.random.default_rng(99)
    n = 400
    y_true = np.exp(rng.normal(10.0, 0.45, size=n))
    over_optimistic_floor = y_true * rng.uniform(0.95, 1.45, size=n)
    weights = rng.uniform(50_000, 300_000, size=n)

    crc = ConformalRiskController(target_risk=0.12).fit(y_true, over_optimistic_floor, weights=weights)
    assert 0.50 <= crc.eta < 1.00
    assert crc.calibrated_empirical_risk <= 0.125


def test_cold_start_eb_shrinkage_and_support_badges() -> None:
    s_hi, w_hi, infl_hi, b_hi = compute_empirical_bayes_shrinkage(0.60, 0.0, n_format_posts=24, tau=8.0)
    s_mid, w_mid, infl_mid, b_mid = compute_empirical_bayes_shrinkage(0.60, 0.0, n_format_posts=4, tau=8.0)
    s_ext, w_ext, infl_ext, b_ext = compute_empirical_bayes_shrinkage(0.60, 0.0, n_format_posts=1, tau=8.0)

    assert b_hi == "high_support"
    assert b_mid == "shrunk_prior"
    assert b_ext == "extrapolated_format"
    assert s_ext < s_mid < s_hi
    assert w_ext < w_mid < w_hi
    assert infl_ext > infl_mid > infl_hi


def test_auditor_copy_ethics_lint_blocks_accusatory_words() -> None:
    assert_non_accusatory("Unusual likes-to-comments ratio detected — human verification suggested.")
    for banned in ["This creator uses fake followers", "Detected bot farm", "Likely fraud account", "Total scam"]:
        with pytest.raises(ValueError):
            assert_non_accusatory(banned)


def test_eval_artifacts_and_auditor_outputs_when_trained() -> None:
    eval_path = ARTIFACTS_DIR / "eval_report.json"
    auditor_path = ARTIFACTS_DIR / "auditor_signals.json"
    if not eval_path.exists() or not auditor_path.exists():
        pytest.skip("Run `python -m ml.eval_four_checks` first to verify trained artifacts.")

    report = json.loads(eval_path.read_text(encoding="utf-8"))
    assert report["check_3_calibration"]["quantile_crossing_rate"] == 0.0
    assert 0.65 <= report["check_3_calibration"]["empirical_coverage"] <= 0.92
    assert set(report["check_4_policy_backtest"]["regimes"].keys()) == {
        "linear_followers",
        "sublinear_f075",
        "views_cpm",
    }

    audits = json.loads(auditor_path.read_text(encoding="utf-8"))
    assert len(audits) >= 50
    for rec in audits.values():
        assert rec["audit_state"] in {"Consistent Pattern", "Verification Suggested", "Brand-Fit Caution"}
        haystack = " ".join(rec["triggers"]) + " " + rec["verification_step"]
        assert not BANNED_ACCUSATORY_RE.search(haystack)
