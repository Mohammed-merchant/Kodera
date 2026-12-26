// Building blocks shared by the website's pages. Quiet on purpose: no labels above headings,
// no card grids, no motion of their own (the home hero carries the one animated moment).
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/cn";

export function Container({ className, children }: { className?: string; children: React.ReactNode }) {
  return <div className={cn("mx-auto w-full max-w-[1180px] px-6 lg:px-10", className)}>{children}</div>;
}

export function SectionHead({ title, sub, center }: { title: string; sub?: string; center?: boolean }) {
  return (
    <div className={cn("grid max-w-2xl gap-4", center && "mx-auto justify-items-center text-center")}>
      <h2 className="font-display text-[clamp(2rem,4vw,3.25rem)] text-ink">{title}</h2>
      {sub && <p className="text-lg leading-relaxed text-ink-3">{sub}</p>}
    </div>
  );
}

// The plans as the platform bills them (app/services/usage.py DEFAULT_PLANS).
export const PLANS = [
  { key: "starter", name: "Starter", price: "₹4,999", minutes: "1,000", calls: "2", extra: "₹6", best: "One location, one line" },
  { key: "growth", name: "Growth", price: "₹14,999", minutes: "4,000", calls: "5", extra: "₹5", best: "Busy teams", featured: true },
  { key: "enterprise", name: "Enterprise", price: "₹49,999", minutes: "15,000", calls: "20", extra: "₹4", best: "Hospitals and chains" },
];

const ROWS: [string, (p: (typeof PLANS)[number]) => string][] = [
  ["Minutes a month", (p) => p.minutes],
  ["Calls answered at once", (p) => p.calls],
  ["Extra minutes", (p) => `${p.extra} each`],
  ["Booking, reminders, campaigns", () => "Included"],
  ["Recordings and transcripts", () => "Included"],
];

/** Plans side by side: what changes between them is a few numbers, so a table says it best. */
export function PricingTable() {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] border-collapse text-left">
        <caption className="sr-only">Plans and what they include</caption>
        <thead>
          <tr>
            <th className="w-[34%]" />
            {PLANS.map((p) => (
              <th key={p.key} scope="col" className={cn("px-5 pb-6 align-bottom font-normal", p.featured && "rounded-t-2xl bg-ink text-bg")}>
                <span className={cn("block pt-6 text-sm", p.featured ? "text-bg/60" : "text-ink-3")}>{p.best}</span>
                <span className="mt-1 block text-xl font-medium">{p.name}</span>
                <span className="mt-3 block text-[2rem] font-medium leading-none tracking-tight">{p.price}</span>
                <span className={cn("block text-sm", p.featured ? "text-bg/60" : "text-ink-3")}>a month</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {ROWS.map(([label, value]) => (
            <tr key={label} className="border-t border-border">
              <th scope="row" className="py-4 pr-4 text-base font-normal text-ink-2">{label}</th>
              {PLANS.map((p) => (
                <td key={p.key} className={cn("px-5 py-4 text-base tabular-nums", p.featured ? "bg-ink text-bg" : "text-ink")}>{value(p)}</td>
              ))}
            </tr>
          ))}
          <tr>
            <td />
            {PLANS.map((p) => (
              <td key={p.key} className={cn("px-5 pb-6 pt-2", p.featured && "rounded-b-2xl bg-ink")}>
                <Button asChild variant={p.featured ? "primary" : "secondary"} className="w-full">
                  <Link href={`/demo?plan=${p.key}`}>Book a demo</Link>
                </Button>
              </td>
            ))}
          </tr>
        </tbody>
      </table>
    </div>
  );
}

export const FAQS = [
  { q: "Does it sound like a robot?", a: "No. It speaks in a natural voice, waits for the caller to finish and keeps its answers short." },
  { q: "Which languages does it speak?", a: "English, Hindi and Gujarati. It answers in the language the caller uses." },
  { q: "Can I keep my number?", a: "Yes. Forward your existing number to Avaaz, or take a new one from us." },
  { q: "What happens when someone needs a person?", a: "Avaaz takes a message for a callback. Emergencies go straight to the phone you choose." },
  { q: "Is my customers' data safe?", a: "Recordings are encrypted, every look at them is logged, and old data is deleted on the schedule you set." },
];

export function Faq() {
  return (
    <div className="divide-y divide-border border-y border-border">
      {FAQS.map((f) => (
        <details key={f.q} className="group py-6 [&_summary::-webkit-details-marker]:hidden">
          <summary className="flex cursor-pointer list-none items-center justify-between gap-6 text-lg font-medium text-ink">
            {f.q}
            <span className="relative size-4 shrink-0" aria-hidden>
              <span className="absolute inset-x-0 top-1/2 h-[1.5px] -translate-y-1/2 bg-ink" />
              <span className="absolute inset-y-0 left-1/2 w-[1.5px] -translate-x-1/2 bg-ink transition-transform duration-300 group-open:scale-y-0" />
            </span>
          </summary>
          <p className="mt-3 max-w-2xl text-md leading-relaxed text-ink-3">{f.a}</p>
        </details>
      ))}
    </div>
  );
}

/** The closing ask, on Voice Orange with Signal Black (the guide's "on orange" version). */
export function CtaBand({ title = "Your phone is ringing somewhere right now.", sub }: { title?: string; sub?: string }) {
  return (
    <section className="bg-accent text-accent-ink">
      <Container className="grid gap-8 py-20 lg:grid-cols-[1.4fr_1fr] lg:items-end lg:py-28">
        <h2 className="font-display text-[clamp(2.25rem,5vw,4rem)]">{title}</h2>
        <div className="grid gap-5 lg:justify-items-end">
          <p className="max-w-sm text-lg lg:text-right">{sub ?? "Book a 20-minute demo and hear Avaaz answer for your business."}</p>
          <Button asChild size="lg" className="border-ink bg-ink text-bg hover:border-ink hover:bg-ink/85">
            <Link href="/demo">Book a demo</Link>
          </Button>
        </div>
      </Container>
    </section>
  );
}
