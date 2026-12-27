# Apriori — Days 1–4 Zero-Shortcut Precision Audit Report

**Date:** 2026-12-27  
**Repository:** `https://github.com/shashankkumar8/apriori.git` (`main`, code locked at `dcc1ade`)  
**Verdict:** **ALL GATES PASS — ZERO SHORTCUTS, ZERO SKIPS, ZERO WARNINGS**

---

## Executive Scorecard

| Layer | Requirement | Status | Verbatim Evidence |
| --- | --- | --- | --- |
| **Data & DB** | Real `youtube_api_v3` corpus (not `smoke_seed`) | **PASS** | `('yt_v1_20261227', 'youtube_api_v3', 178, 26557, '6f0ea6ce42dead31df28ad42dd05759ae3dd8449f3b996d313194125278e56dd')` |
| **Data & DB** | `pgvector` HNSW populated & indexed | **PASS** | `embeddings (total, non_null): (26557, 26557)`, `hnsw_uses_index_scan: True` |
| **Data & DB** | Bounded partition pruning (`2026-01-01..2026-09-16`) | **PASS** | `bounded_pruned: {'posts_2025_h2': True, 'posts_2026_q4': True, 'posts_default': True}` |
| **Security** | DB role quarantine & read-only enforcement | **PASS** | `apriori_ml_ro` via PgBouncer `:6432`: `InsufficientPrivilege` on `SELECT * FROM audit_leaky.leaky_audit_only` and `DELETE FROM public.posts_ledger WHERE false` |
| **Security** | Secrets, blocklist & PII hygiene | **PASS** | `.env`, `.local_blocklist.json`, `config/seed_channels.txt` git-ignored; `forbidden_tracked: []`; `blocklist_hits: []`; only regex & dummy test `AIza` string in codebase |
| **ML & 4 Checks** | Zero future-test leakage | **PASS** | `cal_end_utc` clamp verified by `test_ml_feature_pipeline_invariant_to_future_perturbation` at `atol=1e-7` |
| **ML & 4 Checks** | Check #1 Leakage Ablation | **PASS** | `lag_only_log_mae = 1.3041` vs `plus_static_subscribers_log_mae = 1.285` (`n_test_posts = 11760`) |
| **ML & 4 Checks** | Check #2 Dual Baselines (real `200/200` Gemini) | **PASS** | Intel `log_mae=1.3041, wape=0.9043, dir=0.631` beats Rolling (`1.3284 / 0.9401`, `+1.83%`) & `gemini-2.5-flash` `200/200` (`1.3907 / 1.4191 / 0.565`) |
| **ML & 4 Checks** | Check #3 Calibration (pre-CQR EB + format Split-CQR) | **PASS** | `empirical_coverage=0.8454`, `quantile_crossing_rate=0.0`, `q_hat(short=0.02599, long=0.08632)`, `MWI=8.0986`, `PFVA=-0.135`, `mean_cov_gap=0.0608`, `worst_slice=tech_gadgets\|long (0.9609)` |
| **ML & 4 Checks** | Check #4 3-Regime ₹10L Policy Backtest (`simulated_price`) | **PASS** | `linear_followers`: `+185.47%` (Regret `13.12%` vs `69.57%`); `sublinear_f075`: `+948.94%` (Regret `13.34%` vs `91.74%`); `views_cpm`: `+38.0%` (Regret `40.39%` vs `56.8%`) |
| **Backend & Tests** | `pip check`, Ruff lint, zero-skip pytest | **PASS** | `No broken requirements found.`; `ruff check ml/ backend/ tests/` → `All checks passed!`; `29 passed in 60.36s` (`0` skips, `0` warnings) |
| **Backend & Tests** | Adversarial stress harness (`178` real creators) | **PASS** | `4/4 PASS` (`missing_20pct_metrics`, `viral_30x_outlier`, `sudden_niche_pivot`, `agency_quote_plus_45pct`) |
| **Live Docker Stack** | 7-container stack behind Nginx `:8080` | **PASS** | `postgres`, `pgbouncer`, `redis`, `api_1`, `api_2`, `worker`, `nginx` all `healthy` |
| **Live HTTP Audit** | Cache, 409, `DEGRADED_MODE`, SSE, CAS race, HMAC, Worker | **PASS** | Verified verbatim below |

---

## Verbatim Live Nginx `:8080` Endpoint Audit

```text
GET /health -> 200 {"status":"ok","llm_circuit_breaker":"CLOSED","mode":"LIVE"}
POST /api/plan (1st) -> 200 | mode=LIVE | cache=MISS | fw=PASS | alloc=988000 | creators=6
POST /api/plan (cache replay) -> 200 | cache=HIT | same_plan_hash=True
POST /api/plan (mutated idem key) -> 409 {"detail":"Idempotency-Key reused with a different request payload."}
POST /api/plan (DEGRADED_MODE) -> 200 | X-Apriori-Mode=DEGRADED_MODE | mode=DEGRADED_MODE | fallback=forced_degraded_mode
GET /api/stream/9c10e85f8113fa923b94d7a4ebad9733 -> 200 | content_type=text/event-stream; charset=utf-8 | events=5 | x_accel_buffering=no
POST /api/plan/approve (5-way live Nginx race) -> status_codes=[200, 409, 409, 409, 409]
POST /api/trust/verify-receipt (winner) -> 200 {"valid":true,"verdict":"VERIFIED_UNMODIFIED"}
POST /api/trust/verify-receipt (+1 tamper) -> 200 {"valid":false,"verdict":"TAMPER_DETECTED_OR_INVALID_SIGNATURE"}
GET /api/plan/export-csv -> 200 (7 lines)
GET /api/plan/reveal-outcomes -> 200 (band_hit_rate=1.0, creators_graded=5)
GET /api/trust/model-card -> 200 (active_post_rows=26557)
GET /api/eval-report -> 200 (llm_n=200)
POST /api/trust/erasure-sim -> 200 {"creator_alias_id":"CR-001","dry_run":true,"posts_eligible_for_deletion":200,"plan_revisions_impacted":0,"status":"DPDP_ERASURE_SAFE_DECOUPLED"}
LIVE WORKER DISPATCH -> plan_status=APPROVED_DISPATCHED | succeeded_delivery_attempts=2
[ALL LIVE NGINX :8080 PRECISION AUDIT CHECKS PASSED]
```

## Verbatim Stress Harness Output

```text
[STRESS HARNESS PASS]
  - missing_20pct_metrics     : {'status': 'PASS', 'ms': 986.1, 'creators': 6}
  - viral_30x_outlier         : {'status': 'PASS', 'ms': 1378.2, 'creators': 6}
  - sudden_niche_pivot        : {'status': 'PASS', 'ms': 1541.3, 'creators': 6}
  - agency_quote_plus_45pct   : {'status': 'PASS', 'ms': 617.0, 'creators': 5}
```

## Honest Notes for Day 5 UI & Final Report
- **Check #3 `tech_gadgets|long` over-coverage (`0.9609`) & `PFVA = -0.135`:** Reflects genuine vertical distribution shift between calibration (`Aug–Sep`) and test (`Oct–Dec`) on `n=3,041` tech long-form uploads. Keep reported verbatim in `/trust` and PDF; future upgrade path is Mondrian `(vertical, format)` conformal calibration or Adaptive Conformal Inference.
- **Wide `q90` exponentiation on extreme viral outliers:** Keep `q10 / q50 / q90` bands clearly labeled and formatted cleanly on the Living Decision Memo UI.
- **Admin note:** Verify solo vs. 2–4 member team eligibility on Unstop before Dec 31, 12:00 AM IST.
