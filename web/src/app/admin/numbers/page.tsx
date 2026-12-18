"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Hash, Plus } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { DataTable, EmptyState, ErrorState, PageHeader, Panel } from "@/components/ui/data";
import { Dialog, useConfirm } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { StatusBadge } from "@/components/ui/status";
import { toast } from "@/components/ui/toast";
import { api, unwrap } from "@/lib/api/client";
import { can, useMe } from "@/lib/auth";
import { fmt } from "@/lib/format";

import { useTenants } from "../hooks";

export default function NumbersPage() {
  const me = useMe().data;
  const qc = useQueryClient();
  const confirm = useConfirm();
  const [adding, setAdding] = useState(false);
  const [number, setNumber] = useState("");
  const [label, setLabel] = useState("");
  const tenants = useTenants();
  const nums = useQuery({ queryKey: ["admin", "numbers"], queryFn: () => unwrap(api.GET("/admin/numbers", { params: { query: { page_size: 100 } } })) });
  const names = new Map(tenants.data?.items.map((t) => [t.id, t.name]));
  const done = (msg: string) => { qc.invalidateQueries({ queryKey: ["admin"] }); toast.success(msg); };
  const add = useMutation({
    mutationFn: () => unwrap(api.POST("/admin/numbers", { body: { number, label, provider: "exotel", region: number.replace(/\s/g, "").startsWith("+1") ? "US" : "IN", monthly_cost: 0 } })),
    onSuccess: () => { done("Number added"); setAdding(false); setNumber(""); setLabel(""); },
  });
  const assign = useMutation({
    mutationFn: (v: { id: number; tenant: number }) => unwrap(api.POST("/admin/numbers/{number_id}/assign", { params: { path: { number_id: v.id } }, body: { tenant_id: v.tenant } })),
    onSuccess: () => done("Number assigned: its calls now reach that client"),
  });
  const release = useMutation({
    mutationFn: (id: number) => unwrap(api.POST("/admin/numbers/{number_id}/release", { params: { path: { number_id: id } } })),
    onSuccess: () => done("Number released"),
  });
  const write = can(me, "numbers:write");
  return (
    <>
      <PageHeader title="Phone numbers" description="Calls to a number reach the client it is assigned to."
        actions={write && <Button variant="primary" onClick={() => setAdding(true)}><Plus />Add number</Button>} />
      <Panel flush>
        {nums.error ? <ErrorState error={nums.error} onRetry={() => nums.refetch()} /> : (
          <DataTable
            caption="Phone numbers"
            rows={nums.data?.items}
            loading={nums.isLoading}
            rowKey={(n) => n.id}
            empty={<EmptyState icon={<Hash />} title="No numbers yet" body="Add your Exotel or Twilio number." />}
            columns={[
              { key: "n", header: "Number", cell: (n) => <span className="font-mono tabular">{fmt.phone(n.number)}</span> },
              { key: "l", header: "Label", cell: (n) => n.label || "–" },
              { key: "p", header: "Provider", cell: (n) => <span className="capitalize">{n.provider} · {n.region}</span> },
              { key: "s", header: "Status", cell: (n) => <StatusBadge status={n.status} /> },
              { key: "c", header: "Client", cell: (n) => write ? (
                <Select aria-label={`Client for ${n.number}`} className="h-8 w-52" placeholder="Not assigned"
                  value={n.tenant_id ? String(n.tenant_id) : undefined}
                  options={(tenants.data?.items ?? []).map((t) => ({ value: String(t.id), label: t.name }))}
                  onValueChange={(v) => assign.mutate({ id: n.id, tenant: Number(v) })}
                  disabled={!!n.tenant_id} />
              ) : (n.tenant_id ? names.get(n.tenant_id) : "–") },
              { key: "a", header: "", align: "right", cell: (n) => write && n.tenant_id && (
                <Button size="sm" variant="danger" onClick={async () => {
                  if (await confirm({ title: "Release this number?", body: `Calls to ${n.number} will go to the default client.`, confirm: "Release" })) release.mutate(n.id);
                }}>Release</Button>
              ) },
            ]}
          />
        )}
      </Panel>
      <Dialog open={adding} onOpenChange={setAdding} title="Add a number" description="With country code, e.g. +91 80 4123 7702."
        footer={<><Button onClick={() => setAdding(false)}>Cancel</Button><Button variant="primary" loading={add.isPending} onClick={() => add.mutate()}>Add</Button></>}>
        <div className="grid gap-4">
          <Field label="Number"><Input autoFocus value={number} onChange={(e) => setNumber(e.target.value)} className="font-mono" /></Field>
          <Field label="Label" optional><Input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Main line" /></Field>
        </div>
      </Dialog>
    </>
  );
}
