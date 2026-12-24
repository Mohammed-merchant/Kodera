"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { addDays, addMonths, endOfMonth, endOfWeek, format, isSameDay, isSameMonth, startOfDay, startOfMonth, startOfWeek } from "date-fns";
import { ChevronLeft, ChevronRight, Plus } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { Button, IconButton } from "@/components/ui/button";
import { DataTable, EmptyState, ErrorState, KeyValue, PageHeader, Panel, Skeleton } from "@/components/ui/data";
import { Dialog, Sheet } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { StatusBadge } from "@/components/ui/status";
import { Tabs } from "@/components/ui/tabs";
import { toast } from "@/components/ui/toast";
import { api, ApiError, unwrap, type Schemas } from "@/lib/api/client";
import { can, useMe } from "@/lib/auth";
import { cn } from "@/lib/cn";
import { fmt } from "@/lib/format";

type Appt = Schemas["AppointmentOut"];
type View = "month" | "week" | "day" | "list";
const STATUSES = [
  { value: "booked", label: "Confirmed" }, { value: "completed", label: "Completed" },
  { value: "no_show", label: "No-show" }, { value: "cancelled", label: "Cancelled" },
];

/** Every appointment in [from, to): the API pages at 100, a busy month has more. */
async function fetchRange(from: Date, to: Date): Promise<Appt[]> {
  const out: Appt[] = [];
  for (let page = 1; page <= 10; page++) {
    const r = await unwrap(api.GET("/tenant/appointments", { params: { query: {
      view: "all", date_from: from.toISOString(), date_to: to.toISOString(), page, page_size: 100, sort: "slot_start",
    } } }));
    out.push(...r.items);
    if (out.length >= r.total) break;
  }
  return out;
}

function Chip({ a, onClick }: { a: Appt; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick}
      className={cn("w-full truncate rounded-sm border-l-2 px-1.5 py-0.5 text-left text-xs transition-colors duration-[140ms] hover:bg-sunken",
        a.status === "booked" ? "border-accent bg-accent-soft/60 text-ink" : a.status === "cancelled" ? "border-err text-ink-3 line-through" : "border-border-strong text-ink-2")}>
      <span className="tabular text-ink-2">{fmt.time(a.slot_start)}</span> {a.patient_name}
    </button>
  );
}

const REMINDER: Record<string, string> = {
  calling: "Calling now", called: "Called", failed: "Could not call", skipped: "Not needed (booked shortly before)",
};

export default function AppointmentsPage() {
  const me = useMe().data;
  const write = can(me, "appointments:write");
  const [view, setView] = useState<View>("week");
  const [cursor, setCursor] = useState(() => startOfDay(new Date()));
  const [openId, setOpenId] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const range = useMemo(() => {
    if (view === "day") return [cursor, addDays(cursor, 1)] as const;
    // End = the start of the day after the last shown day (endOfWeek is 23:59:59.999).
    if (view === "week") return [startOfWeek(cursor, { weekStartsOn: 1 }), startOfDay(addDays(endOfWeek(cursor, { weekStartsOn: 1 }), 1))] as const;
    return [startOfWeek(startOfMonth(cursor), { weekStartsOn: 1 }), startOfDay(addDays(endOfWeek(endOfMonth(cursor), { weekStartsOn: 1 }), 1))] as const;
  }, [view, cursor]);
  const q = useQuery({
    queryKey: ["tenant", "appointments", view === "list" ? "list" : range[0].toISOString(), view],
    queryFn: () => (view === "list"
      ? unwrap(api.GET("/tenant/appointments", { params: { query: { view: "upcoming", page_size: 100 } } })).then((r) => r.items)
      : fetchRange(range[0], range[1])),
  });
  const items = q.data ?? [];
  const on = (d: Date) => items.filter((a) => isSameDay(new Date(a.slot_start), d));
  const step = (n: number) => setCursor((c) => (view === "month" ? addMonths(c, n) : addDays(c, view === "week" ? 7 * n : n)));
  const title = view === "month" ? format(cursor, "MMMM yyyy") : view === "week" ? `${format(range[0], "d MMM")} – ${format(addDays(range[1], -1), "d MMM yyyy")}` : format(cursor, "EEEE d MMMM");

  return (
    <>
      <PageHeader title="Appointments" description="Bookings made by your agent and your team."
        actions={write && <Button variant="primary" onClick={() => setCreating(true)}><Plus />New appointment</Button>} />
      <Tabs value={view} onValueChange={(v) => setView(v as View)} aria-label="Calendar view" className="mb-4"
        items={[{ value: "day", label: "Day" }, { value: "week", label: "Week" }, { value: "month", label: "Month" }, { value: "list", label: "Upcoming list" }]} />
      {view !== "list" && (
        <div className="mb-3 flex items-center gap-2">
          <IconButton label="Previous" variant="secondary" onClick={() => step(-1)}><ChevronLeft /></IconButton>
          <IconButton label="Next" variant="secondary" onClick={() => step(1)}><ChevronRight /></IconButton>
          <Button size="sm" variant="ghost" onClick={() => setCursor(startOfDay(new Date()))}>Today</Button>
          <h2 className="ml-2 text-md font-semibold">{title}</h2>
        </div>
      )}
      {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : q.isLoading ? <Skeleton className="h-[480px]" /> : (
        <>
          {view === "month" && (
            <div className="overflow-hidden rounded-lg border border-border bg-surface">
              <div className="grid grid-cols-7 border-b border-border bg-surface-2">
                {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => <div key={d} className="px-2 py-1.5 font-mono text-xs uppercase text-ink-3">{d}</div>)}
              </div>
              <div className="grid grid-cols-7">
                {Array.from({ length: Math.round((range[1].getTime() - range[0].getTime()) / 86_400_000) }, (_, i) => addDays(range[0], i)).map((d) => {
                  const day = on(d);
                  return (
                    <div key={d.toISOString()} className={cn("min-h-28 border-b border-r border-border p-1.5", !isSameMonth(d, cursor) && "bg-sunken/50")}>
                      <button type="button" onClick={() => { setCursor(d); setView("day"); }}
                        className={cn("mb-1 grid size-6 place-items-center rounded-full text-xs tabular", isSameDay(d, new Date()) ? "bg-accent text-accent-ink" : "text-ink-2 hover:bg-sunken")}>{format(d, "d")}</button>
                      <div className="grid gap-0.5">
                        {day.slice(0, 3).map((a) => <Chip key={a.id} a={a} onClick={() => setOpenId(a.id)} />)}
                        {day.length > 3 && <button type="button" className="text-left text-xs text-ink-3 hover:underline" onClick={() => { setCursor(d); setView("day"); }}>+{day.length - 3} more</button>}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
          {view === "week" && (
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-7">
              {Array.from({ length: 7 }, (_, i) => addDays(range[0], i)).map((d) => (
                <div key={d.toISOString()} className={cn("min-h-64 rounded-lg border border-border bg-surface p-2", isSameDay(d, new Date()) && "border-accent")}>
                  <button type="button" onClick={() => { setCursor(d); setView("day"); }} className="mb-2 text-left">
                    <div className="font-mono text-xs uppercase text-ink-3">{format(d, "EEE")}</div>
                    <div className="text-md font-semibold tabular">{format(d, "d")}</div>
                  </button>
                  <div className="grid gap-1">{on(d).map((a) => <Chip key={a.id} a={a} onClick={() => setOpenId(a.id)} />)}</div>
                </div>
              ))}
            </div>
          )}
          {(view === "day" || view === "list") && (
            <Panel flush>
              <DataTable caption="Appointments" rows={view === "day" ? on(cursor) : items} rowKey={(a) => a.id} onRowClick={(a) => setOpenId(a.id)}
                empty={<EmptyState title={view === "day" ? "Nothing booked this day" : "No upcoming appointments"} />}
                columns={[
                  { key: "t", header: "When", cell: (a) => <span className="whitespace-nowrap">{view === "day" ? fmt.time(a.slot_start) : fmt.dateTime(a.slot_start)}</span> },
                  { key: "n", header: "Name", cell: (a) => <div><div className="font-medium">{a.patient_name}</div><div className="font-mono text-xs text-ink-3">{fmt.phone(a.phone)}</div></div> },
                  { key: "r", header: "Reason", cell: (a) => <span className="text-ink-2">{a.reason ?? "–"}</span> },
                  { key: "b", header: "Booked by", cell: (a) => (a.call_id || a.booked_via_call ? "Agent" : "Team") },
                  { key: "s", header: "Status", cell: (a) => <StatusBadge status={a.status === "booked" ? "confirmed" : a.status} /> },
                ]} />
            </Panel>
          )}
        </>
      )}
      <Sheet open={!!openId} onOpenChange={(o) => !o && setOpenId(null)} title="Appointment">
        {openId && <ApptDetail id={openId} write={write} onDone={() => setOpenId(null)} />}
      </Sheet>
      <NewAppointment open={creating} onOpenChange={setCreating} />
    </>
  );
}

function ApptDetail({ id, write, onDone }: { id: number; write: boolean; onDone: () => void }) {
  const qc = useQueryClient();
  const a = useQuery({ queryKey: ["tenant", "appointment", id], queryFn: () => unwrap(api.GET("/tenant/appointments/{appt_id}", { params: { path: { appt_id: id } } })) });
  const [when, setWhen] = useState("");
  const patch = useMutation({
    mutationFn: (body: { status?: "booked" | "cancelled" | "completed" | "no_show"; slot_start?: string }) => unwrap(api.PATCH("/tenant/appointments/{appt_id}", { params: { path: { appt_id: id } }, body })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["tenant"] }); toast.success("Saved"); },
  });
  if (!a.data) return <Skeleton className="h-60" />;
  const x = a.data;
  return (
    <div className="grid gap-5">
      <KeyValue items={[
        ["Name", x.patient_name], ["Phone", <span key="p" className="font-mono">{fmt.phone(x.phone)}</span>],
        ["When", fmt.dateTime(x.slot_start)], ["Reason", x.reason ?? "–"], ...(x.doctor ? [["With", x.doctor] as [string, string]] : []),
        ["Booked", `${fmt.dateTime(x.created_at)} by ${x.call_id || x.booked_via_call ? "the agent" : "your team"}`],
        ...(x.reminder_status ? [["Reminder call", REMINDER[x.reminder_status] ?? x.reminder_status] as [string, string]] : []),
      ]} />
      {x.call_id && <Button asChild variant="secondary"><Link href={`/app/calls?call=${x.call_id}`}>Open the call that booked it</Link></Button>}
      {write && (
        <>
          <Field label="Status"><Select value={x.status} options={STATUSES} onValueChange={(v) => patch.mutate({ status: v as "booked" })} /></Field>
          <div className="flex items-end gap-2">
            <Field label="Move to" className="flex-1"><Input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} /></Field>
            <Button disabled={!when} loading={patch.isPending} onClick={() => patch.mutate({ slot_start: when }, { onSuccess: onDone })}>Reschedule</Button>
          </div>
        </>
      )}
    </div>
  );
}

function NewAppointment({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient();
  const [f, setF] = useState({ patient_name: "", phone: "", slot_start: "", reason: "" });
  const [err, setErr] = useState<Record<string, string>>({});
  const save = useMutation({
    meta: { silent: true },
    mutationFn: () => unwrap(api.POST("/tenant/appointments", { body: { ...f, doctor: "" } })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["tenant"] }); toast.success("Appointment booked"); onOpenChange(false); setF({ patient_name: "", phone: "", slot_start: "", reason: "" }); },
    onError: (e) => setErr(e instanceof ApiError ? { ...e.fields, _: e.message } : { _: "Could not book." }),
  });
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="New appointment" description="Times are in your business's time zone."
      footer={<><Button onClick={() => onOpenChange(false)}>Cancel</Button><Button variant="primary" loading={save.isPending} onClick={() => { setErr({}); save.mutate(); }}>Book</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        {err._ && <p role="alert" className="text-base text-err sm:col-span-2">{err._}</p>}
        <Field label="Name" error={err.patient_name}><Input autoFocus value={f.patient_name} onChange={(e) => setF({ ...f, patient_name: e.target.value })} /></Field>
        <Field label="Phone" error={err.phone}><Input type="tel" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></Field>
        <Field label="Date and time" error={err.slot_start}><Input type="datetime-local" value={f.slot_start} onChange={(e) => setF({ ...f, slot_start: e.target.value })} /></Field>
        <Field label="Reason" optional><Input value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} /></Field>
      </div>
    </Dialog>
  );
}
