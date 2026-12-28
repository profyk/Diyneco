"use client";

/**
 * The charts every Diyneco app uses (dataviz method). Three validated series colours in a
 * fixed order (--color-chart, -2, -3; light and dark), thin columns with 4px rounded data ends
 * and 2px gaps, a hairline grid, a tooltip on hover and keyboard focus, and the same numbers as
 * a table under every plot, so nothing depends on seeing the chart. One scale per chart.
 */
import { type ReactNode, useEffect, useId, useRef, useState } from "react";

import { cn } from "./primitives";

export interface Point {
  /** Axis label. */
  label: string;
  value: number;
  /** Full text for the tooltip and the table. */
  tooltip: string;
}

export interface Series {
  key: string;
  label: string;
}

export interface StackPoint {
  label: string;
  /** Heading of the tooltip, e.g. the whole date. */
  title: string;
  values: Record<string, number>;
}

const FILL = ["fill-chart", "fill-chart-2", "fill-chart-3"];
const DOT = ["bg-chart", "bg-chart-2", "bg-chart-3"];

function niceMax(v: number): number {
  if (v <= 4) return 4;
  const pow = 10 ** Math.floor(Math.log10(v));
  // The middle line is half of this, so small counts only use even steps.
  for (const step of pow === 1 ? [6, 8, 10] : [1, 2, 3, 4, 5, 6, 8, 10]) if (step * pow >= v) return step * pow;
  return 10 * pow;
}

function compact(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(n >= 10_000_000 ? 0 : 1)}M`;
  return n >= 1000 ? `${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}K` : String(n);
}

/** Draws at the real width, so labels keep their size on a phone and on a wide screen. */
function useWidth(initial = 640) {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(initial);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => e && setWidth(Math.max(240, Math.round(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return { ref, width };
}

function Tip({ x, width, children }: { x: number; width: number; children: ReactNode }) {
  // Kept inside the plot: near an edge it opens towards the middle.
  const side = x < 90 ? "translate-x-0" : x > width - 90 ? "-translate-x-full" : "-translate-x-1/2";
  return (
    <div
      className={cn("pointer-events-none absolute top-0 z-10 w-max max-w-64 rounded-lg border border-line bg-surface px-3 py-2 text-xs text-ink shadow-float", side)}
      style={{ left: x }}
    >
      {children}
    </div>
  );
}

function AsTable({ head, rows }: { head?: string[]; rows: string[][] }) {
  return (
    <details className="mt-3 text-xs text-muted">
      <summary className="w-fit cursor-pointer rounded hover:text-ink">Show as a table</summary>
      <div className="mt-2 max-h-64 overflow-auto">
        <table className="w-full text-left">
          {head ? (
            <thead>
              <tr>
                {head.map((h) => (
                  <th key={h} className="py-1 pr-3 font-medium">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
          ) : null}
          <tbody>
            {rows.map((r, i) => (
              <tr key={i} className="border-t border-line">
                {r.map((c, n) => (
                  <td key={n} className="py-1 pr-3 tabular-nums text-ink">
                    {c}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

const TOP = 10;
const BOTTOM = 24;
const LEFT = 40;

function Grid({ ticks, y, width, format }: { ticks: number[]; y: (v: number) => number; width: number; format: (n: number) => string }) {
  return (
    <>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={LEFT} x2={width} y1={y(t)} y2={y(t)} className="stroke-line" strokeWidth={1} />
          <text x={LEFT - 8} y={y(t) + 4} textAnchor="end" className="fill-muted text-[11px] tabular-nums">
            {format(t)}
          </text>
        </g>
      ))}
    </>
  );
}

/** A column with a square foot and a 4px rounded top. */
function column(x: number, w: number, y0: number, y1: number, rounded: boolean): string {
  const r = rounded ? Math.min(4, y0 - y1, w / 2) : 0;
  return `M${x},${y0} V${y1 + r} Q${x},${y1} ${x + r},${y1} H${x + w - r} Q${x + w},${y1} ${x + w},${y1 + r} V${y0} Z`;
}

/** Columns split into up to three parts that add up, with a legend. */
export function StackedColumns({
  title,
  series,
  points,
  height = 220,
  format = compact,
  formatFull = String,
}: {
  title: string;
  series: Series[];
  points: StackPoint[];
  height?: number;
  /** Axis numbers. */
  format?: (n: number) => string;
  /** Tooltip and table numbers. */
  formatFull?: (n: number) => string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const { ref, width } = useWidth();
  const id = useId();
  const shownSeries = series.slice(0, FILL.length);
  const total = (p: StackPoint) => shownSeries.reduce((n, s) => n + Math.max(0, p.values[s.key] ?? 0), 0);
  const max = niceMax(Math.max(0, ...points.map(total)));
  const plotH = height - TOP - BOTTOM;
  const slot = (width - LEFT) / Math.max(points.length, 1);
  const bar = Math.max(2, Math.min(28, slot - 4));
  const every = Math.max(1, Math.ceil(points.length / Math.max(2, Math.floor(width / 80))));
  const y = (v: number) => TOP + plotH - (v / max) * plotH;
  const shown = hover !== null ? points[hover] : undefined;
  const many = shownSeries.length > 1;
  return (
    <figure>
      <figcaption className="sr-only">{title}</figcaption>
      {many ? (
        <ul className="mb-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
          {shownSeries.map((s, i) => (
            <li key={s.key} className="flex items-center gap-1.5">
              <span className={cn("size-2.5 rounded-[3px]", DOT[i])} aria-hidden />
              {s.label}
            </li>
          ))}
        </ul>
      ) : null}
      <div ref={ref} className="relative">
        <svg width={width} height={height} className="block max-w-full" role="group" aria-labelledby={`${id}-t`} onMouseLeave={() => setHover(null)}>
          <title id={`${id}-t`}>{title}</title>
          <Grid ticks={[0, max / 2, max]} y={y} width={width} format={format} />
          {points.map((p, i) => {
            const x = LEFT + i * slot + (slot - bar) / 2;
            const parts = shownSeries.map((s, n) => ({ n, v: Math.max(0, p.values[s.key] ?? 0) })).filter((s) => s.v > 0);
            let base = 0;
            return (
              <g key={p.title} className={cn("transition-opacity", hover !== null && hover !== i && "opacity-40")}>
                {parts.map((s, k) => {
                  const y0 = y(base) - (k ? 2 : 0); // a 2px gap between the parts
                  base += s.v;
                  const y1 = Math.min(y(base), y0 - 1);
                  return <path key={s.n} d={column(x, bar, y0, y1, k === parts.length - 1)} className={FILL[s.n]} />;
                })}
                {i % every === 0 ? (
                  <text x={x + bar / 2} y={height - 6} textAnchor="middle" className="fill-muted text-[11px]">
                    {p.label}
                  </text>
                ) : null}
                <rect
                  x={LEFT + i * slot}
                  y={TOP}
                  width={slot}
                  height={plotH}
                  fill="transparent"
                  tabIndex={0}
                  role="img"
                  aria-label={`${p.title}: ${many ? shownSeries.map((s) => `${s.label} ${formatFull(p.values[s.key] ?? 0)}`).join(", ") : formatFull(total(p))}`}
                  onMouseEnter={() => setHover(i)}
                  onFocus={() => setHover(i)}
                  onBlur={() => setHover(null)}
                />
              </g>
            );
          })}
        </svg>
        {shown && hover !== null ? (
          <Tip x={LEFT + hover * slot + slot / 2} width={width}>
            <p className="font-medium">{shown.title}</p>
            {many ? (
              <ul className="mt-1 space-y-0.5">
                {shownSeries.map((s, i) => (
                  <li key={s.key} className="flex items-center gap-2">
                    <span className={cn("size-2 rounded-[2px]", DOT[i])} aria-hidden />
                    <span className="text-muted">{s.label}</span>
                    <span className="ml-auto pl-3 tabular-nums">{formatFull(shown.values[s.key] ?? 0)}</span>
                  </li>
                ))}
              </ul>
            ) : null}
            <p className={cn("tabular-nums", many && "mt-1 border-t border-line pt-1 font-medium")}>{formatFull(total(shown))}</p>
          </Tip>
        ) : null}
      </div>
      <AsTable
        head={["", ...shownSeries.map((s) => s.label), ...(many ? ["Total"] : [])]}
        rows={points.map((p) => [p.title, ...shownSeries.map((s) => formatFull(p.values[s.key] ?? 0)), ...(many ? [formatFull(total(p))] : [])])}
      />
    </figure>
  );
}

/** Columns over time (one series): the title says what is plotted, so there is no legend. */
export function ColumnChart({ title, points, height = 200, format = compact }: { title: string; points: Point[]; height?: number; format?: (n: number) => string }) {
  const [hover, setHover] = useState<number | null>(null);
  const { ref, width } = useWidth();
  const id = useId();
  const max = niceMax(Math.max(0, ...points.map((p) => p.value)));
  const plotH = height - TOP - BOTTOM;
  const slot = (width - LEFT) / Math.max(points.length, 1);
  const bar = Math.max(2, Math.min(24, slot - 2));
  const every = Math.max(1, Math.ceil(points.length / Math.max(2, Math.floor(width / 80))));
  const y = (v: number) => TOP + plotH - (v / max) * plotH;
  const shown = hover !== null ? points[hover] : undefined;
  return (
    <figure>
      <figcaption className="sr-only">{title}</figcaption>
      <div ref={ref} className="relative">
        <svg width={width} height={height} className="block max-w-full" role="group" aria-labelledby={`${id}-t`} onMouseLeave={() => setHover(null)}>
          <title id={`${id}-t`}>{title}</title>
          <Grid ticks={[0, max / 2, max]} y={y} width={width} format={format} />
          {points.map((p, i) => {
            const x = LEFT + i * slot + (slot - bar) / 2;
            return (
              <g key={p.label + i}>
                {p.value > 0 ? (
                  <path d={column(x, bar, y(0), Math.min(y(p.value), y(0) - 1), true)} className={cn("fill-chart transition-opacity", hover !== null && hover !== i && "opacity-40")} />
                ) : null}
                {i % every === 0 ? (
                  <text x={x + bar / 2} y={height - 6} textAnchor="middle" className="fill-muted text-[11px]">
                    {p.label}
                  </text>
                ) : null}
                <rect
                  x={LEFT + i * slot}
                  y={TOP}
                  width={slot}
                  height={plotH}
                  fill="transparent"
                  tabIndex={0}
                  role="img"
                  aria-label={p.tooltip}
                  onMouseEnter={() => setHover(i)}
                  onFocus={() => setHover(i)}
                  onBlur={() => setHover(null)}
                />
              </g>
            );
          })}
        </svg>
        {shown && hover !== null ? (
          <Tip x={LEFT + hover * slot + slot / 2} width={width}>
            {shown.tooltip}
          </Tip>
        ) : null}
      </div>
      <AsTable rows={points.map((p) => [p.tooltip])} />
    </figure>
  );
}

/** One measure over time as a line with a soft fill, e.g. occupancy. */
export function LineChart({ title, points, max: fixedMax, height = 200, format = compact }: { title: string; points: Point[]; max?: number; height?: number; format?: (n: number) => string }) {
  const [hover, setHover] = useState<number | null>(null);
  const { ref, width } = useWidth();
  const id = useId();
  const max = fixedMax ?? niceMax(Math.max(0, ...points.map((p) => p.value)));
  const plotH = height - TOP - BOTTOM;
  const inner = width - LEFT - 12;
  const step = inner / Math.max(points.length - 1, 1);
  const x = (i: number) => LEFT + 4 + i * step;
  const y = (v: number) => TOP + plotH - (Math.min(v, max) / max) * plotH;
  const every = Math.max(1, Math.ceil(points.length / Math.max(2, Math.floor(width / 80))));
  const line = points.map((p, i) => `${i ? "L" : "M"}${x(i)},${y(p.value)}`).join(" ");
  const shown = hover !== null ? points[hover] : undefined;
  return (
    <figure>
      <figcaption className="sr-only">{title}</figcaption>
      <div ref={ref} className="relative">
        <svg width={width} height={height} className="block max-w-full" role="group" aria-labelledby={`${id}-t`} onMouseLeave={() => setHover(null)}>
          <title id={`${id}-t`}>{title}</title>
          <Grid ticks={[0, max / 2, max]} y={y} width={width} format={format} />
          {points.length ? (
            <>
              <path d={`${line} L${x(points.length - 1)},${y(0)} L${x(0)},${y(0)} Z`} className="fill-chart opacity-10" />
              <path d={line} fill="none" className="stroke-chart" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
            </>
          ) : null}
          {hover !== null && shown ? (
            <>
              <line x1={x(hover)} x2={x(hover)} y1={TOP} y2={TOP + plotH} className="stroke-muted" strokeWidth={1} strokeDasharray="3 3" />
              <circle cx={x(hover)} cy={y(shown.value)} r={5} className="fill-chart stroke-surface" strokeWidth={2} />
            </>
          ) : null}
          {points.map((p, i) => (
            <g key={p.label + i}>
              {i % every === 0 ? (
                <text x={x(i)} y={height - 6} textAnchor={i === 0 ? "start" : "middle"} className="fill-muted text-[11px]">
                  {p.label}
                </text>
              ) : null}
              <rect
                x={x(i) - step / 2}
                y={TOP}
                width={step}
                height={plotH}
                fill="transparent"
                tabIndex={0}
                role="img"
                aria-label={p.tooltip}
                onMouseEnter={() => setHover(i)}
                onFocus={() => setHover(i)}
                onBlur={() => setHover(null)}
              />
            </g>
          ))}
        </svg>
        {shown && hover !== null ? (
          <Tip x={x(hover)} width={width}>
            {shown.tooltip}
          </Tip>
        ) : null}
      </div>
      <AsTable rows={points.map((p) => [p.tooltip])} />
    </figure>
  );
}

/** Ranked horizontal bars: the name and its number are always written out. */
export function BarList({ rows, empty }: { rows: { key: string; label: ReactNode; value: number; display: ReactNode; detail?: ReactNode }[]; empty?: ReactNode }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  if (!rows.length) return <p className="py-6 text-center text-sm text-muted">{empty ?? "Nothing to show yet."}</p>;
  return (
    <ol className="flex flex-col gap-3.5">
      {rows.map((r) => (
        <li key={r.key} className="text-sm">
          <div className="flex items-baseline justify-between gap-3">
            <span className="min-w-0 truncate text-ink">{r.label}</span>
            <span className="shrink-0 font-medium tabular-nums text-ink">{r.display}</span>
          </div>
          <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-surface-2">
            <div className="h-full rounded-full bg-chart" style={{ width: `${r.value > 0 ? Math.max(2, (r.value / max) * 100) : 0}%` }} />
          </div>
          {r.detail ? <p className="mt-1 text-xs text-muted">{r.detail}</p> : null}
        </li>
      ))}
    </ol>
  );
}

/** Horizontal bars for a funnel: value and share of the first step beside each bar. */
export function FunnelBars({ steps }: { steps: { label: string; value: number }[] }) {
  const first = steps[0]?.value ?? 0;
  return (
    <BarList
      rows={steps.map((s) => ({
        key: s.label,
        label: s.label,
        value: s.value,
        display: (
          <>
            {s.value}
            <span className="font-normal text-muted"> · {first ? Math.round((s.value / first) * 100) : 0}%</span>
          </>
        ),
      }))}
    />
  );
}

/** A small trend inside a stat tile. Decoration only: the tile's words carry the number. */
export function Sparkline({ values, className }: { values: number[]; className?: string }) {
  if (values.length < 2 || !values.some((v) => v > 0)) return null;
  const max = Math.max(...values);
  const step = 100 / (values.length - 1);
  const d = values.map((v, i) => `${i ? "L" : "M"}${(i * step).toFixed(1)},${(29 - (v / max) * 26).toFixed(1)}`).join(" ");
  return (
    <svg viewBox="0 0 100 32" preserveAspectRatio="none" className={cn("h-8 w-full", className)} aria-hidden>
      <path d={`${d} L100,32 L0,32 Z`} className="fill-chart opacity-10" />
      <path d={d} fill="none" className="stroke-chart" strokeWidth={1.75} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
    </svg>
  );
}
