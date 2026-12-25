import { Check } from "lucide-react";
import type { Metadata } from "next";
import { Suspense } from "react";

import { CheckoutForm } from "@/components/marketing/checkout-form";
import { MarketingMotion } from "@/components/marketing/motion";
import { Container, Eyebrow } from "@/components/marketing/sections";
import { BRAND } from "@/content/brand";

export const metadata: Metadata = { title: "Start your plan", description: `Buy a ${BRAND.name} plan and go live today.` };

const NEXT = [
  "Pay securely with UPI, card or netbanking",
  "Set your password from the link we send",
  "Fill in your business details in the dashboard",
  "We connect your number and the agent starts answering",
];

export default function CheckoutPage() {
  return (
    <MarketingMotion>
      <section className="relative pb-24 pt-28 lg:pt-36">
        <div className="pointer-events-none absolute inset-x-0 top-0 h-[520px] bg-[radial-gradient(50%_50%_at_20%_10%,var(--accent-soft),transparent_70%)]" aria-hidden />
        <Container className="relative grid items-start gap-12 lg:grid-cols-[1fr_1.15fr]">
          <div className="grid content-start justify-items-start gap-7 lg:sticky lg:top-28">
            <div data-reveal><Eyebrow>Start today</Eyebrow></div>
            <h1 data-split data-split-now className="font-display text-[clamp(2.6rem,5vw,4.2rem)] leading-[1.02] tracking-tight text-ink">Your AI receptionist, live today.</h1>
            <ol className="grid gap-3">
              {NEXT.map((t, i) => (
                <li key={t} data-reveal className="flex items-center gap-3 text-md text-ink-2">
                  <span className="grid size-7 shrink-0 place-items-center rounded-full bg-accent-soft font-mono text-sm text-accent-text">{i + 1}</span>{t}
                </li>
              ))}
            </ol>
            <p data-reveal className="flex items-center gap-2 text-base text-ink-3"><Check className="size-4 text-ok" aria-hidden />Every feature included. Cancel any time.</p>
          </div>
          <div data-reveal><Suspense><CheckoutForm /></Suspense></div>
        </Container>
      </section>
    </MarketingMotion>
  );
}
