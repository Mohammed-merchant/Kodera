"use client";

// The client's Agent settings: what the agent says and does, in plain words. Edits build a
// draft; "Publish" makes it live from the next call. The Test tab compiles the draft (preview)
// and chats with it (playground), so nothing reaches callers before it is published.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, Plus, RotateCcw, Send, Trash2, Upload, X } from "lucide-react";
import { useRef, useState } from "react";

import { Button, IconButton } from "@/components/ui/button";
import { DataTable, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui/data";
import { Dialog, useConfirm } from "@/components/ui/dialog";
import { Field, Input, Textarea } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { AgentStatusBadge, StatusPill } from "@/components/ui/status";
import { TabPanel, Tabs } from "@/components/ui/tabs";
import { toast } from "@/components/ui/toast";
import { Checkbox, Switch } from "@/components/ui/toggles";
import { api, ApiError, unwrap } from "@/lib/api/client";
import { can, useMe } from "@/lib/auth";
import { cn } from "@/lib/cn";
import { fmt } from "@/lib/format";

type FAQ = { q: string; a: string };
type Config = {
  template?: string;
  agent_name?: string;
  business_name?: string;
  greeting?: string;
  instructions?: string;
  tone?: "warm" | "formal" | "concise";
  address?: string;
  pricing?: string;
  knowledge?: string;
  faqs?: FAQ[];
  open_days?: number[];
  sessions?: string[];
  slot_minutes?: number;
  timezone?: string;
  languages?: ("en" | "hi" | "gu")[];
  actions?: string[];
  transfer_number?: string;
  emergency_number?: string;
  escalation_rules?: string[];
  fallback?: "take_message" | "transfer" | "end_politely";
  max_call_seconds?: number;
  recording?: boolean;
  reminder_calls?: boolean;
  reminder_minutes?: number;
};
type Version = { id: number; version: number; config: Config; status: string; note: string; created_at: string };
type Template = { key: string; name: string; actions: string[]; greeting: string; sample: string };
type AgentData = {
  live: Version | null;
  versions: Version[];
  config: Config;
  industry: string;
  template: string;
  templates: Template[];
  agent_status: string;
  developer_override: boolean;
};
type KnowledgeFile = { id: number; filename: string; bytes: number; status: string; characters: number; created_at: string };
type Preview = { prompt: string; greeting: string; template: string; tools: string[]; characters: number; tokens: number };
type ChatTurn = { role: "user" | "assistant"; content: string; tools?: { tool: string }[] };

const ACTIONS = [
  { value: "book_appointment", label: "Book appointments", help: "Checks your free times and books them." },
  { value: "take_message", label: "Take a message", help: "Notes what the caller wants; you call back." },
  { value: "capture_lead", label: "Capture leads", help: "Saves interested callers with their needs and budget." },
  { value: "transfer_to_human", label: "Ask for a person", help: "Asks your team to call back when the caller wants a human." },
];
// What the agent can do, from the tools it gets (several booking tools are one ability).
const ABILITY: Record<string, string> = {
  check_available_slots: "Book appointments", book_appointment: "Book appointments", book_appointments: "Book appointments",
  cancel_appointment: "Book appointments", my_appointments: "Book appointments", take_message: "Take messages",
  capture_lead: "Capture leads", request_callback: "Ask for a person",
};
const TOOL_LABEL: Record<string, string> = {
  check_available_slots: "Checked free times", book_appointment: "Booked", book_appointments: "Booked several",
  cancel_appointment: "Cancelled", my_appointments: "Looked up bookings", take_message: "Took a message",
  capture_lead: "Saved a lead", request_callback: "Asked for a callback",
};
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const LANGS = [{ value: "en", label: "English" }, { value: "hi", label: "Hindi" }, { value: "gu", label: "Gujarati" }] as const;
const TONES = [{ value: "warm", label: "Warm and friendly" }, { value: "formal", label: "Polite and formal" }, { value: "concise", label: "Very brief" }];
const FALLBACKS = [{ value: "take_message", label: "Take a message" }, { value: "transfer", label: "Ask the team to call back" }, { value: "end_politely", label: "End the call politely" }];
const LENGTHS = [180, 300, 420, 600, 900, 1200].map((s) => ({ value: String(s), label: `${s / 60} minutes` }));
const TZ = ["Asia/Kolkata", "Asia/Dubai", "Asia/Singapore", "Europe/London", "America/New_York"].map((z) => ({ value: z, label: z.replace("_", " ") }));
const INSTRUCTION_LIMIT = 6000;
const tokens = (s: string) => Math.ceil(s.length / 4);

function useAgent() {
  return useQuery({ queryKey: ["tenant", "agent"], queryFn: async () => (await unwrap(api.GET("/tenant/agent"))) as unknown as AgentData });
}

export function AgentSettings() {
  const me = useMe().data;
  const write = can(me, "agent:write");
  const publishable = can(me, "agent:publish");
  const qc = useQueryClient();
  const confirm = useConfirm();
  const q = useAgent();
  const [draft, setDraft] = useState<Config | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [tab, setTab] = useState("behaviour");

  const saved = q.data?.config ?? {};
  const cfg: Config = draft ?? saved;
  const dirty = draft !== null && JSON.stringify(draft) !== JSON.stringify(saved);
  const set = <K extends keyof Config>(k: K, v: Config[K]) => {
    setDraft({ ...cfg, [k]: v });
    if (Object.keys(errors).length) setErrors({}); // an old error no longer matches the text
  };

  const save = useMutation({
    meta: { silent: true },
    mutationFn: (publish: boolean) =>
      unwrap(api.POST("/tenant/agent", { body: { config: cfg as Record<string, unknown>, publish, note: publish ? "Published from Agent settings" : "Draft" } })),
    onSuccess: (_d, publish) => {
      setDraft(null);
      setErrors({});
      qc.invalidateQueries({ queryKey: ["tenant", "agent"] });
      toast.success(publish ? "Published: your agent uses this from the next call" : "Draft saved");
    },
    onError: (e) => {
      const fields = e instanceof ApiError ? e.fields : {};
      setErrors({ ...fields, _: e instanceof ApiError ? e.message : "Could not save." });
    },
  });

  async function publish() {
    if (await confirm({ title: "Publish these settings?", body: "Callers hear the new agent from the next call. You can roll back any time in Versions.", confirm: "Publish", danger: false })) {
      save.mutate(true);
    }
  }

  if (q.error) return <><PageHeader title="Agent settings" /><ErrorState error={q.error} onRetry={() => q.refetch()} /></>;
  if (!q.data) return <><PageHeader title="Agent settings" /><Skeleton className="h-[32rem]" /></>;
  const data = q.data;
  const template = data.templates.find((t) => t.key === (cfg.template ?? data.template)) ?? data.templates[0];

  return (
    <>
      <PageHeader
        title="Agent settings"
        description="Tell your agent how to behave, in plain words. Changes reach callers only when you publish."
        actions={
          <>
            <AgentStatusBadge status={data.agent_status} />
            {data.live && <span className="font-mono text-sm text-ink-3">Live: v{data.live.version}</span>}
          </>
        }
      />
      {data.developer_override && (
        <p className="mb-4 rounded-md border border-border bg-sunken px-3 py-2 text-sm text-ink-2">
          Your agent uses a custom script set up by our team. Your instructions, FAQs and hours below are still added to it.
        </p>
      )}
      <Tabs
        aria-label="Agent settings sections"
        value={tab}
        onValueChange={setTab}
        items={[
          { value: "behaviour", label: "Behaviour" },
          { value: "knowledge", label: "Knowledge" },
          { value: "hours", label: "Hours and languages" },
          { value: "actions", label: "Actions" },
          { value: "test", label: "Test" },
          { value: "versions", label: "Versions", count: data.versions.length },
        ]}
      >
        <TabPanel value="behaviour" className="pt-4">
          <Behaviour cfg={cfg} set={set} write={write} errors={errors} templates={data.templates} template={template} />
        </TabPanel>
        <TabPanel value="knowledge" className="pt-4">
          <Knowledge cfg={cfg} set={set} write={write} errors={errors} />
        </TabPanel>
        <TabPanel value="hours" className="pt-4">
          <Hours cfg={cfg} set={set} write={write} errors={errors} />
        </TabPanel>
        <TabPanel value="actions" className="pt-4">
          <Actions cfg={cfg} set={set} write={write} errors={errors} template={template} />
        </TabPanel>
        <TabPanel value="test" className="pt-4">
          <Test cfg={dirty ? cfg : null} write={write} />
        </TabPanel>
        <TabPanel value="versions" className="pt-4">
          <Versions data={data} publishable={publishable} />
        </TabPanel>
      </Tabs>

      {write && (dirty || errors._) && (
        <div role="region" aria-label="Unsaved changes"
          className="sticky bottom-4 z-20 mt-6 flex flex-wrap items-center gap-3 rounded-lg border border-border bg-surface px-4 py-3 shadow-[0_8px_24px_-12px_rgb(0_0_0/0.25)]">
          <div className="min-w-0 flex-1 text-base">
            {errors._ ? <span role="alert" className="text-err">{errors._}</span> : <span className="text-ink-2">You have unsaved changes. Try them in the Test tab before publishing.</span>}
          </div>
          <Button variant="ghost" onClick={() => { setDraft(null); setErrors({}); }}>Discard</Button>
          <Button onClick={() => save.mutate(false)} loading={save.isPending && !save.variables}>Save draft</Button>
          {publishable && <Button variant="primary" onClick={publish} loading={save.isPending && save.variables}>Publish</Button>}
        </div>
      )}
    </>
  );
}

type SectionProps = {
  cfg: Config;
  set: <K extends keyof Config>(k: K, v: Config[K]) => void;
  write: boolean;
  errors: Record<string, string>;
};

function Behaviour({ cfg, set, write, errors, templates, template }: SectionProps & { templates: Template[]; template: Template }) {
  const text = cfg.instructions ?? "";
  const over = text.length > INSTRUCTION_LIMIT;
  return (
    <div className="grid gap-4 lg:grid-cols-[3fr_2fr]">
      <Panel title="How your agent behaves">
        <div className="grid gap-4">
          <Field label="Business type" help="Sets the agent's role and what it can do. Changing it keeps your instructions.">
            <Select disabled={!write} value={template.key} onValueChange={(v) => set("template", v)}
              options={templates.map((t) => ({ value: t.key, label: t.name }))} />
          </Field>
          <Field label="Instructions" error={errors.instructions ?? (over ? `At most ${INSTRUCTION_LIMIT} characters.` : undefined)}
            help={<span className="flex flex-wrap gap-x-3"><span>Write as you would brief a new receptionist.</span><span className="font-mono tabular-nums">{text.length} / {INSTRUCTION_LIMIT} characters · about {tokens(text)} tokens</span></span>}>
            <Textarea rows={10} disabled={!write} value={text} placeholder={template.sample} onChange={(e) => set("instructions", e.target.value)} />
          </Field>
          {write && template.sample && !text && (
            <div className="flex flex-wrap items-center gap-2 text-sm text-ink-3">
              Example for {template.name.toLowerCase()}:
              <Button size="sm" variant="ghost" onClick={() => set("instructions", template.sample)}>Use the example</Button>
            </div>
          )}
          <Field label="Greeting" optional error={errors.greeting} help={`The first thing callers hear. Default: “${template.greeting.replace("{clinic}", "your business")}”`}>
            <Input disabled={!write} maxLength={400} value={cfg.greeting ?? ""} onChange={(e) => set("greeting", e.target.value)} />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Agent name" optional error={errors.agent_name}>
              <Input disabled={!write} maxLength={40} value={cfg.agent_name ?? ""} onChange={(e) => set("agent_name", e.target.value)} />
            </Field>
            <Field label="Tone">
              <Select disabled={!write} value={cfg.tone ?? "warm"} onValueChange={(v) => set("tone", v as Config["tone"])} options={TONES} />
            </Field>
          </div>
        </div>
      </Panel>
      <Panel title="Good instructions" className="self-start">
        <ul className="grid gap-3 text-base text-ink-2">
          <li><span className="font-medium text-ink">Say what to ask first.</span> “Ask the budget and area before offering a site visit.”</li>
          <li><span className="font-medium text-ink">Say what not to promise.</span> “Never confirm a discount; the manager decides.”</li>
          <li><span className="font-medium text-ink">Say when to hand over.</span> “For groups of 9 or more, take a message for the manager.”</li>
          <li className="text-sm text-ink-3">Our safety rules always stay above your instructions: the agent never asks for card numbers, OTPs or passwords.</li>
        </ul>
      </Panel>
    </div>
  );
}

function Knowledge({ cfg, set, write, errors }: SectionProps) {
  const faqs = cfg.faqs ?? [];
  const setFaq = (i: number, patch: Partial<FAQ>) => set("faqs", faqs.map((f, j) => (j === i ? { ...f, ...patch } : f)));
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel title="Frequently asked questions" description="The agent answers these word for word."
        actions={write && faqs.length < 50 && <Button size="sm" onClick={() => set("faqs", [...faqs, { q: "", a: "" }])}><Plus />Add</Button>}>
        {faqs.length === 0 ? (
          <EmptyState title="No questions yet" body="Add what callers ask most: parking, fees, timings." />
        ) : (
          <ol className="grid gap-4">
            {faqs.map((f, i) => (
              <li key={i} className="grid gap-2 rounded-md border border-border p-3">
                <div className="flex items-start gap-2">
                  <Field label={`Question ${i + 1}`} className="flex-1">
                    <Input disabled={!write} maxLength={300} value={f.q} onChange={(e) => setFaq(i, { q: e.target.value })} />
                  </Field>
                  {write && <IconButton label={`Remove question ${i + 1}`} variant="ghost" className="mt-6" onClick={() => set("faqs", faqs.filter((_, j) => j !== i))}><X /></IconButton>}
                </div>
                <Field label="Answer"><Textarea rows={2} disabled={!write} maxLength={1000} value={f.a} onChange={(e) => setFaq(i, { a: e.target.value })} /></Field>
              </li>
            ))}
          </ol>
        )}
        {errors.faqs && <p role="alert" className="mt-2 text-sm text-err">{errors.faqs}</p>}
      </Panel>
      <div className="grid content-start gap-4">
        <Panel title="Business facts">
          <div className="grid gap-4">
            <Field label="Address" optional error={errors.address}><Input disabled={!write} maxLength={300} value={cfg.address ?? ""} onChange={(e) => set("address", e.target.value)} /></Field>
            <Field label="Prices" optional error={errors.pricing} help="For example: Consultation 500 rupees."><Input disabled={!write} maxLength={300} value={cfg.pricing ?? ""} onChange={(e) => set("pricing", e.target.value)} /></Field>
            <Field label="Other facts" optional error={errors.knowledge} help="Services, policies, directions. The agent may tell callers these.">
              <Textarea rows={5} disabled={!write} maxLength={4000} value={cfg.knowledge ?? ""} onChange={(e) => set("knowledge", e.target.value)} />
            </Field>
          </div>
        </Panel>
        <KnowledgeFiles write={write} />
      </div>
    </div>
  );
}

function KnowledgeFiles({ write }: { write: boolean }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const input = useRef<HTMLInputElement>(null);
  const q = useQuery({ queryKey: ["tenant", "knowledge"], queryFn: async () => (await unwrap(api.GET("/tenant/agent/knowledge"))) as unknown as KnowledgeFile[] });
  const done = () => { qc.invalidateQueries({ queryKey: ["tenant", "knowledge"] }); qc.invalidateQueries({ queryKey: ["tenant", "agent-preview"] }); };
  const upload = useMutation({
    mutationFn: (file: File) =>
      unwrap(api.POST("/tenant/agent/knowledge", {
        params: { query: { filename: file.name } },
        body: file as never,
        bodySerializer: (b: unknown) => b as BodyInit,
        headers: { "Content-Type": file.type || "text/plain" },
      })),
    onSuccess: () => { done(); toast.success("File added: the agent knows it from the next call"); },
  });
  const remove = useMutation({
    mutationFn: (id: number) => unwrap(api.DELETE("/tenant/agent/knowledge/{file_id}", { params: { path: { file_id: id } } })),
    onSuccess: () => { done(); toast.success("File removed"); },
  });
  return (
    <Panel flush title="Knowledge files" description="Menus, price lists, policies (.txt, .md or .csv, up to 1 MB). Used from the next call, no publishing needed."
      actions={write && (
        <>
          <input ref={input} type="file" accept=".txt,.md,.csv,text/plain,text/markdown,text/csv" className="sr-only" tabIndex={-1} aria-hidden
            onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); e.target.value = ""; }} />
          <Button size="sm" loading={upload.isPending} onClick={() => input.current?.click()}><Upload />Upload</Button>
        </>
      )}>
      <DataTable caption="Knowledge files" rows={q.data} loading={q.isLoading} rowKey={(f) => f.id} dense
        empty={<EmptyState title="No files yet" body="Upload your menu or price list as a text or CSV file." />}
        columns={[
          { key: "n", header: "File", cell: (f) => <span className="flex items-center gap-2"><FileText className="size-4 text-ink-3" aria-hidden />{f.filename}</span> },
          { key: "c", header: "Text", cell: (f) => <span className="tabular-nums">{fmt.number(f.characters)} chars</span> },
          { key: "d", header: "Added", cell: (f) => fmt.ago(f.created_at) },
          { key: "a", header: "", align: "right", cell: (f) => write && (
            <IconButton label={`Remove ${f.filename}`} variant="ghost" onClick={async () => {
              if (await confirm({ title: `Remove ${f.filename}?`, body: "The agent stops using it from the next call.", confirm: "Remove" })) remove.mutate(f.id);
            }}><Trash2 /></IconButton>
          ) },
        ]} />
    </Panel>
  );
}

function Hours({ cfg, set, write, errors }: SectionProps) {
  const days = cfg.open_days ?? [0, 1, 2, 3, 4, 5];
  const sessions = cfg.sessions?.length ? cfg.sessions : ["10:00-13:00", "17:00-20:00"];
  const setSession = (i: number, part: 0 | 1, value: string) => {
    const next = sessions.map((s, j) => {
      if (j !== i) return s;
      const [a, b] = s.split("-");
      return part === 0 ? `${value}-${b}` : `${a}-${value}`;
    });
    set("sessions", next);
  };
  const langs = cfg.languages ?? ["en", "hi", "gu"];
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel title="Opening hours" description="The agent offers times only inside these hours.">
        <div className="grid gap-4">
          <fieldset>
            <legend className="mb-2 text-sm font-medium text-ink-2">Open on</legend>
            <div className="flex flex-wrap gap-1.5">
              {DAYS.map((d, i) => {
                const on = days.includes(i);
                return (
                  <button key={d} type="button" disabled={!write} aria-pressed={on}
                    onClick={() => set("open_days", on ? days.filter((x) => x !== i) : [...days, i].sort())}
                    className={cn("h-9 min-w-12 rounded-md border px-3 text-sm font-medium transition-colors duration-[140ms] disabled:opacity-60",
                      on ? "border-ink bg-ink text-surface" : "border-border text-ink-2 hover:bg-sunken")}>
                    {d}
                  </button>
                );
              })}
            </div>
          </fieldset>
          <fieldset className="grid gap-2">
            <legend className="mb-1 text-sm font-medium text-ink-2">Sessions each open day</legend>
            {sessions.map((s, i) => {
              const [a, b] = s.split("-");
              return (
                <div key={i} className="flex items-center gap-2">
                  <Input type="time" aria-label={`Session ${i + 1} opens`} disabled={!write} value={a} onChange={(e) => setSession(i, 0, e.target.value)} className="w-32" />
                  <span className="text-ink-3">to</span>
                  <Input type="time" aria-label={`Session ${i + 1} closes`} disabled={!write} value={b} onChange={(e) => setSession(i, 1, e.target.value)} className="w-32" />
                  {write && sessions.length > 1 && <IconButton label={`Remove session ${i + 1}`} variant="ghost" onClick={() => set("sessions", sessions.filter((_, j) => j !== i))}><X /></IconButton>}
                </div>
              );
            })}
            {write && sessions.length < 6 && <Button size="sm" variant="ghost" className="justify-self-start" onClick={() => set("sessions", [...sessions, "18:00-21:00"])}><Plus />Add a session</Button>}
            {errors.sessions && <p role="alert" className="text-sm text-err">{errors.sessions}</p>}
          </fieldset>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Appointment length" help="Minutes per booking.">
              <Input type="number" min={5} max={240} disabled={!write} value={cfg.slot_minutes ?? 15} onChange={(e) => set("slot_minutes", Number(e.target.value) || undefined)} />
            </Field>
            <Field label="Time zone"><Select disabled={!write} value={cfg.timezone ?? "Asia/Kolkata"} onValueChange={(v) => set("timezone", v)} options={TZ} /></Field>
          </div>
        </div>
      </Panel>
      <Panel title="Languages and calls" className="self-start">
        <div className="grid gap-4">
          <fieldset className="grid gap-1">
            <legend className="mb-1 text-sm font-medium text-ink-2">Languages the agent speaks</legend>
            {LANGS.map((l) => (
              <Checkbox key={l.value} label={l.label} disabled={!write || (langs.length === 1 && langs.includes(l.value))} checked={langs.includes(l.value)}
                onCheckedChange={(on) => set("languages", on ? [...langs, l.value] : langs.filter((x) => x !== l.value))} />
            ))}
          </fieldset>
          <Field label="Longest call" help="The agent wraps up politely at this length.">
            <Select disabled={!write} value={String(cfg.max_call_seconds ?? 420)} onValueChange={(v) => set("max_call_seconds", Number(v))} options={LENGTHS} />
          </Field>
          <Switch label="Record calls" description="Callers hear “This call may be recorded.” Recordings appear with each call."
            disabled={!write} checked={cfg.recording !== false} onCheckedChange={(v) => set("recording", v)} />
          <Switch label="Reminder calls" description="The agent calls each patient before their appointment. They can confirm, cancel or pick another time. Needs a Twilio number."
            disabled={!write} checked={!!cfg.reminder_calls} onCheckedChange={(v) => set("reminder_calls", v)} />
          {cfg.reminder_calls && (
            <Field label="Call them" error={errors.reminder_minutes}>
              <Select disabled={!write} value={String(cfg.reminder_minutes ?? 60)} onValueChange={(v) => set("reminder_minutes", Number(v))} options={REMINDER_TIMES} />
            </Field>
          )}
        </div>
      </Panel>
    </div>
  );
}

const REMINDER_TIMES = [
  { value: "30", label: "30 minutes before" },
  { value: "60", label: "1 hour before" },
  { value: "120", label: "2 hours before" },
  { value: "1440", label: "1 day before" },
];

function Actions({ cfg, set, write, errors, template }: SectionProps & { template: Template }) {
  const actions = cfg.actions ?? template.actions;
  const rules = cfg.escalation_rules ?? [];
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel title="What the agent may do" description={cfg.actions ? undefined : `Using the ${template.name.toLowerCase()} defaults.`}>
        <fieldset className="grid gap-3">
          <legend className="sr-only">Allowed actions</legend>
          {ACTIONS.map((a) => (
            <Switch key={a.value} label={a.label} description={a.help} disabled={!write || (actions.length === 1 && actions.includes(a.value))}
              checked={actions.includes(a.value)} onCheckedChange={(on) => set("actions", on ? [...actions, a.value] : actions.filter((x) => x !== a.value))} />
          ))}
        </fieldset>
      </Panel>
      <Panel title="When the agent cannot help" className="self-start">
        <div className="grid gap-4">
          <Field label="Then it should">
            <Select disabled={!write} value={cfg.fallback ?? "take_message"} onValueChange={(v) => set("fallback", v as Config["fallback"])} options={FALLBACKS} />
          </Field>
          <Field label="Emergency number (doctor)" optional error={errors.emergency_number}
            help="When a caller describes an emergency, the agent moves the call to this phone at once. Empty: the team number below is used. With neither, callers are told to call 108.">
            <Input type="tel" disabled={!write} maxLength={32} placeholder="+91 98765 43210" value={cfg.emergency_number ?? ""} onChange={(e) => set("emergency_number", e.target.value)} />
          </Field>
          <Field label="Team phone number" optional error={errors.transfer_number} help="Shared with callers who ask for a person.">
            <Input type="tel" disabled={!write} maxLength={32} value={cfg.transfer_number ?? ""} onChange={(e) => set("transfer_number", e.target.value)} />
          </Field>
          <fieldset className="grid gap-2">
            <legend className="mb-1 text-sm font-medium text-ink-2">Always hand over when…</legend>
            {rules.map((r, i) => (
              <div key={i} className="flex items-center gap-2">
                <Input aria-label={`Rule ${i + 1}`} disabled={!write} maxLength={200} value={r} placeholder="the caller is angry or asks for the owner"
                  onChange={(e) => set("escalation_rules", rules.map((x, j) => (j === i ? e.target.value : x)))} />
                {write && <IconButton label={`Remove rule ${i + 1}`} variant="ghost" onClick={() => set("escalation_rules", rules.filter((_, j) => j !== i))}><X /></IconButton>}
              </div>
            ))}
            {write && rules.length < 20 && <Button size="sm" variant="ghost" className="justify-self-start" onClick={() => set("escalation_rules", [...rules, ""])}><Plus />Add a rule</Button>}
            {errors.escalation_rules && <p role="alert" className="text-sm text-err">{errors.escalation_rules}</p>}
          </fieldset>
        </div>
      </Panel>
    </div>
  );
}

function Test({ cfg, write }: { cfg: Config | null; write: boolean }) {
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [text, setText] = useState("");
  const [showPrompt, setShowPrompt] = useState(false);
  const key = JSON.stringify(cfg);
  const preview = useQuery({
    queryKey: ["tenant", "agent-preview", key],
    queryFn: async () => (await unwrap(api.POST("/tenant/agent/preview", { body: { config: cfg as Record<string, unknown> | null } }))) as unknown as Preview,
  });
  const chat = useMutation({
    meta: { silent: true },
    mutationFn: async (history: ChatTurn[]) =>
      (await unwrap(api.POST("/tenant/agent/playground", {
        body: { config: cfg as Record<string, unknown> | null, messages: history.map(({ role, content }) => ({ role, content })) },
      }))) as unknown as { reply: string; tools: { tool: string }[] },
    onSuccess: (r) => setTurns((t) => [...t, { role: "assistant", content: r.reply || "(no reply)", tools: r.tools }]),
  });
  const send = () => {
    const msg = text.trim();
    if (!msg || chat.isPending) return;
    const next = [...turns, { role: "user" as const, content: msg }];
    setTurns(next);
    setText("");
    chat.mutate(next);
  };
  const p = preview.data;
  return (
    <div className="grid gap-4 lg:grid-cols-[3fr_2fr]">
      <Panel title="Try your agent" description={cfg ? "Testing your unsaved changes." : "Testing the live settings."}
        actions={turns.length > 0 && <Button size="sm" variant="ghost" onClick={() => { setTurns([]); chat.reset(); }}><RotateCcw />Start over</Button>}>
        <div className="grid gap-3">
          <ol aria-live="polite" className="grid max-h-[28rem] min-h-48 content-start gap-2 overflow-y-auto">
            {p && <Bubble role="assistant" content={p.greeting} />}
            {turns.map((t, i) => <Bubble key={i} {...t} />)}
            {chat.isPending && <li className="text-sm text-ink-3">The agent is typing…</li>}
          </ol>
          {chat.error && (
            <p role="alert" className="text-sm text-err">
              {chat.error instanceof ApiError ? chat.error.message : "Could not reach the agent."}
            </p>
          )}
          {write ? (
            <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); send(); }}>
              <Input aria-label="Your message as a caller" placeholder="Type what a caller would say…" maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} />
              <Button type="submit" variant="primary" loading={chat.isPending} disabled={!text.trim()}><Send />Send</Button>
            </form>
          ) : <p className="text-sm text-ink-3">Your role can view the settings but not test them.</p>}
          <p className="text-sm text-ink-3">Test mode: nothing is booked or saved. Calls use the voice model; replies here are the same words, typed.</p>
        </div>
      </Panel>
      <Panel title="What the agent is told" className="self-start"
        actions={p && <Button size="sm" variant="ghost" onClick={() => setShowPrompt(true)}>Full text</Button>}>
        {preview.error ? <ErrorState error={preview.error} onRetry={() => preview.refetch()} /> : !p ? <Skeleton className="h-40" /> : (
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-base">
            <dt className="text-ink-3">Business type</dt><dd className="capitalize">{p.template.replace("_", " ")}</dd>
            <dt className="text-ink-3">Size</dt><dd className="tabular-nums">{fmt.number(p.characters)} characters · about {fmt.number(p.tokens)} tokens</dd>
            <dt className="text-ink-3">Can do</dt>
            <dd className="flex flex-wrap gap-1">{p.tools.length ? [...new Set(p.tools.map((t) => ABILITY[t] ?? t))].map((t) => <StatusPill key={t} tone="outline">{t}</StatusPill>) : "Answer questions only"}</dd>
          </dl>
        )}
      </Panel>
      <Dialog open={showPrompt} onOpenChange={setShowPrompt} title="What the agent is told" description="Your settings as the agent reads them. Our safety rules are added above this." className="max-w-3xl">
        <pre className="max-h-[60vh] overflow-auto whitespace-pre-wrap rounded-md bg-sunken p-3 font-mono text-sm text-ink-2">{p?.prompt}</pre>
      </Dialog>
    </div>
  );
}

function Bubble({ role, content, tools }: ChatTurn) {
  const agent = role === "assistant";
  return (
    <li className={cn("grid max-w-[85%] gap-1", agent ? "justify-self-start" : "justify-self-end")}>
      <span className="text-xs text-ink-3">{agent ? "Agent" : "Caller"}</span>
      <div className={cn("rounded-lg px-3 py-2 text-base", agent ? "bg-sunken text-ink" : "bg-ink text-surface")}>{content}</div>
      {tools && tools.length > 0 && (
        <div className="flex flex-wrap gap-1">{tools.map((t, i) => <StatusPill key={i} tone="accent">{TOOL_LABEL[t.tool] ?? t.tool} · test</StatusPill>)}</div>
      )}
    </li>
  );
}

function Versions({ data, publishable }: { data: AgentData; publishable: boolean }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const [compare, setCompare] = useState<Version | null>(null);
  const act = useMutation({
    mutationFn: (v: { version: number; kind: "publish" | "rollback" }) =>
      v.kind === "publish"
        ? unwrap(api.POST("/tenant/agent/{version}/publish", { params: { path: { version: v.version } } }))
        : unwrap(api.POST("/tenant/agent/{version}/rollback", { params: { path: { version: v.version } } })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["tenant", "agent"] }); toast.success("Live version changed: used from the next call"); },
  });
  const live = data.live;
  return (
    <Panel flush title="Versions" description="Every save is kept. One version is live; rolling back publishes an old one again as a new version.">
      <DataTable caption="Agent versions" rows={data.versions} rowKey={(v) => v.id}
        empty={<EmptyState title="No versions yet" body="Save your first draft in the other tabs." />}
        columns={[
          { key: "v", header: "Version", cell: (v) => <span className="font-mono">v{v.version}</span> },
          { key: "s", header: "Status", cell: (v) => v.status === "live" ? <StatusPill tone="ok">Live</StatusPill> : v.status === "draft" ? <StatusPill tone="outline">Draft</StatusPill> : <StatusPill>Archived</StatusPill> },
          { key: "n", header: "Note", cell: (v) => <span className="text-ink-2">{v.note || "–"}</span> },
          { key: "w", header: "Saved", cell: (v) => fmt.ago(v.created_at) },
          { key: "a", header: "", align: "right", cell: (v) => (
            <span className="inline-flex gap-1">
              {live && v.id !== live.id && <Button size="sm" variant="ghost" onClick={() => setCompare(v)}>Compare</Button>}
              {publishable && v.status === "draft" && (
                <Button size="sm" onClick={async () => { if (await confirm({ title: `Publish v${v.version}?`, body: "Callers hear it from the next call.", confirm: "Publish", danger: false })) act.mutate({ version: v.version, kind: "publish" }); }}>Publish</Button>
              )}
              {publishable && v.status === "archived" && (
                <Button size="sm" variant="ghost" onClick={async () => { if (await confirm({ title: `Roll back to v${v.version}?`, body: "It becomes live from the next call.", confirm: "Roll back", danger: false })) act.mutate({ version: v.version, kind: "rollback" }); }}><RotateCcw />Roll back</Button>
              )}
            </span>
          ) },
        ]} />
      {compare && live && <Compare a={compare} b={live} onClose={() => setCompare(null)} />}
    </Panel>
  );
}

const FIELD_LABEL: Record<string, string> = {
  instructions: "Instructions", greeting: "Greeting", faqs: "FAQs", actions: "Actions", open_days: "Open days", sessions: "Sessions",
  languages: "Languages", recording: "Recording", reminder_calls: "Reminder calls", reminder_minutes: "Reminder time", template: "Business type", tone: "Tone", knowledge: "Other facts", pricing: "Prices",
  address: "Address", transfer_number: "Team number", emergency_number: "Emergency number", escalation_rules: "Hand-over rules", fallback: "When it cannot help",
  max_call_seconds: "Longest call", slot_minutes: "Appointment length", timezone: "Time zone", agent_name: "Agent name",
};

function show(v: unknown): string {
  if (v === undefined || v === null) return "(default)";
  if (typeof v === "string") return v;
  return JSON.stringify(v, null, 1);
}

function Compare({ a, b, onClose }: { a: Version; b: Version; onClose: () => void }) {
  const q = useQuery({
    queryKey: ["tenant", "agent-diff", a.version, b.version],
    queryFn: async () => (await unwrap(api.GET("/tenant/agent/diff", { params: { query: { a: a.version, b: b.version } } }))) as unknown as { field: string; before: unknown; after: unknown }[],
  });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`v${a.version} compared with live v${b.version}`} className="max-w-3xl">
      {q.error ? <ErrorState error={q.error} /> : !q.data ? <Skeleton className="h-40" /> : q.data.length === 0 ? (
        <EmptyState title="No differences" />
      ) : (
        <ul className="grid max-h-[60vh] gap-3 overflow-auto">
          {q.data.map((d) => (
            <li key={d.field} className="grid gap-1">
              <div className="text-sm font-medium text-ink">{FIELD_LABEL[d.field] ?? d.field}</div>
              <div className="grid gap-2 sm:grid-cols-2">
                <pre className="whitespace-pre-wrap rounded-md bg-err-soft/60 p-2 font-mono text-sm text-ink-2"><span className="sr-only">v{a.version}: </span>{show(d.before)}</pre>
                <pre className="whitespace-pre-wrap rounded-md bg-ok-soft/60 p-2 font-mono text-sm text-ink-2"><span className="sr-only">Live: </span>{show(d.after)}</pre>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Dialog>
  );
}
