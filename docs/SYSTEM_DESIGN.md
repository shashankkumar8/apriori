# System Design, Cloud Portability, SRE SLOs & Failure Modes

## What Runs Today
React + Vite editorial SPA, FastAPI (stateless replicas behind Nginx L7 proxy), PostgreSQL 16 with `pgvector` via PgBouncer (`transaction` mode, `prepare_threshold=None`), Redis 7, and an outbox worker. Models are trained offline on real public YouTube data (`youtube_api_v3`) and served as frozen, SHA-256-versioned artifacts (`mtime`-cached in memory); the request path reads frozen artifacts and solves a linearized integer program (`scipy.optimize.milp`).

```text
browser -> CDN/static -> Nginx L7 / LB -> FastAPI (stateless, /healthz, /ready, /metrics) -> PgBouncer -> Postgres 16 (pgvector)
                                              |-> Redis 7 (plan cache, rate limit, SSE trace, circuit breaker)
                                              |-> Transactional Outbox -> worker -> allowlisted HTTPS webhooks / WhatsApp sandbox
batch: harvest -> causal feature store -> Trend Scout + Influencer Intel (Split-CQR/CRC) + Auditor -> 4-Check Eval -> PSI/KS Drift
```

## Cloud Mapping (Design & Portability — Local/Render Deployed for Round 1)
| Layer | AWS Equivalent | Google Cloud Equivalent |
| :--- | :--- | :--- |
| Web Frontend | S3 + CloudFront | Cloud Storage + Cloud CDN |
| API & Worker | ECS Fargate behind ALB | Cloud Run / Cloud Run Worker Pool |
| Database + Vector | RDS / Aurora PostgreSQL (`pgvector`) + RDS Proxy | Cloud SQL / AlloyDB (`pgvector`) |
| Cache & Streams | ElastiCache for Redis / Valkey | Memorystore for Redis |
| Batch ML & TTL Purge | EventBridge Scheduler + ECS Task | Cloud Scheduler + Cloud Run Jobs |
| Versioned Artifacts | S3 (versioned by SHA-256) | Cloud Storage |
| Secrets & Keys | AWS Secrets Manager | GCP Secret Manager |
| Logs, Traces & Metrics | CloudWatch Logs + Managed Prometheus + X-Ray | Cloud Logging + Cloud Monitoring + Cloud Trace |

## Targets & Load Verification
- **SLOs:** Cached plan `p95 < 1.0 s`; cold plan `p95 < 15.0 s`; `99.5%+` availability during judging; `0` concurrent budget double-spends; `0.0%` quantile crossing rate.
- **Measurement Rule:** Always verify real deployed latency with `python -m scripts.load_test <url> 30 5` and quote only measured numbers from the live environment.

## Bottlenecks (Where It Breaks First & Exact Fix Order)
| Bottleneck | Exact Next Fix |
| :--- | :--- |
| Cold solve + 7-step walk-away search is CPU-bound in request path | Compute walk-away asynchronously/lazily after initial slate paint; move solves to a process pool or job queue |
| Per-request DB connection creation | `psycopg_pool` connection pool (or RDS Proxy / Cloud SQL connector) |
| Rate limiting keyed by proxy IP | Add user auth + per-tenant quotas |
| Single Postgres instance (`> 50M` rows / `> 500` QPS) | Enable `docker-compose.scale.yml` read replica; Citus hash-sharding by tenant |

## Security & Operational Guardrails Implemented in Code
- **Admin Auth:** `/api/cron/*` and `/metrics` require `x-admin-token` verified via constant-time `secrets.compare_digest`.
- **SSRF Protection:** Outbound webhook URLs must be `https://` and match explicit `WEBHOOK_ALLOWLIST` (blocks `169.254.169.254`, `localhost`, and private IPs).
- **Rate Limiting & Headers:** Per-IP POST rate limiting (`RATE_LIMIT_PER_MIN`, Redis-backed with in-process fallback when Redis is down) + `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `CORS_ORIGINS` (`allow_credentials=False`).
- **Observability & GenAI FinOps:** W3C `traceparent` + structured JSON logs, Prometheus `/metrics` (Four Golden Signals + `apriori_finops_zero_token_ratio` + `MAX_DAILY_LLM_TOKENS` cap), DB-free `/healthz` liveness vs. dependency-checked `/ready` (`/readyz`), and `SIGTERM` graceful drain (`preStop` 10s + Uvicorn 20s timeout in `k8s/deployment.yaml` + `k8s/pdb.yaml`).
- **Procurement / ERP Readiness:** `DealDesk` supports bulk pasting real agency rate cards (`CR-001, 45000`) and exporting formula-sanitized purchase requisition CSVs (`plan_id, vendor_ref, quantity_posts, unit_price_inr, net_value_inr, walk_away_inr, currency`), plus `scripts/bootstrap_db.py` for managed Postgres password rotation.
- **Explicitly Deferred (Honest Scope):** User login, multi-tenant RBAC, and server-side brand-memory audit trail (planned for Round 2).

## Failure Modes & Runbooks
| Failure | Automated Runtime Behavior | Operator Recovery |
| :--- | :--- | :--- |
| LLM outage / quota / token cap | Negation-aware rules parse brief; deterministic NLG runs (`DEGRADED_MODE`) | Check `LLM_API_KEY` / `MAX_DAILY_LLM_TOKENS`; circuit breaker auto-probes after 30s |
| Redis down | Rate limiter falls back in-process; cache bypasses cleanly | Restore Redis; verify `/ready` returns `redis: true` |
| Postgres down | `/ready` & `/readyz` return `503` (stops traffic) while `/healthz` stays `200` (prevents restart storm) | Inspect PgBouncer pools and Postgres health |
| Covariate drift (`PSI > 0.25`) | `python -m ml.drift` flags feature `retrain` and surfaces on `/api/trust/drift` | Refresh public YouTube data within 30-day TTL and retrain |
| Webhook dispatch fails 5x | ACID budget deduction & HMAC receipt stay valid; scrubbed payload routes to `dead_letter_events` | Fix target webhook and run `python -m backend.app.worker --replay-dlq` |
