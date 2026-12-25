import { ArrowRight, BellRing, CalendarCheck2, Headphones, Languages, LineChart, Lock, MessageSquareText, PhoneForwarded, ShieldCheck, Sparkles, Webhook } from "lucide-react";
import Link from "next/link";

import { MarketingMotion } from "@/components/marketing/motion";
import { LiveCall, type DemoCall } from "@/components/marketing/live-call";
import { IndustryMarquee } from "@/components/marketing/marquee";
import { Container, CtaBand, Eyebrow, Faq, FAQS, PricingCards, SectionHead } from "@/components/marketing/sections";
import { Steps, type Step } from "@/components/marketing/steps";
import { Button } from "@/components/ui/button";
import { BRAND } from "@/content/brand";
import { INDUSTRIES, industryBySlug } from "@/content/industries";

const HERO_CALLS: DemoCall[] = (
  [["salons", "Glow Salon"], ["restaurants", "Spice Route"], ["clinics", "City Care Clinic"], ["real-estate", "Skyline Homes"]] as const
).map(([slug, business]) => {
  const i = industryBySlug(slug)!;
  return { label: i.name, business, turns: i.call };
});

const FEATURES = [
  { icon: Headphones, title: "Sounds like your best receptionist", body: "A natural voice that listens, waits its turn and answers in short, clear sentences.", wide: true },
  { icon: CalendarCheck2, title: "Books appointments", body: "Offers real free times from your schedule and books them. No double bookings." },
  { icon: BellRing, title: "Reminder calls", body: "Calls each customer before their appointment to confirm, cancel or move it." },
  { icon: Languages, title: "English, Hindi, Gujarati", body: "Replies in the language your caller speaks." },
  { icon: MessageSquareText, title: "Messages and leads", body: "Takes messages, qualifies leads and notes who wants a callback." },
  { icon: PhoneForwarded, title: "Urgent calls, straight through", body: "Emergencies move to the phone number you choose, at once." },
  { icon: Webhook, title: "Fits your tools", body: "E-mail alerts and webhooks send every booking and lead where you work." },
  // 3 wide + 6 single cards = three full rows of four on large screens.
  { icon: LineChart, title: "A dashboard for every call", body: "Recordings, transcripts, AI summaries, outcomes and busy hours, live.", wide: true },
  { icon: ShieldCheck, title: "Private by design", body: "Encryption, two-step sign-in, an access log and automatic deletion of old data.", wide: true },
];

function MiniField({ label, value }: { label: string; value: string }) {
  return (
    <div className="grid gap-1">
      <span className="text-xs text-ink-3">{label}</span>
      <span className="rounded-md border border-border bg-surface-2 px-3 py-2 text-sm text-ink">{value}</span>
    </div>
  );
}

const STEPS: Step[] = [
  {
    title: "Tell it about your business",
    body: "Write your services, hours, prices and rules in plain words, or pick a template for your industry. Try it in the dashboard before it takes a single call.",
    visual: (
      <div className="grid w-full max-w-sm gap-3 rounded-xl border border-border bg-surface p-5 text-left">
        <div className="flex items-center gap-2 text-sm font-medium text-ink"><Sparkles className="size-4 text-accent-text" />Agent settings</div>
        <MiniField label="Business" value="Glow Salon, Bandra" />
        <MiniField label="Open" value="Tue–Sun, 10 AM – 8 PM" />
        <MiniField label="Instructions" value="Offer the Sunday combo; ask for the stylist's name." />
      </div>
    ),
  },
  {
    title: "Connect your number",
    body: "Forward your existing business number, or take a new local number. Calls reach your agent within seconds, day and night.",
    visual: (
      <div className="grid w-full max-w-sm justify-items-center gap-4 rounded-xl border border-border bg-surface p-6 text-center">
        <span className="grid size-14 place-items-center rounded-full bg-accent-soft text-accent-text"><PhoneForwarded className="size-6" /></span>
        <div className="font-mono text-lg text-ink">+91 80 4123 7702</div>
        <span className="rounded-full bg-ok-soft px-3 py-1 text-xs font-medium text-ok">Connected · answering</span>
      </div>
    ),
  },
  {
    title: "It answers, books and reports",
    body: "Every call is answered, recorded and summarised. Bookings, leads and messages land in your dashboard, and your team gets an alert.",
    visual: (
      <div className="grid w-full max-w-sm gap-2 rounded-xl border border-border bg-surface p-4 text-left">
        {[["Priya S.", "Booked · Sun 3 PM", "ok"], ["Rahul M.", "Lead · 2 BHK, Powai", "info"], ["Kapoor", "Table for 6 · Fri 8 PM", "ok"], ["Unknown", "Message for the manager", "warn"]].map(([n, t, tone]) => (
          <div key={n} className="flex items-center justify-between gap-3 rounded-lg bg-surface-2 px-3 py-2.5">
            <span className="text-sm font-medium text-ink">{n}</span>
            <span className={tone === "ok" ? "text-xs text-ok" : tone === "info" ? "text-xs text-info" : "text-xs text-warn"}>{t}</span>
          </div>
        ))}
      </div>
    ),
  },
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
      <section className="relative pb-16 pt-28 lg:pb-24 lg:pt-36">
        <div className="pointer-events-none absolute inset-x-0 top-0 -z-0 h-[640px] bg-[radial-gradient(60%_50%_at_70%_20%,var(--accent-soft),transparent_70%)]" aria-hidden />
        <Container className="relative grid items-center gap-14 lg:grid-cols-[1.15fr_1fr]">
          <div className="grid justify-items-start gap-7">
            <div data-reveal><Eyebrow>AI receptionist for every business</Eyebrow></div>
            <h1 data-split data-split-now className="font-display text-[clamp(2.9rem,6.6vw,5.4rem)] leading-[0.98] tracking-tight text-ink">
              Every call answered.<br />Every customer <em className="text-accent-text">won.</em>
            </h1>
            <p data-reveal className="max-w-xl text-md text-ink-2 lg:text-lg">{BRAND.description}</p>
            <div data-reveal className="flex flex-wrap gap-3">
              <Button asChild size="lg" variant="primary"><Link href="/demo">Book a free demo <ArrowRight /></Link></Button>
              <Button asChild size="lg"><Link href="#how">See how it works</Link></Button>
            </div>
            <ul data-reveal className="flex flex-wrap gap-x-6 gap-y-2 text-base text-ink-3">
              {["Answers 24/7", "English · Hindi · Gujarati", "Keep your number"].map((t) => (
                <li key={t} className="flex items-center gap-2"><span className="size-1.5 rounded-full bg-ok" aria-hidden />{t}</li>
              ))}
            </ul>
          </div>
          <div data-reveal className="relative">
            <div className="absolute -inset-6 -z-10 rounded-[2rem] border border-border/70 bg-surface-2/60" data-parallax="0.06" aria-hidden />
            <LiveCall calls={HERO_CALLS} />
          </div>
        </Container>
      </section>

      {/* Industries strip */}
      <section className="border-y border-border bg-surface-2 py-8" aria-label="Industries">
        <Container className="grid gap-5">
          <p className="text-center text-sm uppercase tracking-wider text-ink-3">Answers the phone for</p>
          <IndustryMarquee />
        </Container>
      </section>

      {/* Numbers */}
      <section className="py-20 lg:py-28">
        <Container className="grid gap-14">
          <SectionHead center eyebrow="Why it matters" title="A missed call is a customer who calls someone else."
            sub="People rarely leave voicemails. They hang up and dial the next business. Your agent picks up on the first ring, every time." />
          <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-border bg-border lg:grid-cols-4">
            {[["24", "hours a day, including nights"], ["7", "days a week, including holidays"], ["3", "languages on the same line"], ["60", "minutes before: reminder calls"]].map(([n, label]) => (
              <div key={label} data-reveal className="grid gap-2 bg-surface p-7">
                <dt className="order-2 text-base text-ink-3">{label}</dt>
                <dd className="order-1 font-display text-[3.5rem] leading-none text-ink"><span data-count={n}>{n}</span></dd>
              </div>
            ))}
          </dl>
        </Container>
      </section>

      {/* How it works */}
      <section id="how" className="scroll-mt-20 border-t border-border bg-surface-2 py-20 lg:py-28">
        <Container className="grid gap-14">
          <SectionHead eyebrow="How it works" title="Live in an afternoon. Working every hour after." />
          <Steps steps={STEPS} />
        </Container>
      </section>

      {/* Features */}
      <section id="features" className="scroll-mt-20 py-20 lg:py-28">
        <Container className="grid gap-14">
          <SectionHead eyebrow="Features" title="Everything a great front desk does. Without the hold music."
            sub="One agent that answers, books, reminds, qualifies and reports, set up for the way your business works." />
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {FEATURES.map((f) => (
              <article key={f.title} data-reveal
                className={`group grid content-start gap-3 rounded-2xl border border-border bg-surface p-6 transition-[border-color,transform] duration-300 hover:-translate-y-1 hover:border-border-strong ${f.wide ? "lg:col-span-2" : ""}`}>
                <span className="grid size-10 place-items-center rounded-xl bg-accent-soft text-accent-text transition-transform duration-300 group-hover:scale-110"><f.icon className="size-5" aria-hidden /></span>
                <h3 className="text-md font-semibold text-ink">{f.title}</h3>
                <p className="text-base text-ink-2">{f.body}</p>
              </article>
            ))}
          </div>
        </Container>
      </section>

      {/* Industries */}
      <section className="border-t border-border bg-surface-2 py-20 lg:py-28">
        <Container className="grid gap-14">
          <div className="flex flex-wrap items-end justify-between gap-6">
            <SectionHead eyebrow="Industries" title="Made for your kind of business." sub="The same agent, shaped by your words. Pick your industry to see a call." />
            <Button asChild data-reveal><Link href="/industries">All industries <ArrowRight /></Link></Button>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {INDUSTRIES.map((i) => (
              <Link key={i.slug} href={`/industries/${i.slug}`} data-reveal
                className="group grid content-start gap-4 rounded-2xl border border-border bg-surface p-6 transition-[border-color,transform] duration-300 hover:-translate-y-1 hover:border-ink">
                <i.icon className="size-6 text-accent-text" aria-hidden />
                <h3 className="text-md font-semibold text-ink">{i.name}</h3>
                <p className="text-base text-ink-2">{i.short}</p>
                <span className="mt-auto flex items-center gap-1 text-sm font-medium text-ink-3 transition-colors group-hover:text-accent-text">See a call <ArrowRight className="size-3.5 transition-transform group-hover:translate-x-1" /></span>
              </Link>
            ))}
          </div>
        </Container>
      </section>

      {/* Security */}
      <section className="py-20 lg:py-28">
        <Container className="grid items-center gap-12 lg:grid-cols-2">
          <SectionHead eyebrow="Security" title="Your customers' calls stay private."
            sub="Built to HIPAA standards from day one, so even hospitals can trust it with patient calls." />
          <ul className="grid gap-3 sm:grid-cols-2">
            {[["Encrypted at rest", "Recordings, backups and keys, AES-256."], ["Two-step sign-in", "Authenticator codes for every user."], ["Access log", "Who opened which call or recording, and when."], ["You decide how long", "Automatic deletion after the period you choose."], ["Roles and permissions", "Owners, managers and viewers see only what they should."], ["Auto sign-out", "Idle dashboards sign out after 15 minutes."]].map(([t, b]) => (
              <li key={t} data-reveal className="flex gap-3 rounded-xl border border-border bg-surface p-4">
                <Lock className="mt-0.5 size-4 shrink-0 text-accent-text" aria-hidden />
                <span className="grid gap-0.5"><span className="text-base font-medium text-ink">{t}</span><span className="text-sm text-ink-3">{b}</span></span>
              </li>
            ))}
          </ul>
        </Container>
      </section>

      {/* Pricing */}
      <section className="border-t border-border bg-surface-2 py-20 lg:py-28">
        <Container className="grid gap-14">
          <SectionHead center eyebrow="Pricing" title="Simple monthly plans. Every feature included." sub="Start with a free trial of 100 minutes. Change plans any time." />
          <PricingCards />
        </Container>
      </section>

      {/* FAQ */}
      <section id="faq" className="scroll-mt-20 py-20 lg:py-28">
        <Container className="grid gap-12">
          <SectionHead center eyebrow="FAQ" title="Questions, answered." />
          <Faq />
        </Container>
      </section>

      <CtaBand />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(faqLd) }} />
    </MarketingMotion>
  );
}
