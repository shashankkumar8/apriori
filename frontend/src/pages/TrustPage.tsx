import React, { useEffect, useState } from "react";
import { fetchDriftReport, fetchModelCard, simulateErasure, verifyReceipt } from "../lib/api";

interface TrustPageProps {
  onNavigate: (path: string) => void;
}

export const TrustPage: React.FC<TrustPageProps> = ({ onNavigate }) => {
  const [card, setCard] = useState<Record<string, unknown> | null>(null);
  const [drift, setDrift] = useState<Record<string, unknown> | null>(null);
  const [planHash, setPlanHash] = useState("");
  const [allocatedInr, setAllocatedInr] = useState("988000");
  const [budgetId, setBudgetId] = useState("BUDGET-DEMO-10L");
  const [receiptHmac, setReceiptHmac] = useState("");
  const [verifyRes, setVerifyRes] = useState<{ valid: boolean; verdict: string } | null>(null);

  const [erasureId, setErasureId] = useState("CR-001");
  const [erasureRes, setErasureRes] = useState<Record<string, unknown> | null>(null);
  const [dark, setDark] = useState(() => document.documentElement.dataset.theme === "dark");

  const toggleTheme = () => {
    const next = !dark;
    setDark(next);
    document.documentElement.dataset.theme = next ? "dark" : "light";
  };

  useEffect(() => {
    fetchModelCard()
      .then(setCard)
      .catch(() => {});
    fetchDriftReport()
      .then(setDrift)
      .catch(() => {});
  }, []);

  const handleVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await verifyReceipt({
      plan_hash: planHash.trim(),
      allocated_inr: Number(allocatedInr.replace(/[^0-9]/g, "")) || 0,
      budget_id: budgetId.trim(),
      receipt_hmac: receiptHmac.trim(),
    });
    setVerifyRes(res);
  };

  const handleErasure = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await simulateErasure(erasureId.trim().toUpperCase());
    setErasureRes(res);
  };

  const ttl = (card?.ttl_status || {}) as Record<string, unknown>;
  const evalSum = (card?.evaluation_summary || {}) as Record<string, unknown>;

  return (
    <main className="memo-column" style={{ paddingBottom: 48 }}>
      <div style={{ marginBottom: 16, display: "flex", justifyContent: "space-between", alignItems: "flex-end", gap: 12, flexWrap: "wrap" }}>
        <div>
          <div className="section-label">Governance & Audit Portal</div>
          <h1 className="serif-title" style={{ margin: 0, fontSize: 32 }}>
            Apriori Trust Center
          </h1>
        </div>
        <button className="btn btn-sm" onClick={toggleTheme}>
          {dark ? "Light Paper" : "Dark Telemetry"}
        </button>
      </div>

      <section className="card">
        <div className="section-label">Model Card & Provenance Lineage</div>
        {!card ? (
          <div className="mono" style={{ fontSize: 12, color: "var(--ink-muted)" }}>
            Loading /api/trust/model-card...
          </div>
        ) : (
          <div style={{ fontSize: 13 }}>
            <div style={{ fontWeight: 600, marginBottom: 6 }}>{String(card.model_name)}</div>
            <div className="mono" style={{ fontSize: 11.5, color: "var(--ink-secondary)", marginBottom: 10 }}>
              Schema: {String(card.version)} · Artifact SHA-256: {String(card.model_artifact_sha256)}
            </div>
            <p style={{ margin: "0 0 8px" }}>
              <strong>Intended Use:</strong> {String(card.intended_use)}
            </p>
            <p style={{ margin: "0 0 12px" }}>
              <strong>Out of Scope:</strong> {String(card.out_of_scope)}
            </p>
            <div className="verdict-grid" style={{ gridTemplateColumns: "repeat(3, 1fr)" }}>
              <div>
                <div className="verdict-metric-label">80% Empirical Coverage</div>
                <div className="verdict-metric-val">{String(evalSum.empirical_80pct_coverage ?? "-")}</div>
              </div>
              <div>
                <div className="verdict-metric-label">Quantile Crossing</div>
                <div className="verdict-metric-val">{String(evalSum.quantile_crossing_rate ?? "0.0")}</div>
              </div>
              <div>
                <div className="verdict-metric-label">Active Public Posts</div>
                <div className="verdict-metric-val">{String(ttl.active_post_rows ?? "-")}</div>
              </div>
            </div>
            <div className="mono" style={{ fontSize: 11, color: "var(--ink-muted)" }}>
              TTL Policy: {String(ttl.policy)} · Oldest Row: {String(ttl.oldest_fetched_at || "N/A")}
            </div>
          </div>
        )}
      </section>

      <div className="two-col">
        <section className="card" style={{ marginBottom: 0 }}>
          <div className="section-label">Interactive HMAC-SHA256 Receipt Verifier</div>
          <p style={{ fontSize: 12, color: "var(--ink-secondary)", marginTop: 0 }}>
            Paste an approved receipt from the Boardroom Sign-Off Brief. Changing even INR 1 triggers tamper detection.
          </p>
          <form onSubmit={handleVerify} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <input
              id="verify-plan-hash"
              name="plan_hash"
              className="text-input mono"
              placeholder="Plan Hash (64 hex chars)"
              value={planHash}
              onChange={(e) => setPlanHash(e.target.value)}
            />
            <input
              id="verify-allocated-inr"
              name="allocated_inr"
              className="text-input mono"
              placeholder="Allocated INR"
              value={allocatedInr}
              onChange={(e) => setAllocatedInr(e.target.value)}
            />
            <input
              id="verify-budget-id"
              name="budget_id"
              className="text-input mono"
              placeholder="Budget ID"
              value={budgetId}
              onChange={(e) => setBudgetId(e.target.value)}
            />
            <input
              id="verify-receipt-hmac"
              name="receipt_hmac"
              className="text-input mono"
              placeholder="Receipt HMAC-SHA256"
              value={receiptHmac}
              onChange={(e) => setReceiptHmac(e.target.value)}
            />
            <button className="btn btn-primary" type="submit">
              Verify Cryptographic Receipt
            </button>
          </form>
          {verifyRes && (
            <div
              className={`mono ${verifyRes.valid ? "status-live" : "status-danger"}`}
              style={{ marginTop: 10, padding: 10, borderRadius: 3, fontSize: 11.5 }}
            >
              {verifyRes.verdict}
            </div>
          )}
        </section>

        <section className="card" style={{ marginBottom: 0 }}>
          <div className="section-label">DPDP / Creator Opt-Out Dry-Run Simulator</div>
          <p style={{ fontSize: 12, color: "var(--ink-secondary)", marginTop: 0 }}>
            Demonstrates that raw API rows for any anonymized alias can be erased cleanly with zero impact on committed plan revisions.
          </p>
          <form onSubmit={handleErasure} style={{ display: "flex", gap: 8, marginBottom: 10 }}>
            <input
              id="erasure-creator-id"
              name="creator_alias_id"
              className="text-input mono"
              value={erasureId}
              onChange={(e) => setErasureId(e.target.value)}
              placeholder="CR-001"
            />
            <button className="btn btn-primary" type="submit">
              Dry-Run Erasure
            </button>
          </form>
          {erasureRes && (
            <pre
              className="mono"
              style={{
                background: "var(--bg-paper)",
                border: "1px solid var(--border-hairline)",
                padding: 10,
                fontSize: 11,
                overflowX: "auto",
              }}
            >
              {JSON.stringify(erasureRes, null, 2)}
            </pre>
          )}
        </section>
      </div>

      <section className="card" style={{ marginTop: 16 }}>
        <div className="section-label">Feature & Target Drift Monitor (PSI + Two-Sample KS)</div>
        {!drift ? (
          <div className="mono" style={{ fontSize: 12, color: "var(--ink-muted)" }}>
            Loading /api/trust/drift...
          </div>
        ) : (
          <>
            <div style={{ display: "flex", gap: 10, alignItems: "center", marginBottom: 10, fontSize: 12.5 }}>
              <span className={`tag ${drift.overall_status === "stable" ? "tag-ml" : "tag-override"}`}>
                Overall: {String(drift.overall_status)}
              </span>
              <span className="mono" style={{ fontSize: 11, color: "var(--ink-muted)" }}>
                Max feature PSI: {String(drift.max_feature_psi)} · Retrain recommended:{" "}
                {drift.retrain_recommended ? "YES" : "NO"}
              </span>
            </div>
            <div className="ledger-wrap">
              <table className="ledger-table" style={{ fontSize: 11.5 }}>
                <thead>
                  <tr>
                    <th>Feature</th>
                    <th className="num-right">PSI (Train→Test)</th>
                    <th className="num-right">PSI (Cal→Test)</th>
                    <th className="num-right">KS Stat</th>
                    <th className="num-right">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {((drift.feature_details || []) as Array<Record<string, unknown>>).map((row) => (
                    <tr key={String(row.feature)}>
                      <td className="mono">{String(row.feature)}</td>
                      <td className="mono num-right">{String(row.psi_train_to_test)}</td>
                      <td className="mono num-right">{String(row.psi_cal_to_test)}</td>
                      <td className="mono num-right">{String(row.ks_statistic)}</td>
                      <td className="num-right">
                        <span className={`tag ${row.status === "stable" ? "tag-ml" : "tag-override"}`}>
                          {String(row.status)}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>

      <footer className="page-footer">
        <button className="link-btn" onClick={() => onNavigate("/")}>Back to Living Decision Memo</button>
        <div className="footer-links">
          <button className="link-btn" onClick={() => onNavigate("/privacy")}>Privacy Policy</button>
          <button className="link-btn" onClick={() => onNavigate("/terms")}>Terms of Service</button>
        </div>
      </footer>
    </main>
  );
};
