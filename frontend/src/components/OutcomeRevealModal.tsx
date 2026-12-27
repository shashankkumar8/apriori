import React, { useState } from "react";
import { formatViews, saveBrandMemory } from "../lib/api";
import type { RevealOutcomesResponse } from "../types/apriori";

interface OutcomeRevealModalProps {
  data: RevealOutcomesResponse | null;
  onClose: () => void;
  onLessonSaved: () => void;
}

export const OutcomeRevealModal: React.FC<OutcomeRevealModalProps> = ({
  data,
  onClose,
  onLessonSaved,
}) => {
  const [saved, setSaved] = useState(false);

  if (!data) return null;

  const handleSaveLesson = async () => {
    await saveBrandMemory({
      brand_name: "Apriori Demo Brand",
      rule_type: "post_mortem_lesson",
      rule_key: `reveal_${data.plan_id}`,
      rule_value_json: {
        note: `Oct-Dec reveal hit rate ${(data.band_hit_rate * 100).toFixed(0)}% (${formatViews(data.total_realized_views)} realized views)`,
      },
    });
    setSaved(true);
    onLessonSaved();
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true">
      <div className="modal-card">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: 14 }}>
          <div>
            <div className="section-label">Closed-Loop Proof (Unseen Future Split)</div>
            <h2 className="serif-title" style={{ margin: 0, fontSize: 28 }}>
              Fast-Forward 30 Days: Actual Outcomes Revealed
            </h2>
            <div className="mono" style={{ fontSize: 11, color: "var(--ink-muted)", marginTop: 4 }}>
              Window: {data.test_window} · Provenance: Real Public YouTube Posts
            </div>
          </div>
          <button className="btn btn-sm" onClick={onClose}>
            Close
          </button>
        </div>

        <div className="verdict-grid" style={{ gridTemplateColumns: "repeat(3, 1fr)" }}>
          <div>
            <div className="verdict-metric-label">80% Band Hit Rate</div>
            <div className="verdict-metric-val">{(data.band_hit_rate * 100).toFixed(1)}%</div>
            <div className="verdict-metric-sub">{data.creators_graded} creators graded</div>
          </div>
          <div>
            <div className="verdict-metric-label">Predicted Median Reach</div>
            <div className="verdict-metric-val">{formatViews(data.total_predicted_median_views)}</div>
            <div className="verdict-metric-sub">Pre-spend calibrated forecast</div>
          </div>
          <div>
            <div className="verdict-metric-label">Realized Future Views</div>
            <div className="verdict-metric-val" style={{ color: "var(--accent-ok)" }}>
              {formatViews(data.total_realized_views)}
            </div>
            <div className="verdict-metric-sub">Unseen Oct-Dec actuals</div>
          </div>
        </div>

        <div className="section-label">Creator-Level Realized Grading</div>
        <table className="ledger-table" style={{ fontSize: 12, marginBottom: 16 }}>
          <thead>
            <tr>
              <th>Creator</th>
              <th className="num-right">80% Forecast Band</th>
              <th className="num-right">Realized Mean</th>
              <th className="num-right">Unseen Posts</th>
              <th className="num-right">Verdict</th>
            </tr>
          </thead>
          <tbody>
            {data.graded_creators.map((row) => (
              <tr key={row.creator_alias_id}>
                <td className="mono" style={{ fontWeight: 600 }}>{row.creator_alias_id}</td>
                <td className="mono num-right">
                  {formatViews(row.pred_q10)} - {formatViews(row.pred_q90)}
                </td>
                <td className="mono num-right" style={{ fontWeight: 600 }}>
                  {formatViews(row.realized_mean_views)}
                </td>
                <td className="mono num-right">{row.n_unseen_test_posts}</td>
                <td className="num-right">
                  <span className={`tag ${row.inside_80pct_band ? "tag-ml" : "tag-override"}`}>
                    {row.inside_80pct_band ? "Inside 80% Band" : "Outside Band"}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>

        <div className="section-label">Portfolio Regret Scorecard vs. Most-Followed Baseline (INR 10L)</div>
        <table className="ledger-table" style={{ fontSize: 12, marginBottom: 16 }}>
          <thead>
            <tr>
              <th>Pricing Regime</th>
              <th className="num-right">Apriori Realized</th>
              <th className="num-right">Most-Followed</th>
              <th className="num-right">Lift vs. Most-Followed</th>
              <th className="num-right">Decision Regret</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(data.check_4_benchmark_regimes).map(([regime, vals]) => (
              <tr key={regime}>
                <td className="mono">{regime}</td>
                <td className="mono num-right">{formatViews(vals.apriori_realized_views)}</td>
                <td className="mono num-right">{formatViews(vals.most_followed_realized_views)}</td>
                <td className="mono num-right" style={{ color: "var(--accent-ok)", fontWeight: 600 }}>
                  +{vals.apriori_lift_vs_most_followed_pct.toFixed(1)}%
                </td>
                <td className="mono num-right">
                  {vals.apriori_decision_regret_pct.toFixed(1)}% vs {vals.most_followed_decision_regret_pct.toFixed(1)}%
                </td>
              </tr>
            ))}
          </tbody>
        </table>

        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <button className="btn btn-primary" disabled={saved} onClick={handleSaveLesson}>
            {saved ? "Saved to Brand Playbook" : "Save Lesson to Next Quarter Playbook"}
          </button>
          <button className="btn" onClick={onClose}>
            Done
          </button>
        </div>
      </div>
    </div>
  );
};
