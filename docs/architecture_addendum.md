# Apriori — Principal-Grade Architecture Addendum (AWS, GCP/SRE, SAP ERP, ML & Frontend)

Every control listed below is mapped honestly to either **implemented code in this repo** or an **explicit cloud-deployment target**. No unverified production SLA or legal opinion is claimed.

---

## 1. AWS Well-Architected Framework & Generative AI Lens Alignment
* **IaC-First Configuration:** Reproducible local (`infra/docker-compose.yml` 7-container + `infra/docker-compose.demo.yml` 3-container single-command demo), Render Blueprint (`render.yaml`), Vercel SPA (`frontend/vercel.json`), and `kubeconform`-validated Kubernetes manifests (`k8s/deployment.yaml`, `service.yaml`, `hpa.yaml`, `pdb.yaml`, `cronjob-ttl-purge.yaml`).
* **Least-Privilege Data Plane:** Three isolated PostgreSQL roles (`apriori_admin`, `apriori_app`, `apriori_ml_ro`) routed over dedicated PgBouncer pools (`prepare_threshold=None`); `audit_leaky.leaky_audit_only` physically revoked from `apriori_ml_ro`.
* **GenAI FinOps Cost-Per-Plan Telemetry (`GENCOST`):** `backend/app/ops.py` exports `apriori_finops_zero_token_ratio`, `apriori_finops_llm_bypassed_total`, `apriori_finops_estimated_tokens_total`, and enforces `MAX_DAILY_LLM_TOKENS` before external LLM calls.
* **Explicit Recovery Objectives (RTO / RPO Targets by Deployment Tier):**

| Deployment Tier | Target RTO | Target RPO | Recovery Mechanism |
| :--- | :--- | :--- | :--- |
| **Round 1 Single-Region (Render / Docker)** | `<= 15 min` | `<= 15 min` (daily snapshot + WAL/AOF) | Automated container restart (`/healthz`), idempotent `scripts/bootstrap_db.py`, frozen Git/object-store ML artifacts (`model_artifact_sha256`) |
| **Production Multi-AZ (AWS RDS / GCP Cloud SQL HA)** | `<= 2 min` | `~0 s` (synchronous standby replication) | Multi-AZ automatic failover + stateless 2+ replica API (`k8s/pdb.yaml` `minAvailable: 1`) + Redis Streams `XAUTOCLAIM` |

---

## 2. Google Cloud / SRE Reliability Engineering
* **Critical User Journey (CUJ) SLIs & SLOs:**
  * *CUJ 1 — Pre-Spend Plan Generation (`/api/plan`, `/api/plan/reoptimize`):* Availability `>= 99.9%` (30d error budget = `0.1%`), cached latency `p95 < 1.0 s`, cold deterministic solve `p95 < 15.0 s`.
  * *CUJ 2 — Live Trace Streaming (`/api/stream/{request_id}`):* SSE completion with `X-Accel-Buffering: no`.
  * *CUJ 3 — Capital Approval Commitment (`/api/plan/approve`):* `0` concurrent budget double-spends (verified by live 5-way race test).
* **Multi-Window, Multi-Burn-Rate Error-Budget Alerts:** Implemented in both `infra/prometheus/slo_alerts.yml` (Prometheus recording + alert rules: `14.4x` 1h/5m fast page, `6x` 6h/30m medium page, `1x` 3d/6h slow ticket) and live in-process `backend/app/slo_burn.py` (`GET /api/admin/slo-status`).
* **Graceful Degradation Tiers:**
  1. *Tier 0 (Full Live):* Gemini structured brief parsing + narration behind Post-Generation Numeric Firewall + full MILP + Pareto + Overlap Graph.
  2. *Tier 1 (`DEGRADED_MODE` / `LLM_OFF`):* 3-state Circuit Breaker or `llm_narration=false` kill switch disables LLM egress; negation-aware deterministic parser + deterministic NLG keep 100% of planning, negotiation, and approvals operational offline.
  3. *Tier 2 (Overload Shedding):* Priority AIMD limiter (`backend/app/resilience.py`) sheds `P2` analytics at `70%` and `P1` solves at `90%` while preserving `P0` approvals and `/healthz`.
  4. *Tier 3 (Read-Only Maintenance):* `maintenance_read_only=true` kill switch rejects mutations cleanly (`503`) while keeping read/audit views online.

---

## 3. SAP Clean-Core & Enterprise ERP Controls
* **Clean-Core Domain Boundaries:** Statistical ML (`ml/`), Optimization (`arbiter.py`, `quant_analytics.py`), Financial Ledger (`saga.py`, `ledger.py`), and Statutory Tax (`tax_india.py`) are cleanly decoupled from external LLM/webhook adapters.
* **Transactional Outbox + Transactional Inbox Idempotency:** Approvals commit `(plan_revisions CAS + HMAC receipt -> campaign_budgets FOR UPDATE -> budget_ledger_entries hash-chained debit -> outbox_events)` atomically; downstream workers check `public.inbox_processed_events` (`03_inbox_migration.sql`) before executing webhooks/WhatsApp dispatches so `XAUTOCLAIM` redeliveries never double-fire side effects.
* **Procurement & Master-Data Hygiene:** `DealDesk` exports formula-sanitized Purchase Request CSVs (`plan_id, vendor_ref, quantity_posts, unit_price_inr, net_value_inr, walk_away_inr, currency`). All Indian tax/regulatory outputs (Income-tax Act, 2025 Sec. 393(1) TDS, 18% GST, ASCI disclosures, Online Gaming Act Sec. 6) are strictly badged as **illustrative operational estimates — confirm with a qualified CA/legal counsel**.

---

## 4. ML Engineering & Frontend (FD) Engineering Controls
* **ML Governance:** Immutable `dataset_sha256` + `feature_schema_ver` + `model_artifact_sha256`, 14-day maturation embargo, `cal_end` zero-leakage clamp (`atol=1e-7`), post-shrinkage format-conditional Mondrian Split-CQR (`0.0%` crossing), Duan (1983) calibration-fit smearing + Rockafellar–Uryasev CVaR, SPO+ decision-focused ablation, PSI + KS covariate drift monitor (`ml/drift.py`), and `reports/eval_summary.json` claim-hygiene gate.
* **Frontend Craft:** Versioned `PlanArtifact` revision DAG (`parent_revision_id`) with `Ctrl+Z` undo, keyboard-first `/` pushback bar, `tabular-nums` visual alignment, `ErrorBoundary` crash containment, `AbortController` stale-request cancellation, interactive `/` real forecast-vs-reality reveal, `/lab` honest evidence page, `/plan` Pareto + Reach Density + TreeSHAP Quant Studio, and print/CSV boardroom brief export.
