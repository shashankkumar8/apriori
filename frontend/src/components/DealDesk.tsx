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

type Props = { loading: boolean; plan: PlanArtifact; onRates: (rates: Record<string, number>, strict: boolean) => void };

export const DealDesk: React.FC<Props> = ({ plan, onRates, loading }) => {
  const [card, setCard] = useState("");
  const [strict, setStrict] = useState(true);
  const [quotes, setQuotes] = useState<Record<string, string>>({});
  const rates: Record<string, number> = {};
  const issues: string[] = [];
  const lines = [...Object.entries(quotes).filter(([,v])=>v).map(([k,v])=>k+","+v), ...card.split("\n")];
  for (const line of lines) {
    if (!line.trim()) continue;
    const m = line.trim().match(/^(CR-\d{3,})\s*[,;\t ]\s*₹?\s*(\d+)$/i);
    if (!m || +m[2]<1000 || +m[2]>100000000) {
      issues.push("Use CR-001, 45000 with whole rupees from 1000 to 100000000. Omit thousands separators.");
      break;
    }
    const id=m[1].toUpperCase();
    if (rates[id]) issues.push("Duplicate quote for "+id);
    rates[id]=+m[2];
  }
  if(Object.keys(rates).length>500) issues.push("Maximum 500 quotes.");
  const exportRequest = () => {
    // Prefix formula characters so a spreadsheet never executes a cell.
    const cell = (v: string | number) => `"${String(v).replace(/^[=+\-@]/, "'$&").replace(/"/g, '""')}"`;
    const rows = [["plan_id", "vendor_ref", "quantity_posts", "unit_price_inr", "fee_source", "net_value_inr", "walk_away_inr", "currency"],
      ...plan.allocations.map((a) => [plan.plan_id, a.creator_alias_id, a.posts, a.unit_fee_inr, plan.constraints.price_overrides_inr[a.creator_alias_id] ? "entered" : "simulated", a.total_fee_inr, a.walk_away_price_inr, "INR"])];
    const url = URL.createObjectURL(new Blob([rows.map((r) => r.map(cell).join(",")).join("\r\n")], { type: "text/csv" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `purchase-request-${plan.plan_id}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  };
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
      <p>Enter one INR fee per creator for the campaign format. Quotes are user supplied and unverified. Use demo figures on this public server.</p>
      {plan.allocations.map((a) => {
        const quote = Number(quotes[a.creator_alias_id]);
        const top = a.walk_away_price_inr;
        const offer = Math.min(a.unit_fee_inr, top);
        const message = `Thanks for the quote. For ${a.posts} post(s) we can do ${rupees(offer)} per post. Can we close at that?`;
        return (
          <div className="desk-row" key={a.creator_alias_id}>
            <label>
              <span>{a.creator_alias_id}<small>{rupees(a.unit_fee_inr)} / post</small></span>
              <input aria-label={"Quote for "+a.creator_alias_id} type="number" min={1000} max={100000000} inputMode="numeric" placeholder="Quoted ₹ per post"
                value={quotes[a.creator_alias_id] || ""}
                onChange={(e) => setQuotes({ ...quotes, [a.creator_alias_id]: e.target.value })} />
            </label>
            {Number.isInteger(quote) && quote >= 1000 && quote <= 100000000 && (top <= 0 ? <p className="bad">No feasible counteroffer under this budget.</p> : quote <= top ? (
              <p className="good">{rupees(top - quote)} below the estimated ceiling of {rupees(top)}.</p>
            ) : (
              <p className="bad">
                {rupees(quote - top)} above the estimated ceiling of {rupees(top)}.{" "}
                <button className="btn btn-sm" onClick={() => {
                  navigator.clipboard?.writeText(message).then(() => setCopied(a.creator_alias_id), () => setCopied(""));
                }}>{copied === a.creator_alias_id ? "Copied" : "Copy counter-offer"}</button>{" "}
                <a href={`https://wa.me/?text=${encodeURIComponent(message)}`} target="_blank" rel="noreferrer">Send on WhatsApp</a>
              </p>
            ))}
          </div>
        );
      })}

      <h2>Paste a rate card</h2>
      <label>
        One creator per line. Example: CR-001, 45000
        <textarea rows={3} value={card} onChange={(e) => setCard(e.target.value)} style={{ width: "100%" }} />
      </label>
      <p>
        <label><input type="checkbox" checked={strict} onChange={e=>setStrict(e.target.checked)} /> Only consider quotes entered here. Replace earlier fees and exclude all other creators.</label>
        {issues.length>0 && <span role="alert">{issues[0]}</span>}
        <button className="btn" disabled={loading || !!issues.length || !Object.keys(rates).length} onClick={() => onRates(rates, strict)}>
          {loading?"Updating…":"Apply"} {Object.keys(rates).length} {Object.keys(rates).length===1?"quote":"quotes"}
        </button>{" "}
        <button className="btn" onClick={exportRequest}>Download purchase request (CSV)</button>
      </p>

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
