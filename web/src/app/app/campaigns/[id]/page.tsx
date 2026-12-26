"use client";

// One campaign: progress (refreshes while it runs), pause / resume / cancel (campaigns:write),
// and every number with its result.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Pause, Play, X } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { progress, ProgressBar } from "@/components/campaigns/progress";
import { Button } from "@/components/ui/button";
import { DataTable, ErrorState, KeyValue, PageHeader, Panel, Skeleton } from "@/components/ui/data";
import { useConfirm } from "@/components/ui/dialog";
import { Select } from "@/components/ui/select";
import { StatusBadge } from "@/components/ui/status";
import { toast } from "@/components/ui/toast";
import { api, unwrap } from "@/lib/api/client";
import { can, useMe } from "@/lib/auth";
import { fmt } from "@/lib/format";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const SIZE = 100;
const FILTERS = [["", "All numbers"], ["pending", "Waiting"], ["calling", "On a call"], ["completed", "Answered"], ["no_answer", "No answer"],
  ["busy", "Busy"], ["failed", "Failed"], ["skipped", "Skipped"]].map(([value, label]) => ({ value: value || "all", label }));

export default function CampaignPage() {
  const id = Number(useParams<{ id: string }>().id);
  const me = useMe().data;
  const qc = useQueryClient();
  const confirm = useConfirm();
  const write = can(me, "campaigns:write");
  const [filter, setFilter] = useState("");
  const [page, setPage] = useState(1);
  const c = useQuery({
    queryKey: ["tenant", "campaign", id],
    queryFn: () => unwrap(api.GET("/tenant/campaigns/{campaign_id}", { params: { path: { campaign_id: id } } })),
    refetchInterval: (q) => (["running", "scheduled"].includes(q.state.data?.status ?? "") ? 5_000 : false),
  });
  const contacts = useQuery({
    queryKey: ["tenant", "campaign-contacts", id, filter, page, c.data?.stats],
    queryFn: () => unwrap(api.GET("/tenant/campaigns/{campaign_id}/contacts", { params: { path: { campaign_id: id }, query: { status: filter, page, page_size: SIZE } } })),
    enabled: !!c.data,
  });
  const act = useMutation({
    mutationFn: (action: "pause" | "resume" | "cancel") => unwrap(api.POST("/tenant/campaigns/{campaign_id}/{action}", { params: { path: { campaign_id: id, action } } })),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ["tenant"] }); toast.success(`Campaign ${r.status}`); },
  });

  if (c.error) return <ErrorState error={c.error} onRetry={() => c.refetch()} />;
  if (!c.data) return <Skeleton className="h-96" />;
  const x = c.data;
  const s = x.stats ?? {};
  const p = progress(s);
  const pages = Math.max(1, Math.ceil((contacts.data?.total ?? 0) / SIZE));
  return (
    <>
      <PageHeader title={x.name} description={<span className="inline-flex items-center gap-2"><StatusBadge status={x.status} />Starts {fmt.dateTime(x.start_at)}</span>}
        actions={<div className="flex flex-wrap gap-2">
          <Button asChild variant="ghost"><Link href="/app/campaigns"><ArrowLeft />All campaigns</Link></Button>
          {write && ["scheduled", "running"].includes(x.status) && <Button loading={act.isPending} onClick={() => act.mutate("pause")}><Pause />Pause</Button>}
          {write && x.status === "paused" && <Button variant="primary" loading={act.isPending} onClick={() => act.mutate("resume")}><Play />Resume</Button>}
          {write && ["scheduled", "running", "paused"].includes(x.status) && (
            <Button variant="danger" onClick={async () => {
              if (await confirm({ title: "Cancel this campaign?", body: "Numbers not called yet will not be called. This cannot be undone.", confirm: "Cancel campaign" })) act.mutate("cancel");
            }}><X />Cancel</Button>
          )}
        </div>} />
      <div className="grid gap-4">
        <div className="grid gap-4 lg:grid-cols-[1.4fr_1fr]">
          <Panel title="Progress">
            <div className="grid gap-5">
              <div className="flex items-baseline gap-2"><span className="font-display text-[3rem] leading-none text-ink">{p.pct}%</span><span className="text-base text-ink-3">done</span></div>
              <ProgressBar stats={s} />
              <dl className="grid grid-cols-3 gap-3 sm:grid-cols-6">
                {[["Answered", s.completed], ["Waiting", s.pending], ["On a call", s.calling], ["No answer", s.no_answer], ["Busy", s.busy], ["Failed", s.failed]].map(([k, n]) => (
                  <div key={k as string} className="rounded-lg bg-sunken p-3"><dt className="text-xs text-ink-3">{k}</dt><dd className="font-mono text-lg text-ink">{n ?? 0}</dd></div>
                ))}
              </dl>
            </div>
          </Panel>
          <Panel title="Settings">
            <KeyValue items={[
              ["Calls", `${x.call_days.map((d) => DAYS[d]).join(", ")}, ${x.window_start}–${x.window_end}`],
              ["At once", `up to ${x.max_concurrent}`],
              ["Tries", `${x.max_attempts}, ${x.retry_minutes} min apart`],
              ["Opening", <span key="o" className="text-sm">{x.opening}</span>],
            ]} />
          </Panel>
        </div>
        <Panel flush title="Numbers" actions={<Select aria-label="Show" className="w-44" value={filter || "all"} options={FILTERS}
          onValueChange={(v) => { setFilter(v === "all" ? "" : v); setPage(1); }} />}>
          {contacts.error ? <ErrorState error={contacts.error} onRetry={() => contacts.refetch()} /> : (
            <DataTable caption="Campaign numbers" dense rows={contacts.data?.items} loading={contacts.isLoading} rowKey={(r) => r.id}
              columns={[
                { key: "p", header: "Number", cell: (r) => <span className="font-mono">{fmt.phone(r.phone)}</span> },
                { key: "n", header: "Name", cell: (r) => r.name || "–" },
                { key: "s", header: "Result", cell: (r) => <StatusBadge status={r.status} /> },
                { key: "a", header: "Tries", cell: (r) => r.attempts },
                { key: "l", header: "Last call", cell: (r) => (r.last_called_at ? fmt.ago(r.last_called_at) : "–") },
                { key: "d", header: "Length", cell: (r) => (r.duration_seconds ? `${Math.floor(r.duration_seconds / 60)}:${String(r.duration_seconds % 60).padStart(2, "0")}` : "–") },
                { key: "x", header: "Note", cell: (r) => <span className="text-sm text-ink-3">{r.note || (r.next_attempt_at && r.status === "pending" ? `Next try ${fmt.dateTime(r.next_attempt_at)}` : "")}</span> },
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
      </div>
    </>
  );
}
