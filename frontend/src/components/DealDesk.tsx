import React, { useState } from "react";
import type { PlanArtifact } from "../types/apriori";

type Saved = {
  id: string; brief: string; date: string; spend: number;
  low: number; mid: number; high: number; actual?: number;
};
const KEY = "apriori.campaigns";
const rupees = (n: number) => `₹${Math.round(n).toLocaleString("en-IN")}`;

const load = (): Saved[] => {
  try { return JSON.parse(localStorage.getItem(KEY) || "[]") as Saved[]; } catch { return []; }
};

export const DealDesk: React.FC<{ plan: PlanArtifact }> = ({ plan }) => {
  const [quotes, setQuotes] = useState<Record<string, string>>({});
  const [saved, setSaved] = useState<Saved[]>(load);
  const [copied, setCopied] = useState("");

  const persist = (next: Saved[]) => {
    setSaved(next);
    try { localStorage.setItem(KEY, JSON.stringify(next)); } catch { /* storage blocked */ }
  };

  const save = () =>
    persist([{ id: plan.plan_id, brief: plan.constraints.brief_text, date: new Date().toISOString().slice(0, 10),
      spend: plan.allocated_inr, low: plan.total_views_q10, mid: plan.total_views_q50, high: plan.total_views_q90 },
      ...saved.filter((s) => s.id !== plan.plan_id)].slice(0, 20));

  const remind = () => {
    const day = new Date(Date.now() + 14 * 864e5).toISOString().slice(0, 10).replace(/-/g, "");
    const ics = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Apriori//EN", "BEGIN:VEVENT", `UID:${plan.plan_id}@apriori`,
      `DTSTAMP:${day}T000000Z`, `DTSTART;VALUE=DATE:${day}`, "SUMMARY:Log campaign results in Apriori",
      `DESCRIPTION:Plan ${plan.plan_id}. Enter actual views to see how the forecast did.`,
      "END:VEVENT", "END:VCALENDAR"].join("\r\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([ics], { type: "text/calendar" }));
    a.download = "apriori-results-reminder.ics";
    a.click();
    URL.revokeObjectURL(a.href);
  };

  const graded = saved.filter((s) => s.actual !== undefined);
  const hits = graded.filter((s) => s.actual! >= s.low && s.actual! <= s.high).length;

  return (
    <section className="card desk">
      <h2>Check an agency quote</h2>
      {plan.allocations.map((a) => {
        const quote = Number(quotes[a.creator_alias_id]);
        const top = a.walk_away_price_inr;
        const offer = Math.min(a.unit_fee_inr, top);
        const message = `Thanks for the quote. For ${a.posts} post(s) we can do ${rupees(offer)} per post. Can we close at that?`;
        return (
          <div className="desk-row" key={a.creator_alias_id}>
            <label>
              {a.creator_alias_id}
              <input type="number" min={0} inputMode="numeric" placeholder="Quoted ₹ per post"
                value={quotes[a.creator_alias_id] || ""}
                onChange={(e) => setQuotes({ ...quotes, [a.creator_alias_id]: e.target.value })} />
            </label>
            {quote > 0 && (top <= 0 ? <p className="bad">Skip at any price under this budget.</p> : quote <= top ? (
              <p className="good">Accept. {rupees(top - quote)} below your ceiling of {rupees(top)}.</p>
            ) : (
              <p className="bad">
                {rupees(quote - top)} above your ceiling of {rupees(top)}.{" "}
                <button className="btn btn-sm" onClick={() => {
                  navigator.clipboard?.writeText(message).then(() => setCopied(a.creator_alias_id), () => setCopied(""));
                }}>{copied === a.creator_alias_id ? "Copied" : "Copy counter-offer"}</button>{" "}
                <a href={`https://wa.me/?text=${encodeURIComponent(message)}`} target="_blank" rel="noreferrer">Send on WhatsApp</a>
              </p>
            ))}
          </div>
        );
      })}

      <h2>Your campaigns</h2>
      <p>
        <button className="btn btn-primary" onClick={save}>Save this plan</button>{" "}
        <button className="btn" onClick={remind}>Remind me in 14 days</button>
      </p>
      {saved.length === 0 && <p>Save a plan, then come back with the real views to see how close it was.</p>}
      {graded.length > 0 && <p><strong>Your record:</strong> {hits} of {graded.length} results landed inside the forecast range.</p>}
      {saved.map((s) => (
        <div className="desk-row" key={s.id}>
          <span>{s.date} · {rupees(s.spend)} · {s.brief.slice(0, 60)}</span>
          <label>
            Actual views
            <input type="number" min={0} inputMode="numeric" value={s.actual ?? ""}
              onChange={(e) => persist(saved.map((x) => x.id === s.id
                ? { ...x, actual: e.target.value === "" ? undefined : Number(e.target.value) } : x))} />
          </label>
          {s.actual !== undefined && (
            <p className={s.actual < s.low ? "bad" : "good"}>
              {s.actual < s.low ? "Below" : s.actual > s.high ? "Above" : "Inside"} the range of{" "}
              {Math.round(s.low).toLocaleString("en-IN")} to {Math.round(s.high).toLocaleString("en-IN")}.
            </p>
          )}
        </div>
      ))}
      <p className="note">Saved in this browser only.</p>
    </section>
  );
};
