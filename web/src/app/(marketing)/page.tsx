import Link from "next/link";

import { MarketingMotion } from "@/components/marketing/motion";
import { Container, CtaBand, Faq, FAQS, PricingTable, SectionHead } from "@/components/marketing/sections";
import { DashboardVisual } from "@/components/marketing/visuals";
import { VoiceWave } from "@/components/marketing/voice-wave";
import { Button } from "@/components/ui/button";
import { INDUSTRIES } from "@/content/industries";

const JOBS = [
  { title: "Answers and books", body: "Picks up on the first ring, finds a free time in your calendar and books it." },
  { title: "Calls people back", body: "Reminds customers before appointments and works through call lists you upload." },
  { title: "Tells you what happened", body: "Every call is recorded, written out and summed up in your dashboard." },
];

const START = [
  { title: "Describe your business", body: "Your services, opening hours and prices, in plain words." },
  { title: "Forward your number", body: "Keep the number your customers already know." },
  { title: "Let it answer", body: "Check the first calls in your dashboard and adjust anything." },
];

export default function HomePage() {
  const faqLd = {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    mainEntity: FAQS.map((f) => ({ "@type": "Question", name: f.q, acceptedAnswer: { "@type": "Answer", text: f.a } })),
  };
  return (
    <MarketingMotion>
      {/* Hero: Signal Black, the headline, and the live voice wave */}
      <section className="bg-[#0b0b0d] pb-14 pt-32 text-[#fff8f2] lg:pt-40">
        <Container className="grid gap-10">
          <div className="grid items-end gap-8 lg:grid-cols-[1.25fr_1fr] lg:gap-16">
            <h1 data-split-now className="font-display text-[clamp(3.25rem,8vw,7rem)] leading-[1.02]">Every call, answered.</h1>
            <div className="grid gap-7 lg:pb-3">
            <p className="text-lg leading-relaxed text-[#c9beb4]">
              Avaaz is the AI receptionist that picks up, books the appointment and tells you how the call went. Day and night, in English, Hindi and Gujarati.
            </p>
            <div className="flex flex-wrap gap-3">
              <Button asChild size="lg" variant="primary"><Link href="/demo">Book a demo</Link></Button>
              <Button asChild size="lg" className="border-[#fff8f2]/25 bg-transparent text-[#fff8f2] hover:border-[#fff8f2]/50 hover:bg-[#fff8f2]/5">
                <Link href="/pricing">See pricing</Link>
              </Button>
            </div>
            </div>
          </div>
          <VoiceWave />
        </Container>
      </section>

      {/* What it does */}
      <section className="py-24 lg:py-32">
        <Container className="grid gap-16">
          <p className="max-w-4xl text-[clamp(1.6rem,3vw,2.4rem)] font-medium leading-snug tracking-tight text-ink">
            When you can&rsquo;t pick up, your customer calls someone else. Avaaz picks up for you, every time.
          </p>
          <div className="grid gap-10 md:grid-cols-3">
            {JOBS.map((j) => (
              <div key={j.title} className="grid content-start gap-3 border-t-2 border-ink pt-5">
                <h3 className="text-xl font-medium text-ink">{j.title}</h3>
                <p className="text-md leading-relaxed text-ink-3">{j.body}</p>
              </div>
            ))}
          </div>
        </Container>
      </section>

      {/* The product */}
      <section className="bg-surface-2 py-24 lg:py-32">
        <Container className="grid items-center gap-14 lg:grid-cols-[0.9fr_1.1fr]">
          <div className="grid gap-5">
            <SectionHead title="See every call without listening to every call." />
            <p className="max-w-md text-lg leading-relaxed text-ink-3">Your dashboard shows who called, what they wanted and what Avaaz did about it. Open any call to hear it.</p>
          </div>
          <DashboardVisual still />
        </Container>
      </section>

      {/* Getting started: a real sequence */}
      <section className="py-24 lg:py-32">
        <Container className="grid gap-14">
          <SectionHead title="Up and running in an afternoon." />
          <ol className="grid gap-10 md:grid-cols-3">
            {START.map((s, i) => (
              <li key={s.title} className="grid content-start gap-3">
                <span className="flex items-center gap-3">
                  <span className="grid size-9 place-items-center rounded-full bg-ink text-sm font-medium text-bg">{i + 1}</span>
                  {i < START.length - 1 && <span className="hidden h-px flex-1 bg-border-strong md:block" aria-hidden />}
                </span>
                <h3 className="text-xl font-medium text-ink">{s.title}</h3>
                <p className="text-md leading-relaxed text-ink-3">{s.body}</p>
              </li>
            ))}
          </ol>
        </Container>
      </section>

      {/* Industries: a plain list */}
      <section className="bg-surface-2 py-24 lg:py-32">
        <Container className="grid gap-12 lg:grid-cols-[0.8fr_1.2fr]">
          <SectionHead title="Made for businesses that live on the phone." />
          <ul className="grid border-t border-border sm:grid-cols-2 sm:gap-x-10">
            {INDUSTRIES.map((i) => (
              <li key={i.slug} className="border-b border-border">
                <Link href={`/industries/${i.slug}`} className="group flex items-center justify-between gap-4 py-5">
                  <span className="text-lg font-medium text-ink underline-offset-4 group-hover:underline">{i.name}</span>
                  <span className="text-lg text-ink-3 transition-transform group-hover:translate-x-1" aria-hidden>›</span>
                </Link>
              </li>
            ))}
          </ul>
        </Container>
      </section>

      {/* Pricing */}
      <section className="py-24 lg:py-32">
        <Container className="grid gap-14">
          <SectionHead title="Pay for minutes, not for features." sub="Every plan answers, books, reminds and records. Bigger plans take more calls at once." />
          <PricingTable />
        </Container>
      </section>

      {/* Questions */}
      <section className="pb-24 lg:pb-32">
        <Container className="grid gap-10 lg:grid-cols-[0.8fr_1.2fr]">
          <SectionHead title="Questions people ask first." />
          <Faq />
        </Container>
      </section>

      <CtaBand />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(faqLd) }} />
    </MarketingMotion>
  );
}
