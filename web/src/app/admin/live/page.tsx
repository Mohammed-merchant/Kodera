"use client";

import { useQuery } from "@tanstack/react-query";
import { Radio } from "lucide-react";

import { DataTable, EmptyState, ErrorState, PageHeader, Panel } from "@/components/ui/data";
import { LivePulse } from "@/components/ui/status";
import { api, unwrap } from "@/lib/api/client";
import { fmt } from "@/lib/format";

type Live = { items: { call_sid: string; tenant: string; caller: string; started_at: string | null }[]; redis_ok: boolean };

export default function LivePage() {
  const q = useQuery({
    queryKey: ["admin", "live"],
    queryFn: async () => (await unwrap(api.GET("/admin/live/calls"))) as unknown as Live,
    refetchInterval: 5000,
  });
  const n = q.data?.items.length ?? 0;
  return (
    <>
      <PageHeader
        title="Live calls"
        description="Calls in progress on every client. Refreshes every 5 seconds."
        actions={n > 0 && <span className="inline-flex items-center gap-2 text-base"><LivePulse />{n} live now</span>}
      />
      {q.data && !q.data.redis_ok && (
        <p role="status" className="mb-4 rounded-md border border-warn/30 bg-warn-soft px-3 py-2 text-base text-warn">
          Live tracking reads Redis, which is not running here. On the server, live calls show up automatically.
        </p>
      )}
      <Panel flush>
        {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
          <DataTable
            caption="Live calls"
            rows={q.data?.items}
            loading={q.isLoading}
            rowKey={(c) => c.call_sid}
            empty={<EmptyState icon={<Radio />} title="No calls right now" body="Calls appear here the moment an agent answers." />}
            columns={[
              { key: "l", header: "", width: "48px", cell: () => <LivePulse /> },
              { key: "t", header: "Client", cell: (c) => <span className="font-medium">{c.tenant}</span> },
              { key: "c", header: "Caller", cell: (c) => <span className="font-mono tabular">{c.caller || "–"}</span> },
              { key: "s", header: "Started", cell: (c) => fmt.time(c.started_at) },
              { key: "i", header: "Call", cell: (c) => <span className="font-mono text-xs text-ink-3">…{c.call_sid.slice(-8)}</span> },
            ]}
          />
        )}
      </Panel>
    </>
  );
}
