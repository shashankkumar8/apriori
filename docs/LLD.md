# Low-Level Design (LLD)

## Backend Modules (`backend/app/`)
| Module | Exact Responsibility |
| :--- | :--- |
| `main.py` | FastAPI routes, lifespan (`SIGTERM` drain + `close_pools()`), orchestration |
| `auth.py` | `scrypt` password hashing, `HttpOnly` cookie sessions (`apriori_session`), `require_access` / `claim`, keyset-paginated `/api/my/plans` |
| `brief.py`, `money.py`, `llm_gateway.py` | Multi-vertical + negation/Hinglish parsing, Indian money (`10L`, `1 crore`, `₹6,00,000`), shadow-verified clarifying question, XML delimiters, Numeric Firewall, Circuit Breaker |
| `arbiter.py`, `quant_analytics.py`, `portfolio_sim.py` | Linearized HiGHS MILP (`k in {1,2,3}`), McCormick pairwise overlap penalty, 7-step unpinned Walk-Away Price, 6-pt Pareto Frontier, 4,000-draw correlated Monte Carlo reach density & `P(Apriori > Most-Followed)` |
| `saga.py`, `ledger.py`, `worker.py` | Lock-ordered approval transaction, SHA-256 hash-chained double-entry budget ledger, Outbox -> Redis Streams `XAUTOCLAIM` -> Transactional Inbox -> allowlisted webhooks / WA sandbox / DLQ |
| `resilience.py`, `ops.py`, `slo_burn.py` | `P0/P1/P2` AIMD concurrency limiter, 3 bulkheads (`approval_cp`, `milp_cpu`, `llm_io`), runtime kill-switches, SSRF guard, `x-admin-token`, rate limiter, W3C `traceparent`, `/healthz`, `/ready(z)`, `/metrics`, Google SRE burn-rate status |
| `db.py`, `cache.py` | `psycopg_pool.ConnectionPool` (`prepare_threshold=None`, rollback-on-return), `mtime_ns`-cached frozen JSON artifacts, single-flight Redis cache + Lua locks |
| `tax_india.py`, `compliance.py` | Illustrative FY 2026-27 Sec. 393(1) TDS + 18% GST schedule, ASCI addendum, HMAC-SHA256 receipts, CSV formula sanitizer |

## Core Relational Schema (`infra/db/init.sql` + `02_ledger` + `03_inbox` + `04_accounts`)
| Table | Key Columns & Constraints |
| :--- | :--- |
| `posts_ledger` (RANGE partitioned) | `(post_id_hash, published_at)` PK, `creator_alias_id`, `format_type`, `views`, `comments_disabled`, `embedding vector(384)` (HNSW), `idx_posts_published_at` |
| `audit_leaky.leaky_audit_only` | `creator_alias_id` PK, `current_subscribers`, 3 simulated rate columns (`REVOKE ALL` from `apriori_ml_ro`) |
| `users` / `sessions` / `plan_owners` | `users(id, email UNIQUE, password_hash)`, `sessions(token_sha256 PK, user_id, expires_at)`, `plan_owners(plan_id PK, user_id)` |
| `plan_revisions` | `id` PK, `parent_revision_id`, `version`, `status`, `allocated_inr`, `plan_artifact_json`, `plan_hash`, `receipt_hmac`, `firewall_verdict` |
| `campaign_budgets` & `budget_ledger_entries` | `campaign_budgets(id, total_inr, remaining_inr)` + append-only `budget_ledger_entries(entry_id, budget_id, plan_id, entry_type, signed_amount_inr, balance_after_inr, prev_entry_hash, entry_hash)` |
| `idempotency_keys`, `outbox_events`, `inbox_processed_events`, `delivery_attempts`, `dead_letter_events` | Strict CP approval & exactly-once async delivery state |

## Request Flow (`POST /api/plan`)
```mermaid
sequenceDiagram
  Web->>API: POST /api/plan (Idempotency-Key, optional apriori_session cookie)
  API->>API: Ops Guard (RL, traceparent, AIMD P1 admission, maintenance flag)
  API->>DB: Idempotency check (owner check if hit)
  API->>API: understand_brief (negation-safe rules + optional Gemini JSON)
  API->>Redis: Single-flight plan cache lookup / Lua lock
  API->>API: milp_bulkhead -> HiGHS MILP + Overlap + Walk-Away + Pareto + 4k Monte Carlo
  API->>API: Optional LLM narration (llm_bulkhead + Numeric Firewall + CB)
  API->>DB: Persist DRAFT revision + claim(plan_id, user)
  API-->>Web: PlanArtifact + X-Request-ID + traceparent
```

## Approval Transaction (`POST /api/plan/approve` — P0 Bulkhead)
1. Validate `approvals_enabled` kill-switch and `webhook_allowed(req.webhook_url)` SSRF allowlist before opening DB transaction.
2. Check `require_access(req.plan_id, request)` and `Idempotency-Key`.
3. Single ACID transaction (`lock_timeout=1500ms`, `statement_timeout=3000ms`):
   - `UPDATE plan_revisions SET status='APPROVED_PENDING_DISPATCH', version=version+1, receipt_hmac=$hmac WHERE id=$id AND version=$expected AND status='DRAFT'` (Optimistic CAS -> `409`).
   - `SELECT remaining_inr FROM campaign_budgets WHERE id=$budget FOR UPDATE` -> deduct `allocated_inr`.
   - `INSERT INTO budget_ledger_entries` (chained `DEBIT_COMMIT`).
   - `INSERT INTO outbox_events` (`PLAN_APPROVED`).
4. Async worker relays with `FOR UPDATE SKIP LOCKED` -> Redis Stream (`XAUTOCLAIM` 30s) -> checks `inbox_processed_events` -> dispatches -> records `delivery_attempts` / `inbox_processed_events` or PII-scrubbed `dead_letter_events`.

## Key Engineering Trade-Offs (Decisions & Rejected Options)
- **Rejected walk-away candidate shortlisting:** Saved ~2s on cold solve but subtly shifted walk-away ceilings; kept exact unpinned 7-step binary search (~2% precision) over the full filtered pool.
- **HttpOnly cookie sessions over `localStorage` JWTs:** Keeps session tokens unreadable from page JS while keeping guest plans open by ID for zero-friction judging.
- **Duan (1983) calibration-fit smearing:** Recovers linear-scale expected views from log-quantile models without touching the test split, resolving Jensen's inequality bias in portfolio optimization.
