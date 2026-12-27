# Apriori — Pre-Spend Creator Capital Allocation Co-Pilot

> Built for **EnCode 2027 (UDGAM'27, IIT Guwahati × Live2.ai — "Spend It Right")**

**Apriori** turns a messy influencer campaign brief into a calibrated, auditable, budget-optimal **capital allocation slate** before a single rupee is spent. It pairs a zero-leakage causal ML pipeline trained on real public YouTube data with an exact linearized MILP optimizer, Indian GST / Income-tax Act 2025 Sec. 393(1) CFO cashflow scheduling, a zero-trust post-generation numeric firewall, a lock-ordered approval saga, and an editorial React workspace.

---

## Architecture

- **Data Plane (PostgreSQL 16 + `pgvector` + PgBouncer + Redis 7):**
  - Declarative quarterly `RANGE` partitioning on `public.posts_ledger` (`posts_2025_h2`, `posts_2026_q1..q4`, `posts_default`) with bounded partition pruning verified via `EXPLAIN (ANALYZE, BUFFERS)` ([docs/query_plans.md](docs/query_plans.md)).
  - Physical role quarantine: `apriori_ml_ro` has `REVOKE ALL` on `audit_leaky.leaky_audit_only` and zero write privileges on `public.posts_ledger`.
  - Transaction-pooled PgBouncer (`:6432`) with dedicated role DSNs (`DB_ADMIN_DSN`, `DB_APP_DSN`, `DB_ML_RO_DSN`), zero dynamic `SET ROLE`, and prepared statements disabled (`max_prepared_statements = 0`, `prepare_threshold=None`).
  - `26,557` real public posts (`26,843` rows including `286` hypothetical `plan` rows) and `26,557 / 26,557` persisted `all-MiniLM-L6-v2` `vector(384)` embeddings with HNSW cosine `Index Scan`.
  - Salted-SHA256 creator pseudonymization (`CR-001..CR-NNN`); YouTube Policy Sec. III.E.4 30-day TTL purge decoupled from `plan_revisions` and `brand_memory`.

- **ML Core & 3 Specialist Agents (`ml/`):**
  - **Causal Feature Store (`ml/feature_store.py`):** Point-in-time SQL features strictly obeying the 14-day maturation embargo (`config/time_windows.yaml`) and `cal_end_utc` clamping (verified future-perturbation invariant at `atol=1e-7`).
  - **Trend Scout (`ml/trend_scout.py`):** Damped Holt-Winters velocity & niche momentum.
  - **Influencer Intel (`ml/influencer_intel.py` + `ml/conformal.py`):** Regularized LightGBM quantile ensemble (`max_depth=5`, `num_leaves=15`, `min_child_samples=60`, early stopping on chronological tail of `train_df`) with Empirical-Bayes cold-start shrinkage applied **pre-CQR**, **format-stratified Split-CQR** (`short` & `long` calibrators) + Chernozhukov rearrangement (`0.0%` crossing), and `ConformalRiskController`.
  - **Campaign Auditor (`ml/campaign_auditor.py`):** Non-accusatory `comments_per_like` MAD + IsolationForest pattern screening over comment-enabled posts (`likes >= 25`).

- **Backend API, Optimizer & Governance (`backend/`):**
  - FastAPI (`api_1`, `api_2`) behind Nginx (`:8080`) with SSE live execution trace (`/api/trace/{request_id}`).
  - Exact linearized `scipy.optimize.milp` (HiGHS) allocator (`backend/app/arbiter.py`), 6-step binary-search Walk-Away Price, Efficiency Knee sweep, and shadow-MILP counterfactuals (`"Why not CR-019?"`).
  - Indian FY 2026–27 CFO cashflow schedule (`backend/app/tax_india.py`): `+18%` GST, Sec. 393(1) TDS on base fee only, contingency reserve, and CA disclaimer.
  - Zero-trust LLM narration gateway (`backend/app/llm_gateway.py`): randomized XML untrusted-text wrapping, post-generation numeric firewall verifying every emitted digit against the frozen `PlanArtifact`, and 3-state Redis circuit breaker falling back cleanly to `DEGRADED_MODE`.
  - ACID Lock-Ordered Approval Saga (`backend/app/saga.py`), HMAC-SHA256 signed receipts, transactional outbox + Redis Streams worker (`backend/app/worker.py`) with `XAUTOCLAIM` & DLQ compensation, and formula-injection-safe CSV export.

- **Editorial Frontend (`frontend/`):**
  - React 18 + Vite + TypeScript workspace (`warm paper #FAF9F6`, `#FFFFFF` cards, hairline `#E5E4DF` borders, `tabular-nums`, zero raw creator names in DOM).
  - Living Decision Memo, `log10`-scaled 80% Apriori Band ledger, Dual Lens (`Executive` ↔ `Math Proof`), Pushback Command Bar (`/`), Undo (`Ctrl+Z`), 4-tab Inspector Drawer (`Tribunal`, `What-If`, `CFO Tax`, `Judge Proof`), Fast-Forward 30 Days Reveal modal, Boardroom Sign-Off Brief, Trust Center (`/trust` — live Model Card, DPDP dry-run, HMAC verifier), and Legal routes (`/privacy`, `/terms`).

---

## Verified Real-Corpus Benchmark (`ml/artifacts/eval_report.json`)

Corpus: **`youtube_api_v3`** (`yt_v1_20261227`) · **`178` anonymized creators** · **`26,557` real public posts** · `11,760` strictly unseen future test posts (`2026-10-01 .. 2026-12-15`, 14-day embargo).

| Check | Metric | Verified Result |
|-------|--------|-----------------|
| **#1 Zero Leakage** | `lag_only` vs `+static_subscribers` Log-MAE | `1.3046` vs `1.2787` (`apriori_ml_ro` physically quarantined from `audit_leaky`) |
| **#2 Multi-Baseline** | Log-MAE / WAPE / Lift-Dir Accuracy | **Influencer Intel:** `1.3046` · **Recent-5 Mean:** `1.4861` · **Recent-5 Median:** `1.3612` · **All-History Median:** `1.3284` (`+1.79%`) · **Gemini `gemini-2.5-flash` (200/200):** `1.3907` / `1.4191` / `0.565` |
| **#3 Calibration** | 80% Coverage / Crossing / MWI / PFVA | `0.837` / **`0.0`** / `8.5228` / `-0.1981` (`worst_slice`: `tech_gadgets|long`) |
| **#4 ₹10L Policy Backtest** *(simulated rates, Greedy Top-Sub)* | Multi-Post MILP Lift (95% Bootstrap CI) / 1-Post Regret vs Oracle | `linear_followers`: **`+1918.58%`** (`[+406.3%, +13834.2%]`, Regret `13.1%` vs `95.0%`) · `sublinear_f075`: **`+255.17%`** (`[-1.8%, +2005.4%]`, Regret `11.1%` vs `77.3%`) · `views_cpm`: **`+35.24%`** (`[-49.3%, +210.9%]`, Regret `40.4%` vs `54.9%`) |

> Note: Check #3 honestly reports real vertical distribution shift (`tech_gadgets|long` over-covering at `0.9609` and negative PFVA `-0.135`), and Check #4 reports creator-clustered bootstrap 95% CIs transparently (note that `sublinear_f075` and `views_cpm` cross `0%` given finite creator sample size). Multi-post `DIMINISHING_RETURNS` and audit `gamma` penalties are documented as configurable prior assumptions in `model_card.json`. Full verbatim Days 1–4 audit log: [docs/DAY1_4_AUDIT_REPORT.md](docs/DAY1_4_AUDIT_REPORT.md).

---

## Quickstart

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
npm install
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
Latest verified status: `ruff check` exit `0`, **`53 passed`** (`0` skipped, `0` failed), adversarial stress harness **`4/4 PASS`**, `kubeconform` **`Valid: 5`**, load test **`30/30` OK (`cache_hits=26`, `p50=1.057s`, `p95=16.146s`)**, frontend `npm run typecheck && npm run build` exit `0`.

---

## Repository Structure

```text
config/            # time_windows.yaml (single temporal source of truth)
infra/             # Docker Compose (7 services), PgBouncer, Nginx, db/init.sql
ml/                # YouTube harvester, pgvector backfill, feature store, 3 agents, Split-CQR/CRC, eval_four_checks
  artifacts/       # Frozen lightweight JSON reports (eval_report, model_card, signals, llm_baseline_200)
backend/           # FastAPI app, MILP arbiter, tax_india, compliance, llm_gateway, saga, worker, Dockerfile
frontend/          # React 18 + Vite + TypeScript editorial UI
tests/             # 29 automated tests (security, leakage, anonymization, ML core, backend gates) + stress harness
docs/              # architecture.md, query_plans.md, reproducibility.md, sources.md, DAY1_4_AUDIT_REPORT.md
```
