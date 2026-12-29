"""Build a self-contained planner from anonymous model outputs using Python only."""
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads((root / path).read_text(encoding="utf-8"))


rates = read("reports/demo_rates.json")
audits = read("ml/artifacts/auditor_signals.json")
trends = read("ml/artifacts/trend_signals.json")["vertical_trends"]
rows = []
for item in read("ml/artifacts/creator_intel_scores.json"):
    creator = item["creator_alias_id"]
    trend = trends[item["vertical"]]
    audit = audits[creator]
    rows.append(dict(
        id=creator, niche=item["vertical"], format=item["format_type"], fee=rates[creator],
        low=round(item["pred_views_q10"]), mid=round(item["pred_views_q50"]),
        high=round(item["pred_views_q90"]), usual=round(item["usual_median_views"]),
        trend=trend["trend_state"], audit=audit["audit_state"],
        weight=trend["m_trend"] * audit["gamma_audit"],
    ))
template = (root / "frontend/portable.html").read_text(encoding="utf-8")
output = root / "portable/index.html"
output.parent.mkdir(exist_ok=True)
output.write_text(template.replace("/*FORECASTS*/[]", json.dumps(rows)), encoding="utf-8", newline="\n")
