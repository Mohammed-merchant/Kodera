"use client";

import { Building2, Eye, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { DataTable, EmptyState, ErrorState, PageHeader, Panel } from "@/components/ui/data";
import { Input } from "@/components/ui/field";
import { StatusBadge } from "@/components/ui/status";
import { can, useImpersonate, useMe } from "@/lib/auth";
import { fmt } from "@/lib/format";

import { useTenants } from "../hooks";

export default function TenantsPage() {
  const me = useMe().data;
  const [q, setQ] = useState("");
  const router = useRouter();
  const t = useTenants(q);
  const view = useImpersonate();
  return (
    <>
      <PageHeader
        title="Clients"
        description="Every business on the platform."
        actions={can(me, "tenants:write") && <Button variant="primary" asChild><Link href="/admin/tenants/new"><Plus />New client</Link></Button>}
      />
      <Panel flush>
        <div className="border-b border-border p-3">
          <Input aria-label="Search clients" placeholder="Search by name or short id" value={q} onChange={(e) => setQ(e.target.value)} className="max-w-sm" />
        </div>
        {t.error ? (
          <ErrorState error={t.error} onRetry={() => t.refetch()} />
        ) : (
          <DataTable
            caption="Clients"
            rows={t.data?.items}
            loading={t.isLoading}
            rowKey={(x) => x.id}
            onRowClick={(x) => router.push(`/admin/tenants/${x.id}`)}
            empty={<EmptyState icon={<Building2 />} title="No clients found" body="Create one with New client." />}
            columns={[
              { key: "n", header: "Client", cell: (x) => <div><div className="font-medium">{x.name}</div><div className="font-mono text-xs text-ink-3">{x.slug}</div></div> },
              { key: "i", header: "Industry", cell: (x) => <span className="capitalize text-ink-2">{x.industry.replace("_", " ")}</span> },
              { key: "p", header: "Plan", cell: (x) => <span className="capitalize">{x.plan_key}</span> },
              { key: "s", header: "Status", cell: (x) => <StatusBadge status={x.status} /> },
              { key: "c", header: "Calls 30d", align: "right", cell: (x) => fmt.number(x.calls_30d) },
              { key: "m", header: "Minutes", align: "right", cell: (x) => `${fmt.number(x.minutes_this_month)} / ${fmt.number(x.included_minutes)}` },
              { key: "a", header: "", align: "right", cell: (x) => can(me, "impersonate") && (
                <Button size="sm" variant="ghost" loading={view.isPending && view.variables === x.id} onClick={() => view.mutate(x.id)}><Eye />View as client</Button>
              ) },
            ]}
          />
        )}
      </Panel>
    </>
  );
}
