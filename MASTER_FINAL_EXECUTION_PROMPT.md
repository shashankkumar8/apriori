# ANTIGRAVITY FINAL EXECUTION PROMPT — Unify `baf6b34` + `apriori-final-repo (2)` + Cloud/SRE/MLOps Pack

Before running this prompt:
1. Extract `apriori-final-repo (2).zip` into staging folder `C:\Users\LENOVO\Downloads\apriori-v3\` (do NOT overwrite `baf6b34` directly).
2. Extract `apriori-unified-final-pack.zip` (`apriori-unified-final-overlay/`) directly into your real `C:\Users\LENOVO\Downloads\apriori\` (`baf6b34`) workspace.

---

## ROLE & ZERO-SHORTCUT STANDARD
Act as a Principal Full-Stack, Cloud/SRE, and ML Systems Engineer finalizing **`Apriori`** (EnCode 2027 — IIT Guwahati x Live2.ai: "Spend It Right").

**Non-Negotiable Rules:**
- Preserve ALL `baf6b34` real-data hardening (`26,557`-post `youtube_api_v3` Postgres DB, `pgvector` HNSW backfill, `@handle` + `comments_disabled` harvester, `comments_per_like` auditor, regularized LightGBM + early stopping, bounded partition-pruning tests, and full 7-container `infra/docker-compose.yml`).
- Never fabricate metrics, skip tests, or report `smoke_seed` numbers. Print verbatim command outputs for every gate.

---

## STEP-BY-STEP EXECUTION

### Step 1 — Surgical Merge From `apriori-v3` + Unified Security/SRE/MLOps Wiring
1. Copy from `C:\Users\LENOVO\Downloads\apriori-v3\` into `apriori`:
   - `backend/app/brief.py`, `backend/app/money.py`, `backend/app/portfolio_sim.py`
   - `ml/llm_baseline.py`
   - `docs/APPROACH.md`, `docs/DEMO_VIDEO_SCRIPT_2MIN.md`, `docs/ROUND2_FINALE_PLAYBOOK.md`, `docs/CONTINUE_PROMPT.md` (KEEP our unified `docs/SYSTEM_DESIGN.md` and `docs/ROADMAP.md`!)
   - `.github/workflows/ci.yml`, `k8s/service.yaml`, `k8s/hpa.yaml`, `k8s/cronjob-ttl-purge.yaml` (KEEP our hardened `k8s/deployment.yaml` and `k8s/pdb.yaml`!), `render.yaml`, `frontend/vercel.json`, `infra/docker-compose.scale.yml`
   - `scripts/build_technical_report.py`, `scripts/package_submission.py`, `scripts/__init__.py` (KEEP our `scripts/bootstrap_db.py` and `scripts/load_test.py`!)
   - `tests/test_precision_remediation.py` (keep our `tests/test_unified_ops_drift.py` alongside it!)
2. **Fix the `days_since_prev_upload` Train/Test Skew (`ml/feature_store.py`):**
   - Keep `pgvector` HNSW reuse, `current_user == 'apriori_ml_ro'` check, `cal_end` clamp, and momentum deltas — ADD `split == "plan"` hypothetical rows dated `simulated_today_utc`, `recent5_mean_log_views`, and `recent5_median_log_views`.
   - **Critical Skew Fix:** Instead of computing `cur_pub - last_known` (which artificially grows to 80–100 days across Oct–Dec test rows because `last_known <= Sep 16`), compute `days_since_prev_upload` identically across train, cal, test, and plan rows as the creator's **causal median inter-upload gap over matured history** (`float(np.clip(np.median(np.diff(hist_pubs) / np.timedelta64(1, "D")), 0.5, 60.0))` when `len(hist_pubs) >= 2`, else `14.0`). Verify in `ml/drift.py` that `days_since_prev_upload` PSI drops to `stable`!
3. **ML Core & 4-Check Evaluation (`ml/conformal.py`, `ml/influencer_intel.py`, `ml/campaign_auditor.py`, `ml/eval_four_checks.py`):**
   - Keep regularized LightGBM + early stopping — ADD `shrink_quantiles()` strictly BEFORE format-conditional (`groups=format_type`) `SplitCQRCalibrator.fit()` and score `split == "plan"`.
   - Keep `comments_per_like` (disabled-comment safe) in `ml/campaign_auditor.py` — emit `ENGAGEMENT_RATIO_SHIFT` and raise `TREND_VS_AUDIT_SPIKE` in `backend/app/arbiter.py` ONLY when `trend_state == "Accelerating"`.
   - Adopt `recent5_mean` / `recent5_median` + 2,000-resample creator-clustered MAE CI, `ml/llm_baseline.py` (`gemini-3.5-flash-lite`), and Check #4 real multi-post `product_plan()` MILP vs. greedy `most_followed_plan()` + `bootstrap_lift()`.
4. **Backend Performance, Security & SRE (`backend/app/db.py`, `arbiter.py`, `schemas.py`, `llm_gateway.py`, `main.py`):**
   - **`backend/app/db.py` Artifact Memory Cache:** Cache parsed `creator_intel_scores.json`, `trend_signals.json`, `auditor_signals.json`, and `model_manifest.json` in memory keyed by file `mtime_ns` so hot requests never re-read JSON from disk while retraining auto-invalidates immediately.
   - **`backend/app/arbiter.py` & `schemas.py`:** Adopt `verticals: list[str]`, `understanding`, 7-step unpinned `compute_walk_away_price(lo=1_000)`, and `TREND_VS_AUDIT_SPIKE` gated on `trend_state == "Accelerating"`.
   - **`backend/app/main.py`:**
     * Adopt `CORS_ORIGINS` with `allow_credentials=False`, `install(app, redis_client, circuit_breaker=llm_breaker)` from our unified `backend/app/ops.py`, `webhook_allowed(req.webhook_url)` check BEFORE DB mutation (recording `ops_registry.record_ssrf_blocked()` on HTTP 422), `DEMO_MODE=true` reset strictly on `BUDGET-DEMO-10L` (keeping concurrency test budgets untouched), `understanding` + `question_if_it_matters()`, `simulate_portfolio()` + `crc_eta()`, fresh `plan_id` on cache hit, `ops_registry.record_cache(cache_hit)`, `ops_registry.record_finops(...)` (enforcing `token_budget_available()`), `SIGTERM` -> `ops_registry.mark_draining()`, and `GET /api/trust/drift` returning `ml/artifacts/drift_report.json`.
     * Hide static `assumption_pills` whenever `understanding.question` is active.
   - Keep `baf6b34`'s 7-container `infra/docker-compose.yml` and update `infra/nginx.conf` to also proxy `/healthz`, `/ready`, `/readyz`, and `/metrics`.
   - Update `.env.example` with `ADMIN_TOKEN`, `CORS_ORIGINS`, `RATE_LIMIT_PER_MIN`, `WEBHOOK_ALLOWLIST`, `DEMO_MODE=true`, `MAX_DAILY_LLM_TOKENS=250000`.
   - In `tests/test_backend_gates.py`, split `"AIzaSy12345678901234567890"` into `"AIza" + "Sy" + "1234567890" * 2`.
   - Ensure `.gitignore` ignores `.env`, `.local_blocklist.json`, `config/seed_channels.txt`, and `deliverables/Apriori_EnCode2027_Submission.zip`.

### Step 2 — Staff Frontend Merge (Keep `DealDesk` Rate-Card Bulk Paste & Purchase-Request CSV + Fix Layout/Style)
1. Adopt from `apriori-v3`: `LandingPage.tsx`, `SpendSplit.tsx`, `DealDesk.tsx` (including **"Use your own rate card"** bulk paste + **"Download purchase request (CSV)"**), `BriefIntake.tsx`, `WorkspacePage.tsx`, `App.tsx`, `types/apriori.ts`, `lib/api.ts`, `vite-env.d.ts`.
2. Wrap `<App />` in `ErrorBoundary` (`frontend/src/main.tsx`) and wire `nextAbortSignal("plan")` + `isAbortError()` (`frontend/src/lib/requestGuard.ts`) into `createPlan` / `reoptimizePlan`.
3. Fix all 3 UX/CSS defects from `apriori-v3`:
   - Move `<SpendSplit plan={plan} />` right under the Executive Verdict card (above `AllocationLedger`), and move `<DealDesk ... />` ABOVE `<footer className="page-footer">`.
   - Pass `nextPlan.constraints.verticals?.length ? nextPlan.constraints.verticals.join(" + ") : nextPlan.constraints.vertical` to `TopBar.tsx`.
   - Restyle `editorial.css` and `landing.css` in crisp **rectangular editorial geometry (`border-radius: 3px–6px`, zero `999px` pill buttons)** using `#FAF9F6` warm archival paper, `#FFFFFF` cards, `#111111` obsidian stage/verdict ink, `#0F6E4A` forest emerald, `#A14B08` warm amber, and `#A61B1B` muted crimson (cohesive muted palette on `SpendSplit`).
   - On `/trust` (`TrustPage.tsx`), fetch and display the live PSI/KS **Feature Drift Monitor** from `GET /api/trust/drift`.

### Step 3 — Run Real-Data Pipeline, Full Verification, Load Test, 5-Page PDF & Submission ZIP
1. Install `reportlab pypdf` if absent (`pip install reportlab pypdf && pip freeze > requirements.lock`).
2. Run the full real-data ML + Drift pipeline on our `26,557`-post `youtube_api_v3` DB:
   ```powershell
   python -m ml.feature_store
   python -m ml.trend_scout
   python -m ml.influencer_intel
   python -m ml.campaign_auditor
   python -m ml.eval_four_checks
   python -m ml.drift
   ```
3. Run EVERY automated verification gate (ZERO errors, ZERO skipped tests):
   ```powershell
   ruff check ml/ backend/ tests/ scripts/
   pytest -vv tests/
   python -m tests.stress_harness
   cd frontend && npm ci && npm run typecheck && npm run build && cd ..
   docker run --rm -v "${PWD}/k8s:/k8s" ghcr.io/yannh/kubeconform:latest -strict -summary /k8s
   ```
4. Rebuild all 7 Docker containers (`docker compose -f infra/docker-compose.yml --profile app up -d --build && docker compose -f infra/docker-compose.yml --profile app ps`) and run live verification against `http://localhost:8080`:
   - `GET /healthz` -> `200`, `GET /ready` & `GET /readyz` -> `200` (`model_artifacts: true, database_with_corpus: true, redis: true`)
   - `GET /metrics` without token -> `401`; with `x-admin-token` -> `200` (Golden Signals + FinOps)
   - `POST /api/plan/approve` with `webhook_url: "http://169.254.169.254/latest"` -> `422` (SSRF blocked)
   - `GET /api/trust/drift` -> `200` (verify `days_since_prev_upload` PSI is `stable`!)
   - Run `python -m scripts.load_test http://localhost:8080 30 5` and record real `p50` / `p95` latency.
   - Browser QA on desktop (`1440x900`) and phone (`390x844`): Landing -> interactive ticket & conflict toggle -> submit sunscreen brief -> TopBar shows `skincare beauty + college lifestyle`, `SpendSplit` above ledger, `DealDesk` bulk rate-card paste + purchase-request CSV above footer, `/trust` shows Model Card + PSI Drift Monitor + HMAC verifier, zero console errors.
5. Generate strict 5-page PDF and clean-room submission archive:
   ```powershell
   python scripts/build_technical_report.py
   python scripts/package_submission.py --dry-run
   python scripts/package_submission.py
   ```
6. Commit in clean atomic Conventional Commits, push to `origin main`, and print the verbatim final Check #1–#4 scorecard, Drift PSI before/after summary, `load_test` p50/p95, `pytest` count, `kubeconform` status, PDF page count, and submission ZIP size.
