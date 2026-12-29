# Apriori | Spend It Right

A manager has INR 10 lakh for a college sunscreen launch. Which creators deserve a trial, and who stays if the budget falls to six lakh?

[Repository](https://github.com/shashankkumar8/apriori) | [Report](deliverables/Apriori_EnCode2027_Technical_Report.pdf) | [Two-minute walkthrough](docs/DEMO_VIDEO_SCRIPT_2MIN_WINNING.md)

## Try the evidence

With Node installed, run `npm ci --prefix frontend` then `npm run dev --prefix frontend`. Open http://localhost:5173 and reveal the outcomes. The homepage and /lab work from saved data. For planning and approval, use the README backend setup with a populated database. Enter the example above and ask "Cut budget to 6 lakh".

## Audit the comparison

Inspect reports/fair_replay.json for each monthly spend, count and result. Run `python -m scripts.jury_report` with reportlab installed to regenerate the report. For a new replay use `python -m ml.fair_replay` from the root with the ML environment, populated local PostgreSQL, matching feature_snapshots.parquet and influencer_intel_bundle.pkl. These local data and model files are excluded from the ZIP. The original sample cannot be regenerated from scratch from the ZIP alone.

The paired test compares identical post IDs. The planner and lab experiments use different model variants. Historical counts were fetched after publication. Read the reported results as retrospective estimates.
