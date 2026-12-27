import React from "react";
import type { PlanArtifact } from "../types/apriori";

const COLORS = ["#111111", "#0F6E4A", "#4A6B5D", "#A14B08", "#555550", "#2C4A5E", "#8A7A62"];
const inr = (n: number) => `₹${n.toLocaleString("en-IN")}`;

/** One glance answer to "where does the money go?" */
export const SpendSplit: React.FC<{ plan: PlanArtifact }> = ({ plan }) => {
  const parts = plan.allocations.map((a, i) => ({
    name: a.creator_alias_id, value: a.total_fee_inr, note: `${a.posts} post${a.posts > 1 ? "s" : ""}`, color: COLORS[i % COLORS.length],
  }));
  if (plan.unspent_inr > 0) parts.push({ name: "Unspent", value: plan.unspent_inr, note: "kept back", color: "#E5E4DF" });

  return (
    <section className="card split" aria-label="Where the money goes">
      <h2>Where {inr(plan.constraints.budget_inr)} goes</h2>
      <div className="split-bar" aria-hidden="true">
        {parts.map((p) => <i key={p.name} style={{ flexGrow: p.value, background: p.color }} />)}
      </div>
      <ul>
        {parts.map((p) => (
          <li key={p.name}>
            <b style={{ background: p.color }} aria-hidden="true" />
            <span>{p.name}, {p.note}</span>
            <strong>{inr(p.value)}</strong>
          </li>
        ))}
      </ul>
    </section>
  );
};
