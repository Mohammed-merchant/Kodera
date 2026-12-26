import Link from "next/link";

import { BRAND } from "@/content/brand";
import { INDUSTRIES } from "@/content/industries";

import { Logo } from "./nav";

export function MarketingFooter() {
  const cols = [
    { title: "Product", links: [["How it works", "/#how"], ["Features", "/#features"], ["Pricing", "/pricing"], ["Book a demo", "/demo"]] },
    { title: "Industries", links: INDUSTRIES.slice(0, 6).map((i) => [i.name, `/industries/${i.slug}`]) },
    { title: "Company", links: [["Contact", "/contact"], ["Privacy", "/privacy"], ["Terms", "/terms"], ["Refunds & cancellation", "/refund"], ["Sign in", "/login"]] },
  ];
  return (
    <footer className="border-t border-border bg-surface">
      <div className="mx-auto grid max-w-[1200px] gap-10 px-5 py-14 lg:grid-cols-[1.4fr_repeat(3,1fr)] lg:px-8">
        <div className="grid content-start gap-4">
          <Logo />
          <p className="max-w-xs text-base text-ink-3">{BRAND.tagline} For clinics, salons, restaurants, real estate and every business with a phone.</p>
        </div>
        {cols.map((c) => (
          <div key={c.title} className="grid content-start gap-3">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-ink-3">{c.title}</h2>
            <ul className="grid gap-2">
              {c.links.map(([label, href]) => (
                <li key={href}><Link href={href} className="text-base text-ink-2 transition-colors hover:text-ink">{label}</Link></li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      <div className="mx-auto flex max-w-[1200px] flex-wrap items-center justify-between gap-2 border-t border-border px-5 py-6 text-sm text-ink-3 lg:px-8">
        <span>© {BRAND.year} {BRAND.name}. All rights reserved.</span>
        <span>Encrypted recordings · two-step sign-in · access log</span>
      </div>
    </footer>
  );
}
