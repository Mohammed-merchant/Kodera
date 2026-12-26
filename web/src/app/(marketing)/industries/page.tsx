import { ArrowRight } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { MarketingMotion } from "@/components/marketing/motion";
import { Container, CtaBand, SectionHead } from "@/components/marketing/sections";
import { BRAND } from "@/content/brand";
import { INDUSTRIES } from "@/content/industries";

export const metadata: Metadata = {
  title: "Industries",
  description: `${BRAND.name} answers the phone for clinics, real estate, restaurants, salons, auto service, law firms, hotels and schools.`,
};

export default function IndustriesPage() {
  return (
    <MarketingMotion>
      <section className="pb-16 pt-32 lg:pt-40">
        <Container className="grid gap-14">
          <SectionHead eyebrow="Industries" title="One agent. Shaped for your business."
            sub="Describe your services, hours and prices in plain words: the agent answers with them. Here is how it works for different businesses." />
          <div className="grid gap-4 md:grid-cols-2">
            {INDUSTRIES.map((i) => (
              <Link key={i.slug} href={`/industries/${i.slug}`} data-reveal
                className="group grid gap-4 rounded-2xl border border-border bg-surface p-7 transition-[border-color,transform] duration-300 hover:-translate-y-1 hover:border-ink">
                <div className="flex items-center gap-3">
                  <span className="grid size-11 place-items-center rounded-xl bg-accent-soft text-accent-text"><i.icon className="size-5" aria-hidden /></span>
                  <h2 className="text-lg font-semibold text-ink">{i.name}</h2>
                </div>
                <p className="text-md text-ink-2">{i.headline}</p>
                <p className="text-base text-ink-3">{i.short}</p>
                <span className="flex items-center gap-1 text-sm font-medium text-accent-text">See how it works <ArrowRight className="size-3.5 transition-transform group-hover:translate-x-1" /></span>
              </Link>
            ))}
          </div>
          <p data-reveal className="text-center text-md text-ink-2">
            Don&rsquo;t see your industry? The agent works for any business that answers the phone.{" "}
            <Link href="/demo" className="font-medium text-accent-text underline-offset-4 hover:underline">Tell us about yours</Link>.
          </p>
        </Container>
      </section>
      <CtaBand />
    </MarketingMotion>
  );
}
