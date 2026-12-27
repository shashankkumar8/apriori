# ANTIGRAVITY DAY 4 EXECUTION PROMPT — `Apriori` Backend, Linearized MILP, Numeric Firewall & Approval Saga

Extract `apriori-day4-backend-pack.zip` directly over your existing `apriori/` workspace (copying everything inside `apriori-day4-overlay/` into the root of `apriori/`).

---

## ROLE & SCOPE (DAY 4 BACKEND & SYSTEMS VERIFICATION ONLY)
Act as a Principal Backend & Systems Engineer wiring, testing, and verifying **Day 4**:
- Exact linearized MILP Arbitrator (`backend/app/arbiter.py`: discrete packages `k in {1,2,3}`, concave diminishing returns, piecewise-linear topic-excess slack `s_g >= 0`, Walk-Away Price binary search, 6-point Efficiency Knee, shadow-MILP Counterfactual Swap Receipt, Typed Tribunal Rulings)
- Indian CFO Cashflow Module (`backend/app/tax_india.py`: Income-tax Act, 2025 Sec. 393(1) TDS strictly on base fee excluding 18% GST + 10% reserve)
- Cryptographic Signing, ASCI & Formula Sanitizer (`backend/app/compliance.py`: HMAC-SHA256 receipts, replay-windowed webhooks, CSV formula sanitizer, DLQ PII scrubber)
- Zero-Trust LLM Gateway (`backend/app/llm_gateway.py`: deterministic zero-token parser, randomized XML untrusted tags, Post-Generation Numeric Firewall, 3-state Redis Circuit Breaker -> `DEGRADED_MODE`)
- Production FastAPI & Concurrency (`backend/app/db.py`, `cache.py`, `saga.py`, `worker.py`, `main.py`: `<= 4` SQL queries/plan, single-flight versioned Redis cache, `Idempotency-Key`, Canonical Lock-Ordered Approval Saga, Outbox -> Redis Streams `XAUTOCLAIM` -> `delivery_attempts` -> Meta WhatsApp Graph API v21.0 local sandbox -> DLQ, SSE Live Trace, Fast-Forward 30d Outcomes, `/api/plan/stress-test`, `/api/trust/*`, and `backend/Dockerfile`)

**Strict Scope Rule:** Do **NOT** start Day 5 React/Vite frontend UI yet. Stop cleanly once all Day 4 CI gates, `stress_harness`, and live Docker Nginx smoke tests pass with `ruff check ml/ backend/ tests/` = 0 errors.

---

## STEP-BY-STEP DAY 4 EXECUTION PLAN

### Step 1 — Install Backend Dependencies & Update Lockfile
```powershell
pip install -r requirements-backend.txt
pip freeze > requirements.lock
```

### Step 2 — Run Full Lint & Pytest Suite (Days 1–4 Combined)
```powershell
ruff check ml/ backend/ tests/
pytest -vv tests/
```
Fix any Ruff findings cleanly without weakening any test assertion until `ruff check ml/ backend/ tests/` exits `0` and 100% of `pytest` tests pass (including `test_live_db_n_plus_one_concurrency_and_saga_dlq` against live Postgres + PgBouncer + Redis).

### Step 3 — Run Adversarial Stress Harness (`make stress`)
```powershell
python -m tests.stress_harness
```
Verify all 4 scenarios (`missing_20pct_metrics`, `viral_30x_outlier`, `sudden_niche_pivot`, `agency_quote_plus_45pct`) pass with zero `NaN`s and print exact latencies in ms.

### Step 4 — Wire & Boot Full 7-Container Docker App Profile Behind Nginx (`:8080`)
1. Verify `infra/docker-compose.yml` has `api_1`, `api_2`, `worker`, and `nginx` under `profiles: ["app"]` mounting `../ml/artifacts:/app/ml/artifacts:ro` and `../config:/app/config:ro` so containers read your freshly trained real-YouTube artifacts.
2. Boot the full stack:
   ```powershell
   docker compose -f infra/docker-compose.yml --profile app up -d --build
   docker compose -f infra/docker-compose.yml --profile app ps
   ```
3. Run live HTTP smoke tests through Nginx (`http://localhost:8080`) and report verbatim outputs:
   - `GET /health` -> `200 OK`
   - `POST /api/plan` with `Idempotency-Key: smoke-plan-1` and brief `"We are launching a sunscreen for college students and we have INR 10,00,000"` -> print `allocated_inr`, creator count, 80% Apriori Band, Tribunal ruling count, sample Walk-Away Price, and `timings_ms`.
   - Re-send identical `POST /api/plan` with `Idempotency-Key: smoke-plan-1` -> confirm identical cached response; re-send mutated budget with same key -> confirm `409 Conflict`.
   - `POST /api/plan/reoptimize` with `"Cut budget to ₹6,00,000"` -> confirm `allocated_inr <= 600000` and `diff_from_parent` populated.
   - `POST /api/plan/counterfactual` on an unselected creator -> confirm 1-line `summary_line` Swap Receipt Diff.
   - `POST /api/plan/stress-test` (`cfo_cut_40pct`, `top_creator_cancels`, `agency_inflation_20pct`) -> confirm all 3 return valid simulations.
   - `GET /api/plan/reveal-outcomes/{plan_id}` -> confirm real unseen Oct–Dec `band_hit_rate` and `total_realized_views`.
   - `POST /api/trust/verify-receipt` -> confirm valid signature returns `VERIFIED_UNMODIFIED` and `+1 INR` tamper returns `TAMPER_DETECTED_OR_INVALID_SIGNATURE`.

### Step 5 — Atomic Conventional Commits & Push to `origin main`
Commit cleanly in 3 focused Conventional Commits and push to `origin main`:
1. `feat(arbiter): add linearized MILP solver, Walk-Away Price, Efficiency Knee, and Sec. 393/GST tax module`
   - Files: `backend/__init__.py`, `backend/app/__init__.py`, `backend/app/schemas.py`, `backend/app/arbiter.py`, `backend/app/tax_india.py`, `backend/app/compliance.py`
2. `feat(backend): add FastAPI service, numeric firewall, lock-ordered approval saga, outbox worker, and Dockerfile`
   - Files: `backend/app/llm_gateway.py`, `backend/app/db.py`, `backend/app/cache.py`, `backend/app/saga.py`, `backend/app/worker.py`, `backend/app/main.py`, `backend/Dockerfile`, `requirements-backend.txt`, `requirements.lock`, `infra/docker-compose.yml`
3. `test(backend): add Day-4 CI gates (MILP, Sec. 393, HMAC, N+1, 5-way race, DLQ) and adversarial stress harness`
   - Files: `tests/test_backend_gates.py`, `tests/stress_harness.py`

Print the verbatim `ruff check`, `pytest -vv tests/`, `stress_harness`, live Nginx smoke test outputs, and `git log --oneline -n 6`.
