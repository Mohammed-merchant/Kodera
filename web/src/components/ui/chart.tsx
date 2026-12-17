"use client";

// Chart wrappers (Recharts) with our tokens: thin ink and vermilion lines, quiet grid, mono axis
// labels, a tooltip in the surface style, a one-time draw-in. Every chart also renders a visually
// hidden table, so the numbers reach screen readers.
import { motion, useReducedMotion } from "motion/react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

export type Series = { key: string; label: string; color: "chart-1" | "chart-2" | "chart-3"; dashed?: boolean };

const axis = { fontSize: 11, fontFamily: "var(--font-mono)", fill: "var(--ink-3)" };

function ChartTooltip({ active, payload, label, series, formatLabel }: {
  active?: boolean;
  payload?: { dataKey?: string | number; value?: number }[];
  label?: string;
  series: Series[];
  formatLabel?: (l: string) => string;
}) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-md border border-border bg-surface px-3 py-2 text-sm shadow-float">
      <div className="mb-1 text-ink-3">{formatLabel ? formatLabel(String(label)) : label}</div>
      {series.map((s) => {
        const v = payload.find((p) => p.dataKey === s.key)?.value;
        return (
          <div key={s.key} className="flex items-center gap-2">
            <span className="h-0.5 w-3 rounded-full" style={{ background: `var(--${s.color})` }} aria-hidden />
            <span className="text-ink-2">{s.label}</span>
            <span className="ml-auto pl-4 font-medium text-ink tabular">{v ?? "–"}</span>
          </div>
        );
      })}
    </div>
  );
}

/** One-time draw-in: a cover in the surface colour over the plot area scales away from left to
 * right (transform only). Recharts' own animation is off: its clip never advanced in our setup. */
function DrawIn({ reduce }: { reduce: boolean }) {
  if (reduce) return null;
  return (
    <motion.div
      aria-hidden
      className="pointer-events-none absolute inset-y-0 right-0 left-[30px] z-[1] origin-right bg-surface"
      initial={{ scaleX: 1 }}
      animate={{ scaleX: 0 }}
      transition={{ duration: 0.5, ease: [0.2, 0.8, 0.2, 1], delay: 0.05 }}
    />
  );
}

function Legend({ series }: { series: Series[] }) {
  return (
    <div className="mb-3 flex flex-wrap gap-4 text-sm text-ink-2">
      {series.map((s) => (
        <span key={s.key} className="inline-flex items-center gap-2">
          <svg width="16" height="4" aria-hidden>
            <line x1="0" y1="2" x2="16" y2="2" stroke={`var(--${s.color})`} strokeWidth="2" strokeDasharray={s.dashed ? "4 3" : undefined} />
          </svg>
          {s.label}
        </span>
      ))}
    </div>
  );
}

function A11yTable<T extends Record<string, unknown>>({ data, x, series, caption }: { data: T[]; x: keyof T; series: Series[]; caption: string }) {
  return (
    <table className="sr-only">
      <caption>{caption}</caption>
      <thead>
        <tr>
          <th scope="col">{String(x)}</th>
          {series.map((s) => (
            <th key={s.key} scope="col">{s.label}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {data.map((d, i) => (
          <tr key={i}>
            <td>{String(d[x])}</td>
            {series.map((s) => (
              <td key={s.key}>{String(d[s.key] ?? "")}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Trend over time: first series as a filled line, the rest as lines (dashed if asked). */
export function TrendChart<T extends Record<string, unknown>>({
  data,
  x,
  series,
  caption,
  height = 240,
  formatX,
}: {
  data: T[];
  x: keyof T & string;
  series: Series[];
  caption: string;
  height?: number;
  formatX?: (v: string) => string;
}) {
  const reduce = useReducedMotion();
  return (
    <figure className="min-w-0">
      <Legend series={series} />
      <div style={{ height }} aria-hidden className="relative">
        <DrawIn reduce={!!reduce} />
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: -18 }}>
            <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
            <XAxis dataKey={(d: T) => d[x]} tick={axis} tickLine={false} axisLine={false} tickFormatter={formatX} minTickGap={24} />
            <YAxis tick={axis} tickLine={false} axisLine={false} allowDecimals={false} width={44} />
            <Tooltip
              cursor={{ stroke: "var(--border-strong)", strokeWidth: 1 }}
              content={<ChartTooltip series={series} formatLabel={formatX} />}
            />
            {series.map((s, i) => (
              <Area
                key={s.key}
                type="monotone"
                dataKey={s.key}
                stroke={`var(--${s.color})`}
                strokeWidth={i === 0 ? 2 : 1.75}
                strokeDasharray={s.dashed ? "5 4" : undefined}
                fill={i === 0 ? `var(--${s.color})` : "transparent"}
                fillOpacity={i === 0 ? 0.06 : 0}
                isAnimationActive={false}
                dot={false}
                activeDot={{ r: 3.5, strokeWidth: 2, stroke: "var(--surface)" }}
              />
            ))}
          </AreaChart>
        </ResponsiveContainer>
      </div>
      <A11yTable data={data} x={x} series={series} caption={caption} />
    </figure>
  );
}

/** Comparing categories (outcomes, peak hours). */
export function BarsChart<T extends Record<string, unknown>>({
  data,
  x,
  series,
  caption,
  height = 220,
}: {
  data: T[];
  x: keyof T & string;
  series: Series[];
  caption: string;
  height?: number;
}) {
  const reduce = useReducedMotion();
  return (
    <figure className="min-w-0">
      {series.length > 1 && <Legend series={series} />}
      <div style={{ height }} aria-hidden className="relative">
        <DrawIn reduce={!!reduce} />
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: -18 }}>
            <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
            <XAxis
              dataKey={(d: T) => d[x]}
              tick={axis}
              tickLine={false}
              axisLine={false}
              interval={0}
              tickFormatter={(v: string) => (String(v).length > 14 ? `${String(v).slice(0, 13)}…` : String(v))}
            />
            <YAxis tick={axis} tickLine={false} axisLine={false} allowDecimals={false} width={44} />
            <Tooltip cursor={{ fill: "var(--sunken)" }} content={<ChartTooltip series={series} />} />
            {series.map((s) => (
              <Bar key={s.key} dataKey={s.key} fill={`var(--${s.color})`} radius={[3, 3, 0, 0]} maxBarSize={28}
                isAnimationActive={false} />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <A11yTable data={data} x={x} series={series} caption={caption} />
    </figure>
  );
}
