// Building blocks shared by the marketing pages. Server components: the motion comes from data
// attributes picked up by MarketingMotion.
import { Check } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { BRAND } from "@/content/brand";
import { cn } from "@/lib/cn";

export function Container({ className, children }: { className?: string; children: React.ReactNode }) {
  return <div className={cn("mx-auto w-full max-w-[1200px] px-5 lg:px-8", className)}>{children}</div>;
}

export function Eyebrow({ children }: { children: React.ReactNode }) {
  return (
    <span className="inline-flex items-center gap-2 rounded-full border border-border bg-surface px-3 py-1 text-sm text-ink-2">
      <span className="size-1.5 rounded-full bg-accent" aria-hidden />{children}
    </span>
  );
}

export function SectionHead({ eyebrow, title, sub, center }: { eyebrow?: string; title: string; sub?: string; center?: boolean }) {
  return (
    <div className={cn("grid max-w-2xl gap-4", center && "mx-auto justify-items-center text-center")}>
      {eyebrow && <div data-reveal><Eyebrow>{eyebrow}</Eyebrow></div>}
      <h2 data-split className="font-display text-[clamp(2.1rem,4.4vw,3.5rem)] leading-[1.05] tracking-tight text-ink">{title}</h2>
      {sub && <p data-reveal className="text-md text-ink-2 lg:text-lg">{sub}</p>}
    </div>
  );
}

// The plans as the platform bills them (app/services/usage.py DEFAULT_PLANS).
export const PLANS = [
  { key: "starter", name: "Starter", price: "₹4,999", minutes: "1,000", calls: "2", extra: "₹6", best: "Small businesses with one line",
    perks: ["Every feature included", "1,000 minutes of calls", "E-mail support"] },
  { key: "growth", name: "Growth", price: "₹14,999", minutes: "4,000", calls: "5", extra: "₹5", best: "Busy businesses and multiple staff", featured: true,
    perks: ["Every feature included", "5 calls answered at the same time", "Priority e-mail support"] },
  { key: "enterprise", name: "Enterprise", price: "₹49,999", minutes: "15,000", calls: "20", extra: "₹4", best: "Hospitals, chains and call-heavy teams",
    perks: ["Every feature included", "20 calls answered at the same time", "Custom agent behaviour", "Guided onboarding"] },
];

export function PricingCards() {
  return (
    <div className="grid gap-5 lg:grid-cols-3">
      {PLANS.map((p) => (
        <article key={p.key} data-reveal className={cn("relative grid content-start gap-6 rounded-2xl border bg-surface p-7",
          p.featured ? "border-ink shadow-[var(--shadow-float)]" : "border-border")}>
          {p.featured && <span className="absolute -top-3 left-7 rounded-full bg-ink px-3 py-1 text-xs font-medium text-bg">Most popular</span>}
          <div className="grid gap-1">
            <h3 className="text-lg font-semibold text-ink">{p.name}</h3>
            <p className="text-base text-ink-3">{p.best}</p>
          </div>
          <div className="flex items-baseline gap-1.5">
            <span className="font-display text-[3rem] leading-none text-ink">{p.price}</span>
            <span className="text-base text-ink-3">/ month</span>
          </div>
          <dl className="grid grid-cols-3 gap-3 rounded-xl bg-sunken p-4 text-center">
            <div><dt className="text-xs text-ink-3">Minutes</dt><dd className="font-mono text-md text-ink">{p.minutes}</dd></div>
            <div><dt className="text-xs text-ink-3">At once</dt><dd className="font-mono text-md text-ink">{p.calls}</dd></div>
            <div><dt className="text-xs text-ink-3">Extra / min</dt><dd className="font-mono text-md text-ink">{p.extra}</dd></div>
          </dl>
          <ul className="grid gap-2.5">
            {p.perks.map((perk) => (
              <li key={perk} className="flex gap-2.5 text-base text-ink-2"><Check className="mt-0.5 size-4 shrink-0 text-ok" aria-hidden />{perk}</li>
            ))}
          </ul>
          <Button asChild size="lg" variant={p.featured ? "primary" : "secondary"} className="mt-auto">
            <Link href={`/checkout?plan=${p.key}`}>Start with {p.name}</Link>
          </Button>
          <Link href={`/demo?plan=${p.key}`} className="-mt-3 text-center text-sm text-ink-3 underline-offset-4 hover:text-ink hover:underline">or book a free demo first</Link>
        </article>
      ))}
    </div>
  );
}

export const FAQS = [
  { q: "Does it sound like a robot?", a: `No. ${BRAND.name} speaks in a natural voice, waits for the caller to finish, and answers in short, clear sentences.` },
  { q: "Which languages does it speak?", a: "English, Hindi and Gujarati. It replies in the language the caller uses." },
  { q: "Can I keep my business number?", a: "Yes. Forward your existing number to your AI line, or get a new number from us. Calls reach the agent within seconds." },
  { q: "What if a caller needs a real person?", a: "The agent notes the request and your team gets a callback message. Urgent calls, such as a medical emergency, move straight to the phone number you choose." },
  { q: "Does it work for my industry?", a: "Yes. You describe your business, services, hours and prices in plain words, and the agent answers with them. We have ready templates for clinics, real estate and restaurants, and a general one for everything else." },
  { q: "How is my customers' data protected?", a: "Recordings and stored secrets are encrypted, every sign-in can use two-step codes, the dashboard signs out when idle, every look at a recording is logged, and you choose how long data is kept. It is designed to HIPAA standards." },
  { q: "How long does setup take?", a: "You can go live the same day: fill in your business details in the dashboard, connect your number, and make a test call." },
];

export function Faq() {
  return (
    <div className="mx-auto grid max-w-3xl divide-y divide-border rounded-2xl border border-border bg-surface">
      {FAQS.map((f) => (
        <details key={f.q} data-reveal className="group px-6 py-5 [&_summary::-webkit-details-marker]:hidden">
          <summary className="flex cursor-pointer list-none items-center justify-between gap-4 text-md font-medium text-ink">
            {f.q}
            <span className="grid size-7 shrink-0 place-items-center rounded-full border border-border text-ink-3 transition-transform duration-300 group-open:rotate-45" aria-hidden>+</span>
          </summary>
          <p className="mt-3 text-base leading-relaxed text-ink-2">{f.a}</p>
        </details>
      ))}
    </div>
  );
}

export function CtaBand({ title = "Stop missing calls. Start winning customers.", sub }: { title?: string; sub?: string }) {
  return (
    <section className="py-20 lg:py-28">
      <Container>
        <div className="relative overflow-hidden rounded-3xl bg-ink px-6 py-16 text-center text-bg lg:px-16 lg:py-20">
          <div className="pointer-events-none absolute -right-24 -top-24 size-72 rounded-full bg-accent/30 blur-3xl" data-parallax="0.3" aria-hidden />
          <div className="pointer-events-none absolute -bottom-32 -left-16 size-80 rounded-full bg-accent/20 blur-3xl" data-parallax="0.15" aria-hidden />
          <div className="relative mx-auto grid max-w-2xl justify-items-center gap-6">
            <h2 data-split className="font-display text-[clamp(2.2rem,4.6vw,3.75rem)] leading-[1.05] tracking-tight">{title}</h2>
            <p data-reveal className="text-md text-bg/75 lg:text-lg">{sub ?? `Hear ${BRAND.name} answer a call for your business in a free 20-minute demo.`}</p>
            <div data-reveal className="flex flex-wrap justify-center gap-3">
              <Button asChild size="lg" variant="primary"><Link href="/demo">Book a free demo</Link></Button>
              <Button asChild size="lg" className="border-bg/20 bg-transparent text-bg hover:border-bg/40 hover:bg-bg/10"><Link href="/pricing">See pricing</Link></Button>
            </div>
          </div>
        </div>
      </Container>
    </section>
  );
}
