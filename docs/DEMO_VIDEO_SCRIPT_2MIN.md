# Apriori — Shot-by-Shot 2-Minute Demo Video Script (EnCode 2027 Round 1)

**Goal:** One continuous, real-time brand-manager journey (120 seconds, 1080p, crisp mic, zero slide decks) demonstrating Live2.ai's 40% AI-Native UX / 40% Prediction & Reasoning / 20% Execution rubric without cutting away to slides.

---

## Pre-Recording Setup Checklist (5 Minutes Before Recording)
- All 7 Docker containers running (`docker compose -f infra/docker-compose.yml --profile app ps` -> healthy) OR live Render + Vercel URL warm.
- `BUDGET-DEMO-10L` reset to `remaining_inr = 1000000`, clean `brand_memory`, browser zoom at `100%` (`1440x900` viewport), browser console closed, bookmarks bar hidden.
- Pre-copy this exact messy brief to clipboard:
  > `Launching SPF 50 sunscreen for college students. We have 10 lakh budget. We don't want viral stuff — CFO wants a reliable floor and at least 1 rising creator.`

---

## Exact 120-Second Storyboard

| Time | On-Screen Action | Exact Spoken Script (~250 words total) |
| :--- | :--- | :--- |
| **0:00–0:18** | Open `Apriori`. Click **Paste Messy Brief**, paste the sunscreen brief, hit **Parse & Allocate Capital**. Show SSE execution trace + Executive Verdict + stated assumptions + 1 shadow-verified clarifying question. | *"Brand managers commit 10 lakh rupees to creators before knowing if a single post will perform. With Apriori, there are no search filters or dashboards. I paste a messy founder brief — college sunscreen, 10 lakh cap, no viral gamble. Apriori parses the negation, pools both skincare and college creators, solves a linearized MILP in milliseconds, and only asks a clarifying question when a shadow solve proves it would change the slate."* |
| **0:18–0:42** | Hover over the **Monte Carlo 80% Portfolio Band**, scroll the Allocation Ledger (`Apriori Band`, `Walk-Away Price`, provenance tags), flip top-right lens **`Executive` -> `Math Proof`** for 5 seconds to reveal TreeSHAP top-3 drivers & `Rising Creator` tag, then flip back. | *"Every number is tagged with its provenance: real public YouTube data, format-stratified Split-CQR forecasts with zero quantile crossing, or simulated fees. Instead of summing creator bands naively, we run 2,000 correlated Monte Carlo draws for an honest portfolio range, backed by per-creator TreeSHAP reason codes and a reserved rising-creator slot."* |
| **0:42–1:05** | Click top creator's fee inline, type a `+50%` inflated agency quote, click **Apply & Save** -> show **`Walk-Away BREACHED`** & MILP re-solve + **Copy Counter-Offer**. Click the amber **Tribunal** banner -> drawer slides open showing real **Trend vs. Auditor** disagreement + **Pilot-Then-Scale** threshold -> click **Approve 1-Post Pilot** (or **Swap to Runner-Up**). | *"When a talent agency quotes 50% higher on WhatsApp, I edit the fee inline. Apriori immediately flags the Walk-Away Price breach, drafts a counter-offer brief, and re-solves. And where rising category momentum collides with an engagement ratio shift, our Tribunal enforces a 1-post pilot cap with a concrete scale threshold — never accusing anyone of being a bot."* |
| **1:05–1:28** | Press `/` to focus bottom bar, type **`Cut budget to ₹6,00,000`** -> hit Enter -> show instant `Revision Diff` & spend `<= ₹6L`. Type **`Why not CR-019?`** -> show 1-line Shadow-MILP **Swap Receipt Diff**. Click **Undo**. | *"In the CFO meeting, I challenge the plan directly: 'Cut budget to 6 lakh.' Our MILP re-optimizes deterministically with an exact diff. 'Why not CR-019?' runs a live shadow solve showing exact reach loss, floor drop, and displaced creators."* |
| **1:28–1:48** | Click **Fast-Forward 30 Days: Reveal Actuals** -> show real unseen Oct–Dec creator grading + 3-regime Greedy Most-Followed lift & Bootstrap 95% CIs -> close modal. Open **Inspector -> Judge Proof**, click **`Kill LLM (Offline)`** -> show calm amber `DEGRADED_MODE` strip while numbers stay locked. | *"Fast-forwarding 30 days unseals real unseen October-to-December posts — grading our 80% band hit rate and outperforming Most-Followed creators across all three pricing regimes with 95% bootstrap intervals. Even if we kill the LLM completely, Apriori shifts cleanly into DEGRADED_MODE with 100% of forecasting and optimization intact."* |
| **1:48–2:00** | Click **Approve & Boardroom Sign-Off Brief** -> show Sec. 393(1) TDS + 18% GST, ASCI disclosure mandates, promo codes, click **Approve & Lock Capital** -> show signed **HMAC-SHA256 Receipt**. End frame cleanly on signed brief. | *"Approving runs an ACID lock-ordered saga, generating an ASCI and Section 393 tax-ready boardroom brief signed with an HMAC-SHA256 receipt verifiable in our Trust Center. That is Apriori — spend it right before a single rupee leaves the bank."* |
