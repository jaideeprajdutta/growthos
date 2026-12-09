"use client";

import { formatDate, formatNumber } from "@/lib/utils";
import type { MetricTrendPoint } from "@/types";

/**
 * Small dependency-free SVG line chart. It plots only the persisted points it
 * is given; it never interpolates or fills missing periods.
 */
export function MetricChart({
  points,
  unit,
  targetValue,
  baselineValue,
  direction,
}: {
  points: MetricTrendPoint[];
  unit: string;
  targetValue: number | null;
  baselineValue: number | null;
  direction: string;
}) {
  if (points.length === 0) {
    return <p className="py-6 text-center text-sm text-fg-muted">No observations in this range.</p>;
  }
  const width = 640;
  const height = 200;
  const pad = { left: 48, right: 16, top: 16, bottom: 30 };
  const values = points.map((point) => point.value);
  const reference = [targetValue, baselineValue].filter((value): value is number => value !== null);
  const min = Math.min(...values, ...reference);
  const max = Math.max(...values, ...reference);
  const span = max - min || Math.abs(max) || 1;
  const x = (index: number) =>
    pad.left + (points.length === 1 ? (width - pad.left - pad.right) / 2 : (index / (points.length - 1)) * (width - pad.left - pad.right));
  const y = (value: number) =>
    pad.top + (1 - (value - min) / span) * (height - pad.top - pad.bottom);
  const path = points.map((point, index) => `${index === 0 ? "M" : "L"}${x(index).toFixed(1)},${y(point.value).toFixed(1)}`).join(" ");
  const summary = `Line chart of ${points.length} observation${points.length === 1 ? "" : "s"} from ${formatNumber(points[0].value)} to ${formatNumber(points[points.length - 1].value)} ${unit}.`;

  return (
    <figure>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={summary} className="h-auto w-full">
        <title>{summary}</title>
        <desc>Values are recorded observations. Missing periods are not interpolated.</desc>
        {[0, 0.5, 1].map((fraction) => {
          const value = min + span * fraction;
          return (
            <g key={fraction}>
              <line x1={pad.left} x2={width - pad.right} y1={y(value)} y2={y(value)} stroke="currentColor" className="text-line" strokeWidth="1" />
              <text x={pad.left - 6} y={y(value) + 3} textAnchor="end" className="fill-current font-mono text-[9px] text-fg-subtle">
                {formatNumber(value, 1)}
              </text>
            </g>
          );
        })}
        {baselineValue !== null ? (
          <g>
            <line x1={pad.left} x2={width - pad.right} y1={y(baselineValue)} y2={y(baselineValue)} stroke="currentColor" className="text-fg-subtle" strokeDasharray="4 4" strokeWidth="1" />
            <text x={width - pad.right} y={y(baselineValue) - 4} textAnchor="end" className="fill-current font-mono text-[9px] text-fg-subtle">baseline</text>
          </g>
        ) : null}
        {targetValue !== null ? (
          <g>
            <line x1={pad.left} x2={width - pad.right} y1={y(targetValue)} y2={y(targetValue)} stroke="currentColor" className="text-accent" strokeDasharray="2 3" strokeWidth="1.5" />
            <text x={width - pad.right} y={y(targetValue) - 4} textAnchor="end" className="fill-current font-mono text-[9px] text-accent">target</text>
          </g>
        ) : null}
        <path d={path} fill="none" stroke="currentColor" className="text-accent" strokeWidth="2" />
        {points.map((point, index) => (
          <circle key={point.observationId} cx={x(index)} cy={y(point.value)} r="3.5" className="fill-bg-raised stroke-current text-accent" strokeWidth="2">
            <title>{`${formatDate(point.periodEnd)}: ${formatNumber(point.value)} ${unit} (${point.valueType})`}</title>
          </circle>
        ))}
        <text x={pad.left} y={height - 8} className="fill-current font-mono text-[9px] text-fg-subtle">{formatDate(points[0].periodStart)}</text>
        <text x={width - pad.right} y={height - 8} textAnchor="end" className="fill-current font-mono text-[9px] text-fg-subtle">{formatDate(points[points.length - 1].periodEnd)}</text>
      </svg>
      <figcaption className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-[10px] uppercase tracking-[0.08em] text-fg-subtle">
        <span>{points.length} observed period{points.length === 1 ? "" : "s"}</span>
        <span>Desired direction: {direction}</span>
        {targetValue !== null ? <span>Target {formatNumber(targetValue)} {unit}</span> : <span>No target defined</span>}
        {baselineValue !== null ? <span>Baseline {formatNumber(baselineValue)} {unit}</span> : <span>No measured baseline</span>}
      </figcaption>
    </figure>
  );
}
