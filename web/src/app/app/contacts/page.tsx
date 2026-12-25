"use client";

import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Plus, Trash2, UsersRound } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { Button } from "@/components/ui/button";
import { DataTable, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui/data";
import { Dialog, Sheet, useConfirm } from "@/components/ui/dialog";
import { Field, Input, Textarea } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { StatusBadge } from "@/components/ui/status";
import { Tabs } from "@/components/ui/tabs";
import { toast } from "@/components/ui/toast";
import { api, ApiError, unwrap } from "@/lib/api/client";
import { can, useMe } from "@/lib/auth";
import { fmt } from "@/lib/format";

import { CONTACT_STATUSES } from "../hooks";

type Status = "new" | "contacted" | "converted" | "lost";
const SIZE = 25;

function ContactsInner() {
  const me = useMe().data;
  const router = useRouter();
  const openId = Number(useSearchParams().get("contact")) || null;
  const [status, setStatus] = useState("all");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [adding, setAdding] = useState(false);
  const counts = useQueries({
    queries: CONTACT_STATUSES.map((s) => ({
      queryKey: ["tenant", "contacts", "count", s.value],
      queryFn: () => unwrap(api.GET("/tenant/contacts", { params: { query: { status: s.value, page_size: 1 } } })).then((r) => r.total),
    })),
  });
  const list = useQuery({
    queryKey: ["tenant", "contacts", status, q, page],
    queryFn: () => unwrap(api.GET("/tenant/contacts", { params: { query: { status: status === "all" ? "" : status, q, page, page_size: SIZE } } })),
  });
  const pages = Math.max(1, Math.ceil((list.data?.total ?? 0) / SIZE));
  const open = (id: number | null) => router.replace(id ? `/app/contacts?contact=${id}` : "/app/contacts", { scroll: false });
  return (
    <>
      <PageHeader title="Contacts" description="Everyone who called, and people your team added. Move them along as you follow up."
        actions={<>
          <Button asChild><a href="/api/v1/tenant/exports/contacts.csv" download><Download />Export</a></Button>
          {can(me, "contacts:write") && <Button variant="primary" onClick={() => setAdding(true)}><Plus />Add contact</Button>}
        </>} />
      <Tabs value={status} onValueChange={(v) => { setStatus(v); setPage(1); }} aria-label="Pipeline stage" className="mb-4"
        items={[{ value: "all", label: "All" }, ...CONTACT_STATUSES.map((s, i) => ({ value: s.value, label: s.label, count: counts[i].data }))]} />
      <Panel flush>
        <div className="border-b border-border p-3">
          <Input aria-label="Search contacts" placeholder="Name, phone or e-mail" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} className="max-w-sm" />
        </div>
        {list.error ? <ErrorState error={list.error} onRetry={() => list.refetch()} /> : (
          <DataTable caption="Contacts" rows={list.data?.items} loading={list.isLoading} rowKey={(c) => c.id} onRowClick={(c) => open(c.id)}
            empty={<EmptyState icon={<UsersRound />} title="No contacts here" body="Callers become contacts automatically." />}
            columns={[
              { key: "n", header: "Name", cell: (c) => <div><div className="font-medium">{c.name || "Unnamed"}</div><div className="font-mono text-xs text-ink-3">{fmt.phone(c.phone)}</div></div> },
              { key: "s", header: "Stage", cell: (c) => <StatusBadge status={c.status} /> },
              { key: "t", header: "Tags", cell: (c) => <span className="text-sm text-ink-2">{c.tags.join(", ") || "–"}</span> },
              { key: "c", header: "Calls", align: "right", cell: (c) => c.call_count },
              { key: "l", header: "Last contact", cell: (c) => <span title={fmt.dateTime(c.last_contact_at)}>{fmt.ago(c.last_contact_at)}</span> },
            ]} />
        )}
        {pages > 1 && (
          <div className="flex items-center justify-end gap-2 border-t border-border p-3 text-sm text-ink-3">
            Page {page} of {pages}
            <Button size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
            <Button size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
          </div>
        )}
      </Panel>
      <Sheet open={!!openId} onOpenChange={(o) => !o && open(null)} title="Contact">
        {openId && <ContactDetail id={openId} onDeleted={() => open(null)} />}
      </Sheet>
      <AddContact open={adding} onOpenChange={setAdding} />
    </>
  );
}

function ContactDetail({ id, onDeleted }: { id: number; onDeleted: () => void }) {
  const me = useMe().data;
  const qc = useQueryClient();
  const confirm = useConfirm();
  const router = useRouter();
  const c = useQuery({ queryKey: ["tenant", "contact", id], queryFn: () => unwrap(api.GET("/tenant/contacts/{contact_id}", { params: { path: { contact_id: id } } })) });
  const calls = useQuery({
    enabled: !!c.data, queryKey: ["tenant", "contact-calls", id],
    queryFn: () => unwrap(api.GET("/tenant/calls", { params: { query: { q: c.data!.phone, page_size: 10 } } })),
  });
  const [draft, setDraft] = useState<{ name?: string; email?: string; notes?: string; tags?: string } | null>(null);
  const save = useMutation({
    mutationFn: (body: { name?: string; email?: string; notes?: string; tags?: string[]; status?: Status }) => unwrap(api.PATCH("/tenant/contacts/{contact_id}", { params: { path: { contact_id: id } }, body })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["tenant"] }); setDraft(null); toast.success("Saved"); },
  });
  const del = useMutation({
    mutationFn: () => unwrap(api.DELETE("/tenant/contacts/{contact_id}", { params: { path: { contact_id: id } } })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["tenant"] }); toast.success("Contact deleted"); onDeleted(); },
  });
  const erase = useMutation({
    mutationFn: () => unwrap(api.POST("/tenant/contacts/{contact_id}/erase", { params: { path: { contact_id: id } } })),
    onSuccess: (n) => {
      qc.invalidateQueries({ queryKey: ["tenant"] });
      toast.success(`Deleted: ${n.calls} calls' details, ${n.recordings} recordings, ${n.appointments} appointments`);
      onDeleted();
    },
  });
  if (!c.data) return <Skeleton className="h-72" />;
  const x = c.data;
  const write = can(me, "contacts:write");
  const v = { name: draft?.name ?? x.name, email: draft?.email ?? x.email, notes: draft?.notes ?? x.notes, tags: draft?.tags ?? x.tags.join(", ") };
  return (
    <div className="grid gap-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Name"><Input disabled={!write} value={v.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></Field>
        <Field label="Stage"><Select disabled={!write} value={x.status} options={CONTACT_STATUSES} onValueChange={(s) => save.mutate({ status: s as Status })} /></Field>
        <Field label="Phone"><Input disabled value={fmt.phone(x.phone)} className="font-mono" /></Field>
        <Field label="E-mail" optional><Input disabled={!write} type="email" value={v.email} onChange={(e) => setDraft({ ...draft, email: e.target.value })} /></Field>
      </div>
      <Field label="Tags" help="Separate with commas"><Input disabled={!write} value={v.tags} onChange={(e) => setDraft({ ...draft, tags: e.target.value })} /></Field>
      <Field label="Notes"><Textarea rows={5} disabled={!write} value={v.notes} onChange={(e) => setDraft({ ...draft, notes: e.target.value })} /></Field>
      {write && (
        <div className="flex gap-2">
          <Button variant="primary" disabled={!draft} loading={save.isPending}
            onClick={() => save.mutate({ name: v.name, email: v.email, notes: v.notes, tags: v.tags.split(",").map((t) => t.trim()).filter(Boolean) })}>Save</Button>
          {can(me, "contacts:delete") && (
            <Button variant="danger" className="ml-auto" onClick={async () => { if (await confirm({ title: "Delete this contact?", body: "Their calls and appointments stay.", confirm: "Delete" })) del.mutate(); }}><Trash2 />Delete</Button>
          )}
          {can(me, "patient_data:delete") && (
            <Button variant="danger-solid" loading={erase.isPending} onClick={async () => {
              if (await confirm({
                title: `Delete all data of ${x.name || fmt.phone(x.phone)}?`,
                body: "Everything held here for this phone number: call recordings, transcripts and summaries, appointments and this record. This cannot be undone. Copies in your hospital system, Google Sheet or the phone company stay there.",
                confirm: "Delete everything",
              })) erase.mutate();
            }}>Delete patient&rsquo;s data</Button>
          )}
        </div>
      )}
      <Panel flush title="Calls from this number">
        <DataTable caption="Calls from this contact" dense rows={calls.data?.items} loading={calls.isLoading} rowKey={(k) => k.id}
          onRowClick={(k) => router.push(`/app/calls?call=${k.id}`)}
          empty={<p className="p-4 text-sm text-ink-3">No calls.</p>}
          columns={[
            { key: "w", header: "When", cell: (k) => fmt.dateTime(k.started_at) },
            { key: "o", header: "Outcome", cell: (k) => <StatusBadge status={k.outcome} /> },
            { key: "s", header: "Summary", cell: (k) => <span className="line-clamp-1 text-ink-2">{k.summary ?? "–"}</span> },
          ]} />
      </Panel>
    </div>
  );
}

function AddContact({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient();
  const [f, setF] = useState({ name: "", phone: "", email: "", notes: "" });
  const [err, setErr] = useState<Record<string, string>>({});
  const save = useMutation({
    meta: { silent: true },
    mutationFn: () => unwrap(api.POST("/tenant/contacts", { body: { ...f, status: "new", tags: [] } })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["tenant"] }); toast.success("Contact added"); onOpenChange(false); setF({ name: "", phone: "", email: "", notes: "" }); },
    onError: (e) => setErr(e instanceof ApiError ? { ...e.fields, _: e.message } : { _: "Could not add." }),
  });
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Add contact"
      footer={<><Button onClick={() => onOpenChange(false)}>Cancel</Button><Button variant="primary" loading={save.isPending} onClick={() => { setErr({}); save.mutate(); }}>Add</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        {err._ && <p role="alert" className="text-base text-err sm:col-span-2">{err._}</p>}
        <Field label="Name" optional><Input autoFocus value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <Field label="Phone" error={err.phone}><Input type="tel" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></Field>
        <Field label="E-mail" optional className="sm:col-span-2"><Input type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
        <Field label="Notes" optional className="sm:col-span-2"><Textarea rows={3} value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></Field>
      </div>
    </Dialog>
  );
}

export default function ContactsPage() {
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <ContactsInner />
    </Suspense>
  );
}
