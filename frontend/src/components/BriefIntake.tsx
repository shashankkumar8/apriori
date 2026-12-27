import React, { useEffect, useState } from "react";
import { formatInr } from "../lib/api";
import type { BrandMemoryItem, PlanConstraints } from "../types/apriori";

interface BriefIntakeProps {
  constraints: PlanConstraints;
  loading: boolean;
  brandMemory: BrandMemoryItem[];
  onSubmitBrief: (next: PlanConstraints) => void;
}

const PRESETS: Array<{ label: string; brief: string; budget: number; vertical: string }> = [
  {
    label: "Sunscreen Launch (INR 10L)",
    brief:
      "We are launching a sunscreen for college students and we have INR 10,00,000. Prioritize predictable reach and avoid risky profiles.",
    budget: 1_000_000,
    vertical: "skincare_beauty",
  },
  {
    label: "Protein Snack Drop (INR 5L)",
    brief:
      "Launching high-protein hostel snacks for college gym beginners with INR 5,00,000 cap. Need strong downside floor.",
    budget: 500_000,
    vertical: "fitness_nutrition",
  },
  {
    label: "Coding Laptop Sprint (INR 15L)",
    brief:
      "Student coding laptop launch with INR 15,00,000 budget targeting Indian tech reviewers and long-form tutorials.",
    budget: 1_500_000,
    vertical: "tech_gadgets",
  },
];

export const BriefIntake: React.FC<BriefIntakeProps> = ({
  constraints,
  loading,
  brandMemory,
  onSubmitBrief,
}) => {
  const [brief, setBrief] = useState(constraints.brief_text);
  const [budget, setBudget] = useState(String(constraints.budget_inr));
  const [vertical, setVertical] = useState(constraints.vertical || "skincare_beauty");
  const [reserveRising, setReserveRising] = useState(Boolean(constraints.reserve_rising_slot));
  const [messyMode, setMessyMode] = useState(false);

  useEffect(() => {
    setBrief(constraints.brief_text);
    setBudget(String(constraints.budget_inr));
    setVertical(constraints.vertical || "all");
    setReserveRising(Boolean(constraints.reserve_rising_slot));
  }, [constraints.brief_text, constraints.budget_inr, constraints.vertical, constraints.reserve_rising_slot]);

  const handleRun = (e: React.FormEvent) => {
    e.preventDefault();
    const parsedBudget = Math.max(10_000, Number(budget.replace(/[^0-9]/g, "")) || 1_000_000);
    const isMessyAuto = messyMode || vertical === "all";
    onSubmitBrief({
      ...constraints,
      brief_text: brief.trim() || constraints.brief_text,
      budget_inr: parsedBudget,
      vertical: isMessyAuto ? null : vertical,
      verticals: isMessyAuto ? [] : [vertical],
      reserve_rising_slot: reserveRising,
      pinned_creators: [],
      excluded_creators: [],
      previous_slate: [],
    });
  };

  return (
    <section className="card">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, marginBottom: 10 }}>
        <div>
          <div className="section-label" style={{ marginBottom: 2 }}>
            Campaign Brief & Capital Envelope
          </div>
          <h1 className="serif-title" style={{ margin: 0, fontSize: 28, lineHeight: 1.15 }}>
            Pre-Spend Allocation Memo
          </h1>
        </div>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => setMessyMode((v) => !v)}
        >
          {messyMode ? "Compact Input" : "Paste Messy Brief"}
        </button>
      </div>

      <form onSubmit={handleRun}>
        {messyMode ? (
          <textarea
            id="messy-brief-textarea"
            name="brief_text"
            className="textarea-input"
            rows={3}
            value={brief}
            onChange={(e) => setBrief(e.target.value)}
            placeholder="Paste raw WhatsApp/Slack founder forward (e.g., Launching SPF 50 sunscreen for college students, 10L cap, no sketchy profiles, CFO wants predictable floor)..."
            style={{ marginBottom: 10 }}
          />
        ) : (
          <div style={{ display: "grid", gridTemplateColumns: "1fr 165px 180px auto", gap: 8, marginBottom: 10 }}>
            <input
              id="brief-text-input"
              name="brief_text"
              className="text-input"
              value={brief}
              onChange={(e) => setBrief(e.target.value)}
              placeholder="Describe your product launch, target audience, and constraints..."
            />
            <input
              id="budget-inr-input"
              name="budget_inr"
              className="text-input mono"
              value={budget}
              onChange={(e) => setBudget(e.target.value)}
              aria-label="Budget INR"
              placeholder="1000000"
            />
            <select
              id="vertical-select"
              name="vertical"
              className="select-input"
              value={vertical}
              onChange={(e) => setVertical(e.target.value)}
              aria-label="Campaign vertical"
            >
              <option value="skincare_beauty">Skincare & Beauty</option>
              <option value="college_lifestyle">College Lifestyle</option>
              <option value="tech_gadgets">Tech & Gadgets</option>
              <option value="fitness_nutrition">Fitness & Nutrition</option>
              <option value="food_beverages">Food & Beverages</option>
              <option value="all">All Verticals</option>
            </select>
            <button className="btn btn-primary" type="submit" disabled={loading}>
              {loading ? "Solving..." : "Generate Plan"}
            </button>
          </div>
        )}

        {messyMode && (
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, marginBottom: 10 }}>
            <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <label htmlFor="messy-budget-input" className="mono" style={{ fontSize: 11, color: "var(--ink-muted)" }}>Budget (INR):</label>
              <input
                id="messy-budget-input"
                name="budget_inr"
                className="text-input mono"
                style={{ width: 140 }}
                value={budget}
                onChange={(e) => setBudget(e.target.value)}
              />
            </div>
            <button className="btn btn-primary" type="submit" disabled={loading}>
              {loading ? "Solving MILP..." : "Parse & Allocate Capital"}
            </button>
          </div>
        )}
      </form>

      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
          <span className="mono" style={{ fontSize: 10.5, color: "var(--ink-muted)", textTransform: "uppercase" }}>
            Presets:
          </span>
          {PRESETS.map((p) => (
            <button
              key={p.label}
              type="button"
              className="btn btn-sm"
              disabled={loading}
              onClick={() => {
                setBrief(p.brief);
                setBudget(String(p.budget));
                setVertical(p.vertical);
                onSubmitBrief({
                  ...constraints,
                  brief_text: p.brief,
                  budget_inr: p.budget,
                  vertical: p.vertical,
                  verticals: [p.vertical],
                  reserve_rising_slot: reserveRising,
                  pinned_creators: [],
                  excluded_creators: [],
                  previous_slate: [],
                });
              }}
            >
              {p.label}
            </button>
          ))}
        </div>

        <label
          htmlFor="reserve-rising-toggle"
          style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12, cursor: "pointer" }}
        >
          <input
            id="reserve-rising-toggle"
            name="reserve_rising_slot"
            type="checkbox"
            checked={reserveRising}
            onChange={(e) => {
              const checked = e.target.checked;
              setReserveRising(checked);
              onSubmitBrief({
                ...constraints,
                reserve_rising_slot: checked,
              });
            }}
          />
          <span>Reserve 1 Rising-Creator Slot</span>
        </label>
      </div>

      {brandMemory.length > 0 && (
        <div
          style={{
            marginTop: 12,
            paddingTop: 10,
            borderTop: "1px solid var(--border-hairline)",
            display: "flex",
            flexWrap: "wrap",
            gap: 8,
            alignItems: "center",
            fontSize: 12,
          }}
        >
          <span className="mono" style={{ fontSize: 10.5, color: "var(--ink-muted)", textTransform: "uppercase" }}>
            Brand Playbook Memory:
          </span>
          {brandMemory.slice(0, 4).map((m) => (
            <span key={m.memory_id} className="tag">
              {m.rule_type === "rate_override"
                ? `${m.rule_key}: ${formatInr(Number(m.rule_value_json.unit_fee_inr || 0))}`
                : `${m.rule_key}: ${String(m.rule_value_json.note || m.rule_type)}`}
            </span>
          ))}
        </div>
      )}
    </section>
  );
};
