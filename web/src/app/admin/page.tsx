"use client";

import Link from "next/link";

import { BarsChart } from "@/components/ui/chart";
import { DataTable, ErrorState, PageHeader, Panel, Skeleton, StatCard } from "@/components/ui/data";
import { StatusBadge } from "@/components/ui/status";
import { fmt } from "@/lib/format";

import { useTenants } from "./hooks";

export default function AdminOverview() {
  const t = useTenants();
  const rows = t.data?.items;
  const total = (f: (x: NonNullable<typeof rows>[number]) => number) => rows?.reduce((s, x) => s + f(x), 0);
  const near = rows?.filter((x) => x.included_minutes > 0 && x.minutes_this_month / x.included_minutes >= 0.8);
  if (t.error) return <ErrorState error={t.error} onRetry={() => t.refetch()} />;
  return (
    <>
      <PageHeader title="Overview" description="The whole platform at a glance." />
      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard label="Clients" value={rows?.length} loading={t.isLoading} />
        <StatCard label="Active clients" value={rows?.filter((x) => x.status === "active").length} loading={t.isLoading} />
        <StatCard label="Calls, last 30 days" value={total((x) => x.calls_30d)} loading={t.isLoading} />
        <StatCard label="Minutes this month" value={total((x) => x.minutes_this_month)} unit="min" loading={t.isLoading} />
      </div>
      <div className="grid gap-4 lg:grid-cols-[3fr_2fr]">
        <Panel title="Calls per client" description="Last 30 days">
          {rows ? (
            <BarsChart data={rows.map((x) => ({ client: x.name, calls: x.calls_30d }))} x="client"
              caption="Calls per client, last 30 days" series={[{ key: "calls", label: "Calls", color: "chart-2" }]} />
          ) : (
            <Skeleton className="h-56" />
          )}
        </Panel>
        <Panel flush title="Near their plan limit" description="80% or more of this month's minutes">
          <DataTable
            caption="Clients near their limit"
            rows={near}
            loading={t.isLoading}
            rowKey={(x) => x.id}
            empty={<p className="p-4 text-base text-ink-3">No client is near its limit.</p>}
            columns={[
              { key: "n", header: "Client", cell: (x) => <Link href="/admin/tenants" className="font-medium hover:underline">{x.name}</Link> },
              { key: "u", header: "Used", align: "right", cell: (x) => `${fmt.number(x.minutes_this_month)} / ${fmt.number(x.included_minutes)}` },
              { key: "s", header: "Status", cell: (x) => <StatusBadge status={x.status} /> },
            ]}
          />
        </Panel>
      </div>
    </>
  );
}
