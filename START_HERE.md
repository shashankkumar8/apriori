[Launch React + FastAPI](https://apriori-studio.onrender.com) | [Source](https://github.com/shashankkumar8/apriori) | [Two-minute demo](deliverables/Apriori_demo.mp4) | [Docker setup and roadmap](docs/RELEASE_ROADMAP.md)

The public studio uses the real frozen forecast outputs with live optimization, simulated prices and sandbox approvals. Allow time for the free service to wake up. Use fictional briefs. The shared demo database resets on restart.

[Open the portable planner](https://apriori-campaign-desk.onrender.com)

Offline, extract the ZIP and double-click portable/index.html. No installation, credentials or network are needed. Use Python 3.11+ to regenerate it with `python scripts/portable.py`. Frozen forecasts, agent signals and simulated prices are bundled. This edition uses deterministic topic matching, one post per creator and local approvals. The React + FastAPI edition below supports multi-post negotiation and signed approvals.

Try a budget cut, edit a quote, cancel a creator, undo and approve. Reload and resume your last approval in this browser. Download the plan before switching devices.

# Apriori | Spend It Right

A manager has INR 10 lakh for a college sunscreen launch. Which creators deserve a trial, and who stays if the budget falls to six lakh?

[Repository](https://github.com/shashankkumar8/apriori) | [Report](deliverables/Apriori_EnCode2027_Technical_Report.pdf) | [Two-minute walkthrough](docs/DEMO_VIDEO_SCRIPT_2MIN_WINNING.md)

## Try the evidence

With Node installed, run `npm ci --prefix frontend` then `npm run dev --prefix frontend`. Open http://localhost:5173 and reveal the outcomes. The homepage and /lab work from saved data. For planning and approval, use the README backend setup with a populated database. Enter the example above and ask "Cut budget to 6 lakh".

## Audit the comparison

Inspect reports/fair_replay.json for each monthly spend, count and result. Run `python -m scripts.jury_report` with reportlab installed to regenerate the report. For a new replay use `python -m ml.fair_replay` from the root with the ML environment, populated local PostgreSQL, matching feature_snapshots.parquet and influencer_intel_bundle.pkl. These local data and model files are excluded from the ZIP. The original sample cannot be regenerated from scratch from the ZIP alone.

The paired test compares identical post IDs. The planner and lab experiments use different model variants. Historical counts were fetched after publication. Read the reported results as retrospective estimates.
