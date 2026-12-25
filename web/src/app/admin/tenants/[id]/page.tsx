"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Eye, Plus, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { BarsChart } from "@/components/ui/chart";
import { DataTable, EmptyState, ErrorState, KeyValue, PageHeader, Panel, Skeleton } from "@/components/ui/data";
import { Dialog, useConfirm } from "@/components/ui/dialog";
import { Field, Input, Textarea } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { StatusBadge, StatusPill } from "@/components/ui/status";
import { Tabs } from "@/components/ui/tabs";
import { toast } from "@/components/ui/toast";
import { Checkbox } from "@/components/ui/toggles";
import { api, ApiError, unwrap, type Schemas } from "@/lib/api/client";
import { can, ROLE_LABEL, useImpersonate, useMe } from "@/lib/auth";
import { fmt } from "@/lib/format";

import { INDUSTRIES, PLANS } from "../../hooks";
import { ACTIONS, type AgentConfig, type AgentData, type Limits } from "../../types";

const STATUSES = ["onboarding", "active", "paused", "suspended"].map((v) => ({ value: v, label: v[0].toUpperCase() + v.slice(1) }));

export default function TenantDetail() {
  const id = Number(useParams<{ id: string }>().id);
  const me = useMe().data;
  const [tab, setTab] = useState("overview");
  const view = useImpersonate();
  const t = useQuery({ queryKey: ["admin", "tenant", id], queryFn: () => unwrap(api.GET("/admin/tenants/{tenant_id}", { params: { path: { tenant_id: id } } })) });
  if (t.error) return <ErrorState error={t.error} onRetry={() => t.refetch()} />;
  if (!t.data) return <Skeleton className="h-96" />;
  return (
    <>
      <Link href="/admin/tenants" className="mb-3 inline-flex items-center gap-1 text-sm text-ink-3 hover:text-ink"><ArrowLeft className="size-4" />Clients</Link>
      <PageHeader
        eyebrow={t.data.slug}
        title={t.data.name}
        description={<span className="inline-flex items-center gap-2"><StatusBadge status={t.data.status} /><span className="capitalize">{t.data.industry.replace("_", " ")} · {t.data.plan_key} plan</span></span>}
        actions={can(me, "impersonate") && <Button onClick={() => view.mutate(id)} loading={view.isPending}><Eye />View as client</Button>}
      />
      <Tabs value={tab} onValueChange={setTab} aria-label="Client sections" className="mb-4" items={[
        { value: "overview", label: "Overview" }, { value: "agent", label: "Agent" }, { value: "users", label: "Users" },
        { value: "usage", label: "Usage" }, { value: "billing", label: "Billing" }, { value: "logs", label: "Logs" },
      ]} />
      {tab === "overview" && <Overview id={id} tenant={t.data} write={can(me, "tenants:write")} plans={can(me, "plans:write")} />}
      {tab === "agent" && <Agent id={id} write={can(me, "tenants:write")} />}
      {tab === "users" && <Users id={id} write={can(me, "tenants:write")} />}
      {tab === "usage" && <Usage id={id} />}
      {tab === "billing" && <Billing id={id} />}
      {tab === "logs" && <Logs id={id} />}
    </>
  );
}

type Tenant = Schemas["TenantOut"];

function Overview({ id, tenant, write, plans }: { id: number; tenant: Tenant; write: boolean; plans: boolean }) {
  const qc = useQueryClient();
  const limits = useQuery({ queryKey: ["admin", "limits", id], queryFn: async () => (await unwrap(api.GET("/admin/tenants/{tenant_id}/limits", { params: { path: { tenant_id: id } } }))) as unknown as Limits });
  const nums = useQuery({ queryKey: ["admin", "numbers", id], queryFn: () => unwrap(api.GET("/admin/numbers", { params: { query: { tenant_id: id, page_size: 50 } } })) });
  const patch = useMutation({
    mutationFn: (body: { status?: "onboarding" | "active" | "paused" | "suspended"; plan_key?: string; industry?: string }) =>
      unwrap(api.PATCH("/admin/tenants/{tenant_id}", { params: { path: { tenant_id: id } }, body })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin"] }); toast.success("Saved"); },
  });
  const [lim, setLim] = useState<{ minutes: string; concurrent: string } | null>(null);
  const saveLimits = useMutation({
    mutationFn: () => unwrap(api.PUT("/admin/tenants/{tenant_id}/limits", { params: { path: { tenant_id: id } }, body: {
      included_minutes: lim?.minutes ? Number(lim.minutes) : null, max_concurrent_calls: lim?.concurrent ? Number(lim.concurrent) : null,
      soft_warning_pct: limits.data?.override.soft_warning_pct ?? 80, hard_block: limits.data?.override.hard_block ?? true } })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin"] }); setLim(null); toast.success("Limits saved"); },
  });
  const L = limits.data;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel title="Account">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Status"><Select value={tenant.status} disabled={!write} options={STATUSES} onValueChange={(v) => patch.mutate({ status: v as "active" })} /></Field>
          <Field label="Plan"><Select value={tenant.plan_key} disabled={!write} options={PLANS} onValueChange={(v) => patch.mutate({ plan_key: v })} /></Field>
          <Field label="Industry"><Select value={tenant.industry} disabled={!write} options={INDUSTRIES} onValueChange={(v) => patch.mutate({ industry: v })} /></Field>
          <div className="self-end text-sm text-ink-3">Suspended clients cannot sign in. Created {fmt.date(tenant.created_at)}.</div>
        </div>
      </Panel>
      <Panel title="Limits" description="Empty override = the plan's value." actions={plans && lim && <Button size="sm" variant="primary" loading={saveLimits.isPending} onClick={() => saveLimits.mutate()}>Save</Button>}>
        {!L ? <Skeleton className="h-32" /> : (
          <div className="grid gap-4">
            <KeyValue items={[
              ["Minutes this month", `${fmt.number(L.minutes_this_month)} of ${fmt.number(L.effective.included_minutes)}`],
              ["Calls at the same time", String(L.effective.max_concurrent_calls)],
            ]} />
            {plans && (
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label={`Minutes (plan: ${fmt.number(L.plan.included_minutes)})`}><Input inputMode="numeric" placeholder="Plan value" value={lim?.minutes ?? (L.override.included_minutes?.toString() ?? "")} onChange={(e) => setLim({ minutes: e.target.value, concurrent: lim?.concurrent ?? (L.override.max_concurrent_calls?.toString() ?? "") })} /></Field>
                <Field label={`Calls at once (plan: ${L.plan.max_concurrent_calls})`}><Input inputMode="numeric" placeholder="Plan value" value={lim?.concurrent ?? (L.override.max_concurrent_calls?.toString() ?? "")} onChange={(e) => setLim({ minutes: lim?.minutes ?? (L.override.included_minutes?.toString() ?? ""), concurrent: e.target.value })} /></Field>
              </div>
            )}
          </div>
        )}
      </Panel>
      <Panel flush title="Phone numbers" description="Assign or release in Phone numbers." className="lg:col-span-2">
        <DataTable caption="Numbers" rows={nums.data?.items} loading={nums.isLoading} rowKey={(n) => n.id}
          empty={<p className="p-4 text-base text-ink-3">No number yet. Assign one in <Link href="/admin/numbers" className="underline">Phone numbers</Link>.</p>}
          columns={[
            { key: "n", header: "Number", cell: (n) => <span className="font-mono tabular">{fmt.phone(n.number)}</span> },
            { key: "l", header: "Label", cell: (n) => n.label || "–" },
            { key: "p", header: "Provider", cell: (n) => <span className="capitalize">{n.provider} · {n.region}</span> },
          ]} />
      </Panel>
    </div>
  );
}

function Agent({ id, write }: { id: number; write: boolean }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const q = useQuery({ queryKey: ["admin", "agent", id], queryFn: async () => (await unwrap(api.GET("/admin/tenants/{tenant_id}/agent", { params: { path: { tenant_id: id } } }))) as unknown as AgentData });
  const [draft, setDraft] = useState<AgentConfig | null>(null);
  const [err, setErr] = useState("");
  const cfg: AgentConfig = draft ?? q.data?.live?.config ?? {};
  const set = (k: keyof AgentConfig) => (v: unknown) => setDraft({ ...cfg, [k]: v });
  const save = useMutation({
    meta: { silent: true },
    mutationFn: (publish: boolean) => unwrap(api.POST("/admin/tenants/{tenant_id}/agent", { params: { path: { tenant_id: id } }, body: { config: cfg, publish, note: "Edited by platform admin" } })),
    onSuccess: (_d, publish) => { setDraft(null); setErr(""); qc.invalidateQueries({ queryKey: ["admin", "agent", id] }); toast.success(publish ? "Published: live from the next call" : "Draft saved"); },
    onError: (e) => setErr(e instanceof ApiError ? e.message : "Could not save."),
  });
  const act = useMutation({
    mutationFn: (v: { version: number; kind: "publish" | "rollback" }) => v.kind === "publish"
      ? unwrap(api.POST("/admin/tenants/{tenant_id}/agent/{version}/publish", { params: { path: { tenant_id: id, version: v.version } } }))
      : unwrap(api.POST("/admin/tenants/{tenant_id}/agent/{version}/rollback", { params: { path: { tenant_id: id, version: v.version } } })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin", "agent", id] }); toast.success("Live version changed"); },
  });
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (!q.data) return <Skeleton className="h-80" />;
  const actions = cfg.actions ?? [];
  return (
    <div className="grid gap-4 lg:grid-cols-[3fr_2fr]">
      <Panel title="Agent" description="The client edits this in their Agent settings; changes here are recorded under your name."
        actions={write && draft && <><Button size="sm" onClick={() => save.mutate(false)} loading={save.isPending}>Save draft</Button><Button size="sm" variant="primary" onClick={() => save.mutate(true)} loading={save.isPending}>Publish</Button></>}>
        <div className="grid gap-4">
          {err && <p role="alert" className="text-base text-err">{err}</p>}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Agent name"><Input disabled={!write} value={cfg.agent_name ?? ""} onChange={(e) => set("agent_name")(e.target.value)} /></Field>
            <Field label="Business name"><Input disabled={!write} value={cfg.business_name ?? ""} onChange={(e) => set("business_name")(e.target.value)} /></Field>
          </div>
          <Field label="Greeting"><Input disabled={!write} value={cfg.greeting ?? ""} onChange={(e) => set("greeting")(e.target.value)} /></Field>
          <Field label="Instructions" help="Plain language. The platform rules always stay above these."><Textarea rows={8} disabled={!write} value={cfg.instructions ?? ""} onChange={(e) => set("instructions")(e.target.value)} /></Field>
          <fieldset className="grid gap-1"><legend className="mb-1 text-sm font-medium text-ink-2">Allowed actions</legend>
            {ACTIONS.map((a) => <Checkbox key={a.value} label={a.label} disabled={!write} checked={actions.includes(a.value)}
              onCheckedChange={(on) => set("actions")(on ? [...actions, a.value] : actions.filter((x) => x !== a.value))} />)}
          </fieldset>
        </div>
      </Panel>
      <Panel flush className="self-start" title="Versions" description="One version is live. Rolling back publishes an old version as a new one.">
        <DataTable caption="Agent versions" rows={q.data.versions} rowKey={(v) => v.id} dense
          empty={<EmptyState title="No versions yet" />}
          columns={[
            { key: "v", header: "Version", cell: (v) => <span className="font-mono">v{v.version}</span> },
            { key: "s", header: "Status", cell: (v) => v.status === "live" ? <StatusPill tone="ok">Live</StatusPill> : v.status === "draft" ? <StatusPill tone="outline">Draft</StatusPill> : <StatusPill>Archived</StatusPill> },
            { key: "w", header: "Saved", cell: (v) => <span title={v.note}>{fmt.ago(v.created_at)}</span> },
            { key: "a", header: "", align: "right", cell: (v) => write && v.status !== "live" && (
              v.status === "draft"
                ? <Button size="sm" onClick={() => act.mutate({ version: v.version, kind: "publish" })}>Publish</Button>
                : <Button size="sm" variant="ghost" onClick={async () => { if (await confirm({ title: `Roll back to v${v.version}?`, body: "It becomes live from the next call.", confirm: "Roll back", danger: false })) act.mutate({ version: v.version, kind: "rollback" }); }}><RotateCcw />Roll back</Button>
            ) },
          ]} />
      </Panel>
    </div>
  );
}

function Users({ id, write }: { id: number; write: boolean }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [inv, setInv] = useState({ email: "", role: "tenant_manager" });
  const [link, setLink] = useState<string | null>(null);
  const q = useQuery({ queryKey: ["admin", "tenant-users", id], queryFn: () => unwrap(api.GET("/admin/tenants/{tenant_id}/users", { params: { path: { tenant_id: id } } })) });
  const patch = useMutation({
    mutationFn: (v: { uid: number; body: { active?: boolean; role?: "tenant_owner" | "tenant_manager" | "tenant_viewer" } }) =>
      unwrap(api.PATCH("/admin/tenants/{tenant_id}/users/{user_id}", { params: { path: { tenant_id: id, user_id: v.uid } }, body: v.body })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin", "tenant-users", id] }); toast.success("Saved"); },
  });
  const confirm = useConfirm();
  const reset2fa = useMutation({
    mutationFn: (uid: number) => unwrap(api.POST("/admin/tenants/{tenant_id}/users/{user_id}/two-factor/reset", { params: { path: { tenant_id: id, user_id: uid } } })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin", "tenant-users", id] }); toast.success("Two-step sign-in reset"); },
  });
  const invite = useMutation({
    mutationFn: () => unwrap(api.POST("/admin/tenants/{tenant_id}/invitations", { params: { path: { tenant_id: id } }, body: { email: inv.email, name: "", role: inv.role as "tenant_manager" } })),
    onSuccess: (r) => { setLink(r.invite_url ?? null); toast.success("Invitation sent"); if (!r.invite_url) setOpen(false); },
  });
  const ROLES = [{ value: "tenant_owner", label: "Owner" }, { value: "tenant_manager", label: "Manager" }, { value: "tenant_viewer", label: "Viewer" }];
  return (
    <Panel flush title="Users" actions={write && <Button size="sm" variant="primary" onClick={() => { setLink(null); setOpen(true); }}><Plus />Invite</Button>}>
      <DataTable caption="Client users" rows={q.data} loading={q.isLoading} rowKey={(u) => u.id}
        empty={<EmptyState title="No users yet" body="Invite the owner." />}
        columns={[
          { key: "n", header: "Person", cell: (u) => <div><div className="font-medium">{u.name || "–"}</div><div className="text-sm text-ink-3">{u.email}</div></div> },
          { key: "r", header: "Role", cell: (u) => write ? <Select className="h-8 w-40" aria-label={`Role of ${u.email}`} value={u.role} options={ROLES} onValueChange={(v) => patch.mutate({ uid: u.id, body: { role: v as "tenant_viewer" } })} /> : ROLE_LABEL[u.role] },
          { key: "s", header: "Status", cell: (u) => <StatusBadge status={u.active ? "active" : "suspended"} /> },
          { key: "l", header: "Last sign-in", cell: (u) => fmt.ago(u.last_login_at) },
          { key: "t", header: "Two-step", cell: (u) => u.two_factor ? "On" : "Off" },
          { key: "a", header: "", align: "right", cell: (u) => write && (
            <span className="inline-flex gap-1">
              {u.two_factor && <Button size="sm" variant="ghost" onClick={async () => { if (await confirm({ title: `Reset two-step sign-in of ${u.email}?`, body: "Use this when they lost their phone.", confirm: "Reset" })) reset2fa.mutate(u.id); }}>Reset two-step</Button>}
              <Button size="sm" variant={u.active ? "danger" : "secondary"} onClick={() => patch.mutate({ uid: u.id, body: { active: !u.active } })}>{u.active ? "Disable" : "Enable"}</Button>
            </span>
          ) },
        ]} />
      <Dialog open={open} onOpenChange={setOpen} title="Invite to this client" description="They get a link to set their password (valid 7 days)."
        footer={link ? <Button variant="primary" onClick={() => setOpen(false)}>Done</Button> : <><Button onClick={() => setOpen(false)}>Cancel</Button><Button variant="primary" loading={invite.isPending} onClick={() => invite.mutate()}>Send invitation</Button></>}>
        {link ? <Input readOnly value={link} aria-label="Invitation link" className="font-mono text-sm" onFocus={(e) => e.currentTarget.select()} /> : (
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="E-mail"><Input autoFocus type="email" value={inv.email} onChange={(e) => setInv({ ...inv, email: e.target.value })} /></Field>
            <Field label="Role"><Select value={inv.role} options={ROLES} onValueChange={(v) => setInv({ ...inv, role: v })} /></Field>
          </div>
        )}
      </Dialog>
    </Panel>
  );
}

function Usage({ id }: { id: number }) {
  const q = useQuery({ queryKey: ["admin", "tenant-usage", id], queryFn: async () => (await unwrap(api.GET("/admin/tenants/{tenant_id}/usage", { params: { path: { tenant_id: id } } }))) as unknown as { months: { month: string; calls: number; minutes: number; cost: number }[] } });
  if (!q.data) return <Skeleton className="h-64" />;
  if (!q.data.months.length) return <Panel><EmptyState title="No calls yet" body="Usage appears after the first call." /></Panel>;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel title="Minutes per month"><BarsChart data={q.data.months} x="month" caption="Minutes per month" series={[{ key: "minutes", label: "Minutes", color: "chart-2" }]} /></Panel>
      <Panel flush title="By month">
        <DataTable caption="Usage by month" rows={q.data.months} rowKey={(m) => m.month} columns={[
          { key: "m", header: "Month", cell: (m) => m.month },
          { key: "c", header: "Calls", align: "right", cell: (m) => fmt.number(m.calls) },
          { key: "n", header: "Minutes", align: "right", cell: (m) => fmt.number(m.minutes) },
          { key: "k", header: "Cost", align: "right", cell: (m) => fmt.money(m.cost) },
        ]} />
      </Panel>
    </div>
  );
}

function Billing({ id }: { id: number }) {
  const q = useQuery({ queryKey: ["admin", "invoices", id], queryFn: async () => (await unwrap(api.GET("/admin/tenants/{tenant_id}/invoices", { params: { path: { tenant_id: id } } }))) as unknown as { items: { id: number; period: string; amount: number; status: string }[] } });
  return (
    <Panel flush title="Invoices">
      <DataTable caption="Invoices" rows={q.data?.items} loading={q.isLoading} rowKey={(i) => i.id}
        empty={<EmptyState title="No invoices yet" body="Invoices appear here once payments are connected." />}
        columns={[
          { key: "p", header: "Period", cell: (i) => i.period },
          { key: "a", header: "Amount", align: "right", cell: (i) => fmt.money(i.amount) },
          { key: "s", header: "Status", cell: (i) => <span className="capitalize">{i.status}</span> },
        ]} />
    </Panel>
  );
}

function Logs({ id }: { id: number }) {
  const q = useQuery({ queryKey: ["admin", "audit", "tenant", id], queryFn: () => unwrap(api.GET("/admin/audit", { params: { query: { tenant_id: id, page_size: 50 } } })) });
  return (
    <Panel flush title="Activity" description="Latest 50 changes for this client">
      <DataTable caption="Client activity" dense rows={q.data?.items} loading={q.isLoading} rowKey={(a) => a.id}
        empty={<EmptyState title="Nothing recorded yet" />}
        columns={[
          { key: "t", header: "When", cell: (a) => <span title={fmt.dateTime(a.created_at)}>{fmt.ago(a.created_at)}</span> },
          { key: "w", header: "Who", cell: (a) => a.user_email || "system" },
          { key: "a", header: "Action", cell: (a) => <span className="font-mono text-sm">{a.action}</span> },
          { key: "g", header: "Target", cell: (a) => <span className="font-mono text-sm text-ink-2">{a.target || "–"}</span> },
        ]} />
    </Panel>
  );
}


