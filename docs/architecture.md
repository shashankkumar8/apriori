# Apriori Day-1 Verified Data Plane & Locked Architecture

## 1. Day-1 Data Plane (Built & Tested Today)
- **Single System of Record:** PostgreSQL 16 + `pgvector` (`pgvector/pgvector:pg16`). Immutable Parquet exports (`data/frozen_fixture/posts_ledger.parquet`) serve strictly for offline evaluation and Airplane-Mode replay — zero dual-DB drift.
- **Role-Isolated PgBouncer Pooling (`edoburu/pgbouncer:latest`):** Transaction pooling (`pool_mode = transaction`) running as non-root `USER postgres` with dedicated role DSNs (`apriori_admin`, `apriori_app`, `apriori_ml_ro`) — never dynamic `SET ROLE`. Prepared statements are disabled in PgBouncer (`max_prepared_statements = 0`) and Python drivers (`prepare_threshold=None` in `psycopg`; `statement_cache_size=0, prepared_statement_cache_size=0` in `asyncpg`).
- **Declarative RANGE Partitioning:** `public.posts_ledger` is partitioned on `published_at` (`posts_2025_h2`, `posts_2026_q1..q4`, `posts_default`) so PostgreSQL prunes future partitions physically on pre-cutoff queries.
- **Database-Enforced Anti-Leakage Quarantine:** Scrape-day subscriber counts live exclusively in `audit_leaky.leaky_audit_only` (`REVOKE ALL` from `apriori_ml_ro`).
- **30-Day API TTL Compliance (YouTube Policy Sec. III.E.4):** `posts_ledger` is decoupled from `plan_revisions` and `brand_memory`, so `--purge-expired` deletes stale API rows older than 30 days without breaking campaign history.

## 2. Planned Downstream Layers (Days 2-7 — Built After Day 1 Passes Audit)
- **Days 2-3 (ML Core):** Single train-serve causal SQL feature store (`published_at <= cutoff - 14d`), `Trend Scout`, `Influencer Intel` (Format-Normalized Log-Relative-Lift LightGBM Quantiles + Empirical-Bayes shrinkage + custom NumPy Split-CQR with Chernozhukov rearrangement + CRC), `Campaign Auditor`, and `eval_four_checks.py`.
- **Day 4 (FastAPI + MILP + Resilience):** Exact linearized `scipy.optimize.milp`, Walk-Away Price, Efficiency Knee, Counterfactuals, Post-Generation Numeric Firewall + 3-state LLM Circuit Breaker (`DEGRADED_MODE`), lock-ordered Approval Saga (`plan_revisions` CAS + HMAC receipt -> `campaign_budgets FOR UPDATE` -> `outbox_events` -> Redis Streams w/ `XAUTOCLAIM` -> `delivery_attempts` -> DLQ), and SSE trace.
- **Days 5-7 (Editorial UI):** Warm archival paper `#FAF9F6` React + Vite Living Decision Memo (`tabular-nums`, collapsed Right Drawer for Tribunal/Counterfactuals/CFO Tax/Judge Proof, `/trust`, `/privacy`, `/terms`).
