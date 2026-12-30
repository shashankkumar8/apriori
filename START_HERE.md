[Launch React + FastAPI](https://apriori-studio.onrender.com) | [Source](https://github.com/shashankkumar8/apriori) | [Two-minute demo](deliverables/Apriori_demo.mp4) | [Docker setup and roadmap](docs/RELEASE_ROADMAP.md)

The public studio uses the real frozen forecast outputs with live optimization, simulated prices and sandbox approvals. Allow time for the free service to wake up. Use fictional briefs. The shared demo database resets on restart.

[Open the portable planner](https://apriori-campaign-desk.onrender.com/?portable=1)

Offline, extract the ZIP and double-click portable/index.html. No installation, credentials or network are needed. Use Python 3.11+ to regenerate it with `python scripts/portable.py`. Frozen forecasts, agent signals and simulated prices are bundled. This edition uses deterministic topic matching, one post per creator and local approvals. The React + FastAPI edition below supports multi-post negotiation and signed approvals.

## Test the live planner with quotes

On the homepage, choose Sunscreen and select Build my plan. Open the shortlist with Open plan & edit quotes. In the studio, select Use agency quotes. Enter a whole INR rate per post for each shortlisted alias. For a quick test, enter 45000 for the first creator and 50000 for the second. Leave quotes-only checked and re-plan. Only submitted aliases are eligible, even if money remains. Uncheck it to allow simulated alternatives alongside existing overrides. Check the fee source on each pick and in the CSV. One fee applies across formats for each alias, so filter to the contracted format. Prices are unverified inputs. Keep private contracts off the shared demo.

Select Save inputs in this tab before a break. After a service restart or refresh, open Saved campaign inputs and rebuild a new plan. This retains constraints and fees in session storage, without restoring signatures, approvals or revision history. For a cold start, use the portable planner above while the service wakes up.

## Audit forecast timing

The anonymous hours in reports/observation_age.pq match training_features.pq by row position. Each is the whole hours between publication and collection for the same post and view count. The 286 planning rows have no target and use -1. Retraining reads ages only after prediction. Run python -m scripts.retrain for interval coverage and log error by age. Only 160 of 11,760 test uploads fell in the 336 to under 360 hour window. The embargo controls publication order, not the time at which historical counts became available. A prospective study needs timestamped observations at each decision and a new snapshot near hour 336, with late or missing observations reported separately.

Try a budget cut, edit a quote, cancel a creator, undo and approve. Reload and resume your last approval in this browser. Download the plan before switching devices.

# Apriori | Spend It Right

A manager has INR 10 lakh for a college sunscreen launch. Which creators deserve a trial, and who stays if the budget falls to six lakh?

[Repository](https://github.com/shashankkumar8/apriori) | [Report](deliverables/Apriori_EnCode2027_Technical_Report.pdf) | [Two-minute walkthrough](docs/DEMO_VIDEO_SCRIPT_2MIN_WINNING.md)

## Try the evidence

With Node installed, run `npm ci --prefix frontend` then `npm run dev --prefix frontend`. Open http://localhost:5173 and reveal the outcomes. The homepage and /lab work from saved data. For planning and approval, use the README backend setup with a populated database. Enter the example above and ask "Cut budget to 6 lakh".

## Retrain from this ZIP

From the extracted root using Python 3.13 in a new virtual environment:

    python -m pip install -r requirements-retrain.txt
    python -m scripts.retrain

The script refits LightGBM quantiles and calibrators, exports planner scores to retrained/creator_intel_scores.json and evaluates 11,760 later posts. Compare retrained/metrics.json with 1.3046 log-MAE and 83.72% coverage. Publication times are anonymous chronological ranks with ties preserved. The ZIP contains derived numeric features and targets, creator aliases, format and category. It excludes raw channels and titles. This reproduces training from the feature stage. It cannot recreate historical observation times or independently repeat the original YouTube collection.

## Audit the comparison

Inspect reports/fair_replay.json for each monthly spend and comparison. Run python -m scripts.jury_report with reportlab installed to rebuild the PDF. The separate online harvest and full replay scripts require their original source environment. Gemini uses a server-side key on Render. Brief parsing and narration can fall back to deterministic code. Scores and prices come from the numerical pipeline.
