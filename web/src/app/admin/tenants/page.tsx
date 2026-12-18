"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Building2, Copy, Eye, Plus } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { DataTable, EmptyState, ErrorState, PageHeader, Panel } from "@/components/ui/data";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { StatusBadge } from "@/components/ui/status";
import { toast } from "@/components/ui/toast";
import { api, ApiError, unwrap } from "@/lib/api/client";
import { can, useImpersonate, useMe } from "@/lib/auth";
import { fmt } from "@/lib/format";

import { INDUSTRIES, PLANS, useTenants } from "../hooks";

export default function TenantsPage() {
  const me = useMe().data;
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const t = useTenants(q);
  const view = useImpersonate();
  return (
    <>
      <PageHeader
        title="Clients"
        description="Every business on the platform."
        actions={can(me, "tenants:write") && <Button variant="primary" onClick={() => setOpen(true)}><Plus />New client</Button>}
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
      <NewClient open={open} onOpenChange={setOpen} />
    </>
  );
}

function NewClient({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient();
  const [form, setForm] = useState({ name: "", industry: "clinic", plan_key: "starter", owner_email: "", owner_name: "" });
  const [invite, setInvite] = useState<string | null>(null);
  const [err, setErr] = useState<Record<string, string>>({});
  const set = (k: keyof typeof form) => (v: string) => setForm((f) => ({ ...f, [k]: v }));
  const create = useMutation({
    meta: { silent: true },
    mutationFn: () => unwrap(api.POST("/admin/tenants", { body: { ...form, slug: "", timezone: "Asia/Kolkata", contact_email: form.owner_email } })),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["admin", "tenants"] });
      toast.success(`${r.tenant.name} created`);
      if (r.owner_invite?.invite_url) setInvite(r.owner_invite.invite_url);
      else close();
    },
    onError: (e) => setErr(e instanceof ApiError ? { ...e.fields, _: e.message } : { _: "Could not create the client." }),
  });
  const close = () => {
    onOpenChange(false);
    setInvite(null);
    setErr({});
    setForm({ name: "", industry: "clinic", plan_key: "starter", owner_email: "", owner_name: "" });
  };
  return (
    <Dialog
      open={open}
      onOpenChange={(o) => (o ? onOpenChange(true) : close())}
      title={invite ? "Client created" : "New client"}
      description={invite ? "Send this invitation link to the owner (also e-mailed when e-mail is set up)." : "The owner gets an invitation to set their password."}
      footer={invite ? <Button variant="primary" onClick={close}>Done</Button> : (
        <><Button onClick={close}>Cancel</Button><Button variant="primary" loading={create.isPending} onClick={() => { setErr({}); create.mutate(); }}>Create client</Button></>
      )}
    >
      {invite ? (
        <div className="flex items-center gap-2">
          <Input readOnly value={invite} className="font-mono text-sm" aria-label="Invitation link" />
          <Button onClick={() => navigator.clipboard.writeText(invite).then(() => toast.success("Link copied"))}><Copy />Copy</Button>
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2">
          {err._ && <p role="alert" className="text-base text-err sm:col-span-2">{err._}</p>}
          <Field label="Business name" error={err.name} className="sm:col-span-2"><Input autoFocus value={form.name} onChange={(e) => set("name")(e.target.value)} /></Field>
          <Field label="Industry"><Select value={form.industry} onValueChange={set("industry")} options={INDUSTRIES} /></Field>
          <Field label="Plan"><Select value={form.plan_key} onValueChange={set("plan_key")} options={PLANS} /></Field>
          <Field label="Owner's e-mail" optional error={err.owner_email}><Input type="email" value={form.owner_email} onChange={(e) => set("owner_email")(e.target.value)} /></Field>
          <Field label="Owner's name" optional><Input value={form.owner_name} onChange={(e) => set("owner_name")(e.target.value)} /></Field>
        </div>
      )}
    </Dialog>
  );
}
