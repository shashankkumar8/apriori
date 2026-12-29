import React, { useState } from "react";
import { formatInr, formatViews } from "../lib/api";
import type { PlanConstraints } from "../types/apriori";

export interface ConfRSResult {
  feasible_at_nominal: boolean;
  target_views_tau: number;
  nominal_median_views?: number;
  max_nominal_views?: number;
  calibrated_q10_floor_views?: number;
  conformal_safety_margin_k: number;
  conformal_fragility_index: number;
  status: "ROBUST" | "MODERATE" | "FRAGILE" | "TARGET_EXCEEDS_NOMINAL_BUDGET";
  allocated_inr: number;
  selected_creators: string[];
  summary: string;
}

interface Props {
  constraints: PlanConstraints;
  defaultTargetViews: number;
  regretCertificatePct?: number | null;
}

export const SatisficingBar: React.FC<Props> = ({
  constraints,
  defaultTargetViews,
  regretCertificatePct,
}) => {
  const [target, setTarget] = useState(String(Math.round(defaultTargetViews)));
  const [res, setRes] = useState<ConfRSResult | null>(null);
  const [busy, setBusy] = useState(false);

  const runConfRS = async (e: React.FormEvent) => {
    e.preventDefault();
    const tau = Number(target.replace(/[^0-9]/g, ""));
    if (!tau || tau <= 0) return;
    setBusy(true);
    try {
      const r = await fetch("/api/plan/satisfice", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ constraints, target_views_tau: tau }),
      });
      if (r.ok) setRes((await r.json()) as ConfRSResult);
    } finally {
      setBusy(false);
    }
  };

  const badgeClass =
    res?.status === "ROBUST"
      ? "tag tag-ml"
      : res?.status === "MODERATE"
      ? "tag tag-override"
      : "tag tag-danger";

  return (
    <section className="card" style={{ marginBottom: 14 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 8, flexWrap: "wrap", marginBottom: 8 }}>
        <div>
          <div className="section-label" style={{ marginBottom: 2 }}>
            Conformal Robust Satisficing (ConfRS · arXiv:2609.23170)
          </div>
          <div style={{ fontSize: 12.5, color: "var(--ink-secondary)" }}>
            Enter your minimum campaign view target τ — Apriori minimizes conformal fragility and measures how many downside shocks the plan survives.
          </div>
        </div>
        {regretCertificatePct != null && (
          <span className="tag tag-real" title="Reflected Fenchel-Young Split Conformal Regret Bound (arXiv:2612.30058)">
            80% Regret Cert ≤ {regretCertificatePct.toFixed(1)}%
          </span>
        )}
      </div>

      <form onSubmit={runConfRS} style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <label className="mono" style={{ fontSize: 11.5, color: "var(--ink-secondary)" }} htmlFor="confrs-tau">
          Target τ (views):
        </label>
        <input
          id="confrs-tau"
          className="text-input mono"
          style={{ width: 170 }}
          value={target}
          onChange={(e) => setTarget(e.target.value)}
        />
        <button className="btn btn-primary btn-sm" type="submit" disabled={busy}>
          {busy ? "Solving ConfRS..." : "Minimize Fragility"}
        </button>
      </form>

      {res && (
        <div
          style={{
            marginTop: 10,
            padding: "10px 12px",
            background: "var(--bg-paper)",
            border: "1px solid var(--border-hairline)",
            borderRadius: 3,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", marginBottom: 4 }}>
            <span className={badgeClass}>{res.status}</span>
            <span className="mono" style={{ fontSize: 11.5 }}>
              Safety Margin k = {res.conformal_safety_margin_k.toFixed(2)}× · Fragility = {res.conformal_fragility_index.toFixed(2)} ·
              Spend {formatInr(res.allocated_inr)} ({res.selected_creators.length} creators)
            </span>
          </div>
          <div style={{ fontSize: 12, color: "var(--ink-secondary)" }}>
            {res.summary}{" "}
            {res.calibrated_q10_floor_views ? `(q10 floor: ${formatViews(res.calibrated_q10_floor_views)})` : ""}
          </div>
        </div>
      )}
    </section>
  );
};
