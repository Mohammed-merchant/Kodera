import { ArrowRight, Check, X } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { MarketingMotion } from "@/components/marketing/motion";
import { LiveCall } from "@/components/marketing/live-call";
import { Container, CtaBand, Eyebrow, SectionHead } from "@/components/marketing/sections";
import { Button } from "@/components/ui/button";
import { BRAND } from "@/content/brand";
import { INDUSTRIES, industryBySlug } from "@/content/industries";

export function generateStaticParams() {
  return INDUSTRIES.map((i) => ({ slug: i.slug }));
}

export async function generateMetadata({ params }: PageProps<"/industries/[slug]">): Promise<Metadata> {
  const i = industryBySlug((await params).slug);
  if (!i) return {};
  return { title: `AI receptionist for ${i.name.toLowerCase()}`, description: `${i.headline} ${i.sub}` };
}

export default async function IndustryPage({ params }: PageProps<"/industries/[slug]">) {
  const i = industryBySlug((await params).slug);
  if (!i) notFound();
  const others = INDUSTRIES.filter((x) => x.slug !== i.slug).slice(0, 4);
  return (
    <MarketingMotion>
      <section className="relative pb-16 pt-28 lg:pb-24 lg:pt-36">
        <div className="pointer-events-none absolute inset-x-0 top-0 h-[560px] bg-[radial-gradient(55%_50%_at_75%_15%,var(--accent-soft),transparent_70%)]" aria-hidden />
        <Container className="relative grid items-center gap-14 lg:grid-cols-[1.1fr_1fr]">
          <div className="grid justify-items-start gap-7">
            <div data-reveal><Eyebrow>{i.name}</Eyebrow></div>
            <h1 data-split data-split-now className="font-display text-[clamp(2.6rem,5.6vw,4.6rem)] leading-[1.02] tracking-tight text-ink">{i.headline}</h1>
            <p data-reveal className="max-w-xl text-md text-ink-2 lg:text-lg">{i.sub}</p>
            <div data-reveal className="flex flex-wrap gap-3">
              <Button asChild size="lg" variant="primary"><Link href={`/demo?industry=${i.form}`}>Book a free demo <ArrowRight /></Link></Button>
              <Button asChild size="lg"><Link href="/pricing">See pricing</Link></Button>
            </div>
          </div>
          <div data-reveal><LiveCall calls={[{ label: i.name, business: `${i.name}: an example call`, turns: i.call }]} /></div>
        </Container>
      </section>

      <section className="border-t border-border bg-surface-2 py-20 lg:py-28">
        <Container className="grid gap-12 lg:grid-cols-2">
          <div className="grid content-start gap-6">
            <SectionHead eyebrow="Today" title="Sound familiar?" />
            <ul className="grid gap-3">
              {i.pains.map((p) => (
                <li key={p} data-reveal className="flex gap-3 rounded-xl border border-border bg-surface p-4 text-md text-ink-2">
                  <X className="mt-1 size-4 shrink-0 text-err" aria-hidden />{p}
                </li>
              ))}
            </ul>
          </div>
          <div className="grid content-start gap-6">
            <SectionHead eyebrow={`With ${BRAND.name}`} title="What your agent does." />
            <ul className="grid gap-3 sm:grid-cols-2">
              {i.jobs.map((j) => (
                <li key={j.title} data-reveal className="grid gap-2 rounded-xl border border-border bg-surface p-5">
                  <span className="flex items-center gap-2 text-md font-semibold text-ink"><Check className="size-4 text-ok" aria-hidden />{j.title}</span>
                  <span className="text-base text-ink-2">{j.body}</span>
                </li>
              ))}
            </ul>
          </div>
        </Container>
      </section>

      <section className="py-20 lg:py-24">
        <Container className="grid gap-10">
          <SectionHead eyebrow="Also for" title="Other businesses we answer for." />
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {others.map((o) => (
              <Link key={o.slug} href={`/industries/${o.slug}`} data-reveal className="group grid gap-3 rounded-2xl border border-border bg-surface p-6 transition-colors hover:border-ink">
                <o.icon className="size-5 text-accent-text" aria-hidden />
                <span className="text-md font-semibold text-ink">{o.name}</span>
                <span className="text-sm text-ink-3">{o.short}</span>
              </Link>
            ))}
          </div>
        </Container>
      </section>
      <CtaBand title="Never miss another customer call." />
    </MarketingMotion>
  );
}
