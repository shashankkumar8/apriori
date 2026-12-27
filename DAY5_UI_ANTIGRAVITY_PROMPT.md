# ANTIGRAVITY DAY 5-7 EXECUTION PROMPT — `Apriori` Principal-Designer Editorial Frontend

Extract `apriori-day5-ui-pack.zip` directly over your existing `apriori/` workspace (copying `frontend/` into the root of `apriori/`).

---

## ROLE & SCOPE (DAYS 5-7 EDITORIAL FRONTEND + LIVE END-TO-END VERIFICATION)
Act as a Principal Product Designer & Senior Frontend Engineer building and verifying the live **React 18 + Vite + TypeScript** Editorial Living Decision Memo for **`Apriori`** wired 100% to our live Nginx `:8080` backend.

**Strict Scope Rule:** Do **NOT** touch the Python ML core or weaken any backend test. Focus 100% on TypeScript type safety, zero-error production build, visual polish, and live end-to-end verification of every interactive workflow against `http://localhost:8080`.

---

## NON-NEGOTIABLE DESIGN & ANTI-HALLUCINATION GUARDRAILS
1. **Editorial Restraint (Zero AI Slop):**
   - Warm archival paper `#FAF9F6`, crisp `#FFFFFF` cards, `1px solid #E5E4DF` hairlines, `#111111` ink, rectangular 2px-4px buttons, `Instrument Serif` + `Plus Jakarta Sans` + `JetBrains Mono` (`tabular-nums`).
   - Strictly forbidden: purple-to-blue gradients, pill-shaped gradient buttons, Bento grids, emoji headings, em dashes in UI copy, stock photos, placeholder metrics, or dead buttons.
2. **100% Live API Wiring (Zero Mock Fallbacks):**
   - Every single number on screen MUST come from live FastAPI endpoints behind Nginx (`http://localhost:8080/api/...`).
   - Verify zero console errors, zero failed `4xx`/`5xx` requests (outside intentional tamper tests), and zero TypeScript errors (`tsc --noEmit`).
3. **Privacy & Provenance Lint:**
   - Confirm zero raw creator names appear anywhere in the rendered DOM (strictly `CR-001`..`CR-NNN`).
   - Confirm provenance tags (`Trained ML`, `Simulated INR`, `Your Edit`, `Real Public YouTube Posts`) and the `Illustrative Tax Estimate` CA disclaimer render visibly.

---

## STEP-BY-STEP EXECUTION PLAN

### Step 1 — Install Frontend Dependencies & Verify Strict TypeScript + Production Build
```powershell
cd frontend
npm install
npm run typecheck
npm run build
cd ..
```
Confirm `tsc --noEmit` exits `0` and `vite build` emits clean production assets into `frontend/dist/`. Fix any strict TypeScript or Vite bundling issue cleanly.

### Step 2 — Ensure Live Backend Stack Is Running & Start Vite Dev Server
1. Verify all 7 Docker containers are healthy (`docker compose -f infra/docker-compose.yml --profile app ps`).
2. Start `npm run dev` inside `frontend/` (proxying `/api` and `/health` to `http://localhost:8080`).

### Step 3 — Live End-to-End Browser Verification (Every Workflow, Zero Dead Buttons)
Open `http://localhost:5173` (or run Playwright/browser verification against the live dev server) and verify ALL 10 workflows cleanly with zero console errors:
1. **First-Screen Load:** Default college sunscreen INR 10,00,000 brief auto-solves on load; trace strip shows live timings (`Signals / MILP & CQR / Governance / Firewall / SSE`); verdict grid shows Allocated Spend, 80% Apriori Band, CRC Safe Floor, and CFO Cashflow.
2. **Preset & Messy Brief Paste:** Click `Paste Messy Brief`, paste a messy WhatsApp brief, submit, and verify new slate renders cleanly. Switch back to `Sunscreen Launch (INR 10L)`.
3. **Inline Agency Quote Negotiation + Walk-Away Check:** Click a creator's fee inline, type an inflated quote (e.g., `+50%`), click `Apply & Save`, verify the `Brand Playbook Memory` strip updates and MILP re-solves cleanly. Click `Copy Counter-Offer`.
4. **Dual Lens (`Executive` <-> `Math Proof`):** Flip to `Math Proof` and verify inline telemetry (`EB w`, `m_trend`, `gamma`, `MAD_z`, `spon60d`) renders cleanly without layout jitter.
5. **Plain-Language Pushback & Undo:** Press `/` to focus the bottom bar, submit `"Cut budget to ₹6,00,000"`, confirm `Revision Diff (v2)` appears and `allocated_inr <= 600,000`; submit `"Why not CR-019?"` and confirm the inline Swap Receipt Diff card renders; click `Undo (Ctrl+Z)` and confirm clean rollback.
6. **Right Drawer (All 4 Tabs + `Esc`):** Open Inspector, inspect **Tribunal**, run a What-If counterfactual + 1-click **CFO Stress-Test** (`CFO Cuts Budget 40%`), inspect **CFO Tax** (Sec. 393(1) TDS + 18% GST schedule), and inspect **Judge Proof** (verify live `/api/eval-report` metrics load and test `Kill LLM (Offline)` -> calm amber `DEGRADED_MODE` banner appears while numbers stay locked, then click `Restore LLM`). Press `Esc` to close.
7. **Fast-Forward 30 Days Reveal:** Click `Fast-Forward 30 Days: Reveal Actuals`, confirm real unseen Oct-Dec 2026 creator grading and 3-regime Regret Scorecard render cleanly.
8. **Boardroom Sign-Off Brief & CSV Export:** Open `Approve & Boardroom Sign-Off Brief`, verify ASCI disclosure guardrails + Pre-Spend Attribution promo codes (`APRIORI_CRXXX`) + `Export Sanitized CSV` link. (Do not drain `BUDGET-DEMO-10L` permanently, or restore `remaining_inr = 1000000` after testing approval!)
9. **Trust Center (`/trust`) & Legal Routes (`/privacy`, `/terms`):** Navigate to `/trust`, verify live Model Card + 30-day TTL stats load, test `Dry-Run Erasure` (`CR-001`), test `Verify Cryptographic Receipt`, and visit `/privacy` + `/terms` confirming clean navigation back to `/`.
10. **Clean Up Demo State:** Ensure `BUDGET-DEMO-10L` has `remaining_inr = 1000000` and remove any temporary test rows from `brand_memory` if needed so the demo starts crisp.

### Step 4 — Optional Nginx Static Serve Check + Atomic Commits & Push
1. Re-run `npm run build` in `frontend/`, `ruff check ml/ backend/ tests/`, and `pytest -vv tests/` to ensure zero regressions across the full stack.
2. Commit cleanly in 2 focused Conventional Commits and push to `origin main`:
   - `feat(ui): scaffold editorial React/Vite workspace, design system, API client, and SVG favicon` (`frontend/package.json`, `frontend/package-lock.json`, `frontend/tsconfig.json`, `frontend/vite.config.ts`, `frontend/index.html`, `frontend/public/favicon.svg`, `frontend/src/styles/editorial.css`, `frontend/src/types/apriori.ts`, `frontend/src/lib/api.ts`, `frontend/src/main.tsx`, `frontend/src/App.tsx`)
   - `feat(ui): implement Living Decision Memo, Apriori Band ledger, Inspector Drawer, Reveal modal, and Trust/Legal pages` (`frontend/src/components/*.tsx`, `frontend/src/pages/*.tsx`)
3. Print verbatim `npm run typecheck`, `npm run build`, live browser verification checklist (Pass/Fail per workflow), and `git log --oneline -n 5`.
