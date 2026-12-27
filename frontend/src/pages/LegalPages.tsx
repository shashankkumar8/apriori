import React from "react";

interface LegalPageProps {
  kind: "privacy" | "terms";
  onNavigate: (path: string) => void;
}

export const LegalPage: React.FC<LegalPageProps> = ({ kind, onNavigate }) => {
  return (
    <main className="memo-column" style={{ maxWidth: 820, paddingBottom: 48 }}>
      <div className="section-label">Governance Documentation</div>
      <h1 className="serif-title" style={{ margin: "0 0 16px", fontSize: 32 }}>
        {kind === "privacy" ? "Privacy Policy & Data Anonymization" : "Terms of Service & Derived Estimates"}
      </h1>

      <section className="card" style={{ fontSize: 13.5, lineHeight: 1.65 }}>
        {kind === "privacy" ? (
          <>
            <p>
              <strong>Public Metadata Only:</strong> Apriori ingests exclusively publicly available
              YouTube channel and video statistics via official YouTube Data API v3 endpoints. Zero
              private PII, non-public messages, or direct creator contact data is collected.
            </p>
            <p>
              <strong>Salted-SHA256 Pseudonymization:</strong> Every creator identifier is hashed
              at ingestion into opaque aliases (CR-001 through CR-NNN). Real channel names, handles,
              URLs, emails, and thumbnails are stripped prior to database storage and export.
            </p>
            <p>
              <strong>30-Day Platform TTL:</strong> In accordance with YouTube API Services
              Developer Policies Section III.E.4, raw API post metadata carries a fetch timestamp
              and is automatically eligible for purge after 30 calendar days without disrupting
              decoupled campaign audit logs.
            </p>
          </>
        ) : (
          <>
            <p>
              <strong>Apriori Derived Estimates:</strong> All reach forecasts, 80% Apriori Bands,
              Walk-Away Price ceilings, and anomaly flags are statistical estimates derived from
              historical public data, not guarantees of future platform performance.
            </p>
            <p>
              <strong>Non-Accusatory Governance:</strong> Campaign Auditor flags identify
              statistical pattern deviations for human verification and never assert fraudulent
              intent or automated bot verdicts.
            </p>
            <p>
              <strong>Illustrative Tax Calculations:</strong> Indian GST and Income-tax Act, 2025
              Section 393(1) TDS schedules are illustrative budgeting estimates and must be
              confirmed with a qualified Chartered Accountant prior to disbursement.
            </p>
          </>
        )}
      </section>

      <button className="btn" onClick={() => onNavigate("/")}>
        Return to Workspace
      </button>
    </main>
  );
};
