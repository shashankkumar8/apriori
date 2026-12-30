import {handoff} from "../lib/handoff";
import React, { useCallback, useEffect, useState } from "react";
import { formatInr } from "../lib/api";

type SavedPlan = {
  plan_id: string;
  status: string;
  allocated_inr: number;
  brief: string;
  created_at: string;
};

async function apiCall<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(
    path,
    body === undefined
      ? { credentials: "same-origin" }
      : {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
  );
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : "Check your email and use a password of at least 8 characters."
    );
  }
  return data as T;
}

export const AccountPage: React.FC<{ onNavigate: (p: string) => void }> = ({ onNavigate }) => {
  const [email, setEmail] = useState<string | null | undefined>(undefined);
  const [form, setForm] = useState({ email: "", password: "" });
  const [items, setItems] = useState<SavedPlan[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const me = await apiCall<{ email: string | null }>("/api/me");
      setEmail(me.email);
      setItems(me.email ? await apiCall<SavedPlan[]>("/api/my/plans") : []);
    } catch {
      setEmail(null);
      setError("The server is not reachable right now. Try again in a moment.");
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const submit = async (path: string) => {
    setBusy(true);
    setError("");
    try {
      await apiCall(path, form);
      handoff.active=undefined;
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="lab-shell">
      <main className="lab">
        <div className="lab-header">
          <div>
            <div className="section-label">Optional Workspace Accounts</div>
            <h1>My saved plans</h1>
            <p className="lab-lead">
              Use a demo account to revisit plans during this server session. The shared database resets on restart.
              Guest planning always stays open without signup.
            </p>
          </div>
          <div className="lab-nav-actions">
            <button className="btn" onClick={() => onNavigate("/")}>Home</button>
            <button className="btn btn-primary" onClick={() => onNavigate("/plan")}>Open Planner</button>
          </div>
        </div>

        {email === undefined && (
          <p className="mono" style={{ fontSize: 12, color: "var(--ink-muted)" }}>Checking session…</p>
        )}

        {email === null && (
          <section className="card" style={{ maxWidth: 460 }}>
            <div className="section-label">Sign In or Create Account</div>
            <form
              className="auth-form"
              onSubmit={(e) => {
                e.preventDefault();
                submit("/api/auth/login");
              }}
            >
              <label htmlFor="acct-email">
                Email
                <input
                  id="acct-email"
                  name="email"
                  type="email"
                  required
                  autoComplete="email"
                  className="text-input"
                  value={form.email}
                  onChange={(e) => setForm({ ...form, email: e.target.value })}
                />
              </label>
              <label htmlFor="acct-password">
                Password (min 8 characters)
                <input
                  id="acct-password"
                  name="password"
                  type="password"
                  required
                  minLength={8}
                  autoComplete="current-password"
                  className="text-input"
                  value={form.password}
                  onChange={(e) => setForm({ ...form, password: e.target.value })}
                />
              </label>
              <div style={{ display: "flex", gap: 8, marginTop: 6 }}>
                <button type="submit" className="btn btn-primary" disabled={busy}>
                  Sign in
                </button>
                <button
                  type="button"
                  className="btn"
                  disabled={busy}
                  onClick={() => submit("/api/auth/signup")}
                >
                  Create account
                </button>
              </div>
            </form>
          </section>
        )}

        {error && (
          <div className="card status-danger" role="alert" style={{ padding: "10px 14px", fontSize: 12.5 }}>
            {error}
          </div>
        )}

        {email && (
          <section className="card">
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                gap: 12,
                marginBottom: 14,
                flexWrap: "wrap",
              }}
            >
              <div>
                <div className="section-label" style={{ marginBottom: 2 }}>Signed In</div>
                <strong className="mono" style={{ fontSize: 13 }}>{email}</strong>
              </div>
              <button
                className="btn btn-sm"
                onClick={async () => {
                  await apiCall("/api/auth/logout", {});
                  handoff.active=undefined;
                  handoff.pending=undefined;
                  try { sessionStorage.removeItem("apriori.recovery"); } catch { /* disabled */ }
                  refresh();
                }}
              >
                Sign out
              </button>
            </div>

            {items.length === 0 ? (
              <p className="lab-note">
                No saved plans yet. Build a plan in the Planner while signed in and it will appear here.
              </p>
            ) : (
              <div className="ledger-wrap">
                <table className="ledger-table">
                  <thead>
                    <tr>
                      <th>Created</th>
                      <th>Brief</th>
                      <th className="num-right">Committed</th>
                      <th>Status</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {items.map((p) => (
                      <tr key={p.plan_id}>
                        <td className="mono">{new Date(p.created_at).toLocaleDateString("en-IN")}</td>
                        <td>{p.brief}</td>
                        <td className="num-right mono">{formatInr(p.allocated_inr)}</td>
                        <td>
                          <span className={`tag ${p.status === "DRAFT" ? "" : "tag-ml"}`}>
                            {p.status}
                          </span>
                        </td>
                        <td style={{ whiteSpace: "nowrap" }}>
                          <button
                            className="btn btn-sm"
                            style={{ marginRight: 6 }}
                            onClick={() => {
                              sessionStorage.setItem("apriori.brief", p.brief);
                              onNavigate("/plan");
                            }}
                          >
                            Plan again
                          </button>
                          <a
                            className="btn btn-sm"
                            style={{ textDecoration: "none" }}
                            href={`/api/plan/export-csv/${p.plan_id}`}
                            download={`${p.plan_id}.csv`}
                          >
                            CSV
                          </a>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        )}
      </main>
    </div>
  );
};
