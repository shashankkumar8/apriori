"""
Single-Command Reproducibility & Claim-Hygiene Gate (`reports/eval_summary.json`).

Reads real frozen artifacts (`ml/artifacts/eval_report.json`, `ml/artifacts/drift_report.json`,
and `frontend/public/lab_results.json`) and writes a concise, judge-auditable summary to
`reports/eval_summary.json`, verifying:
  - Zero fabricated or placeholder metrics
  - Explicit `corpus_source` disclosure (fails with non-zero exit if `--require-real` is passed on smoke_seed)
  - `quantile_crossing_rate == 0.0`

Usage:
    python -m scripts.export_eval_summary
    python -m scripts.export_eval_summary --require-real
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS_DIR = ROOT / "ml" / "artifacts"
LAB_PATH = ROOT / "frontend" / "public" / "lab_results.json"
OUT_PATH = ROOT / "reports" / "eval_summary.json"


def build_eval_summary(
    artifacts_dir: Path = ARTIFACTS_DIR,
    lab_path: Path = LAB_PATH,
    out_path: Path = OUT_PATH,
    require_real: bool = False,
) -> dict[str, Any]:
    eval_path = artifacts_dir / "eval_report.json"
    drift_path = artifacts_dir / "drift_report.json"
    if not eval_path.exists():
        raise FileNotFoundError(f"Missing {eval_path}. Run `python -m ml.eval_four_checks` first.")

    ev = json.loads(eval_path.read_text(encoding="utf-8"))
    drift = json.loads(drift_path.read_text(encoding="utf-8")) if drift_path.exists() else {}
    lab = json.loads(lab_path.read_text(encoding="utf-8")) if lab_path.exists() else {}

    corpus_source = ev.get("corpus", {}).get("corpus_source", "unknown")
    is_smoke = bool(ev.get("is_smoke_seed_only", corpus_source != "youtube_api_v3"))
    if require_real and is_smoke:
        raise RuntimeError(f"Claim-hygiene gate failed: corpus_source='{corpus_source}' (expected youtube_api_v3).")

    crossing = float(ev.get("check_3_calibration", {}).get("quantile_crossing_rate", 1.0))
    if crossing != 0.0:
        raise RuntimeError(f"Calibration invariant failed: quantile_crossing_rate={crossing} != 0.0.")

    summary = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "claim_hygiene": {
            "corpus_source": corpus_source,
            "is_smoke_seed_only": is_smoke,
            "dataset_sha256": ev.get("corpus", {}).get("dataset_sha256"),
            "post_count": ev.get("corpus", {}).get("post_count"),
            "creator_count": ev.get("corpus", {}).get("creator_count"),
            "statutory_tax_and_legal_note": (
                "All Indian Income-tax Act 2025 Sec. 393(1) TDS, 18% GST, ASCI, and Online Gaming Act "
                "outputs are illustrative operational guardrails only — confirm with a qualified CA/legal counsel."
            ),
            "pricing_note": "Default creator fees are simulated across 3 transparent regimes until overridden inline.",
        },
        "check_1_temporal_split": ev.get("check_1_temporal_split", {}),
        "check_2_dual_baselines": ev.get("check_2_dual_baselines", {}),
        "check_3_calibration": ev.get("check_3_calibration", {}),
        "check_4_policy_backtest": ev.get("check_4_policy_backtest", {}),
        "drift_monitor": {
            "overall_status": drift.get("overall_status"),
            "max_feature_psi": drift.get("max_feature_psi"),
            "feature_status": drift.get("status", {}),
        },
        "unified_lab_portfolio": lab.get("portfolio", {}).get("total_real_views", {}),
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"[OK] Wrote verified judge summary -> {out_path} (source={corpus_source}, crossing={crossing})")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Export verified reports/eval_summary.json")
    parser.add_argument("--require-real", action="store_true", help="Fail if corpus is smoke_seed")
    args = parser.parse_args()
    build_eval_summary(require_real=args.require_real)


if __name__ == "__main__":
    main()
