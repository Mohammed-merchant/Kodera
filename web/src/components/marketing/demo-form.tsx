"use client";

// "Book a demo": saved by POST /api/v1/public/demo-requests and listed on Admin > Demo requests.
// The hidden "website" field catches bots. The page and campaign (utm_*) travel along as
// `source`, so the team knows which page brought the request.
import { CheckCircle2 } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Field, Input, Textarea } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { INDUSTRIES } from "@/content/industries";

import { gsap, useGSAP } from "./gsap";

const INDUSTRY_OPTIONS = [...INDUSTRIES.map((i) => ({ value: i.form, label: i.name })), { value: "other", label: "Something else" }];
const VOLUME = ["Under 300", "300 to 1,000", "1,000 to 5,000", "Over 5,000"].map((v) => ({ value: v, label: `${v} calls a month` }));

type Values = { name: string; email: string; phone: string; company: string; industry: string; calls_per_month: string; message: string; website: string };

export function DemoForm() {
  const params = useSearchParams();
  const industry = params.get("industry") ?? ""; // from an industry page's "Book a demo"
  const root = useRef<HTMLDivElement>(null);
  const [v, setV] = useState<Values>({ name: "", email: "", phone: "", company: "", industry, calls_per_month: "", message: "", website: "" });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const set = (k: keyof Values) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setV({ ...v, [k]: e.target.value });

  useGSAP(() => {
    if (done) gsap.from("[data-thanks] > *", { autoAlpha: 0, y: 16, stagger: 0.08, duration: 0.6 });
  }, { scope: root, dependencies: [done] });

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const local: Record<string, string> = {};
    if (v.name.trim().length < 2) local.name = "Enter your name.";
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v.email.trim())) local.email = "Enter a valid e-mail address.";
    setErrors(local);
    if (Object.keys(local).length) return;
    setBusy(true);
    try {
      const plan = params.get("plan");
      const source = [window.location.pathname, plan && `plan=${plan}`, ...["utm_source", "utm_medium", "utm_campaign"].map((k) => params.get(k) && `${k}=${params.get(k)}`)]
        .filter(Boolean).join(" ").slice(0, 200);
      const res = await fetch("/api/v1/public/demo-requests", {
        // The skip header only matters when the API sits behind a free ngrok tunnel (development).
        method: "POST", headers: { "Content-Type": "application/json", "ngrok-skip-browser-warning": "1" }, body: JSON.stringify({ ...v, source }),
      });
      if (res.ok) { setDone(true); return; }
      const body = await res.json().catch(() => null);
      const fields = (body?.error?.details?.fields ?? []) as { field: string; message: string }[];
      setErrors(fields.length ? Object.fromEntries(fields.map((f) => [f.field, f.message])) : { _: body?.error?.message ?? "Something went wrong. Please try again." });
    } catch {
      setErrors({ _: "Could not send. Check your connection and try again." });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div ref={root} className="rounded-2xl border border-border bg-surface p-6 shadow-[var(--shadow-float)] lg:p-8">
      {done ? (
        <div data-thanks className="grid justify-items-center gap-4 py-10 text-center" role="status">
          <CheckCircle2 className="size-12 text-ok" aria-hidden />
          <h2 className="font-display text-[2rem] leading-tight text-ink">Thank you, {v.name.split(" ")[0]}!</h2>
          <p className="max-w-sm text-md text-ink-2">We will call you within one working day to set up your demo, with your business details in the agent.</p>
        </div>
      ) : (
        <form noValidate onSubmit={submit} className="grid gap-4">
          {errors._ && <p role="alert" className="rounded-md border border-err/30 bg-err-soft px-3 py-2 text-base text-err">{errors._}</p>}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Your name" error={errors.name}><Input autoComplete="name" value={v.name} onChange={set("name")} /></Field>
            <Field label="Work e-mail" error={errors.email}><Input type="email" autoComplete="email" value={v.email} onChange={set("email")} /></Field>
            <Field label="Phone" optional error={errors.phone}><Input type="tel" autoComplete="tel" placeholder="+91 98765 43210" value={v.phone} onChange={set("phone")} /></Field>
            <Field label="Business name" optional error={errors.company}><Input autoComplete="organization" value={v.company} onChange={set("company")} /></Field>
            <Field label="Industry" optional><Select aria-label="Industry" value={v.industry || undefined} onValueChange={(x) => setV({ ...v, industry: x })} options={INDUSTRY_OPTIONS} /></Field>
            <Field label="Calls a month" optional><Select aria-label="Calls a month" value={v.calls_per_month || undefined} onValueChange={(x) => setV({ ...v, calls_per_month: x })} options={VOLUME} /></Field>
          </div>
          <Field label="What should the agent do?" optional error={errors.message}>
            <Textarea rows={3} maxLength={1000} placeholder="For example: book appointments, answer price questions, take messages after 7 PM." value={v.message} onChange={set("message")} />
          </Field>
          {/* Hidden from people; bots fill it in. */}
          <div aria-hidden className="absolute -left-[9999px] size-px overflow-hidden">
            <label>Website<input tabIndex={-1} autoComplete="off" value={v.website} onChange={set("website")} /></label>
          </div>
          <Button type="submit" variant="primary" size="lg" loading={busy} className="mt-1 w-full">Book my free demo</Button>
          <p className="text-center text-sm text-ink-3">Free, 20 minutes, no card needed. We only use your details to contact you about the demo.</p>
        </form>
      )}
    </div>
  );
}
