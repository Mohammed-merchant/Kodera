"use client";

// Requests from the website's "Book a demo" form. Reading: platform:read; changing the
// status: tenants:write (the API checks both).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Inbox } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { DataTable, EmptyState, ErrorState, PageHeader, Panel } from "@/components/ui/data";
import { Select } from "@/components/ui/select";
import { toast } from "@/components/ui/toast";
import { api, unwrap } from "@/lib/api/client";
import { can, useMe } from "@/lib/auth";
import { fmt } from "@/lib/format";

const SIZE = 50;
const STATUSES = [{ value: "new", label: "New" }, { value: "contacted", label: "Contacted" }, { value: "won", label: "Won" }, { value: "lost", label: "Lost" }];
type Status = "new" | "contacted" | "won" | "lost";

export default function DemoRequestsPage() {
  const me = useMe().data;
  const qc = useQueryClient();
  const write = can(me, "tenants:write");
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState("");
  const q = useQuery({
    queryKey: ["admin", "demo-requests", page, status],
    queryFn: () => unwrap(api.GET("/admin/demo-requests", { params: { query: { page, page_size: SIZE, status } } })),
  });
  const save = useMutation({
    mutationFn: (v: { id: number; status: Status }) => unwrap(api.PATCH("/admin/demo-requests/{request_id}", { params: { path: { request_id: v.id } }, body: { status: v.status } })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin", "demo-requests"] }); toast.success("Saved"); },
  });
  const pages = Math.max(1, Math.ceil((q.data?.total ?? 0) / SIZE));
  return (
    <>
      <PageHeader title="Demo requests" description="From the website's Book a demo form, newest first. Call them back within a day."
        actions={<Select aria-label="Show" className="w-40" value={status || "all"} onValueChange={(v) => { setStatus(v === "all" ? "" : v); setPage(1); }}
          options={[{ value: "all", label: "All" }, ...STATUSES]} />} />
      <Panel flush>
        {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
          <DataTable caption="Demo requests" rows={q.data?.items} loading={q.isLoading} rowKey={(r) => r.id}
            empty={<EmptyState icon={<Inbox />} title="No requests yet" body="They appear here as soon as someone books a demo on the website." />}
            columns={[
              { key: "t", header: "When", cell: (r) => <span className="whitespace-nowrap" title={fmt.dateTime(String(r.created_at))}>{fmt.ago(String(r.created_at))}</span> },
              { key: "n", header: "Who", cell: (r) => <div><div className="font-medium">{r.name}</div><div className="text-sm text-ink-3">{r.email}{r.phone && ` · ${r.phone}`}</div></div> },
              { key: "c", header: "Business", cell: (r) => <div><div>{r.company || "–"}</div><div className="text-sm capitalize text-ink-3">{r.industry.replace("_", " ") || "–"}{r.calls_per_month && ` · ${r.calls_per_month}`}</div></div> },
              { key: "m", header: "Needs", cell: (r) => <span className="line-clamp-2 max-w-xs text-sm text-ink-2" title={r.message}>{r.message || "–"}</span> },
              { key: "s", header: "From", cell: (r) => <span className="font-mono text-xs text-ink-3">{r.source || "–"}</span> },
              { key: "st", header: "Status", cell: (r) => write
                ? <Select aria-label={`Status of ${r.name}`} className="h-8 w-36" value={r.status} options={STATUSES} onValueChange={(v) => save.mutate({ id: r.id, status: v as Status })} />
                : <span className="capitalize">{r.status}</span> },
            ]} />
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
