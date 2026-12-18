"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui/data";
import { Field, Input } from "@/components/ui/field";
import { toast } from "@/components/ui/toast";
import { Switch } from "@/components/ui/toggles";
import { api, unwrap, type Schemas } from "@/lib/api/client";
import { can, useMe } from "@/lib/auth";

type Plan = Schemas["PlanOut"];

function PlanCard({ plan, write }: { plan: Plan; write: boolean }) {
  const qc = useQueryClient();
  // Money is stored in paise; people edit rupees.
  const [f, setF] = useState({
    name: plan.name, price: String(plan.price_month / 100), minutes: String(plan.included_minutes),
    concurrent: String(plan.max_concurrent_calls), overage: String(plan.overage_rate / 100), active: plan.active,
  });
  const save = useMutation({
    mutationFn: () => unwrap(api.PUT("/admin/plans/{key}", {
      params: { path: { key: plan.key } },
      body: { name: f.name, price_month: Math.round(Number(f.price) * 100), included_minutes: Number(f.minutes),
        max_concurrent_calls: Number(f.concurrent), overage_rate: Math.round(Number(f.overage) * 100), active: f.active },
    })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin"] }); toast.success(`${f.name} saved`); },
  });
  const num = (k: keyof typeof f) => ({
    value: String(f[k]), inputMode: "decimal" as const, disabled: !write,
    onChange: (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value }),
  });
  return (
    <Panel title={<span className="capitalize">{plan.key}</span>} actions={write && <Button size="sm" variant="primary" loading={save.isPending} onClick={() => save.mutate()}>Save</Button>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Name"><Input value={f.name} disabled={!write} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <Field label="Price per month (₹)"><Input {...num("price")} /></Field>
        <Field label="Minutes included"><Input {...num("minutes")} /></Field>
        <Field label="Calls at the same time"><Input {...num("concurrent")} /></Field>
        <Field label="Extra minute (₹)"><Input {...num("overage")} /></Field>
        <div className="self-end"><Switch label="Offered to new clients" checked={f.active} disabled={!write} onCheckedChange={(v) => setF({ ...f, active: v })} /></div>
      </div>
    </Panel>
  );
}

export default function PlansPage() {
  const write = can(useMe().data, "plans:write");
  const q = useQuery({ queryKey: ["admin", "plans"], queryFn: () => unwrap(api.GET("/admin/plans")) });
  return (
    <>
      <PageHeader title="Plans & limits" description="What each plan costs and includes. Changes apply to every client on the plan." />
      {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : !q.data ? <Skeleton className="h-80" /> : (
        <div className="grid gap-4 lg:grid-cols-2">{q.data.map((p) => <PlanCard key={p.key} plan={p} write={write} />)}</div>
      )}
    </>
  );
}
