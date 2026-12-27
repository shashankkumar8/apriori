# ANTIGRAVITY DAY 2 & DAY 3 EXECUTION PROMPT — `Apriori` ML Core & 4 Mandatory Checks

Extract `apriori-day2-day3-ml-pack.zip` directly over your existing `apriori/` Day-1 workspace (merging `pyproject.toml`, `requirements-ml.txt`, `ml/`, and `tests/`).

---

## ROLE & SCOPE (DAY 1 WRAP-UP + DAYS 2-3 ML CORE ONLY)
Act as a Staff ML Engineer executing **Day 1 cleanup + Days 2-3 (Causal Feature Store, 3 Specialist Agents, Custom Split-CQR/CRC, and All 4 Mandatory Live2.ai Validation Checks)** for **`Apriori`**.

**Strict Scope Rule:** Do **NOT** jump ahead to Day 4 FastAPI/Saga or Day 5 React UI until every Day 2-3 ML and 4-Check gate below passes with real verbatim metrics.

---

## HARD ANTI-HALLUCINATION GUARDRAILS
1. **Real Public Data Mandatory for Final Benchmark:**
   - Before running final Check #1-#4 metrics for the 5-page report, verify `public.corpus_metadata.corpus_source`.
   - If `YOUTUBE_API_KEY` and `config/seed_channels.txt` are populated, run `--harvest-youtube` first so all metrics are computed on real YouTube posts (`corpus_source = 'youtube_api_v3'`).
   - If still on `smoke_seed`, you may run the pipeline to verify end-to-end code correctness, **but explicitly stamp `is_smoke_seed_only: true` in the summary and remind me to swap to real YouTube posts before freezing the PDF.**
2. **Never Fake LLM Baseline Numbers (Check #2):**
   - If `LLM_API_KEY` is set in `.env`, run the real `temperature=0` LLM baseline across 200 stratified test posts and save exact prompt + raw responses to `ml/artifacts/llm_baseline_200.json`.
   - If `LLM_API_KEY` is unset, mark Check #2 LLM baseline as `PENDING_LLM_API_KEY` cleanly — **never invent or estimate LLM numbers.**
3. **Database-Enforced Anti-Leakage:**
   - `ml/feature_store.py`, `ml/trend_scout.py`, `ml/influencer_intel.py`, and `ml/campaign_auditor.py` MUST connect strictly via `DB_ML_RO_DSN` (`apriori_ml_ro`, physically blocked from `audit_leaky`).
   - Only `ml/eval_four_checks.py` may read `audit_leaky.leaky_audit_only` via `DB_APP_DSN` for Check #1's explicit leakage ablation and Check #4's Most-Followed baseline + 3-regime simulated pricing.
4. **Zero Quantile Crossing & Non-Accusatory Copy:**
   - Assert `0.0%` quantile crossing (`q10 <= q50 <= q90`) after Chernozhukov rearrangement.
   - Assert zero banned accusatory words (`fake`, `bot`, `fraud`, `scam`) in all Campaign Auditor outputs.

---

## STEP-BY-STEP EXECUTION PLAN

### Step 1 — Close Day 1 Lint & Upgrade `harvest_youtube.py`
1. Install ML dependencies into `.venv`:
   ```powershell
   pip install -r requirements-ml.txt
   pip freeze > requirements.lock
   ```
2. Run `ruff check --fix ml/ tests/` and resolve any remaining lint findings in Day-1 files so `ruff check ml/ tests/` exits `0`.
3. Upgrade `ml/harvest_youtube.py` to also accept `<vertical>,@handle` in `config/seed_channels.txt` (via 1-unit `channels.list(forHandle=...)`, zero `search.list` calls) and paginate uploads back to `train_start_utc` (`2026-01-01`, capped at `200` posts/channel).
4. If `.env` has a valid `YOUTUBE_API_KEY` and `config/seed_channels.txt` has real public channels, run:
   ```powershell
   python -m ml.harvest_youtube --harvest-youtube --channels-file config/seed_channels.txt
   ```
   Otherwise keep `smoke_seed` temporarily to verify the full Day 2-3 ML pipeline end-to-end.

### Step 2 — Run Offline Conformal & ML Unit Tests First
```powershell
pytest -vv tests/test_ml_core.py -k "not artifact"
```
Confirm 100% pass on Split-CQR, Chernozhukov 0.0% crossing, CRC budget-shortfall bound, Empirical-Bayes shrinkage, and Auditor copy-ethics lint.

### Step 3 — Run Point-in-Time Feature Store & Train All 3 Specialist Agents
Execute in order and inspect real console outputs:
```powershell
python -m ml.feature_store
python -m ml.trend_scout
python -m ml.influencer_intel
python -m ml.campaign_auditor
```
Verify:
- `ml/artifacts/feature_snapshots.parquet` generated strictly via `DB_ML_RO_DSN` (`published_at <= cutoff - 14d`).
- `ml/artifacts/trend_signals.json` contains weekly Holt-Winters forecasts and `Accelerating | Steady | Peaking` states per subtopic.
- `ml/artifacts/influencer_intel_bundle.pkl` + `ml/artifacts/model_manifest.json` saved with `model_artifact_sha256`, `0.0%` quantile crossing, Split-CQR `q_hat`, CRC `eta`, and SPO leverage-weighting ablation.
- `ml/artifacts/auditor_signals.json` contains non-accusatory `Consistent Pattern | Verification Suggested | Brand-Fit Caution` states, MAD Z-scores, `sponsor_density_60d`, creative-fit alignment, and ASCI/restricted flags.

### Step 4 — Execute All 4 Mandatory Live2.ai Checks & Freeze Reports
```powershell
python -m ml.eval_four_checks
```
Verify generated artifacts:
- `ml/artifacts/eval_report.json` (Checks #1-#4, 3-regime ₹10L Decision Regret backtest, MWI, PFVA, `WCovGap` with `MIN_SLICE_POSTS = 30`).
- `ml/artifacts/model_card.json` (structured Google-style Model Card consumed by `/trust`).

### Step 5 — Full CI Gate Audit & Report Back
Run:
```powershell
ruff check ml/ tests/
pytest -vv tests/
```
Report verbatim:
1. `corpus_source` (`youtube_api_v3` vs `smoke_seed`) and `dataset_sha256`.
2. Check #1-#4 exact metrics from `ml/artifacts/eval_report.json` (including worst-calibrated slice and honest failure observations).
3. Exact `pytest -vv tests/` and `ruff check ml/ tests/` pass results.
4. Commit cleanly to git once all checks exit `0`.
