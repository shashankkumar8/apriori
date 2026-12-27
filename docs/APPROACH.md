# Approach

## The real problem
A brand manager commits a fee before any result exists, then faces two questions no directory answers:
"what is the most this post is worth?" and "was the forecast any good?"

| Gap | What Apriori does |
|---|---|
| Point guesses | Low, middle, high range, tested on later posts |
| Per-creator ranges added up into a campaign range | Monte Carlo campaign band with shared topic shocks |
| No negotiation limit | Walk-away price and counter-offer |
| Forms and filters | One sentence; a question only if the answer changes the plan |
| Tool is forgotten after launch | Saved campaigns, actual-vs-forecast record, calendar reminder |

## Method
1. Features use only matured posts published before each post; test and planning rows stop at calibration end.
2. LightGBM quantiles of lift against the creator's usual, shrunk for thin history, then conformal calibration last.
3. Forecasts are for a planning row dated "today", not a re-scored old post.
4. Integer program picks 1 to 3 posts per creator under budget and exposure limits.
5. A trend-versus-audit conflict (rising topic, unusual ratios) caps the creator at one trial post.

## Research this builds on
- Romano, Patterson, Candès, *Conformalized Quantile Regression*, NeurIPS 2019.
- Chernozhukov, Fernández-Val, Galichon, *Quantile and Probability Curves Without Crossing*, Econometrica 2010.
- Angelopoulos et al., *Conformal Risk Control*, ICLR 2024.
- Elmachtoub, Grigas, *Smart "Predict, then Optimize"*, Management Science 2022. We use the two-stage form.
- López-Dawn, Giovanidis, budgeted influencer marketing with Frank-Wolfe, arXiv 2212.05280.

No winning projects from earlier EnCode editions were found publicly, so none are compared.

## Test cases (automated in `tests/`)
Future views multiplied by a million; inflated quote; campaign band vs summed quantiles; "no viral" and
"viral nahi"; 10L, 1 crore, 50k, ₹6,00,000, Rs. 250000; budgets of 0, ₹1,000 and ₹50 crore; creator IDs not read as money.

## Limits
- Creator fees are simulated until a real quote is entered.
- Posts are treated as sponsored using keyword cues; paid placements may be missed.
- The campaign band assumes a within-topic correlation of 0.25. It is an assumption, not an estimate.
- Diminishing returns (1.00, 1.85, 2.55) and audit discounts are chosen, not learned.
- Conformal coverage assumes later posts behave like calibration posts; drift can break it.
- The quote checker's ceiling is for that creator alone, holding other fees fixed.
- The campaign journal lives in one browser.
- YouTube allows custom channel metrics only after accepting its derived-metrics policy amendment:
  accept it for your API project before publishing.
