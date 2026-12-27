import React from "react";
import { formatViews } from "../lib/api";

interface AprioriBandBarProps {
  q10: number;
  q50: number;
  q90: number;
  usualMedian: number;
  scaleMin: number;
  scaleMax: number;
}

function toLogPos(value: number, logMin: number, logMax: number): number {
  const safeVal = Math.max(value, 1);
  const logVal = Math.log10(safeVal);
  const span = Math.max(logMax - logMin, 0.5);
  return Math.min(98, Math.max(1, ((logVal - logMin) / span) * 100));
}

export const AprioriBandBar: React.FC<AprioriBandBarProps> = ({
  q10,
  q50,
  q90,
  usualMedian,
  scaleMin,
  scaleMax,
}) => {
  const logMin = Math.log10(Math.max(scaleMin, 100));
  const logMax = Math.log10(Math.max(scaleMax, scaleMin + 100));
  const leftPct = Math.min(96, toLogPos(q10, logMin, logMax));
  const rightPct = Math.min(99, Math.max(leftPct + 3, toLogPos(q90, logMin, logMax)));
  const midPct = Math.min(98, Math.max(leftPct, toLogPos(q50, logMin, logMax)));
  const usualPct = toLogPos(usualMedian, logMin, logMax);

  return (
    <div className="band-container">
      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11 }} className="mono">
        <span>{formatViews(q10)}</span>
        <strong style={{ color: "var(--ink-primary)" }}>{formatViews(q50)}</strong>
        <span>{formatViews(q90)}</span>
      </div>
      <div
        className="band-track"
        title={`80% Apriori Band (log scale): ${formatViews(q10)} to ${formatViews(q90)} (usual median ${formatViews(usualMedian)})`}
      >
        <div className="band-rail" />
        <div
          className="band-range"
          style={{ left: `${leftPct}%`, width: `${Math.max(2, rightPct - leftPct)}%` }}
        />
        <div className="band-usual" style={{ left: `${usualPct}%` }} />
        <div className="band-median" style={{ left: `${midPct}%` }} />
      </div>
      <div style={{ fontSize: 10.5, color: "var(--ink-muted)", whiteSpace: "nowrap" }} className="mono">
        Usual median: {formatViews(usualMedian)} · log scale
      </div>
    </div>
  );
};
