# PROMPT 2 — DAY 1 INSPECTION & ANTI-HALLUCINATION AUDIT (`Apriori`)

Run a strict, evidence-based audit of everything built in Day 1. For every check below, execute the real command in the terminal and paste **exact, unedited stdout** — do not summarize or skip any check.

## 1. Container & Pooler Health Audit
- Run `docker compose -f infra/docker-compose.yml ps` and confirm `apriori-postgres`, `apriori-pgbouncer`, and `apriori-redis` are all `healthy`.
- Verify PgBouncer actually serves connections on port `6432` by running a read query through `DB_ML_RO_DSN` (`SELECT current_user, current_database();`) and confirming `current_user = 'apriori_ml_ro'`.

## 2. Database Anti-Leakage Quarantine Audit
- Run a direct query as `DB_ML_RO_DSN` attempting `SELECT * FROM audit_leaky.leaky_audit_only LIMIT 1;` and paste the exact `InsufficientPrivilege` / `permission denied` error from PostgreSQL.
- Confirm `DB_ADMIN_DSN` can read `audit_leaky.leaky_audit_only` and print `SELECT COUNT(*), MIN(current_subscribers), MAX(current_subscribers) FROM audit_leaky.leaky_audit_only;`.

## 3. Partition Pruning & Slice Sample-Size Audit
- Print the full contents of `docs/query_plans.md` and confirm `posts_2026_q4` is pruned.
- Run:
  ```sql
  SELECT vertical, format_type, COUNT(*) AS test_posts
  FROM public.posts_ledger
  WHERE published_at >= '2026-10-01T00:00:00Z'::timestamptz
  GROUP BY vertical, format_type
  ORDER BY vertical, format_type;
  ```
  Confirm every single slice has `>= 30` posts.

## 4. Full Pytest & Lint Verification
- Run:
  ```powershell
  pytest -vv tests/
  ruff check ml/ tests/
  ```
- Paste the complete verbatim output. Every test must be `PASSED` (zero `SKIPPED`, zero `XFAIL`, zero `FAILED`).

## 5. Privacy, Secrets & Git Hygiene Audit
- Verify `.env` and `.local_blocklist.json` are matched by `.gitignore` (`git check-ignore -v .env .local_blocklist.json`).
- Verify `data/frozen_fixture/posts_ledger.parquet` contains ONLY `CR-NNN` aliases and zero raw creator names or email addresses.
- Verify `public.corpus_metadata` and state explicitly whether the current loaded dataset is `smoke_seed` (infra test only) or `youtube_api_v3` (real public posts).

## Final Audit Verdict Format
End with a strict Pass/Fail table for Checks 1-5 and list any single defect found (or `ZERO DEFECTS — READY FOR REAL YOUTUBE HARVEST / DAY 2` only if all 5 checks passed verbatim).
