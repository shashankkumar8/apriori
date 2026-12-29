import React, { useEffect, useState } from "react";
import { fetchEvalReport, formatInr, formatViews, runCounterfactual, runStressTest } from "../lib/api";
import type {
  AgentToggles,
  PlanArtifact,
  SabotageConfig,
  StressTestResponse,
  SwapReceiptDiff,
} from "../types/apriori";

export type DrawerTab = "tribunal" | "counterfactuals" | "cfo_tax" | "judge";

interface RightDrawerProps {
  open: boolean;
  activeTab: DrawerTab;
  onTabChange: (tab: DrawerTab) => void;
  onClose: () => void;
  plan: PlanArtifact;
  onApprovePilot: (creatorId: string) => void;
  onSwapToRunnerUp: (creatorId: string) => void;
  onUpdateGovernanceControls: (toggles: AgentToggles, sabotage: SabotageConfig) => void;
  onOpenRedTeam?: () => void;
}

export const RightDrawer: React.FC<RightDrawerProps> = ({
  open,
  activeTab,
  onTabChange,
  onClose,
  plan,
  onApprovePilot,
  onSwapToRunnerUp,
  onUpdateGovernanceControls,
  onOpenRedTeam,
}) => {
  const [cfCreator, setCfCreator] = useState("CR-019");
  const [cfResult, setCfResult] = useState<SwapReceiptDiff | null>(null);
  const [cfLoading, setCfLoading] = useState(false);

  const [stressRes, setStressRes] = useState<StressTestResponse | null>(null);
  const [stressLoading, setStressLoading] = useState(false);

  const [evalReport, setEvalReport] = useState<Record<string, unknown> | null>(null);

  useEffect(() => {
    if (open && activeTab === "judge" && !evalReport) {
      fetchEvalReport()
        .then(setEvalReport)
        .catch(() => {});
    }
  }, [open, activeTab, evalReport]);

  if (!open) return null;

  const handleRunCf = async (e: React.FormEvent) => {
    e.preventDefault();
    setCfLoading(true);
    try {
      const res = await runCounterfactual(cfCreator.trim().toUpperCase(), plan.constraints, plan.plan_id);
      setCfResult(res);
    } finally {
      setCfLoading(false);
    }
  };

  const handleStress = async (
    scenario: "cfo_cut_40pct" | "top_creator_cancels" | "agency_inflation_20pct"
  ) => {
    setStressLoading(true);
    try {
      const res = await runStressTest(plan.constraints, scenario);
      setStressRes(res);
    } finally {
      setStressLoading(false);
    }
  };

  const toggles = plan.constraints.agent_toggles;
  const sabotage = plan.constraints.sabotage;

  const c2 = (evalReport?.check_2_dual_baselines || {}) as Record<string, Record<string, unknown>>;
  const c3 = (evalReport?.check_3_calibration || {}) as Record<string, unknown>;
  const c4 = ((evalReport?.check_4_policy_backtest as Record<string, unknown> | undefined)?.regimes ||
    {}) as Record<string, Record<string, number>>;

  return (
    <aside className="drawer-panel" aria-label="Decision Inspector Drawer">
      <div className="drawer-header">
        <div>
          <div className="mono" style={{ fontSize: 11, fontWeight: 600 }}>
            DECISION INSPECTOR
          </div>
          <div style={{ fontSize: 11, color: "var(--ink-muted)" }}>
            Press Esc to close · Plan {plan.plan_id} (v{plan.version})
          </div>
        </div>
        <button className="btn btn-sm" onClick={onClose}>
          Close
        </button>
      </div>

      <div className="drawer-tabs">
        <button
          className={`drawer-tab ${activeTab === "tribunal" ? "active" : ""}`}
          onClick={() => onTabChange("tribunal")}
        >
          Tribunal ({plan.tribunal_rulings.length})
        </button>
        <button
          className={`drawer-tab ${activeTab === "counterfactuals" ? "active" : ""}`}
          onClick={() => onTabChange("counterfactuals")}
        >
          What-If
        </button>
        <button
          className={`drawer-tab ${activeTab === "cfo_tax" ? "active" : ""}`}
          onClick={() => onTabChange("cfo_tax")}
        >
          CFO Tax
        </button>
        <button
          className={`drawer-tab ${activeTab === "judge" ? "active" : ""}`}
          onClick={() => onTabChange("judge")}
        >
          Judge Proof
        </button>
      </div>

      <div className="drawer-body">
        {activeTab === "tribunal" && (
          <div>
            <div className="section-label">Agent Disagreement Rulings</div>
            {plan.tribunal_rulings.length === 0 ? (
              <div style={{ fontSize: 12.5, color: "var(--ink-secondary)", padding: "12px 0" }}>
                Zero active agent disagreements on the current roster. All selected creators passed
                Trend Scout, Influencer Intel, and Campaign Auditor checks.
              </div>
            ) : (
              plan.tribunal_rulings.map((r, idx) => (
                <div
                  key={`${r.creator_alias_id}-${r.conflict_code}-${idx}`}
                  style={{
                    border: "1px solid #E2B887",
                    background: "#FFFBF4",
                    borderRadius: 3,
                    padding: 12,
                    marginBottom: 12,
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
                    <span className="mono" style={{ fontWeight: 600 }}>{r.creator_alias_id}</span>
                    <span className="tag tag-override">{r.conflict_code}</span>
                  </div>
                  <div style={{ fontSize: 12, marginBottom: 4 }}>
                    <strong>Trend Scout:</strong> {r.trend_signal}
                  </div>
                  <div style={{ fontSize: 12, marginBottom: 4 }}>
                    <strong>Campaign Auditor:</strong> {r.auditor_signal}
                  </div>
                  <div style={{ fontSize: 12, marginBottom: 6, color: "var(--ink-secondary)" }}>
                    <strong>Arbiter Policy:</strong> {r.arbiter_policy}
                  </div>
                  {r.pilot_scale_threshold && (
                    <div
                      style={{
                        fontSize: 11.5,
                        padding: "6px 8px",
                        marginBottom: 8,
                        background: "var(--bg-surface)",
                        border: "1px solid #E2B887",
                        borderRadius: 2,
                      }}
                    >
                      <strong>Pilot-Then-Scale:</strong> {r.pilot_scale_threshold}
                    </div>
                  )}
                  <div style={{ fontSize: 11.5, color: "var(--ink-muted)", marginBottom: 10 }}>
                    Human check: {r.human_verification_step}
                  </div>
                  <div style={{ display: "flex", gap: 6 }}>
                    <button
                      className="btn btn-sm btn-primary"
                      onClick={() => onApprovePilot(r.creator_alias_id)}
                    >
                      Approve 1-Post Pilot
                    </button>
                    <button
                      className="btn btn-sm"
                      onClick={() => onSwapToRunnerUp(r.creator_alias_id)}
                    >
                      Swap to {r.runner_up_creator_id || "Runner-Up"}
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        )}

        {activeTab === "counterfactuals" && (
          <div>
            <div className="section-label">Shadow-MILP Counterfactual ("Why Not CR-X?")</div>
            <form onSubmit={handleRunCf} style={{ display: "flex", gap: 6, marginBottom: 12 }}>
              <input
                id="counterfactual-creator-input"
                name="creator_alias_id"
                className="text-input mono"
                value={cfCreator}
                onChange={(e) => setCfCreator(e.target.value)}
                placeholder="CR-019"
              />
              <button className="btn btn-primary" type="submit" disabled={cfLoading}>
                {cfLoading ? "Solving..." : "Test Swap"}
              </button>
            </form>

            {cfResult && (
              <div
                style={{
                  border: "1px solid var(--border-hairline)",
                  background: "var(--bg-paper)",
                  padding: 12,
                  borderRadius: 3,
                  marginBottom: 18,
                }}
              >
                <div className="mono" style={{ fontSize: 11, fontWeight: 600, marginBottom: 6 }}>
                  SWAP RECEIPT DIFF ({cfResult.candidate_creator_id})
                </div>
                <div style={{ fontSize: 12.5, marginBottom: 8 }}>{cfResult.summary_line}</div>
                <div className="mono" style={{ fontSize: 11, color: "var(--ink-secondary)" }}>
                  Median Delta: {cfResult.delta_median_views >= 0 ? "+" : ""}
                  {formatViews(cfResult.delta_median_views)} · Floor Delta:{" "}
                  {cfResult.delta_floor_views_pct >= 0 ? "+" : ""}
                  {cfResult.delta_floor_views_pct}% · Spend Delta: {formatInr(cfResult.delta_spend_inr)}
                </div>
              </div>
            )}

            <div className="section-label" style={{ marginTop: 18 }}>
              Pre-Meeting CFO Stress-Tests (Non-Destructive)
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 6, marginBottom: 12 }}>
              <button
                className="btn"
                disabled={stressLoading}
                onClick={() => handleStress("cfo_cut_40pct")}
              >
                Simulate: CFO Cuts Budget 40%
              </button>
              <button
                className="btn"
                disabled={stressLoading}
                onClick={() => handleStress("top_creator_cancels")}
              >
                Simulate: Top Creator Drops Out
              </button>
              <button
                className="btn"
                disabled={stressLoading}
                onClick={() => handleStress("agency_inflation_20pct")}
              >
                Simulate: +20% Agency Quote Inflation
              </button>
            </div>

            {stressRes && (
              <div
                style={{
                  border: "1px solid var(--border-strong)",
                  padding: 12,
                  borderRadius: 3,
                  background: "var(--bg-paper)",
                }}
              >
                <div className="mono" style={{ fontSize: 11, fontWeight: 600 }}>
                  {stressRes.label}
                </div>
                <div className="mono" style={{ fontSize: 12, marginTop: 6 }}>
                  Spend: {formatInr(stressRes.shocked_allocated_inr)} · Median Reach:{" "}
                  {formatViews(stressRes.shocked_expected_views_q50)} ({stressRes.delta_views_pct >= 0 ? "+" : ""}
                  {stressRes.delta_views_pct}%)
                </div>
                <div style={{ fontSize: 11.5, color: "var(--ink-secondary)", marginTop: 4 }}>
                  Surviving slate: {stressRes.creators_backed} creators
                </div>
              </div>
            )}
          </div>
        )}

        {activeTab === "cfo_tax" && (
          <div>
            <div className="section-label">CFO Cashflow View ({plan.cfo_cashflow.fiscal_year})</div>
            <div
              style={{
                padding: 10,
                background: "var(--bg-subtle)",
                border: "1px solid var(--border-hairline)",
                borderRadius: 3,
                fontSize: 11.5,
                marginBottom: 12,
              }}
            >
              {plan.cfo_cashflow.disclaimer}
            </div>

            <table className="ledger-table" style={{ fontSize: 12, marginBottom: 14 }}>
              <tbody>
                <tr>
                  <td>Base Creator Fees (Taxable)</td>
                  <td className="mono num-right">{formatInr(plan.cfo_cashflow.total_base_creator_fees_inr)}</td>
                </tr>
                <tr>
                  <td>+18% GST</td>
                  <td className="mono num-right">{formatInr(plan.cfo_cashflow.total_gst_18_inr)}</td>
                </tr>
                <tr>
                  <td>Gross Invoices</td>
                  <td className="mono num-right">{formatInr(plan.cfo_cashflow.total_gross_invoices_inr)}</td>
                </tr>
                <tr>
                  <td>Less: Sec. 393(1) TDS (Base Only)</td>
                  <td className="mono num-right">-{formatInr(plan.cfo_cashflow.total_tds_payable_govt_inr)}</td>
                </tr>
                <tr>
                  <td>Net Bank Transfer to Creators</td>
                  <td className="mono num-right" style={{ fontWeight: 600 }}>
                    {formatInr(plan.cfo_cashflow.total_net_creator_bank_transfer_inr)}
                  </td>
                </tr>
                <tr>
                  <td>Contingency Reserve ({plan.cfo_cashflow.contingency_reserve_pct}%)</td>
                  <td className="mono num-right">{formatInr(plan.cfo_cashflow.contingency_reserve_inr)}</td>
                </tr>
                <tr>
                  <td><strong>Total CFO Cashflow Requirement</strong></td>
                  <td className="mono num-right">
                    <strong>{formatInr(plan.cfo_cashflow.total_cfo_cashflow_requirement_inr)}</strong>
                  </td>
                </tr>
              </tbody>
            </table>

            <div className="section-label">Per-Creator Tax Schedule</div>
            {plan.cfo_cashflow.line_items.map((item) => (
              <div
                key={item.creator_alias_id}
                style={{
                  borderBottom: "1px solid var(--border-hairline)",
                  padding: "8px 0",
                  fontSize: 11.5,
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between" }} className="mono">
                  <strong>{item.creator_alias_id}</strong>
                  <span>Net {formatInr(item.net_bank_payout_inr)}</span>
                </div>
                <div className="mono" style={{ color: "var(--ink-muted)", fontSize: 10.5 }}>
                  Base {formatInr(item.base_fee_inr)} · GST {formatInr(item.gst_18_inr)} · TDS ({item.tds_rate_pct}%) {formatInr(item.tds_deducted_inr)}
                </div>
              </div>
            ))}
          </div>
        )}

        {activeTab === "judge" && (
          <div>
            <div className="section-label">Live 3-Agent Ablation Switches</div>
            <div style={{ display: "flex", flexDirection: "column", gap: 8, marginBottom: 16 }}>
              {(
                [
                  ["enable_trend_scout", "Agent 1: Trend Scout (Holt-Winters)"],
                  ["enable_influencer_intel", "Agent 2: Influencer Intel (LightGBM + Split-CQR)"],
                  ["enable_campaign_auditor", "Agent 3: Campaign Auditor (MAD + IsoForest)"],
                ] as const
              ).map(([key, label]) => (
                <label
                  key={key}
                  style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12.5, cursor: "pointer" }}
                >
                  <input
                    id={`toggle-${key}`}
                    name={key}
                    type="checkbox"
                    checked={toggles[key]}
                    onChange={(e) =>
                      onUpdateGovernanceControls(
                        { ...toggles, [key]: e.target.checked },
                        { ...sabotage, bypass_cache: true }
                      )
                    }
                  />
                  <span>{label}</span>
                </label>
              ))}
            </div>

            <div className="section-label">Jury Sandboxed Sabotage Mode</div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 6, marginBottom: 16 }}>
              <button
                className={`btn btn-sm ${sabotage.force_degraded_llm ? "btn-warn" : ""}`}
                onClick={() =>
                  onUpdateGovernanceControls(toggles, {
                    ...sabotage,
                    force_degraded_llm: !sabotage.force_degraded_llm,
                    bypass_cache: true,
                  })
                }
              >
                {sabotage.force_degraded_llm ? "Restore LLM" : "Kill LLM (Offline)"}
              </button>
              <button
                className={`btn btn-sm ${sabotage.inject_viral_30x ? "btn-warn" : ""}`}
                onClick={() =>
                  onUpdateGovernanceControls(toggles, {
                    ...sabotage,
                    inject_viral_30x: !sabotage.inject_viral_30x,
                    bypass_cache: true,
                  })
                }
              >
                {sabotage.inject_viral_30x ? "Clear 30x Spike" : "Inject 30x Spike"}
              </button>
              <button
                className={`btn btn-sm ${sabotage.inject_agency_inflation_pct > 0 ? "btn-warn" : ""}`}
                onClick={() =>
                  onUpdateGovernanceControls(toggles, {
                    ...sabotage,
                    inject_agency_inflation_pct: sabotage.inject_agency_inflation_pct > 0 ? 0 : 35,
                    bypass_cache: true,
                  })
                }
              >
                {sabotage.inject_agency_inflation_pct > 0 ? "Reset Quotes" : "+35% Quote Shock"}
              </button>
              <button
                className="btn btn-sm"
                onClick={() =>
                  onUpdateGovernanceControls(toggles, {
                    ...sabotage,
                    bypass_cache: true,
                  })
                }
              >
                Force Cold Re-Solve
              </button>
            </div>

            {onOpenRedTeam && (
              <div style={{ marginBottom: 16 }}>
                <button className="btn btn-primary btn-sm" style={{ width: "100%" }} onClick={onOpenRedTeam}>
                  Run 15s Red-Team Proof
                </button>
              </div>
            )}

            <div className="section-label">Verified 4-Check Benchmark (Live API)</div>
            {!evalReport ? (
              <div className="mono" style={{ fontSize: 11, color: "var(--ink-muted)" }}>
                Loading /api/eval-report...
              </div>
            ) : (
              <div
                className="mono"
                style={{
                  fontSize: 11,
                  background: "var(--bg-paper)",
                  border: "1px solid var(--border-hairline)",
                  padding: 10,
                  borderRadius: 3,
                  lineHeight: 1.7,
                }}
              >
                <div>
                  <strong>Check #2 Log-MAE:</strong> ML {String(c2.influencer_intel?.log_mae)} vs All-Hist Med{" "}
                  {String(c2.baseline_rolling_median?.log_mae)} ({String(c2.baseline_rolling_median?.mae_improvement_pct)}%)
                </div>
                {c2.baseline_recent5_mean && (
                  <div>
                    <strong>Check #2 Recent-5:</strong> Mean {String(c2.baseline_recent5_mean?.log_mae)} · Med{" "}
                    {String(c2.baseline_recent5_median?.log_mae)}
                  </div>
                )}
                <div>
                  <strong>Check #2 Gemini 200:</strong> MAE {String(c2.baseline_zero_shot_llm?.log_mae)} · Dir{" "}
                  {String(c2.influencer_intel?.lift_direction_accuracy)} vs {String(c2.baseline_zero_shot_llm?.lift_direction_accuracy)}
                </div>
                <div>
                  <strong>Check #3 80% Cal:</strong> Cov {String(c3.empirical_coverage)} · Crossing{" "}
                  {String(c3.quantile_crossing_rate)} · MWI {String(c3.mean_winkler_score_log)}
                </div>
                <div>
                  <strong>Check #4 Linear:</strong> +{String(c4.linear_followers?.apriori_lift_vs_most_followed_pct)}% vs Greedy Top-Sub
                  {c4.linear_followers?.apriori_lift_ci95_low_pct !== undefined
                    ? ` (95% CI [${String(c4.linear_followers.apriori_lift_ci95_low_pct)}%, ${String(c4.linear_followers.apriori_lift_ci95_high_pct)}%])`
                    : ""}
                </div>
                <div>
                  <strong>Check #4 Sublinear:</strong> +{String(c4.sublinear_f075?.apriori_lift_vs_most_followed_pct)}% vs Greedy Top-Sub
                  {c4.sublinear_f075?.apriori_lift_ci95_low_pct !== undefined
                    ? ` (95% CI [${String(c4.sublinear_f075.apriori_lift_ci95_low_pct)}%, ${String(c4.sublinear_f075.apriori_lift_ci95_high_pct)}%])`
                    : ""}
                </div>
                <div>
                  <strong>Check #4 Views-CPM:</strong> +{String(c4.views_cpm?.apriori_lift_vs_most_followed_pct)}% vs Greedy Top-Sub
                  {c4.views_cpm?.apriori_lift_ci95_low_pct !== undefined
                    ? ` (95% CI [${String(c4.views_cpm.apriori_lift_ci95_low_pct)}%, ${String(c4.views_cpm.apriori_lift_ci95_high_pct)}%])`
                    : ""}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </aside>
  );
};
