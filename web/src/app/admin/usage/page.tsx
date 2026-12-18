"use client";

import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { DataTable, ErrorState, PageHeader, Panel, StatCard } from "@/components/ui/data";
import { Input } from "@/components/ui/field";
import { api, unwrap } from "@/lib/api/client";
import { fmt } from "@/lib/format";

type Row = { tenant_id: number; tenant: string; plan: string; calls: number; minutes: number; cost_telephony: number; cost_ai: number; cost: number; revenue: number; margin: number };
type Usage = { month: string; items: Row[] };

export default function UsagePage() {
  const [month, setMonth] = useState(() => new Date().toISOString().slice(0, 7));
  const q = useQuery({
    queryKey: ["admin", "usage", month],
    queryFn: async () => (await unwrap(api.GET("/admin/usage", { params: { query: { month } } }))) as unknown as Usage,
  });
  const rows = q.data?.items;
  const total = (k: keyof Row) => rows?.reduce((s, r) => s + Number(r[k]), 0);
  const inr = (n: number) => fmt.money(n);
  return (
    <>
      <PageHeader
        title="Usage & costs"
        description="Per client: minutes, what they cost (telephony and AI), plan revenue and margin."
        actions={
          <>
            <Input type="month" aria-label="Month" value={month} onChange={(e) => e.target.value && setMonth(e.target.value)} className="w-44" />
            <Button asChild><a href={`/api/v1/admin/usage/statement.csv?month=${month}`} download><Download />Statement CSV</a></Button>
          </>
        }
      />
      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard label="Minutes" value={total("minutes")} loading={q.isLoading} />
        <StatCard label="Cost" value={total("cost")} format={inr} loading={q.isLoading} />
        <StatCard label="Plan revenue" value={total("revenue")} format={inr} loading={q.isLoading} />
        <StatCard label="Margin" value={total("margin")} format={inr} loading={q.isLoading} />
      </div>
      <Panel flush title="By client" description="Costs come from each call; revenue is the plan price (invoicing arrives later).">
        {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
          <DataTable
            caption="Usage by client"
            rows={rows}
            loading={q.isLoading}
            rowKey={(r) => r.tenant_id}
            columns={[
              { key: "t", header: "Client", cell: (r) => <div><div className="font-medium">{r.tenant}</div><div className="text-xs capitalize text-ink-3">{r.plan}</div></div> },
              { key: "c", header: "Calls", align: "right", cell: (r) => fmt.number(r.calls) },
              { key: "m", header: "Minutes", align: "right", cell: (r) => fmt.number(r.minutes) },
              { key: "tel", header: "Telephony", align: "right", cell: (r) => inr(r.cost_telephony) },
              { key: "ai", header: "AI", align: "right", cell: (r) => inr(r.cost_ai) },
              { key: "rev", header: "Revenue", align: "right", cell: (r) => inr(r.revenue) },
              { key: "mar", header: "Margin", align: "right", cell: (r) => <span className={r.margin < 0 ? "text-err" : "text-ok"}>{inr(r.margin)}</span> },
            ]}
          />
        )}
      </Panel>
    </>
  );
}
