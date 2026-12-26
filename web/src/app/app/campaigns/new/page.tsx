"use client";

// New outbound campaign in three steps: 1 numbers (Excel / CSV / text file, or pasted),
// 2 what the agent says, 3 when it may call. The server reads the file and shows every
// number it found; the client removes any before launching. Needs campaigns:write.
import { useMutation } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, FileSpreadsheet, Rocket, Trash2, Upload } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { EmptyState, PageHeader, Panel } from "@/components/ui/data";
import { Field, Input, Textarea } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { Checkbox } from "@/components/ui/toggles";
import { toast } from "@/components/ui/toast";
import { api, ApiError, unwrap } from "@/lib/api/client";
import { can, useMe } from "@/lib/auth";
import { cn } from "@/lib/cn";
import { fmt } from "@/lib/format";

type Row = { phone: string; name: string; raw: string; valid: boolean; reason: string; keep: boolean };
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const REASON: Record<string, string> = { invalid: "Not a phone number", duplicate: "Already in the list", do_not_call: "On the do-not-call list" };
const pad = (n: number) => String(n).padStart(2, "0");

function tomorrowAt10() {
  const d = new Date(Date.now() + 864e5);
  return { date: `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`, time: "10:00" };
}

export default function NewCampaignPage() {
  const me = useMe().data;
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [step, setStep] = useState(1);
  const [rows, setRows] = useState<Row[]>([]);
  const [paste, setPaste] = useState("");
  const [drag, setDrag] = useState(false);
  const [error, setError] = useState("");
  const start = tomorrowAt10();
  const [v, setV] = useState({
    name: "", opening: "Hello {name}, this is the assistant from " + (me?.tenant?.name ?? "our team") + ".", instructions: "",
    date: start.date, time: start.time, days: [0, 1, 2, 3, 4, 5], from: "10:00", to: "19:00", concurrent: "1", attempts: "2", retry: "60",
  });

  const parse = useMutation({
    meta: { silent: true },
    mutationFn: (f: { name: string; body: Blob }) => unwrap(api.POST("/tenant/campaigns/parse", {
      params: { query: { filename: f.name } }, body: f.body as never, bodySerializer: (b: unknown) => b as BodyInit,
      headers: { "Content-Type": f.body.type || "text/plain" },
    })),
    onSuccess: (r) => {
      setError("");
      setRows((old) => {
        const have = new Set(old.map((x) => x.phone).filter(Boolean));
        const fresh = r.numbers.map((n) => ({ ...n, valid: n.valid && !have.has(n.phone), reason: n.valid && have.has(n.phone) ? "duplicate" : n.reason }))
          .map((n) => ({ ...n, keep: n.valid }));
        return [...old, ...fresh];
      });
      toast.success(`${r.valid} numbers found`);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "Could not read this file."),
  });
  const create = useMutation({
    meta: { silent: true },
    mutationFn: () => unwrap(api.POST("/tenant/campaigns", { body: {
      name: v.name, opening: v.opening, instructions: v.instructions, start_at: `${v.date}T${v.time}:00`,
      call_days: v.days, window_start: v.from, window_end: v.to, max_concurrent: Number(v.concurrent),
      max_attempts: Number(v.attempts), retry_minutes: Number(v.retry),
      numbers: rows.filter((r) => r.keep).map((r) => ({ phone: r.phone, name: r.name })),
    } })),
    onSuccess: (c) => { toast.success("Campaign scheduled"); router.push(`/app/campaigns/${c.id}`); },
    onError: (e) => setError(e instanceof ApiError ? e.message : "Could not create the campaign."),
  });

  const file = (f: File | undefined) => { if (f) parse.mutate({ name: f.name, body: f }); };
  const kept = rows.filter((r) => r.keep).length;
  const preview = v.opening.replace("{name}", rows.find((r) => r.keep && r.name)?.name.split(" ")[0] ?? "Ravi");
  const okStep2 = v.name.trim().length >= 2 && v.opening.trim().length >= 5;
  const okStep3 = v.days.length > 0 && v.from < v.to && !!v.date && !!v.time;

  if (me && !can(me, "campaigns:write")) {
    return <EmptyState title="Only owners and managers can create campaigns" action={<Button asChild><Link href="/app/campaigns">Back</Link></Button>} />;
  }

  return (
    <>
      <PageHeader title="New campaign" description="Your agent calls each number, a few at a time, only inside your calling hours."
        actions={<Button asChild variant="ghost"><Link href="/app/campaigns"><ArrowLeft />All campaigns</Link></Button>} />
      <ol className="mb-5 flex flex-wrap gap-2" aria-label="Steps">
        {["Numbers", "Message", "Schedule"].map((t, i) => (
          <li key={t} className={cn("flex items-center gap-2 rounded-full border px-3 py-1.5 text-sm",
            step === i + 1 ? "border-ink bg-surface text-ink" : step > i + 1 ? "border-border bg-surface text-ok" : "border-border text-ink-3")}>
            <span className="font-mono">{i + 1}</span>{t}
          </li>
        ))}
      </ol>
      {error && <p role="alert" className="mb-4 rounded-md border border-err/30 bg-err-soft px-3 py-2 text-base text-err">{error}</p>}

      {step === 1 && (
        <div className="grid gap-4 lg:grid-cols-[1fr_1.4fr]">
          <Panel title="Add numbers" description="Excel (.xlsx), CSV or a text file, up to 2 MB. A column called Phone or Mobile is used; a Name column fills in names.">
            <div className="grid gap-4">
              <button type="button" onClick={() => input.current?.click()}
                onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
                onDrop={(e) => { e.preventDefault(); setDrag(false); file(e.dataTransfer.files?.[0]); }}
                className={cn("grid place-items-center gap-2 rounded-xl border-2 border-dashed px-6 py-10 text-center transition-colors",
                  drag ? "border-accent bg-accent-soft" : "border-border hover:border-border-strong")}>
                <FileSpreadsheet className="size-8 text-ink-3" aria-hidden />
                <span className="text-base font-medium text-ink">{parse.isPending ? "Reading…" : "Drop a file here, or click to choose"}</span>
                <span className="text-sm text-ink-3">.xlsx · .csv · .txt</span>
              </button>
              <input ref={input} type="file" accept=".xlsx,.xlsm,.csv,.txt,text/csv,text/plain" className="sr-only" tabIndex={-1} aria-hidden
                onChange={(e) => { file(e.target.files?.[0]); e.target.value = ""; }} />
              <Field label="Or paste numbers" help="One per line; a name after a comma is used.">
                <Textarea rows={4} value={paste} onChange={(e) => setPaste(e.target.value)} placeholder={"+91 98765 43210, Ravi\n98765 43211"} />
              </Field>
              <Button disabled={!paste.trim()} loading={parse.isPending} onClick={() => { parse.mutate({ name: "pasted.csv", body: new Blob([`phone,name\n${paste}`], { type: "text/csv" }) }); setPaste(""); }}>
                <Upload />Add pasted numbers
              </Button>
            </div>
          </Panel>
          <Panel flush title={`${kept} numbers to call`} description={rows.length ? `${rows.length - rows.filter((r) => r.valid).length} not usable` : "Numbers appear here"}
            actions={rows.length > 0 && <Button size="sm" variant="ghost" onClick={() => setRows([])}>Clear</Button>}>
            {rows.length === 0 ? <EmptyState icon={<FileSpreadsheet />} title="No numbers yet" body="Upload a file or paste numbers on the left." /> : (
              <div className="max-h-[460px] overflow-auto">
                <table className="w-full text-sm">
                  <thead className="sticky top-0 bg-surface-2 text-left text-xs text-ink-3">
                    <tr><th className="w-10 px-4 py-2"><span className="sr-only">Call</span></th><th className="px-2 py-2">Number</th><th className="px-2 py-2">Name</th><th className="px-2 py-2">Note</th><th className="w-10" /></tr>
                  </thead>
                  <tbody>
                    {rows.map((r, i) => (
                      <tr key={i} className={cn("border-t border-border", !r.valid && "text-ink-3")}>
                        <td className="px-4 py-1.5">
                          <Checkbox label={<span className="sr-only">Call {r.phone || r.raw}</span>} disabled={!r.valid} checked={r.keep}
                            onCheckedChange={(on) => setRows(rows.map((x, j) => (j === i ? { ...x, keep: on } : x)))} />
                        </td>
                        <td className="px-2 py-1.5 font-mono">{r.phone ? fmt.phone(r.phone) : r.raw}</td>
                        <td className="px-2 py-1.5">{r.name || "–"}</td>
                        <td className="px-2 py-1.5">{r.reason ? <span className="text-warn">{REASON[r.reason] ?? r.reason}</span> : ""}</td>
                        <td className="pr-2"><button type="button" aria-label="Remove" className="grid size-7 place-items-center rounded text-ink-3 hover:bg-sunken hover:text-ink"
                          onClick={() => setRows(rows.filter((_, j) => j !== i))}><Trash2 className="size-3.5" /></button></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
          <div className="flex justify-end lg:col-span-2">
            <Button variant="primary" disabled={!kept} onClick={() => setStep(2)}>Next: message <ArrowRight /></Button>
          </div>
        </div>
      )}

      {step === 2 && (
        <div className="grid gap-4 lg:grid-cols-[1.3fr_1fr]">
          <Panel title="What the agent says">
            <div className="grid gap-4">
              <Field label="Campaign name" help="Only you see it."><Input value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} placeholder="January check-up reminders" /></Field>
              <Field label="First sentence" help="{name} becomes each person's first name.">
                <Textarea rows={2} maxLength={400} value={v.opening} onChange={(e) => setV({ ...v, opening: e.target.value })} />
              </Field>
              <Field label="What should the agent do on the call?" help="Plain words, like you'd brief a new receptionist.">
                <Textarea rows={6} maxLength={4000} value={v.instructions} onChange={(e) => setV({ ...v, instructions: e.target.value })}
                  placeholder="Tell them about our free check-up camp this Saturday, 10 AM to 1 PM. If they want to come, book a slot. If they have questions about prices, say the camp is free." />
              </Field>
            </div>
          </Panel>
          <Panel title="Preview" description="How a call starts.">
            <div className="grid gap-2.5">
              <p className="max-w-[90%] justify-self-start rounded-2xl rounded-bl-sm bg-sunken px-3.5 py-2 text-sm text-ink">{preview}</p>
              <p className="text-sm text-ink-3">If someone asks not to be called again, the agent says so and adds them to your do-not-call list.</p>
            </div>
          </Panel>
          <div className="flex justify-between lg:col-span-2">
            <Button onClick={() => setStep(1)}><ArrowLeft />Back</Button>
            <Button variant="primary" disabled={!okStep2} onClick={() => setStep(3)}>Next: schedule <ArrowRight /></Button>
          </div>
        </div>
      )}

      {step === 3 && (
        <div className="grid gap-4 lg:grid-cols-[1.3fr_1fr]">
          <Panel title="When to call">
            <div className="grid gap-5">
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Start on"><Input type="date" value={v.date} onChange={(e) => setV({ ...v, date: e.target.value })} /></Field>
                <Field label="At"><Input type="time" value={v.time} onChange={(e) => setV({ ...v, time: e.target.value })} /></Field>
              </div>
              <fieldset className="grid gap-2">
                <legend className="mb-1 text-sm font-medium text-ink-2">Days the agent may call</legend>
                <div className="flex flex-wrap gap-2">
                  {DAYS.map((d, i) => (
                    <button key={d} type="button" aria-pressed={v.days.includes(i)}
                      onClick={() => setV({ ...v, days: v.days.includes(i) ? v.days.filter((x) => x !== i) : [...v.days, i].sort() })}
                      className={cn("h-9 w-12 rounded-md border text-sm transition-colors", v.days.includes(i) ? "border-ink bg-ink text-bg" : "border-border text-ink-2 hover:border-border-strong")}>{d}</button>
                  ))}
                </div>
              </fieldset>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Calling hours from"><Input type="time" value={v.from} onChange={(e) => setV({ ...v, from: e.target.value })} /></Field>
                <Field label="Until" error={v.from >= v.to ? "Must be after the start." : undefined}><Input type="time" value={v.to} onChange={(e) => setV({ ...v, to: e.target.value })} /></Field>
              </div>
              <p className="text-sm text-ink-3">No calls outside these days and hours, and never to numbers on your do-not-call list.</p>
              <div className="grid gap-4 sm:grid-cols-3">
                <Field label="Calls at the same time"><Select aria-label="Calls at the same time" value={v.concurrent} onValueChange={(x) => setV({ ...v, concurrent: x })}
                  options={["1", "2", "3", "5"].map((n) => ({ value: n, label: n }))} /></Field>
                <Field label="Tries per number"><Select aria-label="Tries per number" value={v.attempts} onValueChange={(x) => setV({ ...v, attempts: x })}
                  options={["1", "2", "3"].map((n) => ({ value: n, label: n === "1" ? "Once" : `Up to ${n}` }))} /></Field>
                <Field label="Try again after"><Select aria-label="Try again after" value={v.retry} onValueChange={(x) => setV({ ...v, retry: x })}
                  options={[["30", "30 min"], ["60", "1 hour"], ["120", "2 hours"], ["240", "4 hours"], ["1440", "1 day"]].map(([value, label]) => ({ value, label }))} /></Field>
              </div>
            </div>
          </Panel>
          <Panel title="Summary">
            <dl className="grid gap-3 text-base">
              {[["Campaign", v.name], ["Numbers", String(kept)], ["Starts", `${v.date} at ${v.time}`],
                ["Calls", `${v.days.map((d) => DAYS[d]).join(", ")} · ${v.from}–${v.to}`], ["At once", `up to ${v.concurrent}`]].map(([k, x]) => (
                <div key={k} className="flex justify-between gap-4 border-b border-border pb-2 last:border-0"><dt className="text-ink-3">{k}</dt><dd className="text-right text-ink">{x}</dd></div>
              ))}
            </dl>
            <p className="mt-4 text-sm text-ink-3">Calls are queued so the line stays free for incoming calls. Busy or unanswered numbers are tried again later.</p>
          </Panel>
          <div className="flex justify-between lg:col-span-2">
            <Button onClick={() => setStep(2)}><ArrowLeft />Back</Button>
            <Button variant="primary" disabled={!okStep3} loading={create.isPending} onClick={() => create.mutate()}><Rocket />Schedule campaign</Button>
          </div>
        </div>
      )}
    </>
  );
}
