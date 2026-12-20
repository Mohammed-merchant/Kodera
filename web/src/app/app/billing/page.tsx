"use client";

import { useQuery } from "@tanstack/react-query";

import { DataTable, EmptyState, ErrorState, KeyValue, PageHeader, Panel, Skeleton } from "@/components/ui/data";
import { api, unwrap } from "@/lib/api/client";
import { cn } from "@/lib/cn";
import { fmt } from "@/lib/format";

type Billing = {
  plan: { key: string; name: string; price_month: number; currency: string; overage_rate: number };
  included_minutes: number; max_concurrent_calls: number; minutes_this_month: number; soft_warning_pct: number;
  invoices: { id: number; period: string; amount: number; currency: string; status: string }[];
};

export default function BillingPage() {
  const q = useQuery({ queryKey: ["tenant", "billing"], queryFn: async () => (await unwrap(api.GET("/tenant/billing"))) as unknown as Billing });
  const b = q.data;
  const used = b ? b.minutes_this_month / Math.max(1, b.included_minutes) : 0;
  return (
    <>
      <PageHeader title="Billing & usage" description="Your plan and what you used this month." />
      {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : !b ? <Skeleton className="h-72" /> : (
        <div className="grid gap-4">
          <div className="grid gap-4 lg:grid-cols-2">
            <Panel title={`${b.plan.name} plan`}>
              <KeyValue items={[
                ["Price", `${fmt.money(b.plan.price_month, b.plan.currency)} a month`],
                ["Minutes included", fmt.number(b.included_minutes)],
                ["Extra minutes", `${fmt.money(b.plan.overage_rate, b.plan.currency)} each`],
                ["Calls at the same time", String(b.max_concurrent_calls)],
              ]} />
              <p className="mt-3 text-sm text-ink-3">To change plans, contact your account manager.</p>
            </Panel>
            <Panel title="This month">
              <div className="grid gap-2">
                <div className="flex items-baseline gap-2"><span className="font-display text-2xl tabular">{fmt.number(b.minutes_this_month)}</span><span className="text-sm text-ink-3">of {fmt.number(b.included_minutes)} minutes</span></div>
                <div className="h-2 overflow-hidden rounded-full bg-sunken" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(used * 100)} aria-label="Minutes used">
                  <div className={cn("h-full origin-left rounded-full", used >= 0.95 ? "bg-err" : used * 100 >= b.soft_warning_pct ? "bg-warn" : "bg-ink")} style={{ transform: `scaleX(${Math.min(1, used)})` }} />
                </div>
                <p className="text-sm text-ink-3">{used >= 1 ? "Your included minutes are used up; extra minutes are billed." : `${fmt.number(Math.max(0, b.included_minutes - b.minutes_this_month))} minutes left this month.`}</p>
              </div>
            </Panel>
          </div>
          <Panel flush title="Invoices">
            <DataTable caption="Invoices" rows={b.invoices} rowKey={(i) => i.id}
              empty={<EmptyState title="No invoices yet" body="Invoices appear here once online payments are switched on." />}
              columns={[
                { key: "p", header: "Month", cell: (i) => i.period },
                { key: "a", header: "Amount", align: "right", cell: (i) => fmt.money(i.amount, i.currency) },
                { key: "s", header: "Status", cell: (i) => <span className="capitalize">{i.status}</span> },
              ]} />
          </Panel>
        </div>
      )}
    </>
  );
}
