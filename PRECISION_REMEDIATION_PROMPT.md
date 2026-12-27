# ANTIGRAVITY PRECISION REMEDIATION PROMPT — Fixing Every External Audit Flaw Cleanly

Extract `apriori-precision-remediation-pack.zip` over `C:\Users\LENOVO\Downloads\apriori\` (copying everything inside `apriori-remediation-overlay/` into the root of `apriori/`).

---

## CONTEXT & MISSION
An independent Principal-Engineer audit surfaced **8 real technical & UX defects** across our ML, optimizer, brief parser, and backtest layers. Our live `baf6b34` repo ALREADY fixed the `cal_end` leak, `200/200` Gemini baseline, and pre-CQR calibration — **DO NOT overwrite or lose those `baf6b34` fixes**.

Wire the 4 newly added drop-in modules (`backend/app/portfolio_sim.py`, `backend/app/brief_parser.py`, `ml/next_post_forecast.py`, `ml/backtest_rigor.py`), fix all 8 remaining flaws at the root cause, re-run every ML check & CI gate, and push clean atomic commits to `origin/main`.

---

## THE 8 SURGICAL FIXES TO IMPLEMENT & VERIFY

### Fix 1 — Hypothetical Future Campaign Post Scoring + TreeSHAP Reason Codes + Rising Creators (`ml/influencer_intel.py`)
- Replace `latest_rows = pre_df.groupby(...).tail(1).copy()` in `ml/influencer_intel.py` with `build_hypothetical_campaign_rows(df, cal_end_utc, trend_map, feature_cols)` from `ml/next_post_forecast.py`.
- Compute native LightGBM TreeSHAP (`extract_treeshap_reason_codes(models["q50"], hypo_df, feature_cols, top_k=3)`) and store `reason_codes` (top-3 positive/negative feature drivers) and `is_rising_creator` (bool) inside every row of `ml/artifacts/creator_intel_scores.json`.

### Fix 2 — Real Multi-Agent Tribunal Disagreement + Pilot-Then-Scale Policy (`ml/campaign_auditor.py` & `backend/app/arbiter.py`)
- In `ml/campaign_auditor.py`, rename the auditor's raw ratio shift code from `TREND_VS_AUDIT_SPIKE` to **`ENGAGEMENT_RATIO_SHIFT`**.
- In `backend/app/arbiter.py`, fuse Trend Scout + Influencer Intel + Campaign Auditor and emit `TREND_VS_AUDIT_SPIKE` **ONLY when** `ENGAGEMENT_RATIO_SHIFT` is present **AND** (`trend_state == "Accelerating"` OR `m_trend > 1.03` OR `lift_vs_usual_pct > 5.0`). Otherwise emit a separate non-disagreement caution (`AUDIT_RATIO_REVIEW`).
- Add a concrete **Pilot-Then-Scale threshold** on every `TREND_VS_AUDIT_SPIKE` ruling (`"Start with 1 pilot post valued at q10 floor; scale to 2-3 posts only if post #1 exceeds q50 views and maintains normal comments-per-like ratio"`).

### Fix 3 — Fix Walk-Away Price Binary Search (`backend/app/arbiter.py`)
- In `compute_walk_away_price()`:
  - NEVER start at `lo = float(current_unit_fee)`. Start at `lo = max(1_000.0, min(current_unit_fee * 0.20, 15_000.0))` and `hi = min(budget * max_creator_share, max(current_unit_fee, base_simulated_fee) * 2.5)`.
  - Remove `creator_id` from `pinned_creators` inside the search copy of constraints so pinned creators still get an honest economic walk-away ceiling.
  - Run **10 iterations** (~INR 500 precision). Assert in tests that inflating a quote by `+200%` returns `walk_away_price_inr < unit_fee_inr` and `walk_away_breached == True`.

### Fix 4 — True LLM-to-Structured-Brief + Negation + Multi-Vertical + Shadow-Verified Clarifying Question (`backend/app/schemas.py`, `backend/app/arbiter.py`, `backend/app/main.py`)
- Extend `PlanConstraints` in `backend/app/schemas.py` with:
  - `verticals: list[str] = Field(default_factory=list)` (when non-empty, `arbiter.py` filters `raw["vertical"] in constraints.verticals`).
  - `reserve_rising_slot: bool = False` (when `True`, add a linear MILP constraint requiring `>= 1` selected creator with `is_rising_creator == True` if any exist in the pool).
- Wire `parse_brief_with_llm_fallback` from `backend/app/brief_parser.py` into `POST /api/plan` and `POST /api/plan/reoptimize` (respecting `force_degraded_llm` / Circuit Breaker for offline negation-aware fallback).
- Replace hardcoded `assumption_pills` in `backend/app/main.py` with `generate_shadow_verified_clarifying_pills(...)` so the app **ONLY** asks a question when flipping it changes the MILP slate! Expose `stated_assumptions: list[str]` and `parser_source: str` on `PlanArtifact`.

### Fix 5 — True Monte Carlo Portfolio 80% Range (`backend/app/main.py`)
- Replace naive `sum(package_views_q10)` / `sum(package_views_q90)` in `_generate_plan_sync` with `simulate_portfolio_reach_band(alloc_dicts, n_sims=2000, rho_shared=0.25)` from `backend/app/portfolio_sim.py`.
- Set `total_views_q10 = sim["portfolio_views_q10"]`, `total_views_q50 = sim["portfolio_views_q50"]`, `total_views_q90 = sim["portfolio_views_q90"]`, and expose `portfolio_simulation: dict` on `PlanArtifact`.

### Fix 6 — Honest Check #2 Recent-Average Baselines & Check #4 Greedy Most-Followed + Multi-Post MILP + Bootstrap 95% CIs (`ml/eval_four_checks.py`)
- In Check #2, report **ALL FOUR** comparators on the unseen Oct–Dec test split:
  1. `Influencer Intel`
  2. `Recent 5-Post Mean` & `Recent 5-Post Median` (`compute_recent_average_baselines`)
  3. `All-History Format Median`
  4. `Zero-Shot gemini-2.5-flash (200/200, temperature=0)` (reusing cached `ml/artifacts/llm_baseline_200.json`)
- In Check #4:
  - Replace the Most-Followed knapsack with `greedy_most_followed_allocation(...)` (strictly `current_subscribers DESC` — zero linear-cost tie distortion).
  - Evaluate `Apriori` using the **actual product multi-post MILP (`solve_milp_core`)** over `k in {1,2,3}` (documenting `DIMINISHING_RETURNS` and audit penalties as configurable prior assumptions in `model_card.json`).
  - Add **creator-clustered bootstrap 95% CIs** (`bootstrap_lift_ci_by_creator`, `B=1000`) across all 3 pricing regimes.
- Re-run `python -m ml.influencer_intel && python -m ml.campaign_auditor && python -m ml.eval_four_checks` and report every updated metric honestly verbatim.

### Fix 7 — Surface Upgrades Cleanly in Editorial UI & Scrub Hype Copy (`frontend/` & `docs/`)
- Update `frontend/src/types/apriori.ts`, `AllocationLedger.tsx`, `WorkspacePage.tsx`, and `RightDrawer.tsx`:
  - Show `stated_assumptions` quietly under the verdict and render shadow-verified `assumption_pills` (with `question` + `plan_impact`) ONLY when non-empty.
  - Display top-3 TreeSHAP `reason_codes` inside `Math Proof` lens, a subtle `Rising Creator` tag, and a 1-click `Reserve 1 Rising-Creator Slot` option.
  - Label the portfolio range `"80% Portfolio Band (Monte Carlo, 2,000 draws, rho=0.25)"` and show the `Pilot-Then-Scale` threshold on Tribunal cards.
  - Scrub hype phrasing ("mathematically proves", "Staff-Engineer reliability") from UI copy and docs.

### Fix 8 — Expand Regression Tests, Live Rebuild, Atomic Commits & Push
- Extend `tests/test_precision_remediation.py` to also assert:
  - Walk-Away downward search (`walk_away_price_inr < unit_fee_inr` and `walk_away_breached == True` on `+200%` quote override, even when pinned)
  - True Tribunal Disagreement (`TREND_VS_AUDIT_SPIKE` does NOT fire when `trend_state == 'Steady'` and DOES fire when `Accelerating` + `ENGAGEMENT_RATIO_SHIFT`)
  - Rising-Creator MILP constraint (`reserve_rising_slot=True` guarantees >=1 rising creator selected)
- Run full verification (`ruff check ml/ backend/ tests/`, `pytest -vv tests/` with 0 skipped, `python -m tests.stress_harness`, `cd frontend && npm run typecheck && npm run build`, rebuild 7 Docker containers behind Nginx `:8080`, and live HTTP test the negation + multi-vertical sunscreen brief and `+200%` walk-away breach).
- Commit in clean atomic Conventional Commits and push to `origin/main`.
