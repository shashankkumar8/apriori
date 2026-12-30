"""Generate the jury report from frozen metrics without a database."""
import json
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen.canvas import Canvas

root = Path(__file__).resolve().parents[1]
replay = json.loads((root / "reports/fair_replay.json").read_text())
summary = json.loads((root / "reports/eval_summary.json").read_text())
assert replay["dataset"] == summary["claim_hygiene"]["dataset_sha256"]
pdf = Canvas(str(root / "deliverables/Apriori_EnCode2027_Technical_Report.pdf"), pagesize=A4)
pdf.setTitle("Apriori | Spend It Right")
ink = "#102E29"
green = "#14694F"


def label(x, y, value, size=11, font="Helvetica", color=ink):
    pdf.setFillColor(color)
    pdf.setFont(font, size)
    pdf.drawString(x, y, value)


def page(number, heading):
    if number > 1:
        pdf.showPage()
    label(44, 796, "APRIORI     /     SPEND IT RIGHT", 11, "Helvetica-Bold", green)
    label(465, 796, "ENCODE 2027", 10)
    label(44, 734, heading, 30, "Times-Bold")
    label(44, 35, "IIT Guwahati   /   Live2.ai                                      Retrospective study     /     Simulated fees", 9)
    label(520, 35, f"{number} / 3", 9)


def section(y, heading, body):
    label(44, y, heading, 14, "Helvetica-Bold", green)
    lines = simpleSplit(body, "Helvetica", 11.5, 502)
    for i, line in enumerate(lines):
        label(44, y - 24 - i * 16, line, 11.5)
    assert y - len(lines) * 16 > 50


def row(y, values, header=False):
    pdf.setFillColor(ink if header else "#EDF4EF")
    pdf.rect(44, y-10, 506, 31, fill=1, stroke=0)
    for x, value in zip([54, 190, 312, 430], values, strict=False):
        label(x, y, value, 10, "Helvetica-Bold", "#FFFFFF" if header else ink)


page(1, "Who should get the next rupee?")
section(680, "A college sunscreen launch, with INR 10 lakh to spend",
        "A manager describes the launch in plain language. Apriori proposes creators, post counts, simulated fees and view ranges. A follow-up can reduce the budget to INR 6 lakh. The manager sees which creators leave, compares alternatives and approves a versioned plan.")
section(563, "Three signals behind one decision",
        "Trend Scout estimates category momentum. Influencer Intel predicts performance relative to each creator's usual format. Campaign Auditor screens for unusual engagement. When a rising topic coincides with a ratio warning, a one-post trial limits exposure while the manager checks the signal.")
section(440, "From a forecast to an offer",
        "An integer optimizer chooses one to three posts per creator. It weights the median and lower forecast by risk preference. A quote can be edited and the plan solved again to estimate a walk-away price. Repeat-post discounts and audit weights are policy assumptions. The language model handles the brief and narration.")
section(310, "What the evidence supports",
        "The trained forecast had lower average log error than the recent-five mean. Its allocation led under view-based prices. Simpler forecasts led under both follower-based schedules. Get real quotes before relying on a ranking.")
section(198, "Scope",
        "Public YouTube Data API v3, 26,557 posts and 178 anonymized creators. The outcome is cumulative views at collection. The study cannot establish paid campaign conversions, incremental sales or fixed 14-day reach.")

page(2, "How accurate were the forecasts?")
section(680, "Check 1   /   Chronological replay",
        "Training ends August 1, 2026. Calibration ends September 16. Testing spans October 1 to December 15. A 14-day publication embargo limits history. Older videos can accumulate views after a decision date. Historical snapshots are unavailable, so look-ahead bias remains possible.")
section(554, "Check 2   /   Log-MAE, lower is better",
        "LightGBM estimates log lift by format with shrinkage for sparse histories. The paired column matches all 200 cached Gemini predictions by post ID and checks the outcome counts.")
row(465, ["Forecast", "11,760 uploads", "Paired 200", "Inputs"], True)
for i, (key, inputs) in enumerate(zip(["Intel","Recent five","Format median","Metadata only","pred_views"],
                                     ["History + context","Recent average","Format history","Category, day, type","Prompt context"], strict=False)):
    row(432-i*33, ["Gemini 2.5 Flash" if key == "pred_views" else key,
                   str(replay["errors"].get(key,"-")), str(replay["paired"][key]), inputs])
section(250, "Check 3   /   An 80% interval needs useful width",
        "Format-specific conformal calibration covered 83.72% overall. Coverage varied from 68.31% to 95.66% by slice. The interval score was worse than constant conformal (8.52 vs 7.11, lower wins). The separate Lab experiments use other fits. Drift monitoring flagged retraining.")
section(133, "Campaign uncertainty",
        "The planner uses 4,000 simulations with assumed within-topic correlation 0.25. Portfolio coverage remains unverified. Reference: Romano et al., Conformalized Quantile Regression, 2019.")

page(3, "Which forecast bought more views?")
section(680, "Check 4   /   Same budget, rates and post limits",
        "Each month, give every method INR 10 lakh, cap each creator at 30% and buy at most one post per creator. The same knapsack solver uses each forecast. The follower comparator greedily buys the largest accounts that fit. Replay rates are simulated. Live quotes-only mode excludes unquoted creators.")
row(560, ["Total view proxy", "Linear", "Sublinear", "Views CPM"], True)
for i, method in enumerate(["Intel","Recent five","Format median","Metadata only","Followers"]):
    totals = [sum(r["views"] for r in replay["markets"] if r["method"] == method and r["regime"] == regime)
              for regime in ["linear","sublinear","cpm"]]
    row(527-33*i, [method] + [f"{v:,}" for v in totals])
section(338, "Where the decision changed",
        "Intel led on CPM, recent-five led on linear pricing and format median narrowly led on sublinear pricing. The single-post experiment isolates forecast choice. The interactive product additionally considers risk, trend, audit and multiple posts.")
section(224, "Interpret with care",
        "Totals sum three monthly runs including a partial December. Each creator earns the mean of their observed uploads that month. Eligibility and post mix are known retrospectively. Subscriber ranks use collection-time data. Three windows cannot establish a reliable future advantage.")
section(105, "Reproduction",
        "Run python -m scripts.retrain. At 14 to under 15 days, 160 test posts had log-MAE 1.554 versus 1.120 on 6,701 aged 30+ days. This is a retrospective slice.")
pdf.save()
