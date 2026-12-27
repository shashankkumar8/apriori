# ANTIGRAVITY PACK 5 — FINAL LAUNCH, CI/CD, 5-PAGE PDF REPORT, LIVE DEPLOY & CLEAN-ROOM SUBMISSION

Extract `apriori-pack5-final-launch.zip` directly over `C:\Users\LENOVO\Downloads\apriori\` (copying everything inside `apriori-pack5-overlay/` into the root of `apriori/`).

---

## MISSION & ZERO-SHORTCUT STANDARD
Execute the **final production launch & submission verification pass** for **`Apriori`** (EnCode 2027 — IIT Guwahati x Live2.ai: *"Spend It Right"*).

**Strict Rules:**
- NEVER fabricate metrics, URLs, or test results. Every number inside the 5-page PDF MUST come programmatically from `ml/artifacts/eval_report.json` built on our real `youtube_api_v3` corpus.
- Ensure BOTH **Pack 4 (Editorial UI)** and **Precision Remediation (all 8 audit fixes)** are already integrated and passing before running final packaging.

---

## STEP-BY-STEP FINAL LAUNCH EXECUTION PLAN

### Step 1 — Install PDF Packaging Tools & Full Codebase Lint / Test Sweep
1. Activate `.venv`, install `reportlab` and `pypdf`, and freeze lockfile:
   ```powershell
   pip install reportlab pypdf
   pip freeze > requirements.lock
   ```
2. Run the complete verification sweep (zero failures, zero skips):
   ```powershell
   ruff check ml/ backend/ tests/ scripts/
   pytest -vv tests/
   python -m tests.stress_harness
   cd frontend && npm run typecheck && npm run build && cd ..
   ```
   Confirm `0` Ruff errors, `0` failed / `0` skipped pytest gates, `4/4` stress scenarios PASS, and clean Vite production build.

### Step 2 — Generate & Visually Audit the Strict 5-Page Technical Report PDF
1. Run:
   ```powershell
   python scripts/build_technical_report.py
   ```
   Confirm it exits `0` and asserts **strictly 5 pages** (`deliverables/Apriori_EnCode2027_Technical_Report.pdf`).
2. Extract text from all 5 pages and verify:
   - Every Check #1–#4 number matches `ml/artifacts/eval_report.json` verbatim (including Recent-5-Post baselines, 200/200 Gemini, 0.0% quantile crossing, Greedy Most-Followed lift, and Bootstrap 95% CIs).
   - Zero `N/A` values on implemented checks, zero raw creator names from `.local_blocklist.json`, and zero hype phrasing ("mathematically proves", "Staff-Engineer reliability").
   - If any table wraps awkwardly or overflows onto page 6, tune spacing/column widths cleanly in `scripts/build_technical_report.py` until all 5 pages look crisp and balanced.

### Step 3 — Validate Kubernetes Manifests, Docker Stack & Mobile Viewport
1. Validate `k8s/` manifests cleanly (via local `kubeconform` or `docker run --rm -v "${PWD}/k8s:/k8s" ghcr.io/yannh/kubeconform:latest -strict -summary /k8s`).
2. Rebuild and verify all 7 Docker containers (`docker compose -f infra/docker-compose.yml --profile app up -d --build && docker compose -f infra/docker-compose.yml --profile app ps`).
3. Verify the frontend on both desktop (`1440x900`) and mobile phone (`390x844`) viewports with zero horizontal overflow, zero console errors, and live Nginx `:8080` API responses.

### Step 4 — Clean-Room Submission Audit & Archive Build
1. Run dry-run audit first:
   ```powershell
   python scripts/package_submission.py --dry-run
   ```
   Fix any flagged issue immediately (never use `--allow-smoke` for final submission!).
2. Build the final submission archive:
   ```powershell
   python scripts/package_submission.py
   ```
   Confirm `deliverables/Apriori_EnCode2027_Submission.zip` builds cleanly with zero `.env`, zero `.local_blocklist.json`, zero `seed_channels.txt`, zero `AIza` keys, and zero raw creator names.

### Step 5 — Atomic Final Commits, Push to GitHub & Live Cloud Deploy Checklist
1. Commit Pack 5 files cleanly in 2 Conventional Commits and push to `origin/main`:
   - `ci(deploy): add GitHub Actions CI, kubeconform K8s manifests, Render blueprint, and Vercel SPA config`
     (`.github/workflows/ci.yml`, `k8s/*.yaml`, `render.yaml`, `frontend/vercel.json`, `infra/docker-compose.scale.yml`)
   - `docs(release): add automated 5-page PDF report builder, submission auditor, demo script, and finale playbook`
     (`scripts/__init__.py`, `scripts/build_technical_report.py`, `scripts/package_submission.py`, `docs/DEMO_VIDEO_SCRIPT_2MIN.md`, `docs/ROUND2_FINALE_PLAYBOOK.md`, `deliverables/Apriori_EnCode2027_Technical_Report.pdf`)
2. Verify `git push origin main` succeeds and GitHub Actions CI turns green.
3. Print the final clean-room submission checklist showing:
   - Exact `pytest` count (`0 failed, 0 skipped`), `ruff` = `0`, `npm run build` = `0`, `kubeconform` = `0`
   - Exact PDF page count (`5`) and size
   - Exact submission ZIP path & size
   - Exact live Render + Vercel deployment URLs (once connected in Render/Vercel dashboard: remember to update `frontend/vercel.json` destination URL if your Render service name differs from `apriori-api.onrender.com`).
