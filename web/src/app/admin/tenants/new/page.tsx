"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Check, Copy } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { PageHeader, Panel } from "@/components/ui/data";
import { Field, Input, Textarea } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { toast } from "@/components/ui/toast";
import { Checkbox } from "@/components/ui/toggles";
import { api, ApiError, unwrap } from "@/lib/api/client";
import { cn } from "@/lib/cn";
import { fmt } from "@/lib/format";
import { DUR, EASE_OUT } from "@/lib/motion";

import { INDUSTRIES, PLANS } from "../../hooks";
import { ACTIONS, LANGUAGES, type TemplateInfo } from "../../types";

const STEPS = ["Business", "Template", "Phone number", "Agent", "Plan", "Owner"];
const TIMEZONES = ["Asia/Kolkata", "Asia/Dubai", "Asia/Singapore", "Europe/London", "America/New_York", "America/Chicago", "America/Los_Angeles"]
  .map((z) => ({ value: z, label: z.replace("_", " ") }));

type Form = {
  name: string; industry: string; timezone: string; contact_email: string;
  template: string; languages: string[];
  number_id: string;
  agent_name: string; greeting: string; instructions: string; actions: string[];
  plan_key: string; minutes: string;
  owner_email: string; owner_name: string;
};

export default function NewClientWizard() {
  const router = useRouter();
  const qc = useQueryClient();
  const [step, setStep] = useState(0);
  const [dir, setDir] = useState(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState<{ id: number; invite: string | null } | null>(null);
  const [f, setF] = useState<Form>({
    name: "", industry: "clinic", timezone: "Asia/Kolkata", contact_email: "", template: "clinic", languages: ["en"],
    number_id: "none", agent_name: "", greeting: "", instructions: "", actions: ["book_appointment", "take_message"],
    plan_key: "starter", minutes: "", owner_email: "", owner_name: "",
  });
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setF((x) => ({ ...x, [k]: v }));
  const prompts = useQuery({ queryKey: ["admin", "prompts"], queryFn: async () => (await unwrap(api.GET("/admin/prompts"))) as unknown as { templates: TemplateInfo[] } });
  const numbers = useQuery({ queryKey: ["admin", "numbers", "available"], queryFn: () => unwrap(api.GET("/admin/numbers", { params: { query: { status: "available", page_size: 100 } } })) });
  const plans = useQuery({ queryKey: ["admin", "plans"], queryFn: () => unwrap(api.GET("/admin/plans")) });

  const pickTemplate = (key: string) => {
    const t = prompts.data?.templates.find((x) => x.key === key);
    const v = t?.versions.find((x) => x.status === "published") ?? t?.versions[0];
    setF((x) => ({ ...x, template: key, greeting: x.greeting || v?.default_greeting || "", instructions: x.instructions || v?.sample_instructions || "" }));
  };
  const problem = (): string => {
    if (step === 0 && f.name.trim().length < 2) return "Enter the business name.";
    if (step === 3 && !f.greeting.trim()) return "Write the greeting callers hear first.";
    if (step === 5 && f.owner_email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(f.owner_email)) return "Enter a valid e-mail, or leave it empty.";
    return "";
  };
  const go = (d: number) => {
    const p = d > 0 ? problem() : "";
    if (p) return setError(p);
    setError("");
    setDir(d);
    setStep((s) => s + d);
  };

  const finish = async () => {
    const p = problem();
    if (p) return setError(p);
    setBusy(true);
    setError("");
    try {
      const created = await unwrap(api.POST("/admin/tenants", { body: {
        name: f.name.trim(), slug: "", industry: f.industry, timezone: f.timezone, plan_key: f.plan_key,
        contact_email: f.contact_email || f.owner_email, owner_email: f.owner_email, owner_name: f.owner_name,
      } }));
      const id = created.tenant.id;
      if (f.number_id !== "none") {
        await unwrap(api.POST("/admin/numbers/{number_id}/assign", { params: { path: { number_id: Number(f.number_id) } }, body: { tenant_id: id } }));
      }
      await unwrap(api.POST("/admin/tenants/{tenant_id}/agent", { params: { path: { tenant_id: id } }, body: {
        publish: true, note: "Set up with the client",
        config: { business_name: f.name.trim(), template: f.template, languages: f.languages, agent_name: f.agent_name || undefined,
          greeting: f.greeting, instructions: f.instructions || undefined, actions: f.actions, timezone: f.timezone },
      } }));
      if (f.minutes) {
        await unwrap(api.PUT("/admin/tenants/{tenant_id}/limits", { params: { path: { tenant_id: id } }, body: { included_minutes: Number(f.minutes), max_concurrent_calls: null, soft_warning_pct: 80, hard_block: true } }));
      }
      qc.invalidateQueries({ queryKey: ["admin"] });
      toast.success(`${f.name} is set up`);
      setDone({ id, invite: created.owner_invite?.invite_url ?? null });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something went wrong. Nothing after the failed step was saved.");
    } finally {
      setBusy(false);
    }
  };

  if (done)
    return (
      <div className="mx-auto max-w-xl">
        <Panel title="Client created">
          <div className="grid gap-4">
            <p className="text-base text-ink-2"><strong className="text-ink">{f.name}</strong> is set up and its agent is live.</p>
            {done.invite && (
              <Field label="Owner's invitation link" help="Also e-mailed once e-mail sending is configured.">
                <div className="flex gap-2">
                  <Input readOnly value={done.invite} className="font-mono text-sm" />
                  <Button onClick={() => navigator.clipboard.writeText(done.invite!).then(() => toast.success("Copied"))}><Copy />Copy</Button>
                </div>
              </Field>
            )}
            <div className="flex gap-2"><Button variant="primary" onClick={() => router.push(`/admin/tenants/${done.id}`)}>Open client</Button><Button asChild><Link href="/admin/tenants">All clients</Link></Button></div>
          </div>
        </Panel>
      </div>
    );

  const available = (numbers.data?.items ?? []).map((n) => ({ value: String(n.id), label: `${fmt.phone(n.number)}${n.label ? ` · ${n.label}` : ""}` }));
  return (
    <div className="mx-auto max-w-3xl">
      <Link href="/admin/tenants" className="mb-3 inline-flex items-center gap-1 text-sm text-ink-3 hover:text-ink"><ArrowLeft className="size-4" />Clients</Link>
      <PageHeader title="New client" description="Six short steps. Nothing is saved until you finish." />
      <ol className="mb-6 grid grid-cols-6 gap-2" aria-label="Steps">
        {STEPS.map((s, i) => (
          <li key={s} aria-current={i === step ? "step" : undefined} className="grid gap-1.5">
            <span className={cn("h-1 rounded-full transition-colors duration-[220ms]", i <= step ? "bg-accent" : "bg-border")} />
            <span className={cn("hidden text-xs sm:block", i === step ? "font-medium text-ink" : "text-ink-3")}>{i < step ? <Check className="mr-1 inline size-3" aria-hidden /> : null}{s}</span>
          </li>
        ))}
      </ol>
      <Panel title={`${step + 1}. ${STEPS[step]}`}>
        <div className="relative overflow-hidden">
          <AnimatePresence mode="wait" custom={dir} initial={false}>
            <motion.div key={step} custom={dir}
              initial={{ opacity: 0, x: dir * 24 }} animate={{ opacity: 1, x: 0, transition: { duration: DUR.ui, ease: EASE_OUT } }}
              exit={{ opacity: 0, x: dir * -24, transition: { duration: DUR.micro } }} className="grid gap-4">
              {step === 0 && (
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label="Business name" className="sm:col-span-2"><Input autoFocus value={f.name} onChange={(e) => set("name", e.target.value)} /></Field>
                  <Field label="Industry"><Select value={f.industry} options={INDUSTRIES} onValueChange={(v) => { set("industry", v); if (prompts.data?.templates.some((t) => t.key === v)) pickTemplate(v); }} /></Field>
                  <Field label="Time zone"><Select value={f.timezone} options={TIMEZONES} onValueChange={(v) => set("timezone", v)} /></Field>
                  <Field label="Billing e-mail" optional className="sm:col-span-2"><Input type="email" value={f.contact_email} onChange={(e) => set("contact_email", e.target.value)} /></Field>
                </div>
              )}
              {step === 1 && (
                <>
                  <div className="grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label="Industry template">
                    {(prompts.data?.templates ?? []).map((t) => (
                      <button key={t.key} type="button" role="radio" aria-checked={f.template === t.key} onClick={() => pickTemplate(t.key)}
                        className={cn("rounded-lg border p-3 text-left transition-colors duration-[140ms]", f.template === t.key ? "border-accent bg-accent-soft" : "border-border hover:border-border-strong")}>
                        <div className="font-medium text-ink">{t.name}</div>
                        <div className="text-sm text-ink-3">{t.description}</div>
                      </button>
                    ))}
                  </div>
                  <fieldset><legend className="mb-1 text-sm font-medium text-ink-2">Languages callers may use</legend>
                    <div className="flex flex-wrap gap-4">{LANGUAGES.map((l) => <Checkbox key={l.value} label={l.label} checked={f.languages.includes(l.value)}
                      onCheckedChange={(on) => set("languages", on ? [...f.languages, l.value] : f.languages.filter((x) => x !== l.value))} />)}</div>
                  </fieldset>
                </>
              )}
              {step === 2 && (
                <Field label="Phone number" help={available.length ? "Calls to this number will reach this client." : "No free numbers. Add one in Phone numbers, or assign later."}>
                  <Select value={f.number_id} onValueChange={(v) => set("number_id", v)} options={[{ value: "none", label: "Assign later" }, ...available]} />
                </Field>
              )}
              {step === 3 && (
                <>
                  <div className="grid gap-4 sm:grid-cols-2">
                    <Field label="Agent's name" optional><Input value={f.agent_name} onChange={(e) => set("agent_name", e.target.value)} placeholder="e.g. Asha" /></Field>
                    <Field label="Greeting"><Input value={f.greeting} onChange={(e) => set("greeting", e.target.value)} placeholder={`Thank you for calling ${f.name || "us"}…`} /></Field>
                  </div>
                  <Field label="Instructions" optional help="Plain language: what the agent should do. The client can change this later."><Textarea rows={6} value={f.instructions} onChange={(e) => set("instructions", e.target.value)} /></Field>
                  <fieldset><legend className="mb-1 text-sm font-medium text-ink-2">What the agent may do</legend>
                    {ACTIONS.map((a) => <Checkbox key={a.value} label={a.label} checked={f.actions.includes(a.value)}
                      onCheckedChange={(on) => set("actions", on ? [...f.actions, a.value] : f.actions.filter((x) => x !== a.value))} />)}
                  </fieldset>
                </>
              )}
              {step === 4 && (
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label="Plan"><Select value={f.plan_key} options={PLANS} onValueChange={(v) => set("plan_key", v)} /></Field>
                  <Field label="Minutes per month" optional help={`Empty = plan's ${fmt.number(plans.data?.find((p) => p.key === f.plan_key)?.included_minutes)}`}>
                    <Input inputMode="numeric" value={f.minutes} onChange={(e) => set("minutes", e.target.value.replace(/\D/g, ""))} />
                  </Field>
                </div>
              )}
              {step === 5 && (
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label="Owner's e-mail" optional help="They get a link to set their password."><Input type="email" value={f.owner_email} onChange={(e) => set("owner_email", e.target.value)} /></Field>
                  <Field label="Owner's name" optional><Input value={f.owner_name} onChange={(e) => set("owner_name", e.target.value)} /></Field>
                </div>
              )}
            </motion.div>
          </AnimatePresence>
        </div>
        {error && <p role="alert" className="mt-4 text-base text-err">{error}</p>}
        <div className="mt-6 flex justify-between border-t border-border pt-4">
          <Button onClick={() => go(-1)} disabled={step === 0 || busy}><ArrowLeft />Back</Button>
          {step < STEPS.length - 1
            ? <Button variant="primary" onClick={() => go(1)}>Next<ArrowRight /></Button>
            : <Button variant="primary" loading={busy} onClick={finish}><Check />Create client</Button>}
        </div>
      </Panel>
    </div>
  );
}
