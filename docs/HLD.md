# High-Level Design (HLD)

## Goals
A brand manager turns one plain-English (or Hinglish) sentence and a rupee budget into an auditable, calibrated creator allocation plan. Every figure comes from trained ML models, stored public data, or explicit user overrides; the language model only parses unstructured language and writes prose behind a Post-Generation Numeric Firewall.

## System Context
```mermaid
flowchart LR
  M[Brand Manager] --> W[React + Vite SPA]
  W -->|same-origin /api & SSE| G[Nginx L7 / CDN Rewrite]
  G --> A[FastAPI Stateless Replicas]
  A -->|psycopg_pool via PgBouncer| P[(PostgreSQL 16 + pgvector)]
  A --> R[(Redis 7: Cache, Locks, RL, Flags, Streams)]
  A -.optional behind CB + Firewall.-> L[Gemini API]
  A --> F[Frozen SHA-256 ML Artifacts]
  P --> K[Outbox/Inbox Worker] --> H[Allow-Listed HTTPS Webhooks + WA Sandbox]
  subgraph Offline Real-Data Pipeline
    D[YouTube API v3 Harvest] --> EMB[pgvector HNSW Backfill] --> FE[Causal Feature Store]
    FE --> T[Trend + LightGBM/CQR/CRC + Duan + Auditor]
    T --> E[4-Check Eval + SPO+ + PSI/KS Drift + Unified Lab] --> F
  end
```

## Components
| Component | Responsibility | Scaling Strategy |
| :--- | :--- | :--- |
| **Web SPA** (`/`, `/lab`, `/plan`, `/account`, `/trust`) | Real forecast reveal, evidence lab, Quant Decision Studio (Pareto + Reach Density + TreeSHAP), private account history, audit verifier | Static CDN hosting (`frontend/vercel.json` or `infra/Dockerfile.web`) |
| **API (`api_1`, `api_2`)** | Brief understanding, linearized MILP + Walk-Away + Monte Carlo, accounts, approval saga, admin kill-switches, Prometheus `/metrics` | Stateless horizontal replicas (`k8s/hpa.yaml`, `k8s/pdb.yaml`) |
| **PostgreSQL 16 (`pgvector`)** | RANGE-partitioned `posts_ledger`, physically quarantined `audit_leaky`, `plan_revisions`, double-entry `budget_ledger_entries`, `outbox_events`, `inbox_processed_events`, `users`/`sessions`/`plan_owners` | `psycopg_pool` + PgBouncer (`transaction` mode), then read replica (`docker-compose.scale.yml`) |
| **Redis 7** | Single-flight plan cache, Lua locks, per-IP rate limiting, runtime kill-switches, SSE trace pub/sub, Outbox streams (`XAUTOCLAIM`) | Managed Redis / Memorystore / ElastiCache |
| **Worker** | Relays transactional outbox, checks transactional inbox idempotency, dispatches allowlisted HTTPS webhooks + WhatsApp v21.0 sandbox, dead-letters failures | Additional consumers in one Redis stream group (or `EMBEDDED_WORKER=true` single-service mode) |
| **Offline ML Pipeline** | Builds causal features, trains quantiles + format-conditional Split-CQR + Duan smearing + SPO+ ablation + PSI/KS drift + unified 2026 `lab_results.json` | Scheduled batch job (`k8s/cronjob-ttl-purge.yaml`) |

## Quality Goals & Implemented Controls
| Goal | Concrete Mechanism in Code |
| :--- | :--- |
| **No double spend** | Optimistic CAS on `plan_revisions` + `SELECT ... FOR UPDATE` on `campaign_budgets` + hash-chained double-entry `budget_ledger_entries` + `Idempotency-Key` |
| **No lost or duplicate events** | Transactional `outbox_events` + Redis Streams `XAUTOCLAIM` + Transactional `inbox_processed_events` + PII-scrubbed `dead_letter_events` |
| **Overload & blast-radius protection** | Priority AIMD concurrency limiter (`P0 > P1 > P2`), 3 isolated bulkheads (`approval_cp`, `milp_cpu`, `llm_io`), runtime kill-switches, Google SRE multi-window burn-rate alerts |
| **Zero-leakage ML** | `audit_leaky` schema revoked from `apriori_ml_ro`, runtime `current_user` assertion, quarterly partition pruning, `cal_end` clamp (`atol=1e-7`) |
| **LLM outage survival** | 3-state Circuit Breaker, Post-Generation Numeric Firewall, negation-aware rule parser, deterministic NLG (`DEGRADED_MODE`) |
| **Privacy between users** | Salted `scrypt` passwords, `HttpOnly` `SameSite=Lax` cookies, `plan_owners` enforcement (`404` to non-owners; guest plans open by id) |
| **Traceability & security** | W3C `traceparent` + `X-Request-ID` JSON logs, SSRF webhook allowlist, `x-admin-token` on admin/metrics, CSV formula-injection neutralization |

## Honest Scope & Limits
- Included from high-scale platforms: accounts, history, connection pooling, single-flight caching, idempotency, outbox/inbox async delivery, priority load shedding, bulkheads, double-entry budget ledger, kill switches, health/readiness probes, and Prometheus metrics.
- Intentionally deferred (no load justifies them at Round 1): live multi-node Kubernetes cluster, microservices split, Citus sharding, email verification/password reset, and multi-tenant org RBAC.
- Default creator fees are simulated until a manager enters real quotes; tax/ASCI/gaming-act checks are illustrative operational guardrails (confirm with CA/legal counsel).
