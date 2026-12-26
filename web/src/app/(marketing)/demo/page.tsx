import { CalendarCheck2, Mic, Settings2 } from "lucide-react";
import type { Metadata } from "next";
import { Suspense } from "react";

import { DemoForm } from "@/components/marketing/demo-form";
import { MarketingMotion } from "@/components/marketing/motion";
import { Container, Eyebrow } from "@/components/marketing/sections";
import { BRAND } from "@/content/brand";

export const metadata: Metadata = {
  title: "Book a free demo",
  description: `Hear ${BRAND.name} answer a call for your business. Free 20-minute demo.`,
};

export default function DemoPage() {
  return (
    <MarketingMotion>
    <section className="relative pb-24 pt-28 lg:pt-36">
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[520px] bg-[radial-gradient(50%_50%_at_20%_10%,var(--accent-soft),transparent_70%)]" aria-hidden />
      <Container className="relative grid items-start gap-12 lg:grid-cols-[1fr_1.1fr]">
        <div className="grid content-start justify-items-start gap-7 lg:sticky lg:top-28">
          <div data-reveal><Eyebrow>Free demo</Eyebrow></div>
          <h1 data-split data-split-now className="font-display text-[clamp(2.6rem,5vw,4.2rem)] leading-[1.02] tracking-tight text-ink">Hear it answer for your business.</h1>
          <p data-reveal className="max-w-md text-md text-ink-2 lg:text-lg">In 20 minutes we set up an agent with your business details and you call it yourself.</p>
          <ul className="grid gap-4">
            {[[Settings2, "Set up with your details", "Your services, hours and prices, in the agent."], [Mic, "Call it live", "Ask it what your customers ask."], [CalendarCheck2, "See the dashboard", "Bookings, recordings and summaries as they happen."]].map(([Icon, t, b]) => {
              const I = Icon as typeof Mic;
              return (
                <li key={t as string} data-reveal className="flex gap-4">
                  <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent-text"><I className="size-5" aria-hidden /></span>
                  <span className="grid gap-0.5"><span className="text-md font-semibold text-ink">{t as string}</span><span className="text-base text-ink-3">{b as string}</span></span>
                </li>
              );
            })}
          </ul>
        </div>
        <div data-reveal>
          <Suspense><DemoForm /></Suspense>
        </div>
      </Container>
    </section>
    </MarketingMotion>
  );
}
