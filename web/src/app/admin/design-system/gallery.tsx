"use client";

// Every component of the design system, for visual review in both themes. Tables, stat cards and
// the bar chart use the real seeded clients; the trend chart and waveform use labelled sample
// series (no endpoint offers them to an admin yet).
import { useQuery } from "@tanstack/react-query";
import { Building2, Inbox, Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import type { DateRange } from "react-day-picker";

import { Button, IconButton } from "@/components/ui/button";
import { Calendar } from "@/components/ui/calendar";
import { BarsChart, TrendChart } from "@/components/ui/chart";
import {
  DataTable,
  EmptyState,
  ErrorState,
  KeyValue,
  PageHeader,
  Panel,
  Skeleton,
  StatCard,
  Timeline,
} from "@/components/ui/data";
import { Dialog, Sheet, useConfirm } from "@/components/ui/dialog";
import { Field, Input, Textarea } from "@/components/ui/field";
import { Menu, MenuContent, MenuItem, MenuTrigger, Tooltip } from "@/components/ui/menu";
import { PasswordInput } from "@/components/ui/password-input";
import { Select } from "@/components/ui/select";
import { AgentStatusBadge, LivePulse, StatusBadge, StatusPill } from "@/components/ui/status";
import { Tabs } from "@/components/ui/tabs";
import { toast } from "@/components/ui/toast";
import { Checkbox, Switch } from "@/components/ui/toggles";
import { Waveform } from "@/components/ui/waveform";
import { api, unwrap } from "@/lib/api/client";
import { fmt } from "@/lib/format";

const TOKENS: [string, string][] = [
  ["bg", "Page"], ["surface", "Surface"], ["surface-2", "Raised"], ["sunken", "Sunken"],
  ["border", "Border"], ["border-strong", "Strong border"], ["ink", "Ink"], ["ink-2", "Ink 2"],
  ["ink-3", "Ink 3"], ["accent", "Signal vermilion"], ["accent-soft", "Accent soft"],
  ["ok", "OK"], ["warn", "Warning"], ["err", "Error"], ["info", "Info"],
];

// Sample series for the gallery only (labelled on screen).
const SAMPLE_TREND = Array.from({ length: 21 }, (_, i) => {
  const d = new Date(Date.UTC(2026, 11, i + 1));
  const calls = Math.round(38 + 14 * Math.sin(i / 2.6) + (i % 7 === 5 ? -15 : 0) + i * 0.6);
  return { date: d.toISOString().slice(0, 10), calls, booked: Math.round(calls * (0.42 + 0.06 * Math.cos(i / 3))) };
});

function useSampleLevels() {
  const [t, setT] = useState(0);
  useEffect(() => {
    const id = setInterval(() => !document.hidden && setT((x) => x + 1), 120);
    return () => clearInterval(id);
  }, []);
  return Array.from({ length: 40 }, (_, i) => {
    const k = t + i;
    return Math.max(0, 0.5 + 0.35 * Math.sin(k / 2.1) * Math.sin(k / 7.3) + 0.15 * Math.sin(k / 1.3));
  });
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="grid gap-3">
      <h2 className="font-mono text-xs uppercase tracking-[0.14em] text-ink-3">{title}</h2>
      {children}
    </section>
  );
}

export function Gallery() {
  const confirm = useConfirm();
  const [tab, setTab] = useState("overview");
  const [plan, setPlan] = useState("growth");
  const [check, setCheck] = useState(true);
  const [sw, setSw] = useState(true);
  const [dialog, setDialog] = useState(false);
  const [sheet, setSheet] = useState(false);
  const [range, setRange] = useState<DateRange | undefined>();
  const levels = useSampleLevels();
  const tenants = useQuery({
    queryKey: ["gallery-tenants"],
    queryFn: () => unwrap(api.GET("/admin/tenants", { params: { query: { page_size: 10, sort: "name" } } })),
  });
  const rows = tenants.data?.items;
  const totalCalls = rows?.reduce((s, t) => s + t.calls_30d, 0);
  const totalMinutes = rows?.reduce((s, t) => s + t.minutes_this_month, 0);

  return (
    <div className="grid gap-10">
      <PageHeader
        eyebrow="Kodera · design system"
        title="Components and tokens"
        description="The building blocks of both dashboards. Switch the theme from the account menu to review dark mode."
      />

      <Section title="Colour tokens">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          {TOKENS.map(([token, name]) => (
            <div key={token} className="overflow-hidden rounded-lg border border-border bg-surface">
              <div className="h-14 border-b border-border" style={{ background: `var(--${token})` }} />
              <div className="px-3 py-2">
                <div className="text-sm font-medium text-ink">{name}</div>
                <div className="font-mono text-xs text-ink-3">--{token}</div>
              </div>
            </div>
          ))}
        </div>
      </Section>

      <Section title="Type">
        <Panel>
          <div className="grid gap-3">
            <p className="font-display text-2xl tracking-tight">Every call answered.</p>
            <p className="font-display text-xl tracking-tight">Page title · Instrument Serif 28</p>
            <p className="text-lg font-semibold">Section heading · Geist 20</p>
            <p className="text-md">Body large · Geist 16. Readable, calm and precise.</p>
            <p className="text-base text-ink-2">Body · Geist 14, the default in tables and forms.</p>
            <p className="text-sm text-ink-3">Supporting text · 13</p>
            <p className="font-mono text-sm tabular">+91 98765 43210 · call #1558 · 17:32:05</p>
          </div>
        </Panel>
      </Section>

      <Section title="Buttons">
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="primary"><Plus />New client</Button>
          <Button>Secondary</Button>
          <Button variant="ghost">Ghost</Button>
          <Button variant="danger"><Trash2 />Delete</Button>
          <Button variant="primary" loading>Saving</Button>
          <Button disabled>Disabled</Button>
          <Button variant="link">Text link</Button>
          <Tooltip content="Icon-only buttons always carry a label">
            <IconButton label="Add"><Plus /></IconButton>
          </Tooltip>
          <Button size="sm">Small</Button>
          <Button size="lg" variant="primary">Large</Button>
        </div>
      </Section>

      <Section title="Forms">
        <Panel>
          <div className="grid gap-5 md:grid-cols-2">
            <Field label="Business name" help="Shown to callers when the agent introduces itself.">
              <Input defaultValue="Skyline Realty" />
            </Field>
            <Field label="E-mail" error="Enter a valid e-mail address.">
              <Input defaultValue="owner@skyline" />
            </Field>
            <Field label="Plan">
              <Select value={plan} onValueChange={setPlan} options={[
                { value: "trial", label: "Trial" }, { value: "starter", label: "Starter" },
                { value: "growth", label: "Growth" }, { value: "enterprise", label: "Enterprise" },
              ]} />
            </Field>
            <Field label="Password" optional>
              <PasswordInput placeholder="At least 10 characters" />
            </Field>
            <Field label="Instructions" className="md:col-span-2">
              <Textarea defaultValue="Always ask if it is the caller's first visit. Offer the earliest slot first." />
            </Field>
            <Checkbox checked={check} onCheckedChange={setCheck} label="Send me a summary after every call" />
            <Switch checked={sw} onCheckedChange={setSw} label="Record calls" description="Callers hear a short notice first." />
          </div>
        </Panel>
      </Section>

      <Section title="Status">
        <div className="flex flex-wrap items-center gap-2">
          {["booked", "cancelled", "rescheduled", "no_show", "lead", "message", "info", "silent", "new", "converted", "lost", "onboarding", "suspended"].map((s) => (
            <StatusBadge key={s} status={s} />
          ))}
          <StatusPill tone="outline" dot={false}>Outline</StatusPill>
        </div>
        <div className="flex flex-wrap items-center gap-4">
          <AgentStatusBadge status="live" />
          <AgentStatusBadge status="paused" />
          <span className="inline-flex items-center gap-2 text-base"><LivePulse />3 calls live now</span>
        </div>
      </Section>

      <Section title="Live waveform (sample levels)">
        <Panel>
          <div className="flex flex-wrap items-center gap-6">
            <Waveform levels={levels} bars={40} label="Sample voice activity" />
            <Waveform bars={40} active={false} label="Silence" />
          </div>
        </Panel>
      </Section>

      <Section title="Stat cards (real: seeded clients)">
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <StatCard label="Clients" value={tenants.data?.total} loading={tenants.isLoading} />
          <StatCard label="Calls, last 30 days" value={totalCalls} loading={tenants.isLoading} />
          <StatCard label="Minutes this month" value={totalMinutes} unit="min" loading={tenants.isLoading} />
          <StatCard label="Reply time (sample)" value={840} format={(n) => fmt.ms(n)} change={-0.08} invert />
        </div>
      </Section>

      <Section title="Charts">
        <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
          <Panel title="Calls per day" description="Sample series for the gallery">
            <TrendChart
              data={SAMPLE_TREND}
              x="date"
              caption="Sample calls and bookings per day"
              formatX={(d) => new Date(d).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}
              series={[{ key: "calls", label: "Calls", color: "chart-1" }, { key: "booked", label: "Booked", color: "chart-2", dashed: true }]}
            />
          </Panel>
          <Panel title="Calls per client" description="Real: last 30 days">
            {rows ? (
              <BarsChart data={rows.map((t) => ({ client: t.name, calls: t.calls_30d }))} x="client" caption="Calls per client, last 30 days" series={[{ key: "calls", label: "Calls", color: "chart-2" }]} />
            ) : (
              <Skeleton className="h-56" />
            )}
          </Panel>
        </div>
      </Section>

      <Section title="Tabs">
        <Tabs value={tab} onValueChange={setTab} aria-label="Client sections" items={[
          { value: "overview", label: "Overview" }, { value: "agent", label: "Agent" },
          { value: "numbers", label: "Numbers", count: 2 }, { value: "users", label: "Users", count: 3 },
        ]} />
      </Section>

      <Section title="Table (real: clients)">
        <Panel flush title="Clients" description="Sticky header, keyboard-operable rows">
          <DataTable
            caption="Clients"
            rows={rows}
            loading={tenants.isLoading}
            rowKey={(t) => t.id}
            onRowClick={(t) => toast(`Open ${t.name} (Phase 4)`)}
            columns={[
              { key: "name", header: "Client", cell: (t) => (
                <div className="flex items-center gap-3">
                  <span className="grid size-8 place-items-center rounded-md border border-border bg-surface-2 text-ink-3"><Building2 className="size-4" aria-hidden /></span>
                  <div className="min-w-0"><div className="truncate font-medium text-ink">{t.name}</div><div className="font-mono text-xs text-ink-3">{t.slug}</div></div>
                </div>) },
              { key: "industry", header: "Industry", cell: (t) => <span className="capitalize text-ink-2">{t.industry.replace("_", " ")}</span> },
              { key: "status", header: "Status", cell: (t) => <StatusBadge status={t.status} /> },
              { key: "calls", header: "Calls 30d", align: "right", cell: (t) => fmt.number(t.calls_30d) },
              { key: "min", header: "Minutes", align: "right", cell: (t) => `${fmt.number(t.minutes_this_month)} / ${fmt.number(t.included_minutes)}` },
            ]}
          />
        </Panel>
      </Section>

      <Section title="Overlays">
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => setDialog(true)}>Open dialog</Button>
          <Button onClick={() => setSheet(true)}>Open side panel</Button>
          <Button variant="danger" onClick={async () => {
            if (await confirm({ title: "Remove this number?", body: "Calls to +91 80412 37702 will go to the default client.", confirm: "Remove" }))
              toast.success("Number removed (gallery only)");
          }}>Confirm a destructive action</Button>
          <Menu>
            <MenuTrigger asChild><Button>Menu</Button></MenuTrigger>
            <MenuContent align="start">
              <MenuItem>View as client</MenuItem>
              <MenuItem>Assign number</MenuItem>
              <MenuItem danger>Suspend</MenuItem>
            </MenuContent>
          </Menu>
          <Button onClick={() => toast.success("Saved. The next call uses it.")}>Toast</Button>
          <Button onClick={() => toast.error("Could not reach the server.")}>Error toast</Button>
        </div>
        <Dialog open={dialog} onOpenChange={setDialog} title="Invite a teammate" description="They get an e-mail link valid for 7 days."
          footer={<><Button onClick={() => setDialog(false)}>Cancel</Button><Button variant="primary" onClick={() => setDialog(false)}>Send invitation</Button></>}>
          <div className="grid gap-4"><Field label="E-mail"><Input autoFocus /></Field></div>
        </Dialog>
        <Sheet open={sheet} onOpenChange={setSheet} title="Call from +91 98765 43210" description="Thursday, 5:32 PM · 2:41">
          <div className="grid gap-6">
            <KeyValue items={[["Outcome", <StatusBadge key="o" status="booked" />], ["Caller", <span key="c" className="font-mono tabular">+91 98765 43210</span>], ["Agent reply time", "840 ms average"]]} />
            <Timeline items={[
              { time: "00:00", title: "Call answered", tone: "accent" },
              { time: "00:14", title: "Asked for an appointment", body: "Fever since two days" },
              { time: "01:52", title: "Booked Thursday 5:30 PM", tone: "accent" },
              { time: "02:41", title: "Caller hung up" },
            ]} />
          </div>
        </Sheet>
      </Section>

      <Section title="Calendar">
        <Panel className="w-fit">
          <Calendar mode="range" selected={range} onSelect={setRange} numberOfMonths={1} />
        </Panel>
      </Section>

      <Section title="States">
        <div className="grid gap-4 lg:grid-cols-3">
          <Panel><EmptyState icon={<Inbox />} title="No calls yet" body="Calls appear here a few seconds after they end." action={<Button size="sm">Call your number</Button>} /></Panel>
          <Panel><ErrorState error={new Error("No connection. Check your network and try again.")} onRetry={() => toast("Retrying")} /></Panel>
          <Panel><div className="grid gap-3"><Skeleton className="h-5 w-1/2" /><Skeleton className="h-4 w-3/4" /><Skeleton className="h-4 w-2/3" /><Skeleton className="h-24" /></div></Panel>
        </div>
      </Section>
    </div>
  );
}
