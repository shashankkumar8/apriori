# Final Execution Roadmap (Dec 28, 2026 -> Jan 6, 2027)

## Pre-Submission Schedule (Hard Deadline: Jan 6, 2027, 11:59 PM IST)

| Date | Priority Milestone | Hard Exit Gate |
| :--- | :--- | :--- |
| **Dec 28** | Merge `apriori-v2` + Unified Cloud/SRE pack onto `baf6b34`; fix `days_since_prev_upload` train/test skew; cache frozen artifacts in memory (`db.py`) | `ruff = 0`, all `pytest` passed (`0` skips), `ml.eval_four_checks` + `ml.drift` green on real `26,557`-post `youtube_api_v3` corpus |
| **Dec 29–30** | **URGENT:** Confirm Unstop team size (`1/4` vs `2–4`) before **Dec 31, 12:00 AM IST**. Deploy Render (`EMBEDDED_WORKER=true`, set `ADMIN_TOKEN`, `CORS_ORIGINS`, `LLM_API_KEY`, run `python -m scripts.bootstrap_db`) + Vercel (`frontend/`) | Live `/ready` returns `200`; `python -m scripts.load_test <url>` records real p50/p95 latency |
| **Dec 31–Jan 2** | Real user & phone QA (3 testers on `390x844` mobile + desktop); fix any confusing copy or layout friction | Every tester moves from vague brief -> quote check -> approved plan unaided |
| **Jan 3–4** | Build & visually audit strict 5-page PDF (`scripts/build_technical_report.py`) strictly from real `eval_report.json` + `drift_report.json` | Exactly 5 pages; zero `N/A`; zero leaked creator names; zero unverified claims |
| **Jan 5** | Record 2-minute continuous video (`docs/DEMO_VIDEO_SCRIPT_2MIN.md`); run `scripts/package_submission.py`; flip repo public; upload ZIP to Unstop | Unstop upload confirmed + GitHub Actions CI green (24h safety buffer) |
| **Jan 6** | **Buffer Only** (zero code changes unless fixing a verified blocker) | Ready for judging |

## Hosting Note (Render Free Tier Caveat)
Render's free web service sleeps after 15 idle minutes (~60s cold wake) and free Postgres expires after 30 days. For the judging window through **Jan 23, 2027**, either use Render Starter + a fresh Postgres instance or configure an uptime ping on `/healthz`.

## Critical ML Bug Fixed in This Pass (`days_since_prev_upload` Skew)
Previously, test rows computed `cur_pub - last_known` where `last_known <= cal_end`, causing upload gaps to artificially grow to 80–100 days across Oct–Dec while training rows saw 3–14 day gaps (triggering artificial `PSI > 0.25` drift). Defining `days_since_prev_upload` identically across train, cal, test, and plan rows as the creator's **causal historical median upload cadence** (`median(diff(hist_pubs))`, clipped to `[0.5, 60.0]` days) eliminates horizon skew completely.

## Round 2 Priorities (IIT Guwahati Finale — Jan 23, 2027)
1. Rolling-origin backtest over multiple cut dates.
2. Empirical estimation of multi-post diminishing returns from repeat campaigns.
3. User authentication, teams, and per-tenant isolation.
4. Decision-focused (SPO) end-to-end training compared against the current two-stage model.
5. Second platform expansion strictly with permitted public API access.
