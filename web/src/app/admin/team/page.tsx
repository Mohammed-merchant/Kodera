"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { DataTable, ErrorState, PageHeader, Panel } from "@/components/ui/data";
import { Dialog, useConfirm } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/field";
import { PasswordInput } from "@/components/ui/password-input";
import { Select } from "@/components/ui/select";
import { StatusBadge } from "@/components/ui/status";
import { toast } from "@/components/ui/toast";
import { api, ApiError, unwrap } from "@/lib/api/client";
import { can, ROLE_LABEL, useMe } from "@/lib/auth";
import { fmt } from "@/lib/format";

type Role = "super_admin" | "support";
const ROLES = [{ value: "super_admin", label: "Super admin" }, { value: "support", label: "Support (read-only)" }];

export default function TeamPage() {
  const me = useMe().data;
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ email: "", name: "", role: "support" as Role, password: "" });
  const [err, setErr] = useState<Record<string, string>>({});
  const team = useQuery({ queryKey: ["admin", "team"], queryFn: () => unwrap(api.GET("/admin/team")) });
  const manage = can(me, "team:manage");
  const add = useMutation({
    meta: { silent: true },
    mutationFn: () => unwrap(api.POST("/admin/team", { body: form })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin", "team"] }); toast.success("Added"); setOpen(false); setForm({ email: "", name: "", role: "support", password: "" }); },
    onError: (e) => setErr(e instanceof ApiError ? { ...e.fields, _: e.message } : { _: "Could not add." }),
  });
  const confirm = useConfirm();
  const reset2fa = useMutation({
    mutationFn: (id: number) => unwrap(api.POST("/admin/team/{user_id}/two-factor/reset", { params: { path: { user_id: id } } })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin", "team"] }); toast.success("Two-step sign-in reset"); },
  });
  const patch = useMutation({
    mutationFn: (v: { id: number; body: { role?: Role; active?: boolean } }) => unwrap(api.PATCH("/admin/team/{user_id}", { params: { path: { user_id: v.id } }, body: v.body })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin", "team"] }); toast.success("Saved"); },
  });
  return (
    <>
      <PageHeader title="Team" description="People who run the platform."
        actions={manage && <Button variant="primary" onClick={() => setOpen(true)}><Plus />Add person</Button>} />
      <Panel flush>
        {team.error ? <ErrorState error={team.error} onRetry={() => team.refetch()} /> : (
          <DataTable
            caption="Platform team"
            rows={team.data}
            loading={team.isLoading}
            rowKey={(u) => u.id}
            columns={[
              { key: "n", header: "Person", cell: (u) => <div><div className="font-medium">{u.name || "–"}</div><div className="text-sm text-ink-3">{u.email}</div></div> },
              { key: "r", header: "Role", cell: (u) => manage && u.id !== me?.id ? (
                <Select aria-label={`Role of ${u.email}`} className="h-8 w-48" value={u.role} options={ROLES} onValueChange={(v) => patch.mutate({ id: u.id, body: { role: v as Role } })} />
              ) : ROLE_LABEL[u.role] ?? u.role },
              { key: "s", header: "Status", cell: (u) => <StatusBadge status={u.active ? "active" : "suspended"} /> },
              { key: "l", header: "Last sign-in", cell: (u) => fmt.ago(u.last_login_at) },
              { key: "t", header: "Two-step", cell: (u) => u.two_factor ? "On" : "Off" },
              { key: "a", header: "", align: "right", cell: (u) => manage && u.id !== me?.id && (
                <span className="inline-flex gap-1">
                  {u.two_factor && <Button size="sm" variant="ghost" onClick={async () => { if (await confirm({ title: `Reset two-step sign-in of ${u.email}?`, body: "Use this when they lost their phone.", confirm: "Reset" })) reset2fa.mutate(u.id); }}>Reset two-step</Button>}
                  <Button size="sm" variant={u.active ? "danger" : "secondary"} onClick={() => patch.mutate({ id: u.id, body: { active: !u.active } })}>{u.active ? "Disable" : "Enable"}</Button>
                </span>
              ) },
            ]}
          />
        )}
      </Panel>
      <Dialog open={open} onOpenChange={setOpen} title="Add a person" description="They sign in with this e-mail and password."
        footer={<><Button onClick={() => setOpen(false)}>Cancel</Button><Button variant="primary" loading={add.isPending} onClick={() => { setErr({}); add.mutate(); }}>Add</Button></>}>
        <div className="grid gap-4">
          {err._ && <p role="alert" className="text-base text-err">{err._}</p>}
          <Field label="E-mail" error={err.email}><Input autoFocus type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
          <Field label="Name" optional><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
          <Field label="Role"><Select value={form.role} options={ROLES} onValueChange={(v) => setForm({ ...form, role: v as Role })} /></Field>
          <Field label="Temporary password" help="At least 10 characters, mixing two kinds." error={err.password}>
            <PasswordInput autoComplete="new-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
          </Field>
        </div>
      </Dialog>
    </>
  );
}
