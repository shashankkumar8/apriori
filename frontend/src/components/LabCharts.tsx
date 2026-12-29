import React, { useEffect, useState } from "react";

export type LabPost = { date: string; low: number; mid: number; high: number; actual: number };

export interface LabResults {
  data: {
    source: string;
    videos: number;
    eligible: number;
    creators: number;
    train: number;
    cal: number;
    test: number;
    train_until?: string;
    test_from?: string;
    caveat: string;
  };
  chosen_model: string;
  ablation: { model: string; log_mae: number; within_2x: number }[];
  gain_vs_best_simple: { baseline: string; pct: number; ci95: number[] };
  calibration: Record<
    string,
    { coverage: number; median_width_ratio: number; weekly: { week: string; coverage: number }[] }
  >;
  rolling_origin: {
    test_from: string;
    n: number;
    model: number;
    recent_median: number;
    recent_average: number;
  }[];
  portfolio: {
    windows: number;
    budget_inr_simulated?: number;
    duan_smearing_factors_cal?: Record<string, number>;
    total_real_views: Record<string, number>;
    worst_window_views?: Record<string, number>;
  };
  llm_baseline?: {
    status: string;
    model?: string;
    n?: number;
    log_mae?: number;
    wape?: number | null;
    lift_direction_accuracy?: number | null;
    our_log_mae_same_videos?: number;
  };
  delay_to_memory_diagnostic?: {
    tau_delay_days: number;
    ar1_phi: number;
    memory_length_L_days: number;
    delay_to_memory_r: number;
    recommended_calibration: string;
  };
  tau_daci_summary?: {
    delay_tau: number;
    empirical_coverage: number;
    final_mean_alpha: number;
  };
  pilot: { creators?: number; shrinkage_k?: number; curve: { pilots: number; log_mae: number }[] };
  examples: { creator: string; posts: LabPost[] }[];
}

export function useLab() {
  const [lab, setLab] = useState<LabResults | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    fetch("/lab_results.json")
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then(setLab)
      .catch(() => setFailed(true));
  }, []);
  return { lab, failed };
}

const shortViews = (n: number) =>
  n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}k` : `${Math.round(n)}`;

/** Forecast ranges as vertical bars, median tick, real outcomes as dots (log10 scale). */
export const ForecastChart: React.FC<{ posts: LabPost[]; reveal: boolean; dark?: boolean }> = ({
  posts,
  reveal,
  dark = false,
}) => {
  if (!posts.length) return null;
  const all = posts.flatMap((p) => [p.low, p.high, p.actual]).map((v) => Math.log10(Math.max(v, 1) + 1));
  const min = Math.min(...all) - 0.12;
  const max = Math.max(...all) + 0.12;
  const span = Math.max(max - min, 0.5);
  const y = (v: number) => 226 - ((Math.log10(Math.max(v, 1) + 1) - min) / span) * 202;
  const step = 540 / posts.length;
  const ticks = [100, 1e3, 1e4, 1e5, 1e6, 1e7].filter((t) => Math.log10(t) > min && Math.log10(t) < max);

  return (
    <svg
      viewBox="0 0 600 258"
      className={dark ? "fc fc-dark" : "fc"}
      role="img"
      aria-label="Forecast ranges and real views per video"
    >
      {ticks.map((t) => (
        <g key={t}>
          <line x1="48" x2="592" y1={y(t)} y2={y(t)} className="grid" />
          <text x="42" y={y(t) + 4} textAnchor="end">
            {shortViews(t)}
          </text>
        </g>
      ))}
      {posts.map((p, i) => {
        const x = 52 + step * i + step / 2;
        const inside = p.actual >= p.low && p.actual <= p.high;
        return (
          <g key={`${p.date}-${i}`}>
            <line
              x1={x}
              x2={x}
              y1={y(p.low)}
              y2={y(p.high)}
              className="band"
              strokeWidth={Math.min(18, step * 0.48)}
            />
            <line x1={x - 10} x2={x + 10} y1={y(p.mid)} y2={y(p.mid)} className="mid" />
            {reveal && (
              <circle
                cx={x}
                cy={y(p.actual)}
                r="5.5"
                className={inside ? "hit" : "miss"}
                style={{ animationDelay: `${i * 55}ms` }}
              >
                <title>{`Real: ${shortViews(p.actual)}. Forecast: ${shortViews(p.low)} to ${shortViews(p.high)}`}</title>
              </circle>
            )}
            <text x={x} y="248" textAnchor="middle">
              {p.date}
            </text>
          </g>
        );
      })}
    </svg>
  );
};

export const Bars: React.FC<{
  rows: { label: string; value: number; mark?: boolean; tone?: "ok" | "warn" | "default" }[];
  format: (v: number) => string;
}> = ({ rows, format }) => {
  const max = Math.max(...rows.map((r) => Math.abs(r.value)), 1e-6);
  return (
    <ul className="bars">
      {rows.map((r) => {
        const cls = r.tone === "ok" ? "on ok" : r.tone === "warn" ? "on warn" : r.mark ? "on" : "";
        return (
          <li key={r.label} className={cls}>
            <span>{r.label}</span>
            <span className="bar-track">
              <i style={{ width: `${Math.min(100, (Math.max(r.value, 0) / max) * 100)}%` }} />
            </span>
            <b>{format(r.value)}</b>
          </li>
        );
      })}
    </ul>
  );
};
