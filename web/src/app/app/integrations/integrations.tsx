"use client";

// Where call results go: e-mail notifications and signed webhooks. Connections that are not
// built yet are shown as "Coming soon", never as switches that do nothing.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, Mail, Plus, Send, Trash2, Webhook as WebhookIcon } from "lucide-react";
import { useState } from "react";

import { Button, IconButton } from "@/components/ui/button";
import { DataTable, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui/data";
import { Dialog, useConfirm } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/field";
import { StatusPill } from "@/components/ui/status";
import { toast } from "@/components/ui/toast";
import { Checkbox, Switch } from "@/components/ui/toggles";
import { api, ApiError, unwrap } from "@/lib/api/client";
import { can, useMe } from "@/lib/auth";
import { fmt } from "@/lib/format";

type EventOpt = { key: string; label: string };
type Hook = { id: number; url: string; events: string[]; active: boolean; created_at: string };
type Delivery = { id: number; event: string; status: string; attempts: number; response_code: number | null; next_retry_at: string | null; created_at: string };
type Data = {
  email: { enabled: boolean; targets: string[]; events: string[] };
  email_events: EventOpt[];
  email_ready: boolean;
  webhook_events: EventOpt[];
  webhooks: Hook[];
  coming_soon: { key: string; name: string; description: string }[];
};

const KEY = ["tenant", "integrations"];

export function Integrations() {
  const me = useMe().data;
  const write = can(me, "integrations:write");
  const q = useQuery({ queryKey: KEY, queryFn: async () => (await unwrap(api.GET("/tenant/integrations"))) as unknown as Data });
  return (
    <>
      <PageHeader title="Notifications & integrations" description="Where your call results go: e-mails to your team and webhooks to your own systems." />
      {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : !q.data ? <Skeleton className="h-96" /> : (
        <div className="grid gap-4">
          <div className="grid gap-4 lg:grid-cols-[2fr_3fr]">
            <EmailPanel data={q.data} write={write} />
            <WebhooksPanel data={q.data} write={write} />
          </div>
          <Panel title="Coming soon" description="Not available yet. Ask us if you need one of these first.">
            <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {q.data.coming_soon.map((c) => (
                <li key={c.key} className="rounded-md border border-dashed border-border p-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-ink">{c.name}</span>
                    <StatusPill tone="outline">Soon</StatusPill>
                  </div>
                  <p className="mt-1 text-sm text-ink-3">{c.description}</p>
                </li>
              ))}
            </ul>
          </Panel>
        </div>
      )}
    </>
  );
}

function EmailPanel({ data, write }: { data: Data; write: boolean }) {
  const qc = useQueryClient();
  const [draft, setDraft] = useState<Data["email"] | null>(null);
  const [targetsText, setTargetsText] = useState<string | null>(null);
  const [err, setErr] = useState<Record<string, string>>({});
  const v = draft ?? data.email;
  const text = targetsText ?? v.targets.join(", ");
  const save = useMutation({
    meta: { silent: true },
    mutationFn: () => {
      const targets = text.split(/[,\s]+/).map((t) => t.trim()).filter(Boolean);
      return unwrap(api.PUT("/tenant/integrations/email", { body: { ...v, targets } }));
    },
    onSuccess: () => { setDraft(null); setTargetsText(null); setErr({}); qc.invalidateQueries({ queryKey: KEY }); toast.success("E-mail notifications saved"); },
    onError: (e) => setErr(e instanceof ApiError ? { ...e.fields, _: e.message } : { _: "Could not save." }),
  });
  const dirty = draft !== null || targetsText !== null;
  const set = (patch: Partial<Data["email"]>) => setDraft({ ...v, ...patch });
  return (
    <Panel title={<span className="inline-flex items-center gap-2"><Mail className="size-4 text-ink-3" aria-hidden />E-mail</span>}
      description="A short e-mail with the AI summary when something needs your attention."
      actions={write && dirty && <Button size="sm" variant="primary" loading={save.isPending} onClick={() => save.mutate()}>Save</Button>}>
      <div className="grid gap-4">
        {!data.email_ready && (
          <p className="rounded-md border border-border bg-sunken px-3 py-2 text-sm text-ink-2">
            E-mail sending is not switched on for this platform yet. Your choices are saved and used once it is.
          </p>
        )}
        <Switch label="Send e-mails" disabled={!write} checked={v.enabled} onCheckedChange={(on) => set({ enabled: on })} />
        <Field label="Send to" help="Up to 5 addresses, separated by commas." error={err.targets}>
          <Input type="text" inputMode="email" disabled={!write} value={text} placeholder="frontdesk@yourbusiness.com" onChange={(e) => setTargetsText(e.target.value)} />
        </Field>
        <fieldset className="grid gap-1">
          <legend className="mb-1 text-sm font-medium text-ink-2">When</legend>
          {data.email_events.map((e) => (
            <Checkbox key={e.key} label={e.label} disabled={!write} checked={v.events.includes(e.key)}
              onCheckedChange={(on) => set({ events: on ? [...v.events, e.key] : v.events.filter((x) => x !== e.key) })} />
          ))}
        </fieldset>
        {err._ && !err.targets && <p role="alert" className="text-sm text-err">{err._}</p>}
      </div>
    </Panel>
  );
}

function WebhooksPanel({ data, write }: { data: Data; write: boolean }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const [adding, setAdding] = useState(false);
  const [log, setLog] = useState<Hook | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: KEY });
  const patch = useMutation({
    mutationFn: (v: { id: number; active: boolean }) => unwrap(api.PATCH("/tenant/webhooks/{webhook_id}", { params: { path: { webhook_id: v.id } }, body: { active: v.active } })),
    onSuccess: () => refresh(),
  });
  const remove = useMutation({
    mutationFn: (id: number) => unwrap(api.DELETE("/tenant/webhooks/{webhook_id}", { params: { path: { webhook_id: id } } })),
    onSuccess: () => { refresh(); toast.success("Webhook removed"); },
  });
  const test = useMutation({
    meta: { silent: true },
    mutationFn: (id: number) => unwrap(api.POST("/tenant/webhooks/{webhook_id}/test", { params: { path: { webhook_id: id } } })) as Promise<unknown> as Promise<Delivery>,
    onSuccess: (d, id) => {
      qc.invalidateQueries({ queryKey: ["tenant", "webhook-log", id] });
      if (d.status === "ok") toast.success(`Test delivered (HTTP ${d.response_code})`);
      else toast.error(d.response_code ? `Your endpoint answered HTTP ${d.response_code}` : "Could not reach your endpoint");
    },
  });
  const label = (k: string) => data.webhook_events.find((e) => e.key === k)?.label ?? k;
  return (
    <Panel flush title={<span className="inline-flex items-center gap-2"><WebhookIcon className="size-4 text-ink-3" aria-hidden />Webhooks</span>}
      description="We POST each event as signed JSON to your URL and retry for about 8 hours if it fails."
      actions={write && data.webhooks.length < 5 && <Button size="sm" variant="primary" onClick={() => setAdding(true)}><Plus />Add webhook</Button>}>
      <DataTable caption="Webhooks" rows={data.webhooks} rowKey={(h) => h.id}
        empty={<EmptyState title="No webhooks" body="Send leads and bookings to your CRM, Zapier or your own server." />}
        columns={[
          { key: "u", header: "URL", cell: (h) => <div className="min-w-0"><div className="truncate font-mono text-sm" title={h.url}>{h.url}</div><div className="text-sm text-ink-3">{h.events.map(label).join(", ")}</div></div> },
          { key: "s", header: "On", cell: (h) => <Switch label={<span className="sr-only">Webhook to {h.url} on</span>} disabled={!write} checked={h.active} onCheckedChange={(on) => patch.mutate({ id: h.id, active: on })} /> },
          { key: "a", header: "", align: "right", cell: (h) => (
            <span className="inline-flex gap-1">
              <Button size="sm" variant="ghost" onClick={() => setLog(h)}>Log</Button>
              {write && <Button size="sm" variant="ghost" loading={test.isPending && test.variables === h.id} onClick={() => test.mutate(h.id)}><Send />Test</Button>}
              {write && <IconButton label={`Remove webhook to ${h.url}`} variant="ghost" onClick={async () => {
                if (await confirm({ title: "Remove this webhook?", body: "Events stop going to this URL at once.", confirm: "Remove" })) remove.mutate(h.id);
              }}><Trash2 /></IconButton>}
            </span>
          ) },
        ]} />
      {adding && <AddWebhook events={data.webhook_events} onClose={() => setAdding(false)} onAdded={refresh} />}
      {log && <DeliveryLog hook={log} onClose={() => setLog(null)} />}
    </Panel>
  );
}

function AddWebhook({ events, onClose, onAdded }: { events: EventOpt[]; onClose: () => void; onAdded: () => void }) {
  const [url, setUrl] = useState("");
  const [chosen, setChosen] = useState<string[]>(["lead.captured", "appointment.booked"]);
  const [secret, setSecret] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [err, setErr] = useState("");
  const add = useMutation({
    meta: { silent: true },
    mutationFn: () => unwrap(api.POST("/tenant/webhooks", { body: { url, events: chosen } })) as Promise<unknown> as Promise<{ secret: string }>,
    onSuccess: (r) => { setSecret(r.secret); onAdded(); },
    onError: (e) => setErr(e instanceof ApiError ? e.message : "Could not add the webhook."),
  });
  if (secret) {
    return (
      <Dialog open onOpenChange={(o) => !o && onClose()} title="Webhook added" description="Copy the signing secret now. For your safety it is not shown again."
        footer={<Button variant="primary" onClick={onClose}>Done</Button>}>
        <div className="grid gap-3">
          <div className="flex items-center gap-2">
            <code className="min-w-0 flex-1 truncate rounded-md bg-sunken px-3 py-2 font-mono text-sm">{secret}</code>
            <Button onClick={async () => { await navigator.clipboard.writeText(secret); setCopied(true); }}>{copied ? <Check /> : <Copy />}{copied ? "Copied" : "Copy"}</Button>
          </div>
          <p className="text-sm text-ink-3">
            Each request has an <code className="font-mono">X-Kodera-Signature: t=…,v1=…</code> header: the HMAC-SHA256 of
            <code className="font-mono"> {`t + "." + body`}</code> with this secret. Check it, and reject requests older than 5 minutes.
          </p>
        </div>
      </Dialog>
    );
  }
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Add a webhook"
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button variant="primary" loading={add.isPending} disabled={!url || !chosen.length} onClick={() => add.mutate()}>Add webhook</Button></>}>
      <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
        <Field label="URL" help="Must start with https://" error={err || undefined}>
          <Input type="url" autoFocus value={url} placeholder="https://example.com/hooks/kodera" onChange={(e) => { setUrl(e.target.value); setErr(""); }} />
        </Field>
        <fieldset className="grid gap-1">
          <legend className="mb-1 text-sm font-medium text-ink-2">Events</legend>
          {events.map((e) => (
            <Checkbox key={e.key} label={e.label} checked={chosen.includes(e.key)}
              onCheckedChange={(on) => setChosen(on ? [...chosen, e.key] : chosen.filter((x) => x !== e.key))} />
          ))}
        </fieldset>
      </form>
    </Dialog>
  );
}

function DeliveryLog({ hook, onClose }: { hook: Hook; onClose: () => void }) {
  const q = useQuery({
    queryKey: ["tenant", "webhook-log", hook.id],
    queryFn: async () => (await unwrap(api.GET("/tenant/webhooks/{webhook_id}/deliveries", { params: { path: { webhook_id: hook.id } } }))) as unknown as Delivery[],
  });
  const tone = (s: string) => (s === "ok" ? "ok" : s === "failed" ? "err" : "warn") as "ok" | "err" | "warn";
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Recent deliveries" description={hook.url} className="max-w-2xl">
      <DataTable caption="Recent deliveries" rows={q.data} loading={q.isLoading} rowKey={(d) => d.id} dense
        empty={<EmptyState title="Nothing sent yet" body="Use Test to send a sample event." />}
        columns={[
          { key: "e", header: "Event", cell: (d) => <span className="font-mono text-sm">{d.event}</span> },
          { key: "s", header: "Result", cell: (d) => <StatusPill tone={tone(d.status)}>{d.status === "ok" ? "Delivered" : d.status === "failed" ? "Failed" : "Retrying"}</StatusPill> },
          { key: "c", header: "HTTP", cell: (d) => <span className="tabular-nums">{d.response_code ?? "–"}</span> },
          { key: "t", header: "Tries", cell: (d) => <span className="tabular-nums">{d.attempts}</span> },
          { key: "w", header: "When", cell: (d) => fmt.ago(d.created_at) },
        ]} />
    </Dialog>
  );
}
