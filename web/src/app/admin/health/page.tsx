"use client";

import { useQuery } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";

import { Button } from "@/components/ui/button";
import { DataTable, ErrorState, KeyValue, PageHeader, Panel, Skeleton, StatCard } from "@/components/ui/data";
import { StatusBadge, StatusPill } from "@/components/ui/status";
import { api, unwrap } from "@/lib/api/client";
import { fmt } from "@/lib/format";

type Svc = { ok: boolean; ms?: number; error?: string };
type Health = {
  postgres: Svc; redis: Svc; model_server: Svc; queue_depth: number | null;
  latency_24h: { stt_ms: number | null; llm_ms: number | null; tts_ms: number | null; reply_ms: number | null };
  failed_calls: { id: number; tenant_id: number; status: string; started_at: string; end_reason: string | null }[];
  config: Record<string, string | boolean>;
};

function Service({ name, s }: { name: string; s: Svc }) {
  return (
    <div className="grid gap-2 rounded-lg border border-border bg-surface p-4">
      <div className="text-sm text-ink-3">{name}</div>
      <div className="flex items-center gap-2">
        {s.ok ? <StatusPill tone="ok">Healthy</StatusPill> : <StatusPill tone="err">Down</StatusPill>}
        <span className="font-mono text-sm text-ink-2">{s.ok ? fmt.ms(s.ms) : s.error}</span>
      </div>
    </div>
  );
}

export default function HealthPage() {
  const q = useQuery({
    queryKey: ["admin", "health"],
    queryFn: async () => (await unwrap(api.GET("/admin/health"))) as unknown as Health,
    refetchInterval: 15000,
  });
  const h = q.data;
  return (
    <>
      <PageHeader title="System health" description="The services every call depends on. Refreshes every 15 seconds."
        actions={<Button onClick={() => q.refetch()} loading={q.isFetching}><RefreshCw />Check now</Button>} />
      {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : !h ? <Skeleton className="h-80" /> : (
        <div className="grid gap-4">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Service name="Database (Postgres)" s={h.postgres} />
            <Service name="Live state (Redis)" s={h.redis} />
            <Service name="AI model server" s={h.model_server} />
            <div className="grid gap-2 rounded-lg border border-border bg-surface p-4">
              <div className="text-sm text-ink-3">Background jobs waiting</div>
              <div className="font-display text-2xl tabular">{h.queue_depth ?? "–"}</div>
            </div>
          </div>
          <div>
            <h2 className="mb-2 font-mono text-xs uppercase tracking-[0.14em] text-ink-3">Agent speed, last 24 hours</h2>
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <StatCard label="Caller waits (reply)" value={h.latency_24h.reply_ms} format={fmt.ms} />
              <StatCard label="Speech to text" value={h.latency_24h.stt_ms} format={fmt.ms} />
              <StatCard label="Model thinking" value={h.latency_24h.llm_ms} format={fmt.ms} />
              <StatCard label="Voice" value={h.latency_24h.tts_ms} format={fmt.ms} />
            </div>
          </div>
          <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
            <Panel flush title="Failed calls" description="Latest 20">
              <DataTable
                caption="Failed calls"
                rows={h.failed_calls}
                rowKey={(c) => c.id}
                empty={<p className="p-4 text-base text-ink-3">No failed calls.</p>}
                columns={[
                  { key: "i", header: "Call", cell: (c) => <span className="font-mono">#{c.id}</span> },
                  { key: "s", header: "Status", cell: (c) => <StatusBadge status={c.status === "failed" ? "cancelled" : "missed"} /> },
                  { key: "r", header: "Reason", cell: (c) => c.end_reason ?? c.status },
                  { key: "t", header: "When", cell: (c) => fmt.dateTime(c.started_at) },
                ]}
              />
            </Panel>
            <Panel title="Server configuration" description="From the server's .env, shared by all clients">
              <KeyValue items={Object.entries(h.config).map(([k, v]) => [k.replace(/_/g, " "), String(v)])} />
            </Panel>
          </div>
        </div>
      )}
    </>
  );
}
