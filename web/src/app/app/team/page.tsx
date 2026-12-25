"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { DataTable, ErrorState, PageHeader, Panel } from "@/components/ui/data";
import { Dialog, useConfirm } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { StatusBadge } from "@/components/ui/status";
import { toast } from "@/components/ui/toast";
import { api, ApiError, unwrap } from "@/lib/api/client";
import { can, ROLE_LABEL, useMe } from "@/lib/auth";
import { fmt } from "@/lib/format";

type Role = "tenant_owner" | "tenant_manager" | "tenant_viewer";
const ROLES = [
  { value: "tenant_owner", label: "Owner: everything, including team and billing" },
  { value: "tenant_manager", label: "Manager: calls, appointments, contacts, agent" },
  { value: "tenant_viewer", label: "Viewer: read only" },
];

export default function TeamPage() {
  const me = useMe().data;
  const write = can(me, "members:write");
  const qc = useQueryClient();
  const confirm = useConfirm();
  const [open, setOpen] = useState(false);
  const [inv, setInv] = useState({ email: "", name: "", role: "tenant_manager" as Role });
  const [link, setLink] = useState<string | null>(null);
  const [err, setErr] = useState("");
  const q = useQuery({ queryKey: ["tenant", "members"], queryFn: () => unwrap(api.GET("/tenant/members")) });
  const done = (m: string) => { qc.invalidateQueries({ queryKey: ["tenant", "members"] }); toast.success(m); };
  const invite = useMutation({
    meta: { silent: true },
    mutationFn: () => unwrap(api.POST("/tenant/members/invitations", { body: inv })),
    onSuccess: (r) => { done("Invitation sent"); setLink(r.invite_url ?? null); if (!r.invite_url) setOpen(false); },
    onError: (e) => setErr(e instanceof ApiError ? e.message : "Could not invite."),
  });
  const patch = useMutation({
    mutationFn: (v: { id: number; body: { role?: Role; active?: boolean } }) => unwrap(api.PATCH("/tenant/members/{user_id}", { params: { path: { user_id: v.id } }, body: v.body })),
    onSuccess: () => done("Saved"),
  });
  const reset2fa = useMutation({
    mutationFn: (id: number) => unwrap(api.POST("/tenant/members/{user_id}/two-factor/reset", { params: { path: { user_id: id } } })),
    onSuccess: () => done("Two-step sign-in reset: they set it up again at their next sign-in"),
  });
  const remove = useMutation({
    mutationFn: (id: number) => unwrap(api.DELETE("/tenant/members/{user_id}", { params: { path: { user_id: id } } })),
    onSuccess: () => done("Removed"),
  });
  return (
    <>
      <PageHeader title="Team" description="People who can use this dashboard."
        actions={write && <Button variant="primary" onClick={() => { setLink(null); setErr(""); setOpen(true); }}><Plus />Invite</Button>} />
      <Panel flush>
        {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
          <DataTable caption="Team" rows={q.data} loading={q.isLoading} rowKey={(u) => u.id}
            columns={[
              { key: "n", header: "Person", cell: (u) => <div><div className="font-medium">{u.name || "–"}{u.id === me?.id && <span className="ml-1 text-xs text-ink-3">(you)</span>}</div><div className="text-sm text-ink-3">{u.email}</div></div> },
              { key: "r", header: "Role", cell: (u) => write && u.id !== me?.id
                ? <Select className="h-8 w-44" aria-label={`Role of ${u.email}`} value={u.role} options={ROLES.map((r) => ({ value: r.value, label: ROLE_LABEL[r.value] }))} onValueChange={(v) => patch.mutate({ id: u.id, body: { role: v as Role } })} />
                : ROLE_LABEL[u.role] },
              { key: "s", header: "Status", cell: (u) => <StatusBadge status={u.active ? "active" : "suspended"} /> },
              { key: "l", header: "Last sign-in", cell: (u) => fmt.ago(u.last_login_at) },
              { key: "t", header: "Two-step", cell: (u) => u.two_factor ? "On" : "Off" },
              { key: "a", header: "", align: "right", cell: (u) => write && u.id !== me?.id && (
                <span className="inline-flex gap-1">
                  {u.two_factor && <Button size="sm" variant="ghost" onClick={async () => { if (await confirm({ title: `Reset two-step sign-in of ${u.email}?`, body: "Use this when they lost their phone. They sign in with the password only until they set it up again.", confirm: "Reset" })) reset2fa.mutate(u.id); }}>Reset two-step</Button>}
                  <Button size="sm" variant="ghost" onClick={() => patch.mutate({ id: u.id, body: { active: !u.active } })}>{u.active ? "Disable" : "Enable"}</Button>
                  <Button size="sm" variant="danger" aria-label={`Remove ${u.email}`} onClick={async () => { if (await confirm({ title: `Remove ${u.email}?`, body: "They can no longer sign in.", confirm: "Remove" })) remove.mutate(u.id); }}><Trash2 /></Button>
                </span>
              ) },
            ]} />
        )}
      </Panel>
      <Dialog open={open} onOpenChange={setOpen} title="Invite a teammate" description="They get an e-mail link to set their password (valid 7 days)."
        footer={link ? <Button variant="primary" onClick={() => setOpen(false)}>Done</Button> : <><Button onClick={() => setOpen(false)}>Cancel</Button><Button variant="primary" loading={invite.isPending} onClick={() => invite.mutate()}>Send invitation</Button></>}>
        {link ? <Field label="Invitation link" help="Shown because e-mail sending is not set up yet."><Input readOnly value={link} className="font-mono text-sm" onFocus={(e) => e.currentTarget.select()} /></Field> : (
          <div className="grid gap-4">
            {err && <p role="alert" className="text-base text-err">{err}</p>}
            <Field label="E-mail"><Input autoFocus type="email" value={inv.email} onChange={(e) => setInv({ ...inv, email: e.target.value })} /></Field>
            <Field label="Name" optional><Input value={inv.name} onChange={(e) => setInv({ ...inv, name: e.target.value })} /></Field>
            <Field label="Role"><Select value={inv.role} options={ROLES} onValueChange={(v) => setInv({ ...inv, role: v as Role })} /></Field>
          </div>
        )}
      </Dialog>
    </>
  );
}
