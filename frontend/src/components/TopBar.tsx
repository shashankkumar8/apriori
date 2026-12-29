import React from "react";
import { formatInr } from "../lib/api";

interface TopBarProps {
  route: string;
  onNavigate: (path: string) => void;
  budgetInr: number;
  vertical: string | null;
  mode: "LIVE" | "REPLAY" | "DEGRADED_MODE";
  lens: "executive" | "math";
  onLensChange: (lens: "executive" | "math") => void;
  drawerOpen: boolean;
  onToggleDrawer: () => void;
  conflictCount: number;
}

export const TopBar: React.FC<TopBarProps> = ({
  route,
  onNavigate,
  budgetInr,
  vertical,
  mode,
  lens,
  onLensChange,
  drawerOpen,
  onToggleDrawer,
  conflictCount,
}) => {
  return (
    <header className="topbar">
      <div className="topbar-left">
        <button className="wordmark" onClick={() => onNavigate("/")}>
          <span className="wordmark-main">Apriori</span>
          <span className="wordmark-sub">Capital Allocator</span>
        </button>
        <div className="topbar-divider" />
        <div className="budget-summary-chip tabular">
          {formatInr(budgetInr)} · {(vertical || "all verticals").replace("_", " ")}
        </div>
        <span
          className={`status-tag ${mode === "DEGRADED_MODE" ? "status-degraded" : "status-live"}`}
          title={
            mode === "DEGRADED_MODE"
              ? "LLM narration bypassed; deterministic ML + MILP active"
              : "Full ML + MILP + Firewall pipeline active"
          }
        >
          <span className="status-dot" />
          {mode}
        </span>
      </div>

      <div className="topbar-right">
        {(route === "/" || route === "/plan") && (
          <>
            <div className="segmented" role="group" aria-label="Audience Lens">
              <button
                className={lens === "executive" ? "active" : ""}
                onClick={() => onLensChange("executive")}
              >
                Executive
              </button>
              <button
                className={lens === "math" ? "active" : ""}
                onClick={() => onLensChange("math")}
              >
                Math Proof
              </button>
            </div>

            <button className="btn" onClick={onToggleDrawer}>
              {drawerOpen ? "Close Inspector" : "Inspector & Tax"}
              {conflictCount > 0 && !drawerOpen && (
                <span className="tag tag-override">{conflictCount}</span>
              )}
            </button>
          </>
        )}

        <button
          className="btn btn-ghost"
          onClick={() => onNavigate("/account")}
        >
          My plans
        </button>

        <button
          className="btn btn-ghost"
          onClick={() => onNavigate("/lab")}
        >
          Evidence Lab
        </button>

        <button
          className={`btn btn-ghost ${route === "/trust" ? "mono" : ""}`}
          onClick={() => onNavigate(route === "/trust" ? "/plan" : "/trust")}
        >
          {route === "/trust" ? "Back to Memo" : "Trust Center"}
        </button>
      </div>
    </header>
  );
};
