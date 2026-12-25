"use client";

import { useQuery } from "@tanstack/react-query";
import { ScrollText } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { DataTable, EmptyState, ErrorState, PageHeader, Panel } from "@/components/ui/data";
import { api, unwrap } from "@/lib/api/client";
import { fmt } from "@/lib/format";

import { useTenants } from "../hooks";

const SIZE = 50;

export default function AuditPage() {
  const [page, setPage] = useState(1);
  const [phiOnly, setPhiOnly] = useState(false);
  const tenants = useTenants();
  const names = new Map(tenants.data?.items.map((t) => [t.id, t.name]));
  const log = useQuery({
    queryKey: ["admin", "audit", page, phiOnly],
    queryFn: () => unwrap(api.GET("/admin/audit", { params: { query: { page, page_size: SIZE, action: phiOnly ? "phi." : "" } } })),
  });
  const pages = Math.max(1, Math.ceil((log.data?.total ?? 0) / SIZE));
  return (
    <>
      <PageHeader title="Audit log" description="Every change in both dashboards, and every look at patient data, newest first."
        actions={<Button variant={phiOnly ? "primary" : "secondary"} onClick={() => { setPhiOnly(!phiOnly); setPage(1); }}>{phiOnly ? "Showing patient data views" : "Only patient data views"}</Button>} />
      <Panel flush>
        {log.error ? <ErrorState error={log.error} onRetry={() => log.refetch()} /> : (
          <DataTable
            caption="Audit log"
            dense
            rows={log.data?.items}
            loading={log.isLoading}
            rowKey={(a) => a.id}
            empty={<EmptyState icon={<ScrollText />} title="Nothing recorded yet" />}
            columns={[
              { key: "t", header: "When", cell: (a) => <span title={fmt.dateTime(a.created_at)} className="whitespace-nowrap">{fmt.ago(a.created_at)}</span> },
              { key: "w", header: "Who", cell: (a) => <span>{a.user_email || "system"}{a.impersonating_user_id && <span className="ml-1 text-xs text-warn">(viewing as client)</span>}</span> },
              { key: "c", header: "Client", cell: (a) => (a.tenant_id ? names.get(a.tenant_id) ?? `#${a.tenant_id}` : "Platform") },
              { key: "a", header: "Action", cell: (a) => <span className="font-mono text-sm">{a.action}</span> },
              { key: "g", header: "Target", cell: (a) => <span className="font-mono text-sm text-ink-2">{a.target || "–"}</span> },
              { key: "i", header: "From", cell: (a) => <span className="font-mono text-sm text-ink-3">{a.ip || "–"}</span> },
            ]}
          />
        )}
        {pages > 1 && (
          <div className="flex items-center justify-end gap-2 border-t border-border p-3 text-sm text-ink-3">
            Page {page} of {pages}
            <Button size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
            <Button size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
          </div>
        )}
      </Panel>
    </>
  );
}
