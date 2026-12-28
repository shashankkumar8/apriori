# Apriori — High-Level Design (HLD) & Low-Level Design (LLD)

This specification documents the **exact implemented architecture** of `Apriori` alongside production reliability patterns drawn from high-scale internet engineering (Uber Cinnamon adaptive load shedding, Zomato bulkhead isolation, Swiggy/Uber double-entry financial ledgers, and Michelangelo single-source feature parity) — distinguishing clearly between **what runs in code today** and **horizontal scale triggers**.

---

## 1. High-Level Design (HLD)

### 1.1 End-to-End Request & Batch Data-Plane Topology

```text
                                     +----------------------------------------+
                                     |   Browser SPA (React 18 + Vite + TS)   |
                                     |   / (Reveal Proof)  /lab (Evidence)    |
                                     |   /plan (Quant Studio)  /trust (Audit) |
                                     +-------------------+--------------------+
                                                         | HTTPS / SSE
                                                         v
                                     +----------------------------------------+
                                     |    Nginx L7 Edge / Reverse Proxy       |
                                     |  least_conn LB | X-Request-ID | SSE    |
                                     +-------------------+--------------------+
                                                         |
                         +-------------------------------+-------------------------------+
                         v                                                               v
       +-------------------------------------+                         +-------------------------------------+
       |      FastAPI Replica 1 (api_1)      |                         |      FastAPI Replica 2 (api_2)      |
       |  1. Ops Guard (Admin/SSRF/RL/W3C)   |                         |  1. Ops Guard (Admin/SSRF/RL/W3C)   |
       |  2. Adaptive Limiter (P0 > P1 > P2) |                         |  2. Adaptive Limiter (P0 > P1 > P2) |
       |  3. Bulkheads: CP | MILP | LLM      |                         |  3. Bulkheads: CP | MILP | LLM      |
       |  4. Runtime Feature Kill-Switches   |                         |  4. Runtime Feature Kill-Switches   |
       +---+---------------+-------------+---+                         +---+---------------+-------------+---+
           |               |             |                                 |               |             |
           | (Redis 7)     | (PgBouncer) | (Optional Egress)               |               |             |
           v               |             v                                 |               |             |
  +-----------------+      |    +------------------+                       |               |             |
  |     Redis 7     |<-----+----|  External LLM    |                       |               |             |
  | - Plan Cache    |      |    | (Gemini JSON +   |                       |               |             |
  | - Lua Locks     |      |    |  Numeric Firewall|                       |               |             |
  | - Rate Limit    |      |    |  + 3-State CB)   |                       |               |             |
  | - Kill Switches |      |    +------------------+                       |               |             |
  | - SSE Pub/Sub   |      |                                               |               |             |
  | - Outbox Stream |      v                                               v               |             |
  +--------+--------+   +------------------------------------------------------+           |             |
           |            |      PgBouncer (:6432, pool_mode = transaction)      |           |             |
           |            |  Dedicated role DSNs: admin | app | ml_ro (no SET)   |           |             |
           |            +--------------------------+---------------------------+           |             |
           |                                       |                                       |             |
           v                                       v                                       |             |
  +-----------------+   +------------------------------------------------------+           |             |
  |  Async Worker   |<->|            PostgreSQL 16 + pgvector (HNSW)           |           |             |
  | - Outbox Relay  |   |  [public]  posts_ledger (RANGE partitioned by Qtr)   |           |             |
  | - XAUTOCLAIM    |   |            plan_revisions, campaign_budgets,         |           |             |
  | - SSRF-checked  |   |            budget_ledger_entries (double-entry hash) |           |             |
  |   HMAC Webhooks |   |            outbox_events, delivery_attempts, DLQ     |           |             |
  | - WA v21.0 Sbox |   |  [audit_leaky] leaky_audit_only (REVOKE ml_ro!)      |           |             |
  +-----------------+   +------------------------------------------------------+           |             |
```

### 1.2 Offline ML & Verification Batch Pipeline (Zero Online/Offline Skew)
```text
YouTube Data API v3 -> harvest_youtube.py (Salted-SHA256 CR-NNN, 30d TTL)
                    -> backfill_embeddings.py (26,557 x 384d pgvector HNSW)
                    -> feature_store.py (apriori_ml_ro, cal_end clamp, split='plan', causal cadence)
                    -> creator_graph.py (pairwise cosine overlap graph)
                    -> trend_scout.py (damped Holt-Winters)
                    -> influencer_intel.py (LightGBM q10/50/90 -> EB shrink -> Mondrian Split-CQR -> CRC -> TreeSHAP -> Duan smearing)
                    -> campaign_auditor.py (comments_per_like MAD + Isolation Forest, non-accusatory)
                    -> eval_four_checks.py (Checks #1-#4 + SPO+ ablation + Gemini baseline)
                    -> drift.py (PSI + KS covariate/target monitor)
                    -> lab/eval_live_corpus.py (unified 2026 lab_results.json for / and /lab)
```

---

## 2. Low-Level Design (LLD)

### 2.1 Concurrency, Bulkhead & Load-Shedding Design (`backend/app/resilience.py`)

| Mechanism | Design Specification | Failure Mode Prevented |
| :--- | :--- | :--- |
| **Priority Classification** | `P0`: `/healthz`, `/ready`, `/api/plan/approve`, `/api/plan/undo`<br>`P1`: `/api/plan`, `/api/plan/reoptimize`, `/api/plan/counterfactual`<br>`P2`: `/api/plan/stress-test`, `/api/plan/reveal-outcomes`, `/api/trust/*` | Prevents non-critical analytics bursts from blocking live capital commitments or health probes. |
| **Adaptive Limiter (AIMD)** | Sliding 64-sample latency window; retunes every 8 completions. If `p90 > 1.25 * target_ms` -> `limit *= 0.80`; if `p90 <= target_ms` -> `limit += 1`. Sheds `P2` at `70%` of limit, `P1` at `90%`, `P0` at `100%`. | Prevents cascading latency collapse & retry storms (Little's Law overload control). |
| **3 Isolated Bulkheads** | `approval_cp` (`max=8`), `milp_cpu` (`max=4`), `llm_io` (`max=6`). Bounded semaphore acquire timeout returns `503 Retry-After: 2`. | Slow external Gemini calls or heavy HiGHS MILP solves can never starve ACID approval transactions. |
| **Runtime Kill Switches** | Redis key `apriori:feature_flags` polled every 5s with local fallback cache: `llm_narration`, `llm_brief_parser`, `pareto_frontier`, `overlap_penalty`, `approvals_enabled`, `maintenance_read_only`. | Instant zero-deploy blast-radius containment (`POST /api/admin/flags` with `x-admin-token`). |

### 2.2 Plan Revision State Machine & Lock-Ordered Approval Saga (`backend/app/saga.py`, `backend/app/ledger.py`)

```text
  [DRAFT v1] --(reoptimize)--> [DRAFT v2] (parent_revision_id = v1; supports Ctrl+Z Undo)
      |
      | POST /api/plan/approve (P0 bulkhead + Idempotency-Key + SSRF check + approvals_enabled flag)
      | BEGIN; SET LOCAL lock_timeout='1500ms'; statement_timeout='3000ms';
      |   1. UPDATE plan_revisions SET status='APPROVED_PENDING_DISPATCH', version=version+1, receipt_hmac=...
      |      WHERE id=$1 AND version=$expected AND status='DRAFT'  (Optimistic CAS -> 409 on stale race)
      |   2. SELECT remaining_inr FROM campaign_budgets WHERE id=$budget FOR UPDATE  (Pessimistic lock)
      |      UPDATE campaign_budgets SET remaining_inr = remaining_inr - allocated_inr
      |   3. INSERT INTO budget_ledger_entries (DEBIT_COMMIT, -allocated_inr, balance_after, prev_hash, entry_hash)
      |   4. INSERT INTO outbox_events (PLAN_APPROVED)
      | COMMIT;
      v
  [APPROVED_PENDING_DISPATCH]
      |
      +-- Worker relays to Redis Streams (XAUTOCLAIM 30s crash recovery)
      +-- Dispatches SSRF-allowlisted HMAC Webhook + Meta WA v21.0 Sandbox (idempotent delivery_attempts)
      |
      +--(all channels 2xx)----------------> [APPROVED_DISPATCHED]
      +--(5 exponential retries exhausted)--> [APPROVAL_FAILED] + PII-scrubbed dead_letter_events + apriori:dlq
                                              (local ACID commitment + HMAC receipt remain valid for ops replay)
```

### 2.3 Database Schema & Indexing Contract (`infra/db/init.sql` + `02_ledger_migration.sql`)
- **`public.posts_ledger` (RANGE partitioned by `published_at`):** Quarterly partitions (`posts_2025_h2..posts_2026_q4`), standalone `idx_posts_published_at`, composite `(creator_alias_id, format_type, published_at DESC)`, GIN on `tags_jsonb`, HNSW `vector_cosine_ops` on `embedding vector(384)`.
- **`audit_leaky.leaky_audit_only`:** Physically quarantined schema with `REVOKE ALL` from `apriori_ml_ro` (verified by CI + runtime `SELECT current_user == 'apriori_ml_ro'`).
- **`public.budget_ledger_entries`:** Append-only hash-chained double-entry financial ledger (`UNIQUE(budget_id, idempotency_key)`), auditable anytime via `GET /api/trust/ledger-audit/{budget_id}`.
- **Connection Discipline:** PgBouncer `:6432` in `transaction` mode with `max_prepared_statements = 0` and `prepare_threshold = None` in `psycopg3` (plus `mtime_ns`-cached in-memory frozen artifacts in `backend/app/db.py` keeping `/api/plan` to `<= 4` SQL queries).

### 2.4 API Contract Summary (Including Admin & Resilience Endpoints)
- **Core Planning:** `POST /api/plan`, `POST /api/plan/reoptimize`, `POST /api/plan/counterfactual`, `POST /api/plan/stress-test`, `POST /api/plan/approve`, `POST /api/plan/undo`, `GET /api/plan/reveal-outcomes/{plan_id}`, `GET /api/plan/export-csv/{plan_id}`, `GET /api/stream/{request_id}`.
- **Trust, Governance & Audit:** `GET /api/eval-report`, `GET /api/trust/model-card`, `GET /api/trust/drift`, `GET /api/trust/ledger-audit/{budget_id}`, `POST /api/trust/verify-receipt`, `POST /api/trust/erasure-sim`, `GET/POST /api/brand-memory`.
- **SRE & Admin (`x-admin-token` gated on `/metrics`, `/api/cron/*`, `/api/admin/*`):** `GET /healthz` (DB-free liveness), `GET /ready` & `GET /readyz` (corpus + Redis + artifacts + drain), `GET /metrics` (Prometheus Golden Signals + FinOps + Bulkhead/Shedding stats), `GET/POST /api/admin/flags` (live kill switches), `GET /api/admin/resilience` (live AIMD limiter + bulkhead snapshot), `POST /api/cron/ttl-purge`.

### 2.5 Frontend Module Architecture (`frontend/src/`)
- **Entry & Evidence:** `/` (`LandingPage.tsx` -> real forecast-vs-reality reveal) -> `/lab` (`LabPage.tsx` -> ablation ladder, rolling-origin CV, calibration trio, Duan CVaR vs. median vs. recent-average portfolio backtest, honest failures).
- **Quant Decision Studio (`/plan`):** `WorkspacePage.tsx` wrapped in `ErrorBoundary.tsx` with `requestGuard.ts` (`AbortController` canceling stale rapid requests) -> `BriefIntake.tsx` -> `ParetoFrontierChart.tsx` + `ReachDensityChart.tsx` -> `SpendSplit.tsx` -> `AllocationLedger.tsx` (horizontal `AprioriBandBar.tsx` + inline `ShapAttributionBar.tsx` + Walk-Away Price) -> collapsible `<details><DealDesk.tsx/></details>` -> `RightDrawer.tsx` + `BoardroomBriefModal.tsx` + `OutcomeRevealModal.tsx`.
- **Audit Portal (`/trust`, `/privacy`, `/terms`):** Model Card, 30-day YouTube TTL monitor, live PSI/KS Drift Monitor, DPDP erasure dry-run, and interactive HMAC-SHA256 receipt verifier.
