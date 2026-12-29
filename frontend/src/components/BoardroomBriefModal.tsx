import React, { useState } from "react";
import { approvePlan, formatInr, formatViews, getCsvExportUrl } from "../lib/api";
import type { ApprovalResponse, PlanArtifact } from "../types/apriori";

interface BoardroomBriefModalProps {
  plan: PlanArtifact;
  open: boolean;
  onClose: () => void;
  onApproved: (approval: ApprovalResponse) => void;
}

export const BoardroomBriefModal: React.FC<BoardroomBriefModalProps> = ({
  plan,
  open,
  onClose,
  onApproved,
}) => {
  const [approving, setApproving] = useState(false);
  const [approval, setApproval] = useState<ApprovalResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const handleApprove = async () => {
    setApproving(true);
    setError(null);
    try {
      const res = await approvePlan(plan.plan_id, plan.version, plan.constraints.budget_id);
      setApproval(res);
      onApproved(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval failed");
    } finally {
      setApproving(false);
    }
  };

  const activeHmac = approval?.receipt_hmac || plan.receipt_hmac;

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true">
      <div className="modal-card">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: 14 }}>
          <div>
            <div className="section-label">1-Page Boardroom Sign-Off Brief</div>
            <h2 className="serif-title" style={{ margin: 0, fontSize: 28 }}>
              Capital Commitment & ASCI Compliance Schedule
            </h2>
            <div className="mono" style={{ fontSize: 11, color: "var(--ink-muted)", marginTop: 4 }}>
              Plan {plan.plan_id} · Version {approval?.version || plan.version} · Plan Hash {plan.plan_hash.slice(0, 16)}
            </div>
          </div>
          <div className="no-print" style={{ display: "flex", gap: 6 }}>
            <a className="btn btn-sm" href={getCsvExportUrl(plan.plan_id)} download>
              Export Sanitized CSV
            </a>
            <button className="btn btn-sm" onClick={() => window.print()}>
              Print / PDF
            </button>
            <button className="btn btn-sm" onClick={onClose}>
              Close
            </button>
          </div>
        </div>

        <p style={{ fontSize: 13, marginTop: 0 }}>{plan.executive_narration}</p>

        <div className="verdict-grid" style={{ gridTemplateColumns: "repeat(4, 1fr)" }}>
          <div>
            <div className="verdict-metric-label">Base Spend</div>
            <div className="verdict-metric-val">{formatInr(plan.allocated_inr)}</div>
          </div>
          <div>
            <div className="verdict-metric-label">CFO Total (GST+Res)</div>
            <div className="verdict-metric-val">
              {formatInr(plan.cfo_cashflow.total_cfo_cashflow_requirement_inr)}
            </div>
          </div>
          <div>
            <div className="verdict-metric-label">80% Apriori Band</div>
            <div className="verdict-metric-val" style={{ fontSize: 16 }}>
              {formatViews(plan.total_views_q10)} - {formatViews(plan.total_views_q90)}
            </div>
          </div>
          <div>
            <div className="verdict-metric-label">Creators Backed</div>
            <div className="verdict-metric-val">{plan.allocations.length}</div>
          </div>
        </div>

        <div className="section-label">Pre-Spend Attribution & ASCI Disclosure Lock</div>
        <table className="ledger-table" style={{ fontSize: 11.5, marginBottom: 14 }}>
          <thead>
            <tr>
              <th>Creator</th>
              <th>Promo Code</th>
              <th>UTM Parameter</th>
              <th>Whitelisting</th>
            </tr>
          </thead>
          <tbody>
            {plan.compliance_addendum.attribution_locks.map((lock) => (
              <tr key={lock.creator_alias_id}>
                <td className="mono" style={{ fontWeight: 600 }}>{lock.creator_alias_id}</td>
                <td className="mono">{lock.promo_code}</td>
                <td className="mono" style={{ fontSize: 10.5, wordBreak: "normal" }}>
                  {lock.utm_template.replace(/&/g, "&\u200b")}
                </td>
                <td className="mono">{lock.whitelisting_window_days}d</td>
              </tr>
            ))}
          </tbody>
        </table>

        <div className="section-label">Mandatory Statutory & Brand-Safety Guardrails</div>
        {plan.compliance_addendum.asci_preflight && (
          <div
            style={{
              padding: "10px 12px",
              marginBottom: 12,
              borderRadius: 3,
              border: "1px solid var(--border-hairline)",
              borderLeft: `3px solid ${
                plan.compliance_addendum.asci_preflight.status === "BLOCKED"
                  ? "var(--accent-danger)"
                  : plan.compliance_addendum.asci_preflight.status === "REVIEW_REQUIRED"
                    ? "var(--accent-warn)"
                    : "var(--accent-ok)"
              }`,
              background: "var(--bg-paper)",
              fontSize: 12,
            }}
          >
            <div className="mono" style={{ fontSize: 11, fontWeight: 600, marginBottom: 4 }}>
              ASCI PRE-FLIGHT: {plan.compliance_addendum.asci_preflight.status}
            </div>
            {plan.compliance_addendum.asci_preflight.findings.map((f, i) => (
              <div key={`${f.code}-${i}`} style={{ marginBottom: 4 }}>
                <strong>[{f.severity.toUpperCase()}] {f.title}:</strong> {f.action}
              </div>
            ))}
            <div style={{ fontSize: 10.5, color: "var(--ink-muted)", marginTop: 4 }}>
              {plan.compliance_addendum.asci_preflight.disclaimer}
            </div>
          </div>
        )}
        <ul style={{ margin: "0 0 14px", paddingLeft: 18, fontSize: 12, color: "var(--ink-secondary)" }}>
          {plan.compliance_addendum.claim_guardrails.map((g, i) => (
            <li key={i} style={{ marginBottom: 4 }}>{g}</li>
          ))}
        </ul>

        {activeHmac ? (
          <div
            style={{
              padding: 12,
              background: "var(--accent-ok-bg)",
              border: "1px solid #B7E0CE",
              borderRadius: 3,
              marginBottom: 12,
            }}
          >
            <div className="mono" style={{ fontSize: 11, fontWeight: 600, color: "var(--accent-ok)" }}>
              COMMITTED & CRYPTOGRAPHICALLY SIGNED (HMAC-SHA256)
            </div>
            <div className="mono" style={{ fontSize: 11, wordBreak: "break-all", marginTop: 4 }}>
              Receipt HMAC: {activeHmac}
            </div>
            <div className="mono" style={{ fontSize: 10.5, color: "var(--ink-secondary)", marginTop: 4 }}>
              Plan Hash: {plan.plan_hash} · Budget ID: {plan.constraints.budget_id} · Verify anytime in /trust
            </div>
          </div>
        ) : (
          <div className="no-print" style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12 }}>
            <div style={{ fontSize: 12, color: "var(--ink-secondary)" }}>
              Approving runs the ACID Lock-Ordered Saga (Optimistic CAS + Budget Lock + HMAC Receipt + Outbox Dispatch).
            </div>
            <button className="btn btn-ok" disabled={approving} onClick={handleApprove}>
              {approving ? "Signing & Locking..." : "Approve & Lock Capital"}
            </button>
          </div>
        )}

        {error && (
          <div className="status-danger" style={{ padding: 10, marginTop: 10, borderRadius: 3, fontSize: 12 }}>
            {error}
          </div>
        )}
      </div>
    </div>
  );
};
