import React, { useState } from "react";
import type { PlanArtifact } from "../types/apriori";

export interface RedTeamCheck {
  id: string;
  title: string;
  attack: string;
  verdict: "DEFENDED" | "FAILED";
  proof: string;
}

export interface RedTeamReport {
  all_defended: boolean;
  checks_passed: number;
  checks_total: number;
  checks: RedTeamCheck[];
}

interface Props {
  plan: PlanArtifact;
  open: boolean;
  onClose: () => void;
}

export const RedTeamModal: React.FC<Props> = ({ plan, open, onClose }) => {
  const [report, setReport] = useState<RedTeamReport | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const runSuite = async () => {
    setRunning(true);
    setError(null);
    try {
      const res = await fetch("/api/trust/red-team", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ plan_id: plan.plan_id }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setReport((await res.json()) as RedTeamReport);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Red-team check failed.");
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Judge Red-Team Proof">
      <div className="modal-card">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: 14 }}>
          <div>
            <div className="section-label">15-Second Adversarial Verification</div>
            <h2 className="serif-title" style={{ margin: 0, fontSize: 28 }}>
              Judge Red-Team Mode
            </h2>
            <p style={{ margin: "4px 0 0", fontSize: 12.5, color: "var(--ink-secondary)" }}>
              Injects 4 live attacks against Plan {plan.plan_id} (prompt injection, poisoned LLM digit,
              +₹1 receipt tamper, and total LLM outage) without mutating your saved budget.
            </p>
          </div>
          <button className="btn btn-sm" onClick={onClose}>Close</button>
        </div>

        <div style={{ marginBottom: 16 }}>
          <button className="btn btn-primary" disabled={running} onClick={runSuite}>
            {running ? "Running 4 Live Attacks..." : report ? "Re-Run All 4 Attacks" : "Run Live Red-Team Suite"}
          </button>
        </div>

        {error && (
          <div className="status-danger" style={{ padding: 10, borderRadius: 3, fontSize: 12, marginBottom: 12 }}>
            {error}
          </div>
        )}

        {report && (
          <div>
            <div
              className={`mono ${report.all_defended ? "status-live" : "status-danger"}`}
              style={{ padding: "8px 12px", borderRadius: 3, fontSize: 12, marginBottom: 12, display: "block" }}
            >
              VERDICT: {report.checks_passed} / {report.checks_total} ADVERSARIAL ATTACKS DEFENDED
            </div>
            {report.checks.map((c) => (
              <div
                key={c.id}
                style={{
                  border: "1px solid var(--border-hairline)",
                  background: "var(--bg-paper)",
                  padding: 12,
                  borderRadius: 3,
                  marginBottom: 10,
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 4 }}>
                  <strong style={{ fontSize: 13 }}>{c.title}</strong>
                  <span className={`tag ${c.verdict === "DEFENDED" ? "tag-ml" : "tag-danger"}`}>
                    {c.verdict}
                  </span>
                </div>
                <div style={{ fontSize: 12, color: "var(--ink-secondary)", marginBottom: 4 }}>
                  <strong>Attack:</strong> {c.attack}
                </div>
                <div className="mono" style={{ fontSize: 11, color: "var(--ink-primary)" }}>
                  {c.proof}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
