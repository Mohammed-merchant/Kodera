import { Mail, MapPin, Phone } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { MarketingMotion } from "@/components/marketing/motion";
import { Container, SectionHead } from "@/components/marketing/sections";
import { Button } from "@/components/ui/button";
import { BRAND } from "@/content/brand";

export const metadata: Metadata = { title: "Contact" };

export default function ContactPage() {
  const rows = [
    [Mail, "E-mail", BRAND.salesEmail, `mailto:${BRAND.salesEmail}`],
    ...(BRAND.phone ? [[Phone, "Phone", BRAND.phone, `tel:${BRAND.phone.replace(/\s/g, "")}`]] : []),
    ...(BRAND.address ? [[MapPin, "Address", BRAND.address, ""]] : []),
  ] as [typeof Mail, string, string, string][];
  return (
    <MarketingMotion>
      <section className="pb-24 pt-32 lg:pt-40">
        <Container className="grid max-w-3xl gap-10">
          <SectionHead eyebrow="Contact" title="Talk to us." sub="Questions about plans, setup or your account. We reply within one working day." />
          <ul className="grid gap-3">
            {rows.map(([Icon, label, value, href]) => (
              <li key={label} data-reveal className="flex items-start gap-4 rounded-2xl border border-border bg-surface p-5">
                <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent-text"><Icon className="size-5" aria-hidden /></span>
                <span className="grid gap-0.5"><span className="text-sm text-ink-3">{label}</span>
                  {href ? <a href={href} className="text-md font-medium text-ink hover:text-accent-text">{value}</a> : <span className="text-md text-ink">{value}</span>}
                </span>
              </li>
            ))}
          </ul>
          {BRAND.legalName && <p data-reveal className="text-base text-ink-3">{BRAND.name} is a service of {BRAND.legalName}.</p>}
          <div data-reveal className="flex flex-wrap gap-3">
            <Button asChild variant="primary" size="lg"><Link href="/demo">Book a free demo</Link></Button>
            <Button asChild size="lg"><Link href="/pricing">See pricing</Link></Button>
          </div>
        </Container>
      </section>
    </MarketingMotion>
  );
}
