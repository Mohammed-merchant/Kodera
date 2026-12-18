"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Flag } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { DataTable, EmptyState, ErrorState, PageHeader, Panel } from "@/components/ui/data";
import { Field, Input } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { toast } from "@/components/ui/toast";
import { Switch } from "@/components/ui/toggles";
import { api, unwrap } from "@/lib/api/client";
import { can, useMe } from "@/lib/auth";
import { fmt } from "@/lib/format";

import { useTenants } from "../hooks";

type Data = {
  flags: { id: number; key: string; enabled: boolean; tenant_id: number | null; updated_at: string }[];
  settings: { key: string; value: unknown; updated_at: string }[];
};

export default function SettingsPage() {
  const write = can(useMe().data, "settings:write");
  const qc = useQueryClient();
  const tenants = useTenants();
  const names = new Map(tenants.data?.items.map((t) => [t.id, t.name]));
  const q = useQuery({ queryKey: ["admin", "flags"], queryFn: async () => (await unwrap(api.GET("/admin/flags"))) as unknown as Data });
  const done = (m: string) => { qc.invalidateQueries({ queryKey: ["admin", "flags"] }); toast.success(m); };
  const flag = useMutation({
    mutationFn: (b: { key: string; enabled: boolean; tenant_id: number | null }) => unwrap(api.PUT("/admin/flags", { body: b })),
    onSuccess: () => done("Flag saved"),
  });
  const setting = useMutation({
    mutationFn: (b: { key: string; value: unknown }) => unwrap(api.PUT("/admin/settings", { body: b })),
    onSuccess: () => done("Setting saved"),
  });
  const [nf, setNf] = useState({ key: "", tenant: "all" });
  const [ns, setNs] = useState({ key: "", value: "" });
  const parse = (v: string) => { try { return JSON.parse(v); } catch { return v; } };
  return (
    <>
      <PageHeader title="Flags & settings" description="Switch features on for everyone or for one client, and keep platform-wide settings." />
      {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
        <div className="grid gap-4 lg:grid-cols-2">
          <Panel flush title="Feature flags">
            <DataTable
              caption="Feature flags"
              rows={q.data?.flags}
              loading={q.isLoading}
              rowKey={(f) => f.id}
              empty={<EmptyState icon={<Flag />} title="No flags yet" body="Add one below." />}
              columns={[
                { key: "k", header: "Flag", cell: (f) => <span className="font-mono text-sm">{f.key}</span> },
                { key: "t", header: "For", cell: (f) => (f.tenant_id ? names.get(f.tenant_id) ?? `#${f.tenant_id}` : "Everyone") },
                { key: "e", header: "On", align: "right", cell: (f) => (
                  <Switch label={<span className="sr-only">{f.key}</span>} checked={f.enabled} disabled={!write}
                    onCheckedChange={(v) => flag.mutate({ key: f.key, enabled: v, tenant_id: f.tenant_id })} />
                ) },
              ]}
            />
            {write && (
              <div className="flex flex-wrap items-end gap-2 border-t border-border p-3">
                <Field label="New flag" className="min-w-40 flex-1"><Input value={nf.key} onChange={(e) => setNf({ ...nf, key: e.target.value.toLowerCase() })} placeholder="e.g. playground" className="font-mono" /></Field>
                <Field label="For" className="w-48"><Select value={nf.tenant} onValueChange={(v) => setNf({ ...nf, tenant: v })}
                  options={[{ value: "all", label: "Everyone" }, ...(tenants.data?.items ?? []).map((t) => ({ value: String(t.id), label: t.name }))]} /></Field>
                <Button variant="primary" disabled={nf.key.length < 2} loading={flag.isPending}
                  onClick={() => { flag.mutate({ key: nf.key, enabled: true, tenant_id: nf.tenant === "all" ? null : Number(nf.tenant) }); setNf({ key: "", tenant: "all" }); }}>Add, on</Button>
              </div>
            )}
          </Panel>
          <Panel flush title="Global settings">
            <DataTable
              caption="Global settings"
              rows={q.data?.settings}
              loading={q.isLoading}
              rowKey={(s) => s.key}
              empty={<p className="p-4 text-base text-ink-3">No settings yet.</p>}
              columns={[
                { key: "k", header: "Setting", cell: (s) => <span className="font-mono text-sm">{s.key}</span> },
                { key: "v", header: "Value", cell: (s) => <span className="font-mono text-sm text-ink-2">{JSON.stringify(s.value)}</span> },
                { key: "u", header: "Changed", cell: (s) => fmt.ago(s.updated_at) },
              ]}
            />
            {write && (
              <div className="flex flex-wrap items-end gap-2 border-t border-border p-3">
                <Field label="Setting" className="w-44"><Input value={ns.key} onChange={(e) => setNs({ ...ns, key: e.target.value.toLowerCase() })} className="font-mono" /></Field>
                <Field label="Value" help="Text, a number, or JSON" className="min-w-40 flex-1"><Input value={ns.value} onChange={(e) => setNs({ ...ns, value: e.target.value })} /></Field>
                <Button variant="primary" disabled={ns.key.length < 2} loading={setting.isPending}
                  onClick={() => { setting.mutate({ key: ns.key, value: parse(ns.value) }); setNs({ key: "", value: "" }); }}>Save</Button>
              </div>
            )}
          </Panel>
        </div>
      )}
    </>
  );
}
