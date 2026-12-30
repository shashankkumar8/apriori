import {handoff} from "../lib/handoff";
import React, { useEffect, useRef, useState } from "react";
import { ActionLoopPanel } from "../components/ActionLoopPanel";
import { AllocationLedger } from "../components/AllocationLedger";
import { BoardroomBriefModal } from "../components/BoardroomBriefModal";
import { BriefIntake } from "../components/BriefIntake";
import { DealDesk } from "../components/DealDesk";
import { OutcomeRevealModal } from "../components/OutcomeRevealModal";
import { RedTeamModal } from "../components/RedTeamModal";
import { DrawerTab, RightDrawer } from "../components/RightDrawer";
import { SatisficingBar } from "../components/SatisficingBar";
import { SpendSplit } from "../components/SpendSplit";
import {
  createPlan,
  DEFAULT_CONSTRAINTS,
  fetchBrandMemory,
  formatInr,
  formatViews,
  isAbortError,
  reoptimizePlan,
  revealOutcomes,
  saveBrandMemory,
  subscribeTraceStream,
  undoPlan,
} from "../lib/api";
import type {
  AgentToggles,
  BrandMemoryItem,
  PlanArtifact,
  PlanConstraints,
  RevealOutcomesResponse,
  RiskPosture,
  SabotageConfig,
  SwapReceiptDiff,
  TraceEvent,
} from "../types/apriori";

interface WorkspacePageProps {
  lens: "executive" | "math";
  drawerOpen: boolean;
  onDrawerOpenChange: (open: boolean) => void;
  onPlanStateSync: (meta: {
    budgetInr: number;
    vertical: string | null;
    mode: "LIVE" | "REPLAY" | "DEGRADED_MODE";
    conflictCount: number;
  }) => void;
  onNavigate: (path: string) => void;
}

export const WorkspacePage: React.FC<WorkspacePageProps> = ({
  lens,
  drawerOpen,
  onDrawerOpenChange,
  onPlanStateSync,
  onNavigate,
}) => {
  const [plan, setPlan] = useState<PlanArtifact | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [cacheTag, setCacheTag] = useState<string>("MISS");
  const [traceEvents, setTraceEvents] = useState<TraceEvent[]>([]);
  const [brandMemory, setBrandMemory] = useState<BrandMemoryItem[]>([]);

  const [drawerTab, setDrawerTab] = useState<DrawerTab>("tribunal");
  const [prior, setPrior] = useState<PlanArtifact | null>(null);
  const [pushbackText, setPushbackText] = useState("");
  const [inlineCounterfactual, setInlineCounterfactual] = useState<SwapReceiptDiff | null>(null);

  const [revealData, setRevealData] = useState<RevealOutcomesResponse | null>(null);
  const [briefModalOpen, setBriefModalOpen] = useState(false);
  const [redTeamOpen, setRedTeamOpen] = useState(false);
  const [railTab, setRailTab] = useState<"quant" | "governance">("quant");
  const [dataSource, setDataSource] = useState<string | null>(null);

  const pushbackInputRef = useRef<HTMLInputElement>(null);
  const [backup, setBackup] = useState<PlanConstraints | null>(() => {
    try { return JSON.parse(sessionStorage.getItem("apriori.recovery") || "null"); } catch { return null; }
  });
  const startedRef = useRef(false);

  const refreshMemory = () => {
    fetchBrandMemory()
      .then(setBrandMemory)
      .catch(() => {});
  };

  const runInitialOrNewPlan = async (nextConstraints: PlanConstraints) => {
    setLoading(true);
    setError(null);
    setInlineCounterfactual(null);
    setTraceEvents([]);
    try {
      const staged = handoff.pending;
      handoff.pending = undefined;
      const { plan: nextPlan, cacheHeader } = staged ?? await createPlan(nextConstraints);
      setPrior(null);
      setPlan(nextPlan);
      setCacheTag(cacheHeader);
      onPlanStateSync({
        budgetInr: nextPlan.constraints.budget_inr,
        vertical: nextPlan.constraints.verticals?.length
          ? nextPlan.constraints.verticals.join(" + ")
          : nextPlan.constraints.vertical,
        mode: nextPlan.mode,
        conflictCount: nextPlan.tribunal_rulings.length,
      });
      subscribeTraceStream(nextPlan.request_id, (ev) => {
        setTraceEvents((prev) => [...prev, ev]);
      });
    } catch (err) {
      if (!isAbortError(err)) {
        setError(err instanceof Error ? err.message : "Failed to generate allocation plan.");
      }
    } finally {
      setLoading(false);
    }
  };

  const applyReoptimization = async (
    payload: { command_text?: string; constraints_override?: PlanConstraints }
  ) => {
    if (!plan) return;
    setLoading(true);
    setError(null);
    setInlineCounterfactual(null);
    try {
      const res = await reoptimizePlan(plan.plan_id, plan.version, payload);
      if ("type" in res && res.type === "counterfactual") {
        setInlineCounterfactual(res.swap_receipt);
      } else {
        const nextPlan = res as PlanArtifact;
        setPrior(plan);
        setPlan(nextPlan);
        setCacheTag("REOPT");
        onPlanStateSync({
          budgetInr: nextPlan.constraints.budget_inr,
          vertical: nextPlan.constraints.verticals?.length
            ? nextPlan.constraints.verticals.join(" + ")
            : nextPlan.constraints.vertical,
          mode: nextPlan.mode,
          conflictCount: nextPlan.tribunal_rulings.length,
        });
      }
    } catch (err) {
      if (!isAbortError(err)) {
        setError(err instanceof Error ? err.message : "Re-optimization failed.");
      }
    } finally {
      setLoading(false);
    }
  };

  const handleUndo = async () => {
    if (!plan?.parent_revision_id) return;
    setLoading(true);
    try {
      const prev = await undoPlan(plan.plan_id);
      setPrior(null);
      setPlan(prev);
      onPlanStateSync({
        budgetInr: prev.constraints.budget_inr,
        vertical: prev.constraints.verticals?.length
          ? prev.constraints.verticals.join(" + ")
          : prev.constraints.vertical,
        mode: prev.mode,
        conflictCount: prev.tribunal_rulings.length,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Undo failed.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (startedRef.current) return;
    startedRef.current = true;
    fetch("/health")
      .then((r) => r.json())
      .then((h) => {
        if (h?.data_source) setDataSource(String(h.data_source));
      })
      .catch(() => {});
    refreshMemory();
    const typed = sessionStorage.getItem("apriori.brief");
    if (typed) {
      sessionStorage.removeItem("apriori.brief");
      runInitialOrNewPlan({
        ...DEFAULT_CONSTRAINTS,
        brief_text: typed,
        vertical: null,
        verticals: [],
      });
    } else {
      runInitialOrNewPlan(DEFAULT_CONSTRAINTS);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Keyboard shortcuts: '/' focus pushback, 'Esc' close drawer/modals, 'Ctrl/Cmd+Z' undo
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (e.key === "/" && tag !== "INPUT" && tag !== "TEXTAREA") {
        e.preventDefault();
        pushbackInputRef.current?.focus();
      } else if (e.key === "Escape") {
        onDrawerOpenChange(false);
        setRevealData(null);
        setBriefModalOpen(false);
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && tag !== "INPUT" && tag !== "TEXTAREA") {
        if (plan?.parent_revision_id) {
          e.preventDefault();
          handleUndo();
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  const handlePushbackSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!pushbackText.trim()) return;
    applyReoptimization({ command_text: pushbackText.trim() });
    setPushbackText("");
  };

  const handlePostureSwitch = (posture: RiskPosture) => {
    if (!plan) return;
    applyReoptimization({
      constraints_override: { ...plan.constraints, risk_posture: posture },
    });
  };

  const handleOverridePrice = async (creatorId: string, newFee: number, persistMemory: boolean) => {
    if (!plan) return;
    if (persistMemory) {
      await saveBrandMemory({
        brand_name: plan.constraints.brand_name,
        rule_type: "rate_override",
        rule_key: creatorId,
        rule_value_json: { unit_fee_inr: newFee },
      }).catch(() => {});
      refreshMemory();
    }
    applyReoptimization({
      constraints_override: {
        ...plan.constraints,
        price_overrides_inr: {
          ...plan.constraints.price_overrides_inr,
          [creatorId]: newFee,
        },
      },
    });
  };

  const handleTogglePin = (creatorId: string) => {
    if (!plan) return;
    const pinned = new Set(plan.constraints.pinned_creators);
    if (pinned.has(creatorId)) pinned.delete(creatorId);
    else pinned.add(creatorId);
    applyReoptimization({
      constraints_override: { ...plan.constraints, pinned_creators: Array.from(pinned) },
    });
  };

  const handleExcludeCreator = (creatorId: string) => {
    if (!plan) return;
    const excluded = Array.from(new Set([...plan.constraints.excluded_creators, creatorId]));
    const pinned = plan.constraints.pinned_creators.filter((c) => c !== creatorId);
    applyReoptimization({
      constraints_override: {
        ...plan.constraints,
        excluded_creators: excluded,
        pinned_creators: pinned,
      },
    });
  };

  const handleApprovePilot = (creatorId: string) => {
    if (!plan) return;
    const approved = Array.from(new Set([...plan.constraints.pilot_approved_creators, creatorId]));
    applyReoptimization({
      constraints_override: { ...plan.constraints, pilot_approved_creators: approved },
    });
  };

  const handleGovernanceControls = (toggles: AgentToggles, sabotage: SabotageConfig) => {
    if (!plan) return;
    runInitialOrNewPlan({
      ...plan.constraints,
      agent_toggles: toggles,
      sabotage,
    });
  };

  const handleRevealOutcomes = async () => {
    if (!plan) return;
    try {
      const res = await revealOutcomes(plan.plan_id);
      setRevealData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load unseen test outcomes.");
    }
  };

  return (
    <div className="workspace-shell">
      <main className="memo-column">
        {backup && <details className="brief-editor"><summary>Saved campaign inputs · {formatInr(backup.budget_inr)}</summary>
          <p>{backup.brief_text}</p>
          <p>Rebuild after a server restart. Creates a new plan without previous approvals or history.</p>
          <button className="btn" disabled={loading} onClick={()=>runInitialOrNewPlan(backup)}>Rebuild saved plan</button>
          <button className="btn" onClick={()=>{sessionStorage.removeItem("apriori.recovery");setBackup(null)}}>Forget</button>
        </details>}
        {loading && <div role="status" className="planning-note">Comparing creator forecasts and checking what fits your budget...</div>}
        {plan && !plan.infeasible_reason && plan.allocations.length > 0 && (
          <section className="campaign-summary" aria-live="polite">
            <small>YOUR YOUTUBE PLAN / REVISION {plan.version}</small>
            <h1>Book {plan.allocations.reduce((n,a)=>n+a.posts,0)} posts with {plan.allocations.length} creators</h1>
            <p>Spend <b>{formatInr(plan.allocated_inr)}</b> of {formatInr(plan.constraints.budget_inr)} for a median forecast of <b>{formatViews(plan.total_views_q50)} views</b>.</p>
            <small>Estimated range {formatViews(plan.total_views_q10)} to {formatViews(plan.total_views_q90)} views. These estimates reflect views at varying post ages, not a 14-day target.</small>
            {prior && plan.version > prior.version && <p className="change-note">
              Previous spend {formatInr(prior.allocated_inr)}. Median views changed from {formatViews(prior.total_views_q50)} to {formatViews(plan.total_views_q50)}.
            </p>}
            <p>Entered fees cover <b>{formatInr(plan.allocations.reduce((sum,a)=>sum+(plan.constraints.price_overrides_inr[a.creator_alias_id] ? a.total_fee_inr : 0),0))}</b> of spend. {plan.constraints.quotes_only ? "Quotes only" : "Remaining fees are simulated"}.</p>
            <div className="picks">
              {plan.allocations.map(a=><div key={a.creator_alias_id}>
                <b>{a.creator_alias_id}</b>
                <span>{a.posts} {a.format_type} {a.posts===1?"post":"posts"}</span>
                <strong>{formatInr(a.total_fee_inr)}</strong>
                <small>{plan.constraints.price_overrides_inr[a.creator_alias_id] ? "Entered" : "Simulated"} · {formatInr(a.unit_fee_inr)}/post</small>
                <progress value={a.total_fee_inr} max={plan.constraints.budget_inr}/>
                <small>{formatViews(a.pred_views_q50)} views per post</small>
              </div>)}
            </div>
            <div className="campaign-actions">
              <button disabled={loading} onClick={()=>document.querySelector(".ledger-table")?.scrollIntoView({block:"center"})}>Compare fees and forecasts</button>
              {plan.constraints.budget_inr>600000 && <button disabled={loading} onClick={()=>applyReoptimization({command_text:"Cut budget to 6 lakh"})}>Try a 6 lakh budget</button>}
              <button disabled={loading} onClick={()=>{const el=document.querySelector<HTMLDetailsElement>("#deal-desk"); if(el){el.open=true;el.scrollIntoView({block:"start"})}}}>Use agency quotes</button>
              <button disabled={loading} onClick={()=>{try{sessionStorage.setItem("apriori.recovery",JSON.stringify(plan.constraints));setBackup(plan.constraints)}catch{setError("Browser storage unavailable. Download a CSV instead.")}}}>Save inputs in this tab</button>
              <button disabled={loading} onClick={()=>setBriefModalOpen(true)}>Review for approval</button>
            </div>
          </section>
        )}
        <details key={plan?.plan_id || "empty"} open={!plan || !!plan.infeasible_reason} className="brief-editor">
          <summary>Edit campaign brief and budget</summary>
        <BriefIntake
          constraints={plan?.constraints || DEFAULT_CONSTRAINTS}
          loading={loading}
          brandMemory={brandMemory}
          onSubmitBrief={runInitialOrNewPlan}
        />

        </details>
        {plan?.understanding && (
          <section className="card understood" aria-live="polite">
            <div className="section-label">How I read your brief ({plan.understanding.source})</div>
            <ul>
              {plan.understanding.assumptions.map((a) => (
                <li key={a}>{a}</li>
              ))}
              {plan.understanding.avoid.map((a) => (
                <li key={a}>Avoiding: {a}</li>
              ))}
            </ul>
            {plan.understanding.question && (
              <div className="ask">
                <p>
                  <strong>{plan.understanding.question.text}</strong>{" "}
                  <span style={{ color: "var(--ink-secondary)" }}>{plan.understanding.question.why}</span>
                </p>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  {plan.understanding.question.options.map((o) => (
                    <button
                      key={o.label}
                      className="btn btn-sm"
                      disabled={loading}
                      onClick={() =>
                        applyReoptimization({ constraints_override: { ...plan.constraints, ...o.patch } })
                      }
                    >
                      {o.label}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </section>
        )}

        {dataSource === "smoke_seed" && (
          <div className="degraded-strip">
            <div>
              <strong>Synthetic Demo Data Active:</strong> Loaded corpus is <code>smoke_seed</code>. Creators and views are synthetic for demonstration only.
            </div>
          </div>
        )}

        {error && (
          <div className="card status-danger" style={{ padding: "10px 14px", fontSize: 12.5 }}>
            {error}
          </div>
        )}

        {plan?.mode === "DEGRADED_MODE" && (
          <div className="degraded-strip">
            <div>
              <strong>Using the offline explanation.</strong> Your plan still uses the trained forecasts and budget optimizer.
            </div>
            <span className="mono" style={{ fontSize: 11 }}>Firewall: {plan.firewall_verdict}</span>
          </div>
        )}

        {plan && (
          <>
            {/* Millisecond Live Execution Trace Strip */}
            {lens === "math" && <div className="trace-strip" aria-label="Execution Trace">
              <span>Signals {plan.timings_ms.db_hydrate_ms ?? 0}ms</span>
              <span className="trace-sep">/</span>
              <span>MILP & CQR {plan.timings_ms.milp_arbiter_ms ?? 0}ms</span>
              <span className="trace-sep">/</span>
              <span>Governance {plan.timings_ms.governance_tax_ms ?? 0}ms</span>
              <span className="trace-sep">/</span>
              <span>Firewall {plan.firewall_verdict}</span>
              <span className="trace-sep">/</span>
              <span>Cache {cacheTag}</span>
              <span className="trace-sep">/</span>
              <span>Plan {plan.plan_id} (v{plan.version})</span>
              {traceEvents.length > 0 && (
                <>
                  <span className="trace-sep">/</span>
                  <span style={{ color: "var(--accent-ok)" }}>SSE {traceEvents.length} events</span>
                </>
              )}
            </div>}

            {/* Executive Verdict Card */}
            <section className="card">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, flexWrap: "wrap" }}>
                <div style={{ maxWidth: 680 }}>
                  <div className="section-label">Why this mix</div>
                  <p style={{ margin: 0, fontSize: 14, color: "var(--ink-primary)" }}>
                    {plan.executive_narration}
                  </p>
                </div>

                <div className="segmented" role="group" aria-label="Risk Posture">
                  {(
                    [
                      ["protect_floor", "Protect Floor"],
                      ["balanced", "Balanced"],
                      ["chase_upside", "Chase Upside"],
                    ] as const
                  ).map(([key, label]) => (
                    <button
                      key={key}
                      className={plan.constraints.risk_posture === key ? "active" : ""}
                      onClick={() => handlePostureSwitch(key)}
                      disabled={loading}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>

              {plan.infeasible_reason ? (
                <div className="status-danger" style={{ padding: 12, marginTop: 12, borderRadius: 3, fontSize: 13 }}>
                  {plan.constraints.quotes_only && <button className="btn" onClick={()=>applyReoptimization({constraints_override:{...plan.constraints,quotes_only:false}})}>Allow simulated alternatives</button>}
                  <strong>Infeasible Plan:</strong> {plan.infeasible_reason}
                </div>
              ) : (
                <div className="verdict-grid">
                  <div>
                    <div className="verdict-metric-label">Allocated Spend</div>
                    <div className="verdict-metric-val">{formatInr(plan.allocated_inr)}</div>
                    <div className="verdict-metric-sub">
                      Unspent buffer: {formatInr(plan.unspent_inr)}
                    </div>
                  </div>
                  <div>
                    <div className="verdict-metric-label">Estimated views (4,000 simulations)</div>
                    <div className="verdict-metric-val" style={{ fontSize: 18 }}>
                      {formatViews(plan.total_views_q10)} - {formatViews(plan.total_views_q90)}
                    </div>
                    <div className="verdict-metric-sub">
                      Median {formatViews(plan.total_views_q50)} views
                    </div>
                  </div>
                  <div>
                    <div className="verdict-metric-label">Downside estimate</div>
                    <div className="verdict-metric-val">{formatViews(plan.crc_safe_floor_views)}</div>
                    <div className="verdict-metric-sub">Budget-weighted downside bound</div>
                  </div>
                  <div>
                    <div className="verdict-metric-label">CFO Cashflow (GST+Res)</div>
                    <div className="verdict-metric-val">
                      {formatInr(plan.cfo_cashflow.total_cfo_cashflow_requirement_inr)}
                    </div>
                    <div className="verdict-metric-sub">
                      Sec. 393 TDS: {formatInr(plan.cfo_cashflow.total_tds_payable_govt_inr)}
                    </div>
                  </div>
                </div>
              )}

              {plan.stated_assumptions && plan.stated_assumptions.length > 0 && (
                <div
                  style={{
                    marginTop: 10,
                    padding: "8px 10px",
                    background: "var(--bg-subtle)",
                    border: "1px solid var(--border-hairline)",
                    fontSize: 12,
                    color: "var(--ink-secondary)",
                  }}
                >
                  <strong className="mono" style={{ fontSize: 10.5, marginRight: 6 }}>
                    STATED ASSUMPTIONS ({plan.parser_source || "parser"}):
                  </strong>
                  {plan.stated_assumptions.join(" · ")}
                </div>
              )}

              {/* Efficiency Knee + Shadow-Verified Assumption Pills */}
              <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: 10, marginTop: 10 }}>
                <div style={{ fontSize: 12, color: "var(--ink-secondary)" }}>
                  {plan.knee_recommendation ? (
                    <>
                      <strong className="mono" style={{ fontSize: 11 }}>EFFICIENCY KNEE:</strong>{" "}
                      {plan.knee_recommendation}
                    </>
                  ) : (
                    <span>Budget sweep linear across active creators.</span>
                  )}
                </div>

                {!plan.understanding?.question && plan.assumption_pills.length > 0 && (
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    {plan.assumption_pills.map((pill) => (
                      <button
                        key={pill.label}
                        className="btn btn-sm"
                        disabled={loading}
                        title={
                          [pill.question, pill.plan_impact].filter(Boolean).join(" — ") || undefined
                        }
                        onClick={() =>
                          applyReoptimization({
                            constraints_override: { ...plan.constraints, ...pill.patch },
                          })
                        }
                      >
                        {pill.label}
                        {pill.plan_impact ? (
                          <span className="mono" style={{ fontSize: 10, color: "var(--ink-muted)" }}>
                            ({pill.plan_impact.replace("Changes slate: ", "")})
                          </span>
                        ) : null}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {/* Revision Diff Indicator + Undo */}
              {plan.diff_from_parent && (
                <div
                  className="mono"
                  style={{
                    marginTop: 12,
                    padding: "8px 10px",
                    background: "var(--bg-subtle)",
                    border: "1px solid var(--border-hairline)",
                    fontSize: 11,
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: 8,
                  }}
                >
                  <div>
                    <strong>Revision Diff (v{plan.version}):</strong>{" "}
                    +{plan.diff_from_parent.added.length} added ({plan.diff_from_parent.added.join(", ") || "none"}) ·{" "}
                    -{plan.diff_from_parent.removed.length} removed ({plan.diff_from_parent.removed.join(", ") || "none"}) ·{" "}
                    {plan.diff_from_parent.resized.length} resized
                  </div>
                  {plan.parent_revision_id && (
                    <button className="btn btn-sm" onClick={handleUndo}>
                      Undo (Ctrl+Z)
                    </button>
                  )}
                </div>
              )}
            </section>

            {/* 1-Line Active Conflict Banner */}
            {plan.tribunal_rulings.length > 0 && (() => {
              const uniqueCreators = Array.from(
                new Set(plan.tribunal_rulings.map((r) => r.creator_alias_id))
              );
              return (
                <div className="conflict-strip">
                  <div>
                    <strong className="mono" style={{ color: "var(--accent-warn)", marginRight: 8 }}>
                      TRIBUNAL ACTIVE
                    </strong>
                    {plan.tribunal_rulings.length} ruling(s) across {uniqueCreators.length} creator(s) (
                    {uniqueCreators.join(", ")}) with automatic Pilot-Cap protection.
                  </div>
                  <button
                    className="btn btn-sm btn-warn"
                    onClick={() => {
                      setDrawerTab("tribunal");
                      onDrawerOpenChange(true);
                    }}
                  >
                    Review in Drawer
                  </button>
                </div>
              );
            })()}

            {/* Inline Swap Receipt Diff when manager asks "Why not CR-X?" in bottom bar */}
            {inlineCounterfactual && (
              <div
                className="card"
                style={{ borderLeft: "3px solid var(--ink-primary)", background: "var(--bg-surface)" }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <div className="section-label" style={{ marginBottom: 4 }}>
                    Live Shadow-MILP Counterfactual ({inlineCounterfactual.candidate_creator_id})
                  </div>
                  <button className="btn btn-sm btn-ghost" onClick={() => setInlineCounterfactual(null)}>
                    Dismiss
                  </button>
                </div>
                <div style={{ fontSize: 13 }}>{inlineCounterfactual.summary_line}</div>
              </div>
            )}

            {/* Spend Split Bar right beneath Executive Verdict Card (above 3-Zone Studio Grid) */}
            {!plan.infeasible_reason && plan.allocations.length > 0 && (
              <SpendSplit plan={plan} />
            )}

            {/* 3-Zone Editorial Decision Studio: Primary Ledger + Right Quant/Governance Rail */}
            <div className="studio-grid">
              <div style={{ minWidth: 0 }}>
                {/* Allocation Ledger */}
                <AllocationLedger
                  allocations={plan.allocations}
                  lens={lens}
                  loading={loading}
                  onOverridePrice={handleOverridePrice}
                  onTogglePin={handleTogglePin}
                  onExcludeCreator={handleExcludeCreator}
                />

                {/* Two-Column Opportunity Cost & Falsification Ledger */}
                <div className="two-col">
                  <section className="card" style={{ marginBottom: 0 }}>
                    <div className="section-label">What We Gave Up (Opportunity Cost)</div>
                    <ul style={{ margin: 0, paddingLeft: 18, fontSize: 12.5, color: "var(--ink-secondary)" }}>
                      {plan.opportunity_cost.map((item, idx) => (
                        <li key={idx} style={{ marginBottom: 6 }}>{item}</li>
                      ))}
                    </ul>
                  </section>

                  <section className="card" style={{ marginBottom: 0 }}>
                    <div className="section-label">What Could Prove This Wrong (Falsification)</div>
                    <ul style={{ margin: 0, paddingLeft: 18, fontSize: 12.5, color: "var(--ink-secondary)" }}>
                      {plan.falsification_triggers.map((item, idx) => (
                        <li key={idx} style={{ marginBottom: 6 }}>{item}</li>
                      ))}
                    </ul>
                  </section>
                </div>

                {/* Action Strip */}
                <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", gap: 10, marginTop: 16 }}>
                  <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                    <button
                      className="btn"
                      onClick={() => {
                        setDrawerTab("counterfactuals");
                        onDrawerOpenChange(true);
                      }}
                    >
                      CFO Stress-Test
                    </button>
                    <button
                      className="btn"
                      onClick={() => {
                        setDrawerTab("cfo_tax");
                        onDrawerOpenChange(true);
                      }}
                    >
                      Sec. 393 / GST Ledger
                    </button>
                    <button className="btn" onClick={handleRevealOutcomes}>
                      Fast-Forward 30 Days: Reveal Actuals
                    </button>
                  </div>
                  <button className="btn btn-ok" onClick={() => setBriefModalOpen(true)}>
                    Approve & Boardroom Sign-Off Brief
                  </button>
                </div>

                {/* Deal Desk & Action Loop above page footer */}
                {plan.allocations.length > 0 && (
                  <details id="deal-desk" className="card tools" style={{ marginTop: 16 }}>
                    <summary className="section-label" style={{ cursor: "pointer", marginBottom: 0 }}>
                      Negotiate, export and track (Deal Desk &amp; Action Loop)
                    </summary>
                    <div style={{ marginTop: 12 }}>
                      <DealDesk
                        key={plan.plan_id}
                        plan={plan}
                        onRates={(rates, strict) =>
                          applyReoptimization({
                            constraints_override: {
                              ...plan.constraints,
                              quotes_only: strict,
                              price_overrides_inr: strict ? rates : {
                                ...plan.constraints.price_overrides_inr,
                                ...rates,
                              },
                            },
                          })
                        }
                      />
                      <div style={{ marginTop: 16, borderTop: "1px solid var(--border-hairline)", paddingTop: 14 }}>
                        <ActionLoopPanel key={`act-${plan.plan_id}`} plan={plan} />
                      </div>
                    </div>
                  </details>
                )}
              </div>

              {/* Sticky Right Rail: Quant Frontier vs Governance & Tax */}
              <aside className="studio-rail" aria-label="Quant Frontier and Governance Rail">
                <div className="studio-rail-tabs" role="tablist">
                  <button
                    type="button"
                    role="tab"
                    aria-selected={railTab === "quant"}
                    className={railTab === "quant" ? "active" : ""}
                    onClick={() => setRailTab("quant")}
                  >
                    Quant Frontier
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={railTab === "governance"}
                    className={railTab === "governance" ? "active" : ""}
                    onClick={() => setRailTab("governance")}
                  >
                    Governance &amp; Tax
                  </button>
                </div>

                {railTab === "quant" ? (
                  <>
                    <SatisficingBar
                      key={`sat-${plan.plan_id}`}
                      constraints={plan.constraints}
                      defaultTargetViews={Math.max(
                        10_000,
                        plan.allocations.reduce((s, a) => s + a.pred_views_q50, 0) * 0.75
                      )}
                      regretCertificatePct={plan.regret_certificate_pct}
                    />
                    {plan.efficiency_knee.length > 0 && (
                      <section className="card" style={{ marginBottom: 0 }}>
                        <div className="section-label">Budget Efficiency Knee</div>
                        <div style={{ display: "grid", gap: 6 }}>
                          {plan.efficiency_knee.slice(0, 5).map((pt) => (
                            <div
                              key={pt.budget_inr}
                              className="mono"
                              style={{
                                display: "flex",
                                justifyContent: "space-between",
                                fontSize: 11.5,
                                fontWeight: pt.is_knee ? 600 : 400,
                                color: pt.is_knee ? "var(--accent-ok)" : "var(--ink-secondary)",
                              }}
                            >
                              <span>{formatInr(pt.budget_inr)}{pt.is_knee ? " ★" : ""}</span>
                              <span>{formatViews(pt.expected_views_q50)} med</span>
                            </div>
                          ))}
                        </div>
                      </section>
                    )}
                  </>
                ) : (
                  <section className="card" style={{ marginBottom: 0 }}>
                    <div className="section-label">ASCI Pre-Flight &amp; CFO Tax Snapshot</div>
                    {plan.compliance_addendum.asci_preflight && (
                      <div style={{ marginBottom: 12 }}>
                        <span
                          className={`tag ${
                            plan.compliance_addendum.asci_preflight.status === "BLOCKED"
                              ? "tag-danger"
                              : plan.compliance_addendum.asci_preflight.status === "REVIEW_REQUIRED"
                                ? "tag-override"
                                : "tag-ml"
                          }`}
                        >
                          ASCI: {plan.compliance_addendum.asci_preflight.status}
                        </span>
                        <div style={{ fontSize: 11.5, color: "var(--ink-secondary)", marginTop: 6 }}>
                          {plan.compliance_addendum.asci_preflight.findings.length} check(s) logged. Confirm scripts with legal counsel.
                        </div>
                      </div>
                    )}
                    <div className="mono" style={{ fontSize: 11.5, display: "grid", gap: 5, borderTop: "1px solid var(--border-hairline)", paddingTop: 10 }}>
                      <div style={{ display: "flex", justifyContent: "space-between" }}>
                        <span>Base fees</span>
                        <span>{formatInr(plan.cfo_cashflow.total_base_creator_fees_inr)}</span>
                      </div>
                      <div style={{ display: "flex", justifyContent: "space-between" }}>
                        <span>18% GST</span>
                        <span>{formatInr(plan.cfo_cashflow.total_gst_18_inr)}</span>
                      </div>
                      <div style={{ display: "flex", justifyContent: "space-between" }}>
                        <span>Sec. 393(1) TDS</span>
                        <span>-{formatInr(plan.cfo_cashflow.total_tds_payable_govt_inr)}</span>
                      </div>
                      <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 600 }}>
                        <span>CFO Cashflow</span>
                        <span>{formatInr(plan.cfo_cashflow.total_cfo_cashflow_requirement_inr)}</span>
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      style={{ width: "100%", marginTop: 12 }}
                      onClick={() => setRedTeamOpen(true)}
                    >
                      Run 15s Red-Team Proof
                    </button>
                  </section>
                )}
              </aside>
            </div>
          </>
        )}

        <footer className="page-footer">
          <div className="mono" style={{ fontSize: 11 }}>
            Apriori · EnCode 2027 (IIT Guwahati x Live2.ai) · Model {plan?.model_artifact_sha256.slice(0, 10) || "..."}
          </div>
          <div className="footer-links">
            <button className="link-btn" onClick={() => onNavigate("/trust")}>Trust Center & Model Card</button>
            <button className="link-btn" onClick={() => onNavigate("/privacy")}>Privacy Policy</button>
            <button className="link-btn" onClick={() => onNavigate("/terms")}>Terms of Service</button>
          </div>
        </footer>
      </main>

      {plan && (
        <RightDrawer
          open={drawerOpen}
          activeTab={drawerTab}
          onTabChange={setDrawerTab}
          onClose={() => onDrawerOpenChange(false)}
          plan={plan}
          onApprovePilot={handleApprovePilot}
          onSwapToRunnerUp={handleExcludeCreator}
          onUpdateGovernanceControls={handleGovernanceControls}
          onOpenRedTeam={() => setRedTeamOpen(true)}
        />
      )}

      {/* Persistent Plain-Language Pushback Command Bar */}
      <div className="pushback-bar">
        <form className="pushback-inner" onSubmit={handlePushbackSubmit}>
          <span className="mono" style={{ fontSize: 11, color: "var(--ink-muted)" }}>/</span>
          <input
            id="pushback-command-input"
            name="command_text"
            ref={pushbackInputRef}
            className="text-input"
            value={pushbackText}
            onChange={(e) => setPushbackText(e.target.value)}
            placeholder='Challenge this plan: "Cut budget to ₹6,00,000", "Why not CR-019?", "Cap any creator at 20%", "Protect floor"'
            disabled={loading || !plan}
          />
          <button className="btn btn-primary" type="submit" disabled={loading || !plan}>
            Re-Solve
          </button>
          {plan?.parent_revision_id && (
            <button type="button" className="btn" onClick={handleUndo} disabled={loading}>
              Undo
            </button>
          )}
        </form>
      </div>

      <OutcomeRevealModal
        data={revealData}
        onClose={() => setRevealData(null)}
        onLessonSaved={refreshMemory}
      />

      {plan && (
        <BoardroomBriefModal
          plan={plan}
          open={briefModalOpen}
          onClose={() => setBriefModalOpen(false)}
          onApproved={(appr) => {
            setPlan({ ...plan, status: appr.status, version: appr.version, receipt_hmac: appr.receipt_hmac });
          }}
        />
      )}

      {plan && (
        <RedTeamModal
          plan={plan}
          open={redTeamOpen}
          onClose={() => setRedTeamOpen(false)}
        />
      )}
    </div>
  );
};
