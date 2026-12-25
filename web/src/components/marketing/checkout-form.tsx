"use client";

// Buy a plan: business details -> Razorpay Checkout (UPI, card, netbanking) -> the server checks
// the payment's signature and creates the client with an owner invitation. The new owner sets
// a password from the link (also e-mailed) and lands in their own dashboard.
import { CheckCircle2, Lock } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { BRAND } from "@/content/brand";
import { INDUSTRIES } from "@/content/industries";
import { cn } from "@/lib/cn";

import { gsap, useGSAP } from "./gsap";
import { PLANS } from "./sections";

type RazorpayResponse = { razorpay_payment_id: string; razorpay_subscription_id: string; razorpay_signature: string };
type RazorpayInstance = { open: () => void; on: (event: string, fn: (e: { error?: { description?: string } }) => void) => void };
declare global {
  interface Window { Razorpay?: new (options: Record<string, unknown>) => RazorpayInstance }
}

const INDUSTRY_OPTIONS = [...INDUSTRIES.map((i) => ({ value: i.form, label: i.name })), { value: "other", label: "Something else" }];
const HEADERS = { "Content-Type": "application/json", "ngrok-skip-browser-warning": "1" };

function loadCheckout(): Promise<void> {
  if (window.Razorpay) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = "https://checkout.razorpay.com/v1/checkout.js";
    s.onload = () => resolve();
    s.onerror = () => reject(new Error("Could not load the payment window."));
    document.body.appendChild(s);
  });
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(path, { method: "POST", headers: HEADERS, body: JSON.stringify(body) });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw Object.assign(new Error(data?.error?.message ?? "Something went wrong."), { code: data?.error?.code, fields: data?.error?.details?.fields });
  return data as T;
}

export function CheckoutForm() {
  const params = useSearchParams();
  const root = useRef<HTMLDivElement>(null);
  const [planKey, setPlanKey] = useState(PLANS.some((p) => p.key === params.get("plan")) ? params.get("plan")! : "growth");
  const plan = PLANS.find((p) => p.key === planKey)!;
  const [v, setV] = useState({ business_name: "", email: "", phone: "", industry: params.get("industry") ?? "" });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [off, setOff] = useState(false);
  const [done, setDone] = useState<{ invite: string | null } | null>(null);

  useGSAP(() => {
    if (done) gsap.from("[data-paid] > *", { autoAlpha: 0, y: 16, stagger: 0.08, duration: 0.6 });
  }, { scope: root, dependencies: [done] });

  const pay = async (e: React.FormEvent) => {
    e.preventDefault();
    const local: Record<string, string> = {};
    if (v.business_name.trim().length < 2) local.business_name = "Enter your business name.";
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v.email.trim())) local.email = "Enter a valid e-mail address.";
    setErrors(local);
    if (Object.keys(local).length) return;
    setBusy(true);
    try {
      const start = await post<{ key_id: string; subscription_id: string }>("/api/v1/public/checkout",
        { plan_key: planKey, ...v, industry: v.industry || "other" });
      await loadCheckout();
      const rzp = new window.Razorpay!({
        key: start.key_id,
        subscription_id: start.subscription_id,
        name: BRAND.name,
        description: `${plan.name} plan · ${plan.price} a month`,
        prefill: { email: v.email, contact: v.phone },
        notes: { business: v.business_name },
        theme: { color: "#d0401b" },
        modal: { ondismiss: () => setBusy(false) },
        handler: async (r: RazorpayResponse) => {
          try {
            const ok = await post<{ invite_url: string | null }>("/api/v1/public/checkout/verify", r);
            setDone({ invite: ok.invite_url });
          } catch (err) {
            setErrors({ _: `${(err as Error).message} Your payment is safe: write to ${BRAND.salesEmail} with payment ${r.razorpay_payment_id}.` });
          } finally {
            setBusy(false);
          }
        },
      });
      rzp.on("payment.failed", (ev) => setErrors({ _: ev.error?.description ?? "The payment failed. No money was taken; try again." }));
      rzp.open();
    } catch (err) {
      const x = err as Error & { code?: string; fields?: { field: string; message: string }[] };
      if (x.code === "payments_off") setOff(true);
      else setErrors(x.fields?.length ? Object.fromEntries(x.fields.map((f) => [f.field, f.message])) : { _: x.message });
      setBusy(false);
    }
  };

  if (done) {
    return (
      <div ref={root} className="rounded-2xl border border-border bg-surface p-8 shadow-[var(--shadow-float)]">
        <div data-paid className="grid justify-items-center gap-4 py-6 text-center" role="status">
          <CheckCircle2 className="size-12 text-ok" aria-hidden />
          <h2 className="font-display text-[2rem] leading-tight text-ink">Welcome to {BRAND.name}!</h2>
          <p className="max-w-sm text-md text-ink-2">Your {plan.name} plan is active. Set your password to open your dashboard: you&rsquo;ll fill in your business details there, and we connect your number.</p>
          {done.invite
            ? <Button asChild size="lg" variant="primary"><a href={done.invite}>Set your password</a></Button>
            : <Button asChild size="lg" variant="primary"><Link href="/login">Sign in to your dashboard</Link></Button>}
          <p className="text-sm text-ink-3">We also sent this link to {v.email}.</p>
        </div>
      </div>
    );
  }

  return (
    <div ref={root} className="rounded-2xl border border-border bg-surface p-6 shadow-[var(--shadow-float)] lg:p-8">
      <fieldset className="mb-6 grid gap-2">
        <legend className="mb-2 text-sm font-medium text-ink-2">Plan</legend>
        <div className="grid gap-2 sm:grid-cols-3">
          {PLANS.map((p) => (
            <label key={p.key} className={cn("grid cursor-pointer gap-0.5 rounded-xl border p-3 transition-colors",
              p.key === planKey ? "border-ink bg-surface-2" : "border-border hover:border-border-strong")}>
              <input type="radio" name="plan" value={p.key} checked={p.key === planKey} onChange={() => setPlanKey(p.key)} className="sr-only" />
              <span className="text-base font-semibold text-ink">{p.name}</span>
              <span className="text-sm text-ink-3">{p.price}/mo · {p.minutes} min</span>
            </label>
          ))}
        </div>
      </fieldset>
      {off ? (
        <div className="grid gap-3 rounded-xl border border-border bg-sunken p-5 text-base text-ink-2" role="status">
          Online payment opens soon. Book a demo and we&rsquo;ll set up your plan with you.
          <Button asChild variant="primary" className="justify-self-start"><Link href={`/demo?plan=${planKey}`}>Book a demo</Link></Button>
        </div>
      ) : (
        <form noValidate onSubmit={pay} className="grid gap-4">
          {errors._ && <p role="alert" className="rounded-md border border-err/30 bg-err-soft px-3 py-2 text-base text-err">{errors._}</p>}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Business name" error={errors.business_name}><Input autoComplete="organization" value={v.business_name} onChange={(e) => setV({ ...v, business_name: e.target.value })} /></Field>
            <Field label="Your e-mail" help="Your sign-in for the dashboard." error={errors.email}><Input type="email" autoComplete="email" value={v.email} onChange={(e) => setV({ ...v, email: e.target.value })} /></Field>
            <Field label="Phone" optional error={errors.phone}><Input type="tel" autoComplete="tel" placeholder="+91 98765 43210" value={v.phone} onChange={(e) => setV({ ...v, phone: e.target.value })} /></Field>
            <Field label="Industry" optional><Select aria-label="Industry" value={v.industry || undefined} onValueChange={(x) => setV({ ...v, industry: x })} options={INDUSTRY_OPTIONS} /></Field>
          </div>
          <Button type="submit" variant="primary" size="lg" loading={busy} className="mt-1 w-full">Pay {plan.price} and start</Button>
          <p className="flex items-center justify-center gap-1.5 text-center text-sm text-ink-3">
            <Lock className="size-3.5" aria-hidden />Secure payment by Razorpay · renews monthly · cancel any time
          </p>
        </form>
      )}
    </div>
  );
}
