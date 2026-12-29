import React, { useState } from "react";
import { formatInr, formatViews } from "../lib/api";
import type { PlanArtifact } from "../types/apriori";

interface RebalanceResult {
  feasible: boolean;
  reason?: string;
  cancelled_creator_id?: string;
  sunk_cost_inr?: number;
  recoverable_cash_inr?: number;
  replacement_creators_added?: string[];
  reach_recovery_pct?: number;
  summary?: string;
}

interface ReconcileResult {
  creators_logged: number;
  realized_80pct_hit_rate: number;
  calibration_gap_vs_80pct: number;
  mean_abs_log_error: number;
  total_predicted_median_views: number;
  total_actual_14d_views: number;
  recalibration_flag: boolean;
}

export const ActionLoopPanel: React.FC<{ plan: PlanArtifact }> = ({ plan }) => {
  const [wlDays, setWlDays] = useState<0 | 30 | 90>(30);
  const [briefBusy, setBriefBusy] = useState(false);

  const [cancelId, setCancelId] = useState(plan.allocations[0]?.creator_alias_id || "");
  const [cancelStage, setCancelStage] = useState<"pre_brief" | "post_script_lock" | "post_draft_approval">("post_script_lock");
  const [rebalRes, setRebalRes] = useState<RebalanceResult | null>(null);
  const [rebalBusy, setRebalBusy] = useState(false);

  const [actualInputs, setActualInputs] = useState<Record<string, string>>({});
  const [reconcileRes, setReconcileRes] = useState<ReconcileResult | null>(null);

  const downloadExecutableBrief = async () => {
    setBriefBusy(true);
    try {
      const res = await fetch(`/api/plan/executable-brief/${encodeURIComponent(plan.plan_id)}?whitelisting_days=${wlDays}`);
      if (!res.ok) return;
      const data = await res.json();
      const blob = new Blob([data.markdown || ""], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `apriori-executable-brief-${plan.plan_id}-${wlDays}d.md`;
      a.click();
      URL.revokeObjectURL(url);
    } finally {
      setBriefBusy(false);
    }
  };

  const runCancelRebalance = async () => {
    if (!cancelId) return;
    setRebalBusy(true);
    try {
      const res = await fetch("/api/plan/cancel-rebalance", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          constraints: plan.constraints,
          cancelled_creator_id: cancelId,
          stage: cancelStage,
        }),
      });
      if (res.ok) setRebalRes((await res.json()) as RebalanceResult);
    } finally {
      setRebalBusy(false);
    }
  };

  const submitActuals = async (e: React.FormEvent) => {
    e.preventDefault();
    const parsed: Record<string, number> = {};
    for (const [cid, val] of Object.entries(actualInputs)) {
      const n = Number(val);
      if (val !== "" && Number.isFinite(n) && n >= 0) parsed[cid] = n;
    }
    if (!Object.keys(parsed).length) return;
    const res = await fetch(`/api/plan/reconcile-actuals/${encodeURIComponent(plan.plan_id)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ actual_views_by_creator: parsed }),
    });
    if (res.ok) setReconcileRes((await res.json()) as ReconcileResult);
  };

  const wlMult = wlDays === 90 ? 1.28 : wlDays === 30 ? 1.15 : 1.0;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* 1. Executable Brief Pack + Whitelisting Usage Rights */}
      <div>
        <div className="section-label">Executable Brief & 30/40/30 Escrow Tranche Pack</div>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center", marginBottom: 8 }}>
          <div className="segmented" role="group" aria-label="Whitelisting Rights">
            {([0, 30, 90] as const).map((d) => (
              <button key={d} type="button" className={wlDays === d ? "active" : ""} onClick={() => setWlDays(d)}>
                {d === 0 ? "Organic (0d)" : `+${d}d Whitelisting`}
              </button>
            ))}
          </div>
          <button type="button" className="btn btn-primary btn-sm" disabled={briefBusy} onClick={downloadExecutableBrief}>
            {briefBusy ? "Building..." : "Download Executable Brief (.md)"}
          </button>
        </div>
        <div className="mono" style={{ fontSize: 11, color: "var(--ink-secondary)" }}>
          Usage-rights ceiling adjustment: {wlMult.toFixed(2)}x · Default escrow: 30% Script / 40% Draft / 30% 14d Views [Simulated Policy]
        </div>
      </div>

      {/* 2. 1-Click Creator Cancellation Auto-Rebalancer */}
      <div style={{ borderTop: "1px solid var(--border-hairline)", paddingTop: 12 }}>
        <div className="section-label">Creator Cancellation / No-Show Auto-Rebalancer</div>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr auto", gap: 6, marginBottom: 8 }}>
          <select className="select-input" value={cancelId} onChange={(e) => setCancelId(e.target.value)}>
            {plan.allocations.map((a) => (
              <option key={a.creator_alias_id} value={a.creator_alias_id}>
                {a.creator_alias_id} ({formatInr(a.total_fee_inr)})
              </option>
            ))}
          </select>
          <select
            className="select-input"
            value={cancelStage}
            onChange={(e) => setCancelStage(e.target.value as "pre_brief" | "post_script_lock" | "post_draft_approval")}
          >
            <option value="pre_brief">Pre-Brief (0% sunk)</option>
            <option value="post_script_lock">48h Pre-Shoot (30% sunk)</option>
            <option value="post_draft_approval">Post-Draft (70% sunk)</option>
          </select>
          <button type="button" className="btn btn-sm" disabled={rebalBusy} onClick={runCancelRebalance}>
            {rebalBusy ? "Solving..." : "Rebalance"}
          </button>
        </div>
        {rebalRes && (
          <div style={{ background: "var(--bg-paper)", border: "1px solid var(--border-hairline)", padding: 10, borderRadius: 3, fontSize: 12 }}>
            {rebalRes.feasible ? (
              <>
                <div style={{ marginBottom: 4 }}>{rebalRes.summary}</div>
                <div className="mono" style={{ fontSize: 11, color: "var(--ink-secondary)" }}>
                  Sunk: {formatInr(rebalRes.sunk_cost_inr || 0)} · Recoverable: {formatInr(rebalRes.recoverable_cash_inr || 0)} ·
                  Recovery: {rebalRes.reach_recovery_pct}%
                </div>
              </>
            ) : (
              <div>{rebalRes.reason}</div>
            )}
          </div>
        )}
      </div>

      {/* 3. Log Actual 14d Views (Closed-Loop Calibration Feedback) */}
      <div style={{ borderTop: "1px solid var(--border-hairline)", paddingTop: 12 }}>
        <div className="section-label">Log Actual 14-Day Views (Close the Learning Loop)</div>
        <form onSubmit={submitActuals} style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          {plan.allocations.slice(0, 4).map((a) => (
            <div key={a.creator_alias_id} style={{ display: "grid", gridTemplateColumns: "90px 1fr", gap: 8, alignItems: "center" }}>
              <span className="mono" style={{ fontSize: 11.5 }}>{a.creator_alias_id}</span>
              <input
                type="number"
                min={0}
                className="text-input mono"
                placeholder={`Actual 14d views (band ${formatViews(a.package_views_q10)}-${formatViews(a.package_views_q90)})`}
                value={actualInputs[a.creator_alias_id] || ""}
                onChange={(e) => setActualInputs({ ...actualInputs, [a.creator_alias_id]: e.target.value })}
              />
            </div>
          ))}
          <button type="submit" className="btn btn-sm" style={{ alignSelf: "flex-start", marginTop: 4 }}>
            Grade Actuals vs. 80% Band
          </button>
        </form>
        {reconcileRes && (
          <div className="mono" style={{ marginTop: 8, padding: 10, background: "var(--bg-paper)", border: "1px solid var(--border-hairline)", fontSize: 11 }}>
            Hit Rate: {(reconcileRes.realized_80pct_hit_rate * 100).toFixed(0)}% ({reconcileRes.creators_logged} logged) ·
            Actual {formatViews(reconcileRes.total_actual_14d_views)} vs. Pred {formatViews(reconcileRes.total_predicted_median_views)} ·
            Log-MAE {reconcileRes.mean_abs_log_error}
            {reconcileRes.recalibration_flag ? " · RECALIBRATION SUGGESTED" : " · CALIBRATION ON TARGET"}
          </div>
        )}
      </div>
    </div>
  );
};
