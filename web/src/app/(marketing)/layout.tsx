import type { Metadata } from "next";
import { Poppins } from "next/font/google";

import { MarketingFooter } from "@/components/marketing/footer";
import { MarketingNav } from "@/components/marketing/nav";
import { BRAND } from "@/content/brand";

// The public website. Unlike the dashboards it is meant to be found: indexed, with its own
// title. The dashboards keep noindex from the root layout.
export const metadata: Metadata = {
  metadataBase: new URL(BRAND.url),
  // absolute: not run through the dashboards' "· Kodera" template of the root layout.
  title: { absolute: `${BRAND.name}: ${BRAND.tagline}`, template: `%s · ${BRAND.name}` },
  description: BRAND.description,
  robots: { index: true, follow: true },
  openGraph: { siteName: BRAND.name, type: "website", title: `${BRAND.name}: ${BRAND.tagline}`, description: BRAND.description },
  twitter: { card: "summary_large_image", title: BRAND.name, description: BRAND.description },
};

// The brand font (Medium for headings, Regular for text), only on the website.
const poppins = Poppins({ weight: ["400", "500", "600"], subsets: ["latin"], variable: "--font-poppins" });

export default function MarketingLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className={`brand-avaaz ${poppins.variable} min-h-screen bg-bg font-sans text-ink [font-kerning:normal]`}>
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-md focus:bg-surface focus:px-3 focus:py-2">Skip to content</a>
      <MarketingNav />
      {/* Each page wraps itself in MarketingMotion: its animations then start only once that
          page is hydrated (the layout hydrates separately, earlier). */}
      <main id="main" className="overflow-x-clip">{children}</main>
      <MarketingFooter />
    </div>
  );
}
