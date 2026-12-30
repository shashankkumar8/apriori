import replay from "../../../reports/fair_replay.json";
import React, { useState } from "react";
import { Bars, ForecastChart, useLab } from "../components/LabCharts";

const PORTFOLIO_LABELS: Record<string, string> = {
  blend: "Gamma expected-views blend",
  cvar_duan: "CVaR MILP + Duan (1983) smearing",
  mean_only_duan: "Mean-only MILP + Duan smearing",
  cvar_median: "CVaR MILP (median only, uncorrected)",
  recent_average: "Buy by recent 5-post average",
  biggest_creators: "Greedy biggest creators (subscribers)",
};

const PORTFOLIO_ORDER = [
  "blend",
  "mean_only_duan",
  "cvar_duan",
  "cvar_median",
  "recent_average",
  "biggest_creators",
];

export const LabPage: React.FC<{ onNavigate: (p: string) => void }> = ({ onNavigate }) => {
  const { lab, failed } = useLab();
  const [who, setWho] = useState(0);
  const [reveal, setReveal] = useState(false);
  const [dark, setDark] = useState(() => document.documentElement.dataset.theme === "dark");

  const toggleTheme = () => {
    const next = !dark;
    setDark(next);
    document.documentElement.dataset.theme = next ? "dark" : "light";
  };

  if (failed) {
    return (
      <main className="lab">
        <p className="card">
          Evidence file missing. Run <code>python -m ml.lab.eval_live_corpus</code> to generate{" "}
          <code>frontend/public/lab_results.json</code> from the live 2026 Postgres corpus.
        </p>
      </main>
    );
  }
  if (!lab) {
    return (
      <main className="lab">
        <p className="mono" style={{ fontSize: 12, color: "var(--ink-muted)" }}>
          Loading real 2026 evaluation evidence…
        </p>
      </main>
    );
  }

  const ex = lab.examples[who] || lab.examples[0];
  const g = lab.gain_vs_best_simple;
  const duanFactors = lab.portfolio.duan_smearing_factors_cal || {};
  const portfolioKeys = PORTFOLIO_ORDER.filter((k) => k in lab.portfolio.total_real_views);
  const bestPortfolioKey = portfolioKeys.reduce(
    (best, k) => (lab.portfolio.total_real_views[k] > lab.portfolio.total_real_views[best] ? k : best),
    portfolioKeys[0]
  );
  const hits = ex ? ex.posts.filter((p) => p.actual >= p.low && p.actual <= p.high).length : 0;

  return (
    <div className="lab-shell">
      <main className="lab">
        <div className="lab-header">
          <div>
            <div className="section-label">Evidence Lab / Retrospective replay</div>
            <h1>Tested on unseen 2026 YouTube uploads</h1>
            <p className="lab-lead">
              {lab.data.videos.toLocaleString("en-IN")} real public posts across{" "}
              {lab.data.creators.toLocaleString("en-IN")} anonymized creators ({lab.data.source}).
              Trained chronologically through {lab.data.train_until || "train split"}, graded strictly on{" "}
              {lab.data.test.toLocaleString("en-IN")} later unseen posts from {lab.data.test_from || "test split"}.{" "}
              Counts are cumulative at collection. Historical values may include later activity. Prices are simulated.
            </p>
          </div>
          <div className="lab-nav-actions">
            <button className="btn" onClick={toggleTheme}>
              {dark ? "Light Paper" : "Dark Telemetry"}
            </button>
            <button className="btn" onClick={() => onNavigate("/")}>Home</button>
            <button className="btn" onClick={() => onNavigate("/trust")}>Trust Center</button>
            <button className="btn btn-primary" onClick={() => onNavigate("/plan")}>Open Planner</button>
          </div>
        </div>
        <section className="card" style={{padding: 24, marginBlock: 20}}>
          <h2>How old were the posts when measured?</h2>
          <p>11,760 held-out uploads, one snapshot per post. The 14-day history embargo does not make these day-14 forecasts. Older uploads had more time to accumulate views.</p>
          <div style={{overflowX:"auto"}}><table><thead><tr><th>Age at measurement</th><th>Posts</th><th>Log MAE ↓</th><th>80% interval coverage</th></tr></thead>
          <tbody>{[["Under 14 days","2,477","1.679","81.3%"],["14 to under 15 days","160","1.554","91.3%"],["15 to under 30 days","2,422","1.416","84.7%"],["30 days or more","6,701","1.120","84.1%"]].map(row=><tr key={row[0]}>{row.map(v=><td key={v}>{v}</td>)}</tr>)}</tbody></table></div>
          <p>Lower log error is better. Age groups also differ in creator mix and upload date. Reproduce with python -m scripts.retrain.</p>
          <h2>Which forecasts earned more views?</h2>
          <p>One post per creator, INR 10 lakh per month, 30% cap per creator.
            October to December 15. Each pick earns its creator's monthly mean views.
            Prices and follower ranks use snapshot data. Higher totals win.</p>
          <div style={{overflowX: "auto"}}>
            <table style={{width:"100%", lineHeight:2, textAlign:"left"}}>
              <thead><tr><th>Fee basis</th>{["Intel","Recent five","Format median","Followers"].map(name =>
                <th key={name}>{name}</th>)}</tr></thead>
              <tbody>{["linear","sublinear","cpm"].map(regime => <tr key={regime}>
                <th>{regime.toUpperCase()}</th>
                {["Intel","Recent five","Format median","Followers"].map(name =>
                  <td key={name}>{replay.markets.filter(row => row.method === name && row.regime === regime)
                    .reduce((sum,row) => sum + row.views,0).toLocaleString("en-IN")}</td>)}
              </tr>)}</tbody>
            </table>
          </div>
          <p>Intel leads on CPM. Recent five leads on linear pricing. The format median narrowly leads on sublinear pricing.</p>
          <p>Planner Intel log-MAE {replay.errors.Intel} across {replay.n} posts. The experiments below use separate model variants.</p>
        </section>


        <section className="lab-kpis">
          <div className="card">
            <div className="section-label">Train / Cal / Test</div>
            <div className="lab-kpi-val">
              {lab.data.train.toLocaleString("en-IN")} / {lab.data.cal.toLocaleString("en-IN")} /{" "}
              {lab.data.test.toLocaleString("en-IN")}
            </div>
            <div className="lab-kpi-sub">14-day maturation embargo enforced</div>
          </div>
          <div className="card">
            <div className="section-label">Best Model (Selected on Cal)</div>
            <div className="lab-kpi-val" style={{ fontSize: 17 }}>{lab.chosen_model}</div>
            <div className="lab-kpi-sub">
              {g.pct >= 0 ? "+" : ""}
              {g.pct.toFixed(2)}% vs {g.baseline} (95% CI [{g.ci95[0]}, {g.ci95[1]}])
            </div>
          </div>
          <div className="card">
            <div className="section-label">Duan (1983) Smearing (Cal Only)</div>
            <div className="lab-kpi-val" style={{ fontSize: 17 }}>
              {Object.entries(duanFactors)
                .map(([k, v]) => `${k === "__global__" ? "global" : k}: ${v.toFixed(2)}x`)
                .join(" · ") || "—"}
            </div>
            <div className="lab-kpi-sub">Retransforms log-median to expected linear views</div>
          </div>
        </section>

        {ex && (
          <section className="card lab-section">
            <div className="section-label">Section 1 · Forecast, Then Reality</div>
            <h2>Per-creator 80% range vs. actual unseen views</h2>
            <div className="pick">
              {lab.examples.map((e, i) => (
                <button
                  key={e.creator}
                  className={`btn btn-sm ${i === who ? "btn-primary" : ""}`}
                  aria-pressed={i === who}
                  onClick={() => {
                    setWho(i);
                    setReveal(false);
                  }}
                >
                  {e.creator}
                </button>
              ))}
              <button className="btn btn-sm btn-ok" onClick={() => setReveal(!reveal)}>
                {reveal ? "Hide real views" : "Reveal real views"}
              </button>
            </div>
            <ForecastChart posts={ex.posts} reveal={reveal} />
            <p className="lab-note">
              Vertical bars show the calibrated 80% interval, dark ticks mark the median estimate, and dots mark real
              unseen views.
              {reveal && (
                <strong>
                  {" "}
                  {hits} of {ex.posts.length} posts landed inside the 80% range.
                </strong>
              )}
            </p>
          </section>
        )}

        <section className="card lab-section">
          <div className="section-label">Section 2 · Model Ablation & Rolling Origin</div>
          <h2>Does learning beat simple trailing baselines?</h2>
          <p className="lab-note">
            Log-MAE on unseen test uploads (lower is better). The calibration-selected model is{" "}
            <strong>
              {g.pct >= 0 ? `${g.pct.toFixed(2)}% better` : `${Math.abs(g.pct).toFixed(2)}% behind`}
            </strong>{" "}
            than the strongest simple rule ({g.baseline}), creator-clustered 95% CI [{g.ci95[0]}, {g.ci95[1]}].
          </p>
          <Bars
            format={(v) => v.toFixed(4)}
            rows={lab.ablation.map((a) => ({
              label: a.model,
              value: a.log_mae,
              mark: a.model === lab.chosen_model,
              tone: a.model === lab.chosen_model ? "ok" : "default",
            }))}
          />
          {lab.llm_baseline?.status === "COMPLETED" && (
            <p className="lab-note" style={{ marginTop: 10 }}>
              <strong>Zero-shot LLM baseline (COMPLETED):</strong>{" "}
              {lab.llm_baseline.model} on n={lab.llm_baseline.n} stratified unseen test posts scored Log-MAE{" "}
              <span className="mono">{lab.llm_baseline.log_mae}</span>
              {lab.llm_baseline.lift_direction_accuracy != null
                ? ` (${(lab.llm_baseline.lift_direction_accuracy * 100).toFixed(1)}% lift-dir)`
                : ""}{" "}
              vs. planner Intel on the same uploads at <span className="mono">{replay.paired.Intel}</span>.
            </p>
          )}
          {lab.rolling_origin.length > 0 && (
            <div className="ledger-wrap" style={{ marginTop: 16 }}>
              <table className="ledger-table">
                <thead>
                  <tr>
                    <th>Test window from</th>
                    <th className="num-right">Posts (n)</th>
                    <th className="num-right">Model Log-MAE</th>
                    <th className="num-right">Recent 5 Median</th>
                    <th className="num-right">Recent 5 Mean</th>
                  </tr>
                </thead>
                <tbody>
                  {lab.rolling_origin.map((f) => (
                    <tr key={f.test_from}>
                      <td className="mono">{f.test_from}</td>
                      <td className="num-right mono">{f.n.toLocaleString("en-IN")}</td>
                      <td className="num-right mono"><strong>{f.model.toFixed(4)}</strong></td>
                      <td className="num-right mono">{f.recent_median.toFixed(4)}</td>
                      <td className="num-right mono">{f.recent_average.toFixed(4)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="card lab-section">
          <div className="section-label">Section 3 · Conformal Calibration Trio</div>
          <h2>Is an 80% prediction interval really 80%?</h2>
          <Bars
            format={(v) => `${(v * 100).toFixed(1)}%`}
            rows={Object.entries(lab.calibration).map(([label, c]) => ({
              label: `${label} (median width ${c.median_width_ratio}x)`,
              value: c.coverage,
              tone: Math.abs(c.coverage - 0.8) <= 0.03 ? "ok" : "warn",
            }))}
          />
          <p className="lab-note">
            Target coverage is 80.0%. Delayed Adaptive Conformal (Gibbs & Candès 2021) updates its miscoverage rate
            only after each post clears the 14-day maturation embargo.
          </p>
          {lab.delay_to_memory_diagnostic && (
            <div
              className="mono"
              style={{
                marginTop: 10,
                padding: "10px 12px",
                background: "var(--bg-paper)",
                border: "1px solid var(--border-hairline)",
                borderRadius: 3,
                fontSize: 11.5,
              }}
            >
              <strong>Delay-to-Memory Diagnostic (arXiv:2609.07251):</strong>{" "}
              AR(1) φ={lab.delay_to_memory_diagnostic.ar1_phi} · Memory L={lab.delay_to_memory_diagnostic.memory_length_L_days}d ·{" "}
              Ratio r=τ/L={lab.delay_to_memory_diagnostic.delay_to_memory_r} ({lab.delay_to_memory_diagnostic.recommended_calibration})
              {lab.tau_daci_summary && (
                <>
                  {" "}· Phase-Decomposed τ-DACI coverage={(lab.tau_daci_summary.empirical_coverage * 100).toFixed(1)}%
                </>
              )}
            </div>
          )}
        </section>

        <section className="card lab-section">
          <div className="section-label">Section 4 · Portfolio Optimization & Duan (1983) Retransformation</div>
          <h2>Total realized views across {lab.portfolio.windows} fortnights</h2>
          <p className="lab-note">
            Exponentiating a log-median underestimates expected linear views due to Jensen’s inequality on right-skewed
            video distributions. Duan (1983) non-parametric smearing estimates the multiplicative mean correction{" "}
            <strong>strictly on the calibration split</strong> before running Rockafellar–Uryasev CVaR optimization.
            Highest realized strategy on unseen test fortnights:{" "}
            <strong>{PORTFOLIO_LABELS[bestPortfolioKey] || bestPortfolioKey}</strong>.
          </p>
          <Bars
            format={(v) => `${(v / 1e6).toFixed(2)}M`}
            rows={portfolioKeys.map((k) => ({
              label: PORTFOLIO_LABELS[k] || k,
              value: lab.portfolio.total_real_views[k],
              mark: k === "cvar_duan" || k === bestPortfolioKey,
              tone: k === bestPortfolioKey ? "ok" : k === "cvar_median" ? "warn" : "default",
            }))}
          />
          {lab.portfolio.worst_window_views && (
            <div className="ledger-wrap" style={{ marginTop: 14 }}>
              <table className="ledger-table">
                <thead>
                  <tr>
                    <th>Portfolio strategy</th>
                    <th className="num-right">Total real views</th>
                    <th className="num-right">Worst fortnight views</th>
                  </tr>
                </thead>
                <tbody>
                  {portfolioKeys.map((k) => (
                    <tr key={k}>
                      <td>{PORTFOLIO_LABELS[k] || k}</td>
                      <td className="num-right mono">
                        {lab.portfolio.total_real_views[k].toLocaleString("en-IN")}
                      </td>
                      <td className="num-right mono">
                        {(lab.portfolio.worst_window_views?.[k] ?? 0).toLocaleString("en-IN")}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="card lab-section lab-fail">
          <div className="section-label" style={{ color: "var(--accent-warn)" }}>
            Section 5 · Where It Fails (Honest Reporting)
          </div>
          <h2>Empirical-Bayes pilot-post update curve & limitations</h2>
          <p className="lab-note">
            Testing whether correcting a creator’s forecast using their first <em>k</em> pilot uploads improves
            accuracy on later uploads (shrinkage <em>k</em>={lab.pilot.shrinkage_k ?? "—"} across{" "}
            {lab.pilot.creators ?? "—"} creators). Lower Log-MAE is better:
          </p>
          <Bars
            format={(v) => v.toFixed(4)}
            rows={lab.pilot.curve.map((c) => ({
              label: `${c.pilots} pilot post${c.pilots === 1 ? "" : "s"}`,
              value: c.log_mae,
              tone: c.pilots === 0 ? "ok" : "default",
            }))}
          />
          <p className="lab-note" style={{ marginTop: 12 }}>
            Known limitations: Creator fees are simulated from follower/view pricing curves until agency quotes are
            entered; sudden viral breakouts and platform algorithm shifts cannot be predicted solely from prior upload
            history.
          </p>
        </section>
      </main>
    </div>
  );
};
