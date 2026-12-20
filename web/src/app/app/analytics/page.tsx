"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { BarsChart, TrendChart } from "@/components/ui/chart";
import { ErrorState, PageHeader, Panel, Skeleton, StatCard } from "@/components/ui/data";
import { Select } from "@/components/ui/select";
import { api, unwrap } from "@/lib/api/client";
import { fmt } from "@/lib/format";

type Analytics = {
  days: number;
  series: { date: string; calls: number; booked: number }[];
  heatmap: number[][];
  outcomes: Record<string, number>;
  top_questions: { question: string; count: number }[];
  missed_reasons: { reason: string; count: number }[];
  conversion: { calls: number; answered: number; booked: number; booking_rate: number; contacts: number; converted: number };
};
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** Peak hours: one cell per weekday and hour, darker = more calls (with the number in the cell
 * title and a table for screen readers). Uses accent opacity steps, not a gradient. */
function Heatmap({ grid }: { grid: number[][] }) {
  const max = Math.max(1, ...grid.flat());
  const hours = Array.from({ length: 24 }, (_, h) => h);
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-separate border-spacing-[3px] text-xs" aria-label="Calls by weekday and hour">
        <thead>
          <tr>
            <th className="w-10" />
            {hours.map((h) => <th key={h} scope="col" className="font-mono font-normal text-ink-3">{h % 3 === 0 ? h : ""}<span className="sr-only">{h}:00</span></th>)}
          </tr>
        </thead>
        <tbody>
          {grid.map((row, d) => (
            <tr key={d}>
              <th scope="row" className="pr-2 text-left font-mono font-normal text-ink-3">{DAYS[d]}</th>
              {row.map((n, h) => (
                <td key={h} title={`${DAYS[d]} ${h}:00 – ${n} calls`} className="h-6 min-w-4 rounded-sm"
                  style={{ background: n ? `color-mix(in srgb, var(--accent) ${Math.round(15 + (n / max) * 85)}%, transparent)` : "var(--sunken)" }}>
                  <span className="sr-only">{n}</span>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function AnalyticsPage() {
  const [days, setDays] = useState("30");
  const q = useQuery({ queryKey: ["tenant", "analytics", days], queryFn: async () => (await unwrap(api.GET("/tenant/analytics", { params: { query: { days: Number(days) } } }))) as unknown as Analytics });
  const a = q.data;
  return (
    <>
      <PageHeader title="Analytics" description="How calls are going, when people call, and what they ask."
        actions={<Select aria-label="Period" className="w-36" value={days} onValueChange={setDays} options={[{ value: "7", label: "7 days" }, { value: "30", label: "30 days" }, { value: "90", label: "90 days" }]} />} />
      {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : !a ? <Skeleton className="h-96" /> : (
        <div className="grid gap-4">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <StatCard label="Calls" value={a.conversion.calls} />
            <StatCard label="Answered" value={a.conversion.answered} />
            <StatCard label="Booking rate" value={Math.round(a.conversion.booking_rate * 100)} format={(n) => `${n}%`} />
            <StatCard label="Contacts converted" value={a.conversion.converted} footer={<span className="text-sm text-ink-3">of {fmt.number(a.conversion.contacts)} contacts</span>} />
          </div>
          <Panel title="Call volume">
            <TrendChart data={a.series} x="date" caption="Calls and bookings per day"
              formatX={(d) => new Date(d).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}
              series={[{ key: "calls", label: "Calls", color: "chart-1" }, { key: "booked", label: "Booked", color: "chart-2", dashed: true }]} />
          </Panel>
          <Panel title="Peak hours" description="In your business's time zone"><Heatmap grid={a.heatmap} /></Panel>
          <div className="grid gap-4 lg:grid-cols-3">
            <Panel title="Outcomes">
              <BarsChart data={Object.entries(a.outcomes).map(([k, v]) => ({ outcome: k, calls: v }))} x="outcome" caption="Calls by outcome" series={[{ key: "calls", label: "Calls", color: "chart-2" }]} />
            </Panel>
            <Panel title="Top questions">
              {a.top_questions.length ? (
                <ol className="grid gap-2">{a.top_questions.map((x) => (
                  <li key={x.question} className="flex items-baseline gap-2 text-base"><span className="flex-1 text-ink-2">{x.question}</span><span className="font-mono text-sm tabular text-ink-3">{x.count}</span></li>
                ))}</ol>
              ) : <p className="text-base text-ink-3">Questions appear once calls are summarised.</p>}
            </Panel>
            <Panel title="Why calls were missed">
              {a.missed_reasons.length ? (
                <ol className="grid gap-2">{a.missed_reasons.map((x) => (
                  <li key={x.reason} className="flex items-baseline gap-2 text-base"><span className="flex-1 capitalize text-ink-2">{x.reason}</span><span className="font-mono text-sm tabular text-ink-3">{x.count}</span></li>
                ))}</ol>
              ) : <p className="text-base text-ink-3">No missed calls in this period.</p>}
            </Panel>
          </div>
        </div>
      )}
    </>
  );
}
