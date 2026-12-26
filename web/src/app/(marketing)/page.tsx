import { ArrowRight, Check, Languages, PhoneForwarded, Plug, Settings2, Sparkles } from "lucide-react";
import Link from "next/link";

import { IndustryMarquee } from "@/components/marketing/marquee";
import { MarketingMotion } from "@/components/marketing/motion";
import { Container, CtaBand, Eyebrow, Faq, FAQS, PricingCards, SectionHead } from "@/components/marketing/sections";
import { CalendarVisual, CampaignVisual, DashboardVisual, HeroPhone, SecurityVisual } from "@/components/marketing/visuals";
import { Button } from "@/components/ui/button";
import { INDUSTRIES } from "@/content/industries";

// Short words, big pictures: each feature is one product picture, a headline and three points.
const FEATURES = [
  { eyebrow: "Answer & book", title: "Books appointments while you work.", points: ["Answers every call on the first ring", "Offers real free times", "No double bookings"], visual: <CalendarVisual /> },
  { eyebrow: "Call out", title: "Calls your customers for you.", points: ["Upload a list: Excel or CSV", "Reminders 1 hour before", "Respects do-not-call and quiet hours"], visual: <CampaignVisual /> },
  { eyebrow: "See everything", title: "Every call, in one dashboard.", points: ["Recordings and transcripts", "AI summary of each call", "Bookings, leads and messages"], visual: <DashboardVisual /> },
  { eyebrow: "Private", title: "Built to HIPAA standards.", points: ["Encrypted recordings", "Two-step sign-in", "You choose how long data is kept"], visual: <SecurityVisual /> },
];

const STEPS = [
  { icon: Settings2, title: "Describe your business", body: "Services, hours, prices." },
  { icon: PhoneForwarded, title: "Forward your number", body: "Keep the number you have." },
  { icon: Sparkles, title: "It answers. You relax.", body: "Bookings land in your dashboard." },
];

export default function HomePage() {
  const faqLd = {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    mainEntity: FAQS.map((f) => ({ "@type": "Question", name: f.q, acceptedAnswer: { "@type": "Answer", text: f.a } })),
  };
  return (
    <MarketingMotion>
      {/* Hero */}
      <section className="relative overflow-hidden pb-20 pt-28 lg:pb-28 lg:pt-36">
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(55%_45%_at_75%_30%,var(--accent-soft),transparent_70%)]" aria-hidden />
        <Container className="relative grid items-center gap-16 lg:grid-cols-[1fr_1fr]">
          <div className="grid justify-items-start gap-7">
            <div data-reveal><Eyebrow>AI receptionist · 24/7</Eyebrow></div>
            <h1 data-split data-split-now className="font-display text-[clamp(3rem,7vw,5.75rem)] leading-[0.95] tracking-tight text-ink">
              Never miss<br />a call <em className="text-accent-text">again.</em>
            </h1>
            <p data-reveal className="max-w-md text-lg text-ink-2">Your AI receptionist answers, books and follows up, day and night.</p>
            <div data-reveal className="flex flex-wrap gap-3">
              <Button asChild size="lg" variant="primary"><Link href="/demo">Book a free demo <ArrowRight /></Link></Button>
              <Button asChild size="lg"><Link href="#features">See it work</Link></Button>
            </div>
            <ul data-reveal className="flex flex-wrap gap-x-5 gap-y-2 text-base text-ink-3">
              {["English · Hindi · Gujarati", "Live in a day", "Keep your number"].map((t) => (
                <li key={t} className="flex items-center gap-1.5"><Check className="size-4 text-ok" aria-hidden />{t}</li>
              ))}
            </ul>
          </div>
          <HeroPhone />
        </Container>
      </section>

      {/* Industries */}
      <section className="py-10" aria-label="Industries">
        <Container className="grid gap-5">
          <p className="text-center text-sm uppercase tracking-widest text-ink-3">For every business with a phone</p>
          <IndustryMarquee />
        </Container>
      </section>

      {/* How it works */}
      <section id="how" className="scroll-mt-20 py-24 lg:py-32">
        <Container className="grid gap-14">
          <SectionHead center eyebrow="How it works" title="Live in three steps." />
          <ol className="grid gap-5 md:grid-cols-3">
            {STEPS.map((s, i) => (
              <li key={s.title} data-reveal className="relative grid justify-items-center gap-4 rounded-3xl bg-surface p-8 text-center">
                <span className="absolute left-6 top-5 font-mono text-sm text-ink-3">0{i + 1}</span>
                <span className="grid size-16 place-items-center rounded-2xl bg-accent-soft text-accent-text"><s.icon className="size-7" aria-hidden /></span>
                <h3 className="text-lg font-semibold text-ink">{s.title}</h3>
                <p className="text-md text-ink-3">{s.body}</p>
              </li>
            ))}
          </ol>
        </Container>
      </section>

      {/* Features: picture + three points, alternating sides */}
      <section id="features" className="scroll-mt-20 bg-surface-2 py-24 lg:py-32">
        <Container className="grid gap-24 lg:gap-32">
          {FEATURES.map((f, i) => (
            <div key={f.title} className="grid items-center gap-10 lg:grid-cols-2 lg:gap-20">
              <div className={i % 2 ? "lg:order-2" : ""}>
                <div className="grid max-w-md gap-5">
                  <div data-reveal><Eyebrow>{f.eyebrow}</Eyebrow></div>
                  <h2 data-split className="font-display text-[clamp(2.25rem,4.5vw,3.5rem)] leading-[1.02] tracking-tight text-ink">{f.title}</h2>
                  <ul className="grid gap-3">
                    {f.points.map((p) => (
                      <li key={p} data-reveal className="flex items-center gap-3 text-lg text-ink-2">
                        <span className="grid size-6 shrink-0 place-items-center rounded-full bg-ok-soft text-ok"><Check className="size-3.5" aria-hidden /></span>{p}
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
              <div data-reveal className={i % 2 ? "lg:order-1" : ""}>{f.visual}</div>
            </div>
          ))}
        </Container>
      </section>

      {/* Numbers */}
      <section className="py-24 lg:py-28">
        <Container>
          <dl className="grid grid-cols-2 gap-y-10 lg:grid-cols-4">
            {[["24", "hours a day"], ["7", "days a week"], ["3", "languages"], ["60", "minute reminder calls"]].map(([n, label]) => (
              <div key={label} data-reveal className="grid justify-items-center gap-1 text-center">
                <dd className="font-display text-[clamp(3.5rem,7vw,5.5rem)] leading-none text-ink"><span data-count={n}>{n}</span></dd>
                <dt className="text-md text-ink-3">{label}</dt>
              </div>
            ))}
          </dl>
        </Container>
      </section>

      {/* Industries grid */}
      <section className="bg-surface-2 py-24 lg:py-32">
        <Container className="grid gap-14">
          <SectionHead center eyebrow="Industries" title="Made for your business." />
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            {INDUSTRIES.map((i) => (
              <Link key={i.slug} href={`/industries/${i.slug}`} data-reveal
                className="group grid justify-items-start gap-4 rounded-3xl bg-surface p-6 transition-transform duration-300 hover:-translate-y-1">
                <span className="grid size-12 place-items-center rounded-2xl bg-accent-soft text-accent-text transition-transform duration-300 group-hover:scale-110"><i.icon className="size-6" aria-hidden /></span>
                <span className="text-md font-semibold text-ink">{i.name}</span>
                <span className="flex items-center gap-1 text-sm text-ink-3 group-hover:text-accent-text">See a call <ArrowRight className="size-3.5 transition-transform group-hover:translate-x-1" /></span>
              </Link>
            ))}
          </div>
          <div data-reveal className="flex flex-wrap justify-center gap-x-8 gap-y-3 text-md text-ink-2">
            <span className="flex items-center gap-2"><Languages className="size-5 text-accent-text" />Speaks your customers&rsquo; language</span>
            <span className="flex items-center gap-2"><Plug className="size-5 text-accent-text" />Works with your tools</span>
          </div>
        </Container>
      </section>

      {/* Pricing */}
      <section className="py-24 lg:py-32">
        <Container className="grid gap-14">
          <SectionHead center eyebrow="Pricing" title="Simple monthly plans." sub="Every feature in every plan." />
          <PricingCards />
        </Container>
      </section>

      {/* FAQ */}
      <section id="faq" className="scroll-mt-20 bg-surface-2 py-24 lg:py-32">
        <Container className="grid gap-12">
          <SectionHead center eyebrow="FAQ" title="Questions?" />
          <Faq />
        </Container>
      </section>

      <CtaBand />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(faqLd) }} />
    </MarketingMotion>
  );
}
