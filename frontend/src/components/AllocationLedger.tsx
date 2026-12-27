import React, { useState } from "react";
import { formatInr } from "../lib/api";
import type { AllocationRow } from "../types/apriori";
import { AprioriBandBar } from "./AprioriBandBar";

interface AllocationLedgerProps {
  allocations: AllocationRow[];
  lens: "executive" | "math";
  loading: boolean;
  onOverridePrice: (creatorId: string, newFee: number, saveToMemory: boolean) => void;
  onTogglePin: (creatorId: string) => void;
  onExcludeCreator: (creatorId: string) => void;
}

export const AllocationLedger: React.FC<AllocationLedgerProps> = ({
  allocations,
  lens,
  loading,
  onOverridePrice,
  onTogglePin,
  onExcludeCreator,
}) => {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draftFee, setDraftFee] = useState("");
  const [copiedId, setCopiedId] = useState<string | null>(null);

  if (loading && allocations.length === 0) {
    return (
      <section className="card">
        <div className="section-label">Recommended Allocation Slate</div>
        <div className="skeleton-row" />
        <div className="skeleton-row" />
        <div className="skeleton-row" />
      </section>
    );
  }

  const minScale = Math.max(
    100,
    Math.min(...allocations.map((a) => Math.max(1, Math.min(a.pred_views_q10, a.usual_median_views)))) * 0.8
  );
  const maxScale = Math.max(...allocations.map((a) => Math.max(a.pred_views_q90, a.usual_median_views)), minScale + 1000);

  const handleCopyCounterOffer = (row: AllocationRow) => {
    const text = row.counter_offer_brief;
    if (navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(text).catch(() => {});
    } else {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand("copy");
      } catch {
        // ignore fallback error
      }
      document.body.removeChild(ta);
    }
    setCopiedId(row.creator_alias_id);
    setTimeout(() => setCopiedId((cur) => (cur === row.creator_alias_id ? null : cur)), 3500);
  };

  return (
    <section className="card">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", marginBottom: 10 }}>
        <div>
          <div className="section-label" style={{ marginBottom: 2 }}>
            Recommended Capital Allocation Slate
          </div>
          <div style={{ fontSize: 12.5, color: "var(--ink-secondary)" }}>
            Click any fee to enter a real agency quote and test against the MILP Walk-Away Price ceiling.
          </div>
        </div>
        <span className="mono" style={{ fontSize: 11, color: "var(--ink-muted)" }}>
          {allocations.length} creator(s) selected · Apriori Derived Estimates
        </span>
      </div>

      <div className="ledger-wrap">
        <table className="ledger-table">
          <thead>
            <tr>
              <th>Creator</th>
              <th>Posts</th>
              <th className="num-right">Fee / Walk-Away</th>
              <th>80% Apriori Band (Per Post)</th>
              <th>Causal Rationale & Governance</th>
              <th className="num-right">Actions</th>
            </tr>
          </thead>
          <tbody>
            {allocations.map((row) => {
              const isEditing = editingId === row.creator_alias_id;
              return (
                <tr key={row.creator_alias_id}>
                  <td>
                    <div className="mono" style={{ fontWeight: 600, fontSize: 13 }}>
                      {row.creator_alias_id}
                    </div>
                    <div style={{ display: "flex", flexWrap: "wrap", gap: 4, marginTop: 4 }}>
                      <span className="tag tag-real">{row.format_type}</span>
                      <span className={`tag ${row.support_badge === "high_support" ? "tag-ml" : "tag-override"}`}>
                        {row.support_badge.replace("_", " ")} ({row.n_format_posts_prior})
                      </span>
                      {row.is_rising_creator && <span className="tag tag-ml">Rising Creator</span>}
                      {row.is_pilot_capped && <span className="tag tag-override">Pilot Cap k=1</span>}
                      {row.is_pinned && <span className="tag">Pinned</span>}
                    </div>
                  </td>

                  <td className="mono" style={{ fontWeight: 600 }}>
                    {row.posts}x
                    <div style={{ fontSize: 11, color: "var(--ink-muted)", fontWeight: 400 }}>
                      {row.trend_state}
                    </div>
                  </td>

                  <td className="num-right">
                    {isEditing ? (
                      <div style={{ display: "flex", flexDirection: "column", gap: 4, alignItems: "flex-end" }}>
                        <input
                          id={`fee-override-${row.creator_alias_id}`}
                          name={`fee_override_${row.creator_alias_id}`}
                          className="text-input mono"
                          style={{ width: 120, textAlign: "right", padding: "4px 6px" }}
                          value={draftFee}
                          onChange={(e) => setDraftFee(e.target.value)}
                          autoFocus
                        />
                        <div style={{ display: "flex", gap: 4 }}>
                          <button
                            className="btn btn-sm btn-primary"
                            onClick={() => {
                              const parsed = Number(draftFee.replace(/[^0-9]/g, ""));
                              if (parsed >= 1_000) {
                                onOverridePrice(row.creator_alias_id, parsed, true);
                              }
                              setEditingId(null);
                            }}
                          >
                            Apply & Save
                          </button>
                          <button className="btn btn-sm" onClick={() => setEditingId(null)}>
                            Cancel
                          </button>
                        </div>
                      </div>
                    ) : (
                      <>
                        <button
                          type="button"
                          onClick={() => {
                            setEditingId(row.creator_alias_id);
                            setDraftFee(String(row.unit_fee_inr));
                          }}
                          style={{
                            background: "none",
                            border: "none",
                            padding: 0,
                            cursor: "pointer",
                            textAlign: "right",
                          }}
                          title="Click to test a real agency quote inline"
                        >
                          <div className="mono" style={{ fontWeight: 600, fontSize: 13 }}>
                            {formatInr(row.total_fee_inr)}
                          </div>
                          <div className="mono" style={{ fontSize: 11, color: "var(--ink-muted)" }}>
                            {formatInr(row.unit_fee_inr)}/post
                          </div>
                        </button>
                        <div style={{ marginTop: 4, display: "flex", justifyContent: "flex-end", gap: 4 }}>
                          <span className={`tag ${row.fee_provenance === "user_override" ? "tag-override" : "tag-sim"}`}>
                            {row.fee_provenance === "user_override" ? "Your Edit" : "Simulated INR"}
                          </span>
                        </div>
                        <div
                          className="mono"
                          style={{
                            fontSize: 10.5,
                            marginTop: 4,
                            whiteSpace: "nowrap",
                            color: row.walk_away_breached ? "var(--accent-danger)" : "var(--ink-secondary)",
                            fontWeight: row.walk_away_breached ? 600 : 400,
                          }}
                        >
                          Walk-Away: {formatInr(row.walk_away_price_inr)}/post
                          {row.walk_away_breached ? " (BREACHED)" : ""}
                        </div>
                      </>
                    )}
                  </td>

                  <td>
                    <AprioriBandBar
                      q10={row.pred_views_q10}
                      q50={row.pred_views_q50}
                      q90={row.pred_views_q90}
                      usualMedian={row.usual_median_views}
                      scaleMin={minScale}
                      scaleMax={maxScale}
                    />
                    <div style={{ marginTop: 3 }}>
                      <span className="tag tag-ml">
                        Trained ML ({row.lift_vs_usual_pct >= 0 ? "+" : ""}
                        {row.lift_vs_usual_pct.toFixed(1)}% lift)
                      </span>
                    </div>
                  </td>

                  <td style={{ maxWidth: 320 }}>
                    <div style={{ fontSize: 12.5, color: "var(--ink-primary)", marginBottom: 6 }}>
                      {row.causal_rationale}
                    </div>
                    <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
                      <span
                        className={`tag ${
                          row.audit_state === "Consistent Pattern" ? "tag-ml" : "tag-override"
                        }`}
                      >
                        Auditor: {row.audit_state}
                      </span>
                      {row.organic_niche_mentions_180d > 0 && (
                        <span className="tag tag-real">
                          {row.organic_niche_mentions_180d} organic mentions (180d)
                        </span>
                      )}
                    </div>

                    {lens === "math" && (
                      <div
                        className="mono"
                        style={{
                          marginTop: 6,
                          padding: "6px 8px",
                          background: "var(--bg-subtle)",
                          border: "1px solid var(--border-hairline)",
                          fontSize: 10.5,
                          color: "var(--ink-secondary)",
                        }}
                      >
                        <div>
                          EB w={row.eb_weight.toFixed(2)} · m_trend={row.m_trend.toFixed(2)} ·
                          gamma={row.gamma_audit.toFixed(2)} · MAD_z={row.likes_per_comment_mad_z.toFixed(2)} ·
                          spon60d={(row.sponsor_density_60d * 100).toFixed(0)}%
                        </div>
                        {row.reason_codes && row.reason_codes.length > 0 && (
                          <div style={{ marginTop: 4, borderTop: "1px solid var(--border-hairline)", paddingTop: 4 }}>
                            TreeSHAP drivers:{" "}
                            {row.reason_codes.map((rc, idx) => (
                              <span key={rc.feature}>
                                {idx > 0 ? " · " : ""}
                                <span style={{ color: rc.direction === "positive" ? "var(--accent-ok)" : "var(--accent-warn)" }}>
                                  {rc.direction === "positive" ? "+" : ""}
                                  {rc.shap_log_lift.toFixed(3)}
                                </span>{" "}
                                {rc.label}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                  </td>

                  <td className="num-right">
                    <div style={{ display: "flex", flexDirection: "column", gap: 5, alignItems: "flex-end" }}>
                      <div style={{ display: "flex", gap: 4 }}>
                        <button
                          className={`btn btn-sm ${row.is_pinned ? "btn-primary" : ""}`}
                          onClick={() => onTogglePin(row.creator_alias_id)}
                        >
                          {row.is_pinned ? "Unpin" : "Pin"}
                        </button>
                        <button
                          className="btn btn-sm"
                          onClick={() => onExcludeCreator(row.creator_alias_id)}
                        >
                          Drop
                        </button>
                      </div>
                      <button
                        className="btn btn-sm btn-ghost"
                        onClick={() => handleCopyCounterOffer(row)}
                      >
                        {copiedId === row.creator_alias_id ? "Copied Brief" : "Copy Counter-Offer"}
                      </button>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
};
