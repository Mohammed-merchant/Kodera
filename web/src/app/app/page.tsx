"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { TrendChart } from "@/components/ui/chart";
import { DataTable, EmptyState, ErrorState, PageHeader, Panel, Skeleton, StatCard } from "@/components/ui/data";
import { useConfirm } from "@/components/ui/dialog";
import { AgentStatusBadge, StatusBadge } from "@/components/ui/status";
import { toast } from "@/components/ui/toast";
import { api, unwrap } from "@/lib/api/client";
import { can, useMe } from "@/lib/auth";
import { cn } from "@/lib/cn";
import { fmt } from "@/lib/format";

import { useOverview } from "./hooks";

export default function Home() {
  const me = useMe().data;
  const router = useRouter();
  const qc = useQueryClient();
  const confirm = useConfirm();
  const today = useOverview(1);
  const month = useOverview(30);
  const recent = useQuery({
    queryKey: ["tenant", "recent"],
    queryFn: () => unwrap(api.GET("/tenant/calls", { params: { query: { page_size: 8 } } })),
    refetchInterval: 10_000,
  });
  const status = useMutation({
    mutationFn: (s: "live" | "paused") => unwrap(api.PUT("/tenant/agent-status", { body: { status: s } })),
    onSuccess: (r) => { qc.invalidateQueries(); toast.success(r.agent_status === "live" ? "Your agent answers calls again" : "Your agent is paused"); },
  });
  const t = today.data;
  const m = month.data;
  const agentStatus = m?.agent_status ?? me?.tenant?.agent_status ?? "live";
  const toggle = async () => {
    const next = agentStatus === "live" ? "paused" : "live";
    const ok = next === "live" || await confirm({ title: "Pause your agent?", body: "Callers will hear that you are unavailable and can leave a message.", confirm: "Pause agent" });
    if (ok) status.mutate(next);
  };
  const used = m ? m.minutes_this_month / Math.max(1, m.included_minutes) : 0;
  const sentimentTotal = m ? Object.values(m.sentiment).reduce((a, b) => a + b, 0) : 0;
  if (today.error) return <ErrorState error={today.error} onRetry={() => today.refetch()} />;
  return (
    <>
      <PageHeader
        title={me?.tenant?.name ?? "Home"}
        description="What your agent did today."
        actions={
          <span className="inline-flex items-center gap-3">
            <AgentStatusBadge status={agentStatus} />
            {can(me, "agent:publish") && <Button size="sm" loading={status.isPending} onClick={toggle}>{agentStatus === "live" ? "Pause agent" : "Go on air"}</Button>}
          </span>
        }
      />
      <h2 className="mb-2 font-mono text-xs uppercase tracking-[0.14em] text-ink-3">Today</h2>
      <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-5">
        <StatCard label="Calls" value={t?.calls} loading={!t} />
        <StatCard label="Answered" value={t?.answered} loading={!t} />
        <StatCard label="Missed" value={t?.missed} loading={!t} />
        <StatCard label="Booked" value={t?.booked} loading={!t} />
        <StatCard label="New leads" value={t?.contacts_new} loading={!t} />
      </div>
      <div className="mb-4 grid gap-4 lg:grid-cols-[2fr_1fr]">
        <Panel title="Calls, last 30 days">
          {m ? <TrendChart data={m.series as { date: string; calls: number; booked: number }[]} x="date" caption="Calls and bookings per day, last 30 days"
            formatX={(d) => new Date(d).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}
            series={[{ key: "calls", label: "Calls", color: "chart-1" }, { key: "booked", label: "Booked", color: "chart-2", dashed: true }]} /> : <Skeleton className="h-60" />}
        </Panel>
        <div className="grid content-start gap-4">
          <Panel title="Minutes this month">
            {m ? (
              <div className="grid gap-2">
                <div className="flex items-baseline gap-2"><span className="font-display text-2xl tabular">{fmt.number(m.minutes_this_month)}</span><span className="text-sm text-ink-3">of {fmt.number(m.included_minutes)}</span></div>
                <div className="h-2 overflow-hidden rounded-full bg-sunken" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(used * 100)} aria-label="Minutes used">
                  <div className={cn("h-full origin-left rounded-full", used >= 0.95 ? "bg-err" : used >= 0.8 ? "bg-warn" : "bg-ink")} style={{ transform: `scaleX(${Math.min(1, used)})` }} />
                </div>
                {used >= 0.8 && <p className="text-sm text-warn">You have used {fmt.percent(used)} of your plan. <Link href="/app/billing" className="underline">See billing</Link></p>}
              </div>
            ) : <Skeleton className="h-16" />}
          </Panel>
          <Panel title="How callers felt" description="Last 30 days">
            {m ? (sentimentTotal ? (
              <ul className="grid gap-2">
                {(["positive", "neutral", "negative"] as const).map((k) => (
                  <li key={k} className="grid grid-cols-[88px_1fr_40px] items-center gap-2 text-sm">
                    <StatusBadge status={k} />
                    <span className="h-1.5 overflow-hidden rounded-full bg-sunken"><span className={cn("block h-full origin-left rounded-full", k === "positive" ? "bg-ok" : k === "negative" ? "bg-err" : "bg-ink-3")} style={{ transform: `scaleX(${(m.sentiment[k] ?? 0) / sentimentTotal})` }} /></span>
                    <span className="text-right tabular text-ink-2">{fmt.percent((m.sentiment[k] ?? 0) / sentimentTotal)}</span>
                  </li>
                ))}
              </ul>
            ) : <p className="text-sm text-ink-3">No calls yet.</p>) : <Skeleton className="h-16" />}
          </Panel>
        </div>
      </div>
      <Panel flush title="Recent calls" actions={<Button asChild size="sm" variant="ghost"><Link href="/app/calls">All calls</Link></Button>}>
        <DataTable caption="Recent calls" rows={recent.data?.items} loading={recent.isLoading} rowKey={(c) => c.id}
          onRowClick={(c) => router.push(`/app/calls?call=${c.id}`)}
          empty={<EmptyState title="No calls yet" body="Calls appear here a few seconds after they end." />}
          columns={[
            { key: "w", header: "When", cell: (c) => <span title={fmt.dateTime(c.started_at)}>{fmt.ago(c.started_at)}</span> },
            { key: "f", header: "Caller", cell: (c) => <span className="font-mono tabular">{fmt.phone(c.from_number)}</span> },
            { key: "s", header: "Summary", cell: (c) => <span className="line-clamp-1 text-ink-2">{c.summary ?? "–"}</span> },
            { key: "o", header: "Outcome", cell: (c) => <StatusBadge status={c.outcome} /> },
          ]} />
      </Panel>
    </>
  );
}
