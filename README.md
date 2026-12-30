# Apriori — YouTube creator campaign planner

[![React](https://img.shields.io/badge/React-18-19647e)](frontend) [![TypeScript](https://img.shields.io/badge/TypeScript-5-3178c6)](frontend/src) [![FastAPI](https://img.shields.io/badge/API-FastAPI-009688)](backend/app/main.py) [![LightGBM](https://img.shields.io/badge/ML-LightGBM-45642c)](ml/influencer_intel.py) [![Optimization](https://img.shields.io/badge/Optimization-HiGHS-10493b)](backend/app/arbiter.py)

**Spend It Right · EnCode 2027 · IIT Guwahati**

A brand has ₹10 lakh to launch sunscreen for college students. Which creators should it hire? How many posts should it buy? What changes when only two agencies send quotes?

Apriori turns that brief into a shortlist with per-post fees, a spend limit for each creator and a range of estimated views. Replace the simulated prices with agency quotes, run the allocation again and see how much money stays unspent.

[Open the studio](https://apriori-studio.onrender.com/) · [Watch the two-minute demo](deliverables/Apriori_demo.mp4) · [Read the technical report](deliverables/Apriori_EnCode2027_Technical_Report.pdf) · [Reproduce the results](START_HERE.md)

## Workspace preview

![Apriori campaign brief with a ₹10 lakh budget and a ₹3 lakh creator cap](docs/campaign.png)

| Shortlist | Quotes-only revision |
| --- | --- |
| ![The optimizer’s proposed allocation](docs/shortlist.png) | ![Revised allocation using the two entered fees](docs/revision.png) |

## Live deployments and access

| Experience | Access | What you can check |
| --- | --- | --- |
| [Studio](https://apriori-studio.onrender.com/) | Public, no sign-in | React and FastAPI, live optimization, revisions, quote entry and sandbox approval |
| [Evidence Lab](https://apriori-studio.onrender.com/lab) | Public | Observation ages, forecast intervals and baseline comparisons |
| [Portable planner](https://apriori-campaign-desk.onrender.com/) | Also available offline in `portable/index.html` | Simplified one-post planner with local state and deterministic matching |

> **Prototype limits** — Use fictional campaign details. Gemini may process brief text. On the shared free host, the first plan after deployment took about 50 seconds in our walkthrough. The video shortens this wait. Repeated requests can be faster. The database resets on restart. Saving inputs in a tab allows a new plan to be built in that tab. It does not restore approvals. No booking, payment or creator contact happens automatically.

## System architecture

```mermaid
flowchart LR
  A[Anonymous training rows] --> B[LightGBM quantiles]
  B --> C[Frozen creator forecasts]
  D[Brief and budget] --> E[FastAPI]
  E --> F[Eligibility and fee checks]
  C --> F
  F --> G[HiGHS allocation]
  G --> H[React shortlist]
  H -->|Entered quotes or budget changes| E
  G --> I[Plan revisions and sandbox approval]
  G --> J[Optional Gemini explanation]
  J --> K[Numeric validation and fallback]
```

## What works in the studio

- **Campaign brief.** Choose a sample or write your own. The starting 30% creator cap changes with the budget. Building a shortlist calls the backend. Opening the result carries the same plan into the workspace.
- **Deal Desk.** Enter whole-rupee fees per post. Quotes-only mode replaces previous rates and excludes aliases without a quote. With it off, unquoted alternatives may use simulated prices. A quote applies to an alias across formats, so choose the contracted format.
- **Revision review.** Compare spend and median views before and after a change. Inspect the assumptions, export a purchase request and review a sandbox approval.
- **Evidence Lab.** Inspect the age distribution before interpreting reach. The measurements describe cumulative views, not conversions or incremental sales.

## Two-minute walkthrough

| Time | Try it yourself |
| --- | --- |
| 0:00 | Choose Sunscreen and ₹10 lakh. Build the plan. |
| 0:21 | Open the shortlist. Check the price source, post count and expected views per post. |
| 0:44 | Choose **Use agency quotes**. Enter 45001 and 45002 for the first two creators. These are example fees. |
| 0:57 | Keep **Only consider quotes entered here** checked. Re-plan and inspect the remaining spend. |
| 1:11 | Save the inputs in this tab. Open the saved campaign to find the rebuild action. |
| 1:23 | Visit Evidence Lab. Compare the 14–15 day slice with posts aged 30 days or more, then inspect baseline results. |

## Forecast integrity

The model uses 26,557 historical posts. The other 286 bundled rows are planning examples. Of 11,760 test uploads, only 160 were measured from hour 336 to just before hour 360. Log-MAE was 1.554 for that group and 1.120 for the 6,701 posts aged at least 30 days. Age and creator mix both vary. The data cannot establish prospective day-14 accuracy.

To refit from the extracted ZIP in a clean Python 3.13 environment, run these commands from the project root.

```sh
python -m pip install -r requirements-retrain.txt
python -m scripts.retrain
```

Inspect `retrained/metrics.json`. The observation-age file is read after predictions. The live planner uses precomputed forecasts and solves each allocation at request time.

## Core API reference

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/health` | Check service readiness |
| POST | `/api/plan` | Create a plan from campaign constraints |
| POST | `/api/plan/reoptimize` | Revise a plan using its ID and expected version |
| POST | `/api/plan/counterfactual` | Evaluate a candidate swap |
| POST | `/api/plan/approve` | Record a sandbox approval |
| GET | `/api/eval-report` | Retrieve evaluation results |

## Documentation index

[Judge guide](START_HERE.md) · [Engineering roadmap](docs/RELEASE_ROADMAP.md) · [Narration transcript](docs/DEMO_VIDEO_SCRIPT_2MIN.md) · [API contracts](backend/app/schemas.py) · [Replay data](reports/fair_replay.json)



## Local development



### 1. Environment & Secrets
```powershell
Copy-Item .env.example .env
# Fill APRIORI_SALT (32-byte hex), HMAC_RECEIPT_SECRET (64-byte hex), YOUTUBE_API_KEY, and optional LLM_API_KEY
```

### 2. Boot All 7 Backend Containers (`http://localhost:8080`)
```powershell
docker compose -f infra/docker-compose.yml --profile app up -d --build
docker compose -f infra/docker-compose.yml --profile app ps
```

### 3. Run the Editorial Frontend (`http://localhost:5173`)
```powershell
cd frontend
npm ci
npm run typecheck
npm run build
npm run dev
```

### 4. Verify Quality Gates
```powershell
.\.venv\Scripts\ruff.exe check ml/ backend/ tests/
.\.venv\Scripts\pytest.exe -vv tests/
.\.venv\Scripts\python.exe -m tests.stress_harness
```
## Repository Structure

```text
config/            # time_windows.yaml (single temporal source of truth)
infra/             # Docker Compose (7 services), PgBouncer, Nginx, db/init.sql
ml/                # YouTube harvester, pgvector backfill, feature store, 3 agents, Split-CQR/CRC, eval_four_checks
  artifacts/       # Frozen lightweight JSON reports (eval_report, model_card, signals, llm_baseline_200)
backend/           # FastAPI app, MILP arbiter, tax_india, compliance, llm_gateway, saga, worker, Dockerfile
frontend/          # React 18 + Vite + TypeScript editorial UI
tests/             # Automated tests (security, leakage, anonymization, ML core, backend gates) + stress harness
docs/              # architecture.md, query_plans.md, reproducibility.md, sources.md, DAY1_4_AUDIT_REPORT.md
```
