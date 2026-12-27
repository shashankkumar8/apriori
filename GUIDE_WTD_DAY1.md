# Day 1 Step-by-Step Guide (WTD — What To Do)

Follow these exact steps on Windows (PowerShell + Docker Desktop + Google Antigravity) to finish **Day 1** cleanly with zero guesswork.

---

## Step 0 — Mandatory Admin Check (5 Minutes, Before Dec 31)
Your Unstop listing shows `1 - 4 Members` in the header and `Team Size: 2–4 members` in *Important Information*, while your registration is `1/4`.
- Email or call one of the IIT Guwahati EnCode organizers listed on Unstop today to confirm whether solo entries are allowed, or add 1 teammate before **Dec 31, 2026 (12:00 AM IST)**.

---

## Step 1 — Extract & Open in Google Antigravity (2 Minutes)
1. Extract `apriori-day1-verified.zip` to a clean folder (e.g., `C:\Projects\apriori-day1`).
2. Make sure **Docker Desktop** is running on Windows (whale icon green in system tray).
3. Open the extracted `apriori-day1` folder in **Google Antigravity**.

---

## Step 2 — Run Prompt 1 (Day 1 Build & Verification)
1. Open `PROMPTS/01_ANTIGRAVITY_DAY1_BUILD.md`.
2. Copy its entire contents and paste it into Antigravity chat.
3. Let Antigravity:
   - Create `.venv`, install `requirements.txt`, and freeze `requirements.lock`.
   - Create `.env` from `.env.example` with random hex secrets.
   - Run offline unit tests (`pytest -v tests/test_unit_day1.py`).
   - Boot `postgres`, `pgbouncer`, and `redis` via Docker Compose.
   - Run `python -m ml.harvest_youtube --smoke-seed` (180 anonymized creators x 75 posts = 13,500 rows).
   - Run full Day-1 integration tests (`pytest -v tests/`).
   - Capture real `EXPLAIN (ANALYZE, BUFFERS)` partition-pruning output into `docs/query_plans.md`.

---

## Step 3 — Run Prompt 2 (Inspect & Catch Any Hallucination)
Never trust an AI agent blindly. As soon as Antigravity says "Day 1 is done":
1. Open `PROMPTS/02_INSPECT_AND_AUDIT_ANTIGRAVITY.md`.
2. Paste it into the **same** Antigravity chat (or a fresh chat in the same workspace).
3. Verify every single inspection check passes with raw terminal proof:
   - `docker compose -f infra/docker-compose.yml ps` shows all 3 containers `healthy`.
   - `pytest -v tests/` shows `10 passed` (4 offline unit + 4 zero-leakage + 2 anonymization + 1 future-perturbation = **11 passed**; zero skipped, zero warnings masked).
   - `docs/query_plans.md` shows `posts_2026_q4` is absent (pruned by PostgreSQL).
   - `public.corpus_metadata` shows `post_count = 13500`, `creator_count = 180`, and a real 64-char `dataset_sha256`.
   - `data/frozen_fixture/posts_ledger.parquet` exists on disk.

---

## Step 4 — Swap Smoke Data for Real Public YouTube Posts (Required Before Day 2)
The official Live2.ai problem statement requires training and testing on **real posts with real results** (`smoke_seed` is only for validating Day 1 infrastructure and tests).

1. **Get a free YouTube Data API v3 Key (2 minutes):**
   - Go to [Google Cloud Console](https://console.cloud.google.com/) -> create/select a project.
   - Go to **APIs & Services -> Library** -> search **YouTube Data API v3** -> click **Enable**.
   - Go to **APIs & Services -> Credentials -> Create Credentials -> API Key**.
   - Paste the key into `.env` as `YOUTUBE_API_KEY=...` (never commit `.env`).
2. **Curate ~150–180 Real Public Channels in `config/seed_channels.txt`:**
   - Format: `<vertical>,<UC_channel_id>` across the 5 verticals (`skincare_beauty`, `college_lifestyle`, `tech_gadgets`, `fitness_nutrition`, `food_beverages`).
   - Prefer active public channels with regular uploads in 2026 so each `(vertical, format_type)` test slice has `>= 30` posts.
   - Quota cost: ~725 units total for 180 channels x 75 posts (free tier gives 10,000 units/day).
3. **Run Real Harvest & Re-Verify:**
   ```powershell
   .\.venv\Scripts\Activate.ps1
   python -m ml.harvest_youtube --harvest-youtube --channels-file config/seed_channels.txt
   pytest -v tests/
   ```
   Confirm `public.corpus_metadata` now shows `corpus_source = 'youtube_api_v3'` and all tests still pass.

---

## Step 5 — Git Checkpoint (Lock Day 1)
```powershell
git init
git status   # Confirm .env and .local_blocklist.json are NOT listed!
git add .
git commit -m "Day 1: Postgres16+pgvector, PgBouncer, Redis, ETL, CI gates"
```
Once committed and green, you are 100% ready for **Day 2** (Causal Feature Store + 3 Specialist Agents + Split-CQR/CRC).
