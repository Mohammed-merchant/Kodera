"use client";

// Outbound campaigns: the list with progress, and the do-not-call list. Creating and changing
// need campaigns:write (owners, managers); everyone with campaigns:read can watch.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Megaphone, PhoneOff, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ProgressBar } from "@/components/campaigns/progress";
import { Button } from "@/components/ui/button";
import { DataTable, EmptyState, ErrorState, PageHeader, Panel } from "@/components/ui/data";
import { useConfirm } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/field";
import { StatusBadge } from "@/components/ui/status";
import { Tabs } from "@/components/ui/tabs";
import { toast } from "@/components/ui/toast";
import { api, ApiError, unwrap } from "@/lib/api/client";
import { can, useMe } from "@/lib/auth";
import { fmt } from "@/lib/format";

function CampaignList({ write }: { write: boolean }) {
  const router = useRouter();
  const q = useQuery({ queryKey: ["tenant", "campaigns"], queryFn: () => unwrap(api.GET("/tenant/campaigns")), refetchInterval: 10_000 });
  return (
    <Panel flush>
      {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
        <DataTable caption="Campaigns" rows={q.data} loading={q.isLoading} rowKey={(c) => c.id}
          onRowClick={(c) => router.push(`/app/campaigns/${c.id}`)}
          empty={<EmptyState icon={<Megaphone />} title="No campaigns yet"
            body="Upload a list of numbers and your agent calls them for you: reminders, follow-ups, offers."
            action={write ? <Button asChild variant="primary"><Link href="/app/campaigns/new"><Plus />New campaign</Link></Button> : undefined} />}
          columns={[
            { key: "n", header: "Campaign", cell: (c) => <div><div className="font-medium">{c.name}</div><div className="text-sm text-ink-3">Starts {fmt.dateTime(c.start_at)}</div></div> },
            { key: "s", header: "Status", cell: (c) => <StatusBadge status={c.status} /> },
            { key: "p", header: "Progress", cell: (c) => <div className="w-56"><ProgressBar stats={c.stats ?? {}} /></div> },
            { key: "w", header: "Calls between", cell: (c) => <span className="font-mono text-sm">{c.window_start}–{c.window_end}</span> },
          ]} />
      )}
    </Panel>
  );
}

function DoNotCall({ write }: { write: boolean }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const [phone, setPhone] = useState("");
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  const q = useQuery({ queryKey: ["tenant", "dnc"], queryFn: () => unwrap(api.GET("/tenant/do-not-call")) });
  const add = useMutation({
    meta: { silent: true },
    mutationFn: () => unwrap(api.POST("/tenant/do-not-call", { body: { phone, reason } })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["tenant"] }); setPhone(""); setReason(""); setErr(""); toast.success("Added: no campaign will call this number"); },
    onError: (e) => setErr(e instanceof ApiError ? e.message : "Could not add."),
  });
  const remove = useMutation({
    mutationFn: (id: number) => unwrap(api.DELETE("/tenant/do-not-call/{dnc_id}", { params: { path: { dnc_id: id } } })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["tenant", "dnc"] }); toast.success("Removed"); },
  });
  return (
    <div className="grid gap-4">
      {write && (
        <Panel title="Add a number" description="Campaigns never call these numbers. People who ask the agent not to call again are added automatically.">
          <form className="grid items-end gap-3 sm:grid-cols-[1fr_1fr_auto]" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
            <Field label="Phone" error={err}><Input type="tel" placeholder="+91 98765 43210" value={phone} onChange={(e) => setPhone(e.target.value)} /></Field>
            <Field label="Reason" optional><Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Asked not to be called" /></Field>
            <Button type="submit" variant="primary" loading={add.isPending} disabled={!phone.trim()}><PhoneOff />Block</Button>
          </form>
        </Panel>
      )}
      <Panel flush>
        {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
          <DataTable caption="Do-not-call list" rows={q.data} loading={q.isLoading} rowKey={(d) => d.id}
            empty={<EmptyState icon={<PhoneOff />} title="Nobody on the list" />}
            columns={[
              { key: "p", header: "Number", cell: (d) => <span className="font-mono">{fmt.phone(d.phone)}</span> },
              { key: "r", header: "Reason", cell: (d) => d.reason || "–" },
              { key: "t", header: "Added", cell: (d) => fmt.ago(d.created_at) },
              { key: "a", header: "", align: "right", cell: (d) => write && (
                <Button size="sm" variant="ghost" aria-label={`Remove ${d.phone}`} onClick={async () => {
                  if (await confirm({ title: "Allow calls to this number again?", body: `${fmt.phone(d.phone)} can be called by new campaigns.`, confirm: "Remove" })) remove.mutate(d.id);
                }}><Trash2 /></Button>
              ) },
            ]} />
        )}
      </Panel>
    </div>
  );
}

export default function CampaignsPage() {
  const me = useMe().data;
  const write = can(me, "campaigns:write");
  const [tab, setTab] = useState("campaigns");
  return (
    <>
      <PageHeader title="Campaigns" description="Your agent calls a list of numbers for you, a few at a time, only in the hours you choose."
        actions={write && <Button asChild variant="primary"><Link href="/app/campaigns/new"><Plus />New campaign</Link></Button>} />
      <Tabs aria-label="Campaigns" value={tab} onValueChange={setTab} className="mb-4"
        items={[{ value: "campaigns", label: "Campaigns" }, { value: "dnc", label: "Do not call" }]} />
      {tab === "campaigns" ? <CampaignList write={write} /> : <DoNotCall write={write} />}
    </>
  );
}
