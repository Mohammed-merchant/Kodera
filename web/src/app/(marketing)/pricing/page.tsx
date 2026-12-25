import type { Metadata } from "next";

import { MarketingMotion } from "@/components/marketing/motion";
import { Container, CtaBand, Faq, PricingCards, SectionHead } from "@/components/marketing/sections";
import { BRAND } from "@/content/brand";

export const metadata: Metadata = {
  title: "Pricing",
  description: `${BRAND.name} plans from ₹4,999 a month. Every feature included, start with a free trial of 100 minutes.`,
};

const INCLUDED = [
  "Answers 24/7 in English, Hindi and Gujarati", "Appointment booking and reminder calls", "Messages, leads and callbacks",
  "Urgent calls to your phone", "Recordings, transcripts and AI summaries", "Analytics and busy-hour reports",
  "E-mail alerts and webhooks", "Team roles, two-step sign-in, access log", "Encryption and automatic data deletion",
];

export default function PricingPage() {
  return (
    <MarketingMotion>
      <section className="pb-16 pt-32 lg:pt-40">
        <Container className="grid gap-14">
          <SectionHead center eyebrow="Pricing" title="Pay for minutes, not for people."
            sub="Every plan has every feature. Start with a free trial of 100 minutes, then pick the plan that fits your calls. Prices exclude GST." />
          <PricingCards />
          <div data-reveal className="grid gap-6 rounded-2xl border border-border bg-surface p-8">
            <h2 className="text-lg font-semibold text-ink">Included in every plan</h2>
            <ul className="grid gap-x-8 gap-y-3 sm:grid-cols-2 lg:grid-cols-3">
              {INCLUDED.map((x) => <li key={x} className="flex gap-2.5 text-base text-ink-2"><span className="mt-2 size-1.5 shrink-0 rounded-full bg-accent" aria-hidden />{x}</li>)}
            </ul>
          </div>
        </Container>
      </section>
      <section className="border-t border-border bg-surface-2 py-20">
        <Container className="grid gap-12"><SectionHead center title="Questions about plans" /><Faq /></Container>
      </section>
      <CtaBand />
    </MarketingMotion>
  );
}
