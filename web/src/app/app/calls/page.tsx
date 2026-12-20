"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCheck, Download, PhoneCall, X } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { CallPlayer } from "@/components/call-player";
import { Button } from "@/components/ui/button";
import { DataTable, EmptyState, ErrorState, KeyValue, PageHeader, Panel, Skeleton, Timeline } from "@/components/ui/data";
import { Sheet } from "@/components/ui/dialog";
import { Input } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { StatusBadge } from "@/components/ui/status";
import { toast } from "@/components/ui/toast";
import { api, ApiError, unwrap } from "@/lib/api/client";
import { can, useMe } from "@/lib/auth";
import { cn } from "@/lib/cn";
import { fmt } from "@/lib/format";

import { OUTCOMES, SENTIMENTS, since } from "../hooks";

const SIZE = 25;

function CallsInner() {
  const router = useRouter();
  const params = useSearchParams();
  const openId = Number(params.get("call")) || null;
  const [f, setF] = useState({ q: "", outcome: "all", sentiment: "all", reviewed: "all", days: "30", page: 1 });
  const set = (k: keyof typeof f, v: string) => setF((x) => ({ ...x, [k]: v, page: 1 }));
  const q = useQuery({
    queryKey: ["tenant", "calls", f],
    queryFn: () => unwrap(api.GET("/tenant/calls", { params: { query: {
      q: f.q, page: f.page, page_size: SIZE,
      outcome: f.outcome === "all" ? "" : f.outcome, sentiment: f.sentiment === "all" ? "" : f.sentiment,
      reviewed: f.reviewed === "all" ? undefined : f.reviewed === "yes", date_from: since(f.days),
    } } })),
  });
  const pages = Math.max(1, Math.ceil((q.data?.total ?? 0) / SIZE));
  const open = (id: number | null) => router.replace(id ? `/app/calls?call=${id}` : "/app/calls", { scroll: false });
  return (
    <>
      <PageHeader title="Calls" description="Every call your agent answered, with the recording and the full conversation."
        actions={<Button asChild><a href="/api/v1/tenant/exports/calls.csv" download><Download />Export CSV</a></Button>} />
      <Panel flush>
        <div className="flex flex-wrap items-end gap-2 border-b border-border p-3">
          <Input aria-label="Search calls" placeholder="Number, name or words said" value={f.q} onChange={(e) => set("q", e.target.value)} className="w-64" />
          <Select aria-label="Outcome" className="w-40" value={f.outcome} onValueChange={(v) => set("outcome", v)} options={[{ value: "all", label: "Any outcome" }, ...OUTCOMES]} />
          <Select aria-label="Sentiment" className="w-40" value={f.sentiment} onValueChange={(v) => set("sentiment", v)} options={[{ value: "all", label: "Any sentiment" }, ...SENTIMENTS]} />
          <Select aria-label="Reviewed" className="w-40" value={f.reviewed} onValueChange={(v) => set("reviewed", v)} options={[{ value: "all", label: "Reviewed or not" }, { value: "no", label: "Not reviewed" }, { value: "yes", label: "Reviewed" }]} />
          <Select aria-label="Period" className="w-36" value={f.days} onValueChange={(v) => set("days", v)} options={[{ value: "1", label: "Today" }, { value: "7", label: "7 days" }, { value: "30", label: "30 days" }, { value: "90", label: "90 days" }, { value: "0", label: "All time" }]} />
        </div>
        {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
          <DataTable
            caption="Calls"
            rows={q.data?.items}
            loading={q.isLoading}
            rowKey={(c) => c.id}
            onRowClick={(c) => open(c.id)}
            empty={<EmptyState icon={<PhoneCall />} title="No calls match" body="Try a longer period or clear the filters." />}
            columns={[
              { key: "w", header: "When", cell: (c) => <span className="whitespace-nowrap">{fmt.dateTime(c.started_at)}</span> },
              { key: "f", header: "Caller", cell: (c) => <span className="font-mono tabular">{fmt.phone(c.from_number)}</span> },
              { key: "s", header: "Summary", cell: (c) => <span className="line-clamp-1 max-w-md text-ink-2">{c.summary ?? "–"}</span> },
              { key: "o", header: "Outcome", cell: (c) => <StatusBadge status={c.outcome} /> },
              { key: "m", header: "Mood", cell: (c) => c.sentiment_label ? <StatusBadge status={c.sentiment_label} /> : "–" },
              { key: "d", header: "Length", align: "right", cell: (c) => fmt.duration(c.duration_seconds) },
              { key: "r", header: "", width: "32px", cell: (c) => c.reviewed_at && <CheckCheck className="size-4 text-ok" aria-label="Reviewed" /> },
            ]}
          />
        )}
        {pages > 1 && (
          <div className="flex items-center justify-end gap-2 border-t border-border p-3 text-sm text-ink-3">
            {fmt.number(q.data?.total)} calls · page {f.page} of {pages}
            <Button size="sm" disabled={f.page <= 1} onClick={() => setF((x) => ({ ...x, page: x.page - 1 }))}>Previous</Button>
            <Button size="sm" disabled={f.page >= pages} onClick={() => setF((x) => ({ ...x, page: x.page + 1 }))}>Next</Button>
          </div>
        )}
      </Panel>
      <Sheet open={!!openId} onOpenChange={(o) => !o && open(null)} width={760} title="Call" description={openId ? `#${openId}` : undefined}>
        {openId && <CallDetail id={openId} />}
      </Sheet>
    </>
  );
}

function CallDetail({ id }: { id: number }) {
  const me = useMe().data;
  const qc = useQueryClient();
  const [now, setNow] = useState(0);
  const [seek, setSeek] = useState<{ ms: number; at: number } | null>(null);
  const [tag, setTag] = useState("");
  const d = useQuery({ queryKey: ["tenant", "call", id], queryFn: () => unwrap(api.GET("/tenant/calls/{call_id}", { params: { path: { call_id: id } } })) });
  const rec = useQuery({
    queryKey: ["tenant", "recording", id],
    retry: false,
    queryFn: () => unwrap(api.GET("/tenant/calls/{call_id}/recording", { params: { path: { call_id: id } } })) as Promise<{ url: string }>,
  });
  const patch = useMutation({
    mutationFn: (body: { reviewed?: boolean; tags?: string[] }) => unwrap(api.PATCH("/tenant/calls/{call_id}", { params: { path: { call_id: id } }, body })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["tenant"] }); toast.success("Saved"); },
  });
  if (d.error) return <ErrorState error={d.error} onRetry={() => d.refetch()} />;
  if (!d.data) return <Skeleton className="h-96" />;
  const { call, turns, appointments, contact, extracted, cost } = d.data;
  const write = can(me, "calls:write");
  const active = turns.reduce((idx, t, i) => (t.start_ms != null && t.start_ms <= now ? i : idx), -1);
  const noRecording = rec.error instanceof ApiError && rec.error.code === "no_recording";
  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge status={call.outcome} />
        {call.sentiment_label && <StatusBadge status={call.sentiment_label} />}
        <span className="text-sm text-ink-3">{fmt.dateTime(call.started_at)} · {fmt.duration(call.duration_seconds)}</span>
        {write && (
          <Button size="sm" className="ml-auto" variant={call.reviewed_at ? "ghost" : "secondary"} onClick={() => patch.mutate({ reviewed: !call.reviewed_at })}>
            <CheckCheck />{call.reviewed_at ? "Reviewed" : "Mark reviewed"}
          </Button>
        )}
      </div>
      {rec.data ? <CallPlayer url={rec.data.url} onTime={setNow} seekTo={seek} /> : noRecording
        ? <p className="rounded-md border border-dashed border-border px-3 py-2 text-sm text-ink-3">This call was not recorded.</p>
        : <Skeleton className="h-24" />}
      {call.summary && <Panel title="Summary"><p className="text-base text-ink-2">{call.summary}</p></Panel>}
      <div className="grid gap-4 sm:grid-cols-2">
        <Panel title="Details">
          <KeyValue items={[
            ["Caller", <span key="p" className="font-mono">{fmt.phone(call.from_number)}</span>],
            ["Contact", contact ? `${contact.name || "Unnamed"} · ${contact.status}` : "–"],
            ...Object.entries(extracted).map(([k, v]) => [k.replace(/_/g, " "), String(v)] as [string, string]),
            ["Agent reply time", fmt.ms(call.avg_response_ms)],
            ["Cost", fmt.money(cost.total)],
          ]} />
        </Panel>
        <Panel title="What happened">
          <Timeline items={[
            { time: "0:00", title: "Call answered", tone: "accent" },
            ...appointments.map((a) => ({ time: fmt.time(a.created_at), title: `Booked ${fmt.date(a.slot_start)}, ${fmt.time(a.slot_start)}`, body: a.reason ?? undefined, tone: "accent" as const })),
            { time: fmt.duration(call.duration_seconds), title: "Call ended" },
          ]} />
        </Panel>
      </div>
      <Panel title="Tags">
        <div className="flex flex-wrap items-center gap-2">
          {call.tags.map((t) => (
            <span key={t} className="inline-flex h-7 items-center gap-1 rounded-md border border-border px-2 text-sm">
              {t}{write && <button type="button" aria-label={`Remove tag ${t}`} onClick={() => patch.mutate({ tags: call.tags.filter((x) => x !== t) })}><X className="size-3.5 text-ink-3" /></button>}
            </span>
          ))}
          {write && (
            <form onSubmit={(e) => { e.preventDefault(); if (tag.trim()) { patch.mutate({ tags: [...call.tags, tag.trim()] }); setTag(""); } }}>
              <Input aria-label="Add a tag" placeholder="Add a tag" value={tag} onChange={(e) => setTag(e.target.value)} className="h-7 w-36 text-sm" />
            </form>
          )}
          {!write && !call.tags.length && <span className="text-sm text-ink-3">No tags.</span>}
        </div>
      </Panel>
      <Panel title="Conversation" description={rec.data ? "Click a line to hear it." : undefined}>
        {turns.length === 0 ? <p className="text-base text-ink-3">No one spoke.</p> : (
          <ol className="grid gap-2">
            {turns.map((t, i) => (
              <li key={i}>
                <button type="button" disabled={!rec.data || t.start_ms == null} onClick={() => setSeek({ ms: t.start_ms ?? 0, at: Date.now() })}
                  className={cn("w-full rounded-lg px-3 py-2 text-left text-base transition-colors duration-[140ms] disabled:cursor-default",
                    t.role === "agent" ? "bg-sunken" : "bg-accent-soft", i === active && "ring-2 ring-accent")}>
                  <span className="mb-0.5 flex gap-2 font-mono text-[11px] uppercase tracking-wider text-ink-3">
                    {t.role === "agent" ? "Agent" : "Caller"}
                    {t.start_ms != null && <span>{fmt.duration(Math.floor(t.start_ms / 1000))}</span>}
                    {t.response_ms != null && <span className="ml-auto normal-case tracking-normal">replied in {fmt.ms(t.response_ms)}</span>}
                  </span>
                  {t.text}
                </button>
              </li>
            ))}
          </ol>
        )}
      </Panel>
    </div>
  );
}

export default function CallsPage() {
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <CallsInner />
    </Suspense>
  );
}
