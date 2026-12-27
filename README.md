# Apriori — Day 1 Verified Foundation Pack

> Built for **EnCode 2027 (UDGAM'27, IIT Guwahati x Live2.ai — "Spend It Right")**

This pack contains the verified **Day 1** infrastructure, database schema, ingestion CLI, automated anti-leakage/anonymization tests, and Antigravity execution + audit prompts for **`Apriori`** (*Pre-Spend Creator Capital Allocation Co-Pilot*).

## Included Files
- `GUIDE_WTD_DAY1.md` — Exact step-by-step What-To-Do guide (Windows PowerShell + Docker + Antigravity + YouTube API key setup)
- `PROMPTS/01_ANTIGRAVITY_DAY1_BUILD.md` — Day-1 build prompt for Antigravity
- `PROMPTS/02_INSPECT_AND_AUDIT_ANTIGRAVITY.md` — Anti-hallucination inspection & verification prompt
- `config/time_windows.yaml` — Single temporal source of truth (`simulated_today_utc: 2026-10-01`, 14-day embargo, `min_slice_posts: 30`)
- `config/seed_channels.txt` — Clean template for real public YouTube channel IDs
- `infra/` — `docker-compose.yml` (`pgvector/pgvector:pg16`, `edoburu/pgbouncer:latest`, `redis:7-alpine`, `nginx:alpine`), `pgbouncer.ini`, `userlist.txt`, `nginx.conf`, `db/init.sql`
- `ml/harvest_youtube.py` — Quota-safe YouTube Data API v3 batch harvester, salted-SHA256 anonymizer, 30-day TTL purge, and deterministic `--smoke-seed`
- `tests/` — 11 automated tests across `test_unit_day1.py`, `test_zero_leakage.py`, `test_anonymization.py`, and `test_future_perturbation.py`
- `docs/` — `architecture.md` and `sources.md` (strictly verified primary URLs)
