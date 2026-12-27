# PROMPT 1 — ANTIGRAVITY DAY 1 EXECUTION (`Apriori`)

You are a Principal Data & Backend Systems Engineer executing **Day 1 ONLY** of **`Apriori`** (*Pre-Spend Creator Capital Allocation Co-Pilot* for **EnCode 2027 — IIT Guwahati x Live2.ai: "Spend It Right"**).

Read `GUIDE_WTD_DAY1.md`, `docs/architecture.md`, `config/time_windows.yaml`, `infra/docker-compose.yml`, `infra/pgbouncer.ini`, and `infra/db/init.sql` before running any command.

## STRICT RULES (ZERO HALLUCINATION)
1. **Day 1 Scope Only:** Do NOT write Day 2 ML training code or Day 5 frontend UI yet.
2. **Evidence Only:** Never claim a command or test succeeded unless you actually ran it in the terminal and pasted the exact verbatim output.
3. **Never Fabricate Data:** Do NOT invent YouTube `UC...` channel IDs or fake API keys. Use `--smoke-seed` strictly to validate infrastructure, schema, partitioning, anonymization, and anti-leakage tests.
4. **Preserve All Security & Pooler Guards:**
   - Keep `audit_leaky.leaky_audit_only` physically revoked from `apriori_ml_ro`.
   - Keep dedicated PgBouncer role DSNs (`DB_ADMIN_DSN`, `DB_APP_DSN`, `DB_ML_RO_DSN`) — zero dynamic `SET ROLE`.
   - Keep server-side prepared statements disabled (`prepare_threshold=None` in `psycopg`, `max_prepared_statements = 0` in `pgbouncer.ini`).
   - Never commit `.env` or `.local_blocklist.json`.

## EXECUTE THESE 5 STEPS IN ORDER

### Step 1 — Python Environment & Offline Unit Tests
- Create `.venv` using Python 3.13, activate it, install `requirements.txt`, and freeze resolved versions to `requirements.lock` (`pip freeze > requirements.lock`).
- Copy `.env.example` to `.env` (only if `.env` does not exist) and generate random 32-byte/64-byte hex values for `APRIORI_SALT` and `HMAC_RECEIPT_SECRET`.
- Run offline unit tests first:
  ```powershell
  pytest -v tests/test_unit_day1.py
  ```
  Confirm all 4 unit tests pass before touching Docker.

### Step 2 — Boot Core Data Plane (`postgres`, `pgbouncer`, `redis`)
- Run:
  ```powershell
  docker compose -f infra/docker-compose.yml up -d postgres pgbouncer redis
  docker compose -f infra/docker-compose.yml ps
  ```
- Wait until all 3 services report `healthy`. If any container fails, inspect `docker compose -f infra/docker-compose.yml logs <service>`, fix the root cause without weakening any security/isolation control, and re-verify.

### Step 3 — Deterministic Smoke Seed & Full Day-1 Integration CI Gates
- Run:
  ```powershell
  python -m ml.harvest_youtube --smoke-seed
  pytest -v tests/
  ```
- Confirm **all 11 tests** across `test_unit_day1.py`, `test_zero_leakage.py`, `test_anonymization.py`, and `test_future_perturbation.py` pass with 0 failures and 0 skips.

### Step 4 — Capture Real Query Plan & Corpus Verification
- Run this exact query using `DB_ML_RO_DSN` and save the verbatim plan output to `docs/query_plans.md`:
  ```sql
  EXPLAIN (ANALYZE, BUFFERS)
  SELECT COUNT(*) FROM public.posts_ledger
  WHERE published_at <= '2026-09-16T23:59:59Z'::timestamptz;
  ```
- Verify `posts_2026_q4` does NOT appear in the plan (proving PostgreSQL RANGE partition pruning).
- Print the exact row from `public.corpus_metadata` (`corpus_version`, `corpus_source`, `creator_count`, `post_count`, `dataset_sha256`) and verify `data/frozen_fixture/posts_ledger.parquet` exists with size > 0 bytes.

### Step 5 — Real YouTube Harvest Gate (Stop & Ask If Missing)
- Check if `.env` contains a real `YOUTUBE_API_KEY` (not starting with `replace-with`) AND `config/seed_channels.txt` contains uncommented channel rows.
- If BOTH are present: run `python -m ml.harvest_youtube --harvest-youtube --channels-file config/seed_channels.txt` and re-run `pytest -v tests/`.
- If EITHER is missing: STOP cleanly after Step 4, paste your exact verified outputs, and ask me for my `YOUTUBE_API_KEY` and `config/seed_channels.txt` before starting Day 2.
