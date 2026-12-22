"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Hash, Link2, Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { DataTable, EmptyState, ErrorState, KeyValue, PageHeader, Panel } from "@/components/ui/data";
import { Dialog, useConfirm } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { StatusBadge, StatusPill } from "@/components/ui/status";
import { toast } from "@/components/ui/toast";
import { ApiError, api, unwrap } from "@/lib/api/client";
import { can, useMe } from "@/lib/auth";
import { fmt } from "@/lib/format";

import { useTenants } from "../hooks";

type Provider = "twilio" | "exotel";

const regionOf = (number: string) => (number.replace(/\s/g, "").startsWith("+1") ? "US" : "IN");

/** The platform's Twilio account: Account SID and Auth Token, checked with Twilio before saving. */
function TwilioAccount() {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const [editing, setEditing] = useState(false);
  const [sid, setSid] = useState("");
  const [token, setToken] = useState("");
  const [err, setErr] = useState<Record<string, string>>({});
  const acct = useQuery({ queryKey: ["admin", "twilio"], queryFn: () => unwrap(api.GET("/admin/twilio", { params: { query: { check: true } } })) });
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin"] });
  const save = useMutation({
    mutationFn: () => unwrap(api.PUT("/admin/twilio", { body: { account_sid: sid.trim(), auth_token: token.trim() } })),
    meta: { silent: true },
    onSuccess: (r) => { refresh(); setEditing(false); setToken(""); toast.success(`Twilio connected: ${r.account_name}`); },
    onError: (e) => setErr(e instanceof ApiError ? { ...e.fields, _: e.message } : { _: "Could not save." }),
  });
  const disconnect = useMutation({
    mutationFn: () => unwrap(api.DELETE("/admin/twilio")),
    onSuccess: () => { refresh(); toast.success("Twilio account removed from the dashboard"); },
  });
  const a = acct.data;
  const open = () => { setSid(a?.account_sid ?? ""); setToken(""); setErr({}); setEditing(true); };
  return (
    <Panel title="Twilio account" description="Calls and Twilio numbers use this account. Changes work from the next call."
      actions={a && (
        <div className="flex gap-2">
          {a.source === "dashboard" && (
            <Button size="sm" variant="danger" loading={disconnect.isPending} onClick={async () => {
              if (await confirm({ title: "Remove the Twilio account?", body: "Calls then use the TWILIO_* values of the server's .env file, if it has them. Without them, Twilio calls stop.", confirm: "Remove" })) disconnect.mutate();
            }}>Remove</Button>
          )}
          <Button size="sm" variant={a.connected ? "secondary" : "primary"} onClick={open}>{a.connected ? "Change" : "Connect Twilio"}</Button>
        </div>
      )}>
      {acct.error ? <ErrorState error={acct.error} onRetry={() => acct.refetch()} /> : !a ? <p className="text-sm text-ink-3">Loading…</p> : (
        <KeyValue items={[
          ["Status", a.error ? <StatusPill tone="err">{a.error}</StatusPill>
            : a.connected ? <StatusPill tone="ok">Connected{a.account_name ? ` · ${a.account_name}` : ""}</StatusPill>
            : <StatusPill tone="warn">Not connected</StatusPill>],
          ["Account SID", a.account_sid ? <span className="font-mono">{a.account_sid}</span> : "–"],
          ["Auth Token", a.auth_token_hint ? <span className="font-mono">{a.auth_token_hint}</span> : "–"],
          ["Saved in", a.source === "dashboard" ? "This dashboard" : a.source === "env" ? "The server's .env file" : "–"],
          ["Calls go to", <span key="u" className="font-mono text-sm">{a.voice_url}</span>],
        ]} />
      )}
      <Dialog open={editing} onOpenChange={setEditing} title={a?.connected ? "Change the Twilio account" : "Connect Twilio"}
        description="Both are on the Twilio Console home page. Twilio checks them before they are saved."
        footer={<><Button onClick={() => setEditing(false)}>Cancel</Button><Button variant="primary" loading={save.isPending} onClick={() => { setErr({}); save.mutate(); }}>Check and save</Button></>}>
        <div className="grid gap-4">
          <Field label="Account SID" error={err.account_sid}><Input autoFocus value={sid} onChange={(e) => setSid(e.target.value)} placeholder="AC…" className="font-mono" autoComplete="off" /></Field>
          <Field label="Auth Token" error={err.auth_token} help={a?.auth_token_hint ? `Leave empty to keep the saved token (${a.auth_token_hint}).` : undefined}>
            <Input type="password" value={token} onChange={(e) => setToken(e.target.value)} className="font-mono" autoComplete="new-password" />
          </Field>
          {err._ && <p role="alert" className="text-sm text-err">{err._}</p>}
        </div>
      </Dialog>
    </Panel>
  );
}

export default function NumbersPage() {
  const me = useMe().data;
  const qc = useQueryClient();
  const confirm = useConfirm();
  const [adding, setAdding] = useState(false);
  const [provider, setProvider] = useState<Provider>("twilio");
  const [number, setNumber] = useState("");
  const [label, setLabel] = useState("");
  const tenants = useTenants();
  const write = can(me, "numbers:write");
  const owner = can(me, "settings:write");
  const nums = useQuery({ queryKey: ["admin", "numbers"], queryFn: () => unwrap(api.GET("/admin/numbers", { params: { query: { page_size: 100 } } })) });
  const inTwilio = useQuery({
    queryKey: ["admin", "twilio", "numbers"],
    queryFn: () => unwrap(api.GET("/admin/twilio/numbers")),
    enabled: adding && provider === "twilio" && write,
    retry: false,
  });
  const names = new Map(tenants.data?.items.map((t) => [t.id, t.name]));
  const done = (msg: string) => { qc.invalidateQueries({ queryKey: ["admin"] }); toast.success(msg); };
  const add = useMutation({
    mutationFn: (v: { number: string; label: string }) => unwrap(api.POST("/admin/numbers", { body: { number: v.number, label: v.label, provider, region: regionOf(v.number), monthly_cost: 0 } })),
    onSuccess: () => {
      done(provider === "twilio" ? "Number added: Twilio now sends its calls here" : "Number added");
      setAdding(false); setNumber(""); setLabel("");
    },
  });
  const assign = useMutation({
    mutationFn: (v: { id: number; tenant: number }) => unwrap(api.POST("/admin/numbers/{number_id}/assign", { params: { path: { number_id: v.id } }, body: { tenant_id: v.tenant } })),
    onSuccess: () => done("Number assigned: its calls now reach that client"),
  });
  const release = useMutation({
    mutationFn: (id: number) => unwrap(api.POST("/admin/numbers/{number_id}/release", { params: { path: { number_id: id } } })),
    onSuccess: () => done("Number released"),
  });
  const point = useMutation({
    mutationFn: (id: number) => unwrap(api.POST("/admin/numbers/{number_id}/point", { params: { path: { number_id: id } } })),
    onSuccess: () => done("Twilio now sends this number's calls here"),
  });
  const remove = useMutation({
    mutationFn: (id: number) => unwrap(api.DELETE("/admin/numbers/{number_id}", { params: { path: { number_id: id } } })),
    onSuccess: () => done("Number deleted"),
  });
  const fresh = (inTwilio.data ?? []).filter((n) => !n.in_inventory);
  return (
    <>
      <PageHeader title="Phone numbers" description="Calls to a number reach the client it is assigned to."
        actions={write && <Button variant="primary" onClick={() => setAdding(true)}><Plus />Add number</Button>} />
      <div className="grid gap-4">
        {owner && <TwilioAccount />}
        <Panel flush>
          {nums.error ? <ErrorState error={nums.error} onRetry={() => nums.refetch()} /> : (
            <DataTable
              caption="Phone numbers"
              rows={nums.data?.items}
              loading={nums.isLoading}
              rowKey={(n) => n.id}
              empty={<EmptyState icon={<Hash />} title="No numbers yet" body="Add a number from your Twilio or Exotel account." />}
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
                { key: "a", header: "", align: "right", cell: (n) => write && (
                  <div className="flex justify-end gap-2">
                    {n.provider === "twilio" && (
                      <Button size="sm" variant="ghost" title="Send this number's calls to this server again (after the public address changed)"
                        loading={point.isPending && point.variables === n.id} onClick={() => point.mutate(n.id)}><Link2 />Point here</Button>
                    )}
                    {n.tenant_id ? (
                      <Button size="sm" variant="danger" onClick={async () => {
                        if (await confirm({ title: "Release this number?", body: `Calls to ${n.number} will go to the default client.`, confirm: "Release" })) release.mutate(n.id);
                      }}>Release</Button>
                    ) : (
                      <Button size="sm" variant="danger" aria-label={`Delete ${n.number}`} onClick={async () => {
                        if (await confirm({ title: "Delete this number?", body: `${n.number} leaves this list. It stays in your ${n.provider === "twilio" ? "Twilio" : "Exotel"} account, so you can add it again later.`, confirm: "Delete" })) remove.mutate(n.id);
                      }}><Trash2 />Delete</Button>
                    )}
                  </div>
                ) },
              ]}
            />
          )}
        </Panel>
      </div>
      <Dialog open={adding} onOpenChange={setAdding} title="Add a number"
        description={provider === "twilio" ? "A number from the connected Twilio account. Its calls are sent to this server automatically." : "With country code, e.g. +91 80 4123 7702."}
        footer={<><Button onClick={() => setAdding(false)}>Cancel</Button><Button variant="primary" loading={add.isPending} onClick={() => add.mutate({ number, label })}>Add</Button></>}>
        <div className="grid gap-4">
          <Field label="Provider">
            <Select aria-label="Provider" value={provider} onValueChange={(v) => setProvider(v as Provider)}
              options={[{ value: "twilio", label: "Twilio" }, { value: "exotel", label: "Exotel" }]} />
          </Field>
          {provider === "twilio" && (
            <div className="grid gap-2">
              <p className="text-sm font-medium text-ink">In your Twilio account</p>
              {inTwilio.isLoading ? <p className="text-sm text-ink-3">Asking Twilio…</p>
                : inTwilio.error ? <p className="text-sm text-err">{inTwilio.error instanceof ApiError ? inTwilio.error.message : "Could not reach Twilio."}</p>
                : fresh.length === 0 ? <p className="text-sm text-ink-3">Every number of the account is already in this list. Buy more in the Twilio Console.</p>
                : (
                  <ul className="grid gap-1.5">
                    {fresh.map((n) => (
                      <li key={n.number} className="flex items-center justify-between gap-3 rounded-md border border-border px-3 py-2">
                        <span className="font-mono tabular">{fmt.phone(n.number)}<span className="ml-2 font-sans text-sm text-ink-3">{n.name}</span></span>
                        <Button size="sm" variant="primary" loading={add.isPending && add.variables?.number === n.number}
                          onClick={() => add.mutate({ number: n.number, label: label || n.name })}>Add</Button>
                      </li>
                    ))}
                  </ul>
                )}
              <p className="text-sm text-ink-3">Or type it:</p>
            </div>
          )}
          <Field label="Number"><Input value={number} onChange={(e) => setNumber(e.target.value)} className="font-mono" placeholder={provider === "twilio" ? "+1 325 399 6343" : "+91 80 4123 7702"} /></Field>
          <Field label="Label" optional><Input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Main line" /></Field>
        </div>
      </Dialog>
    </>
  );
}
