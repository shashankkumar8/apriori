# Apriori — 2026 Research Frontier Methods Implemented in Code

Every mathematical upgrade below maps a recent peer-reviewed / 2026 arXiv formulation directly to an empirical failure mode observed during Apriori's evaluation:

## 1. Conformal Robust Satisficing (ConfRS — arXiv:2609.23170, Sept 2026)
* **Problem Solved:** Brand managers rarely speak in quantile confidence levels (`alpha = 0.20`). They ask: *"We need at least 1.5M views to hit break-even ROAS — which creator mix is least fragile if forecasts miss?"*
* **Implementation (`ml/conformal_frontier.py: solve_conformal_robust_satisficing`):** Treats the calibrated Split-CQR downside radius $r_i = \hat{\mu}_i - \hat{q}_{0.10, i}$ as a common robustness scale and solves via bisection + HiGHS MILP for the largest safety margin $k_{\max}$ such that $\sum_i (\hat{\mu}_i - k \cdot r_i) x_i \ge \tau$, reporting Conformal Fragility $f = 1 / (1 + k_{\max})$.

## 2. Reflected Fenchel-Young / Decision-Regret Conformal Certificate (arXiv:2612.30058, Dec 2026)
* **Problem Solved:** Residual-based conformal sets treat every forecast error equally, ignoring whether an error actually flips the optimal creator slate.
* **Implementation (`ml/conformal_frontier.py: calibrate_decision_regret_certificate`):** Applies finite-sample split conformal calibration directly to normalized portfolio Decision Regret scores $s_m = \frac{\langle c_{\text{true}}, w^*(c_{\text{true}}) - w^*(\hat{c})\rangle}{\langle c_{\text{true}}, w^*(c_{\text{true}})\rangle}$ across held-out calibration markets, issuing an auditable $(1 - \alpha)$ upper bound on future campaign regret.

## 3. Phase-Decomposed $\tau$-Delayed Adaptive Conformal Inference ($\tau$-DACI) & Delay-to-Memory Ratio $r = \tau / L$ (arXiv:2609.07251, Sept 2026)
* **Problem Solved:** Under a 14-day view maturation embargo ($\tau = 14$), naive online Adaptive Conformal Inference oscillates and produces overly wide intervals on our `/lab` benchmark.
* **Implementation (`ml/conformal_frontier.py: estimate_delay_to_memory_diagnostic`, `run_tau_daci_phase_decomposed`):** Decomposes delayed ACI into $\tau$ interleaved phase-wise sequences (`phase = t % tau`) updating strictly from matured feedback at $t - \tau$, and computes the residual AR(1) memory scale $L = -1 / \ln(|\hat{\phi}_1|)$ and diagnostic ratio $r = \tau / L$ to determine quantitatively whether delayed adaptation can track drift or if static Mondrian Split-CQR is optimal.

## 4. Mean Retransformation (Duan 1983) + Gamma Expected-Views Blend
* **Problem Solved:** Exponentiating log-medians underestimates arithmetic campaign totals (Jensen's inequality).
* **Implementation:** `ml/lab/duan_cvar.py` (calibration-fit winsorized Duan smearing + Rockafellar-Uryasev CVaR MILP) compared head-to-head against a Gamma-loss expected-views blend inside `ml/lab/eval_live_corpus.py`.
