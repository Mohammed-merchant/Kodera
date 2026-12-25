import type { MetadataRoute } from "next";

import { BRAND } from "@/content/brand";
import { INDUSTRIES } from "@/content/industries";

export default function sitemap(): MetadataRoute.Sitemap {
  const pages = ["", "/pricing", "/industries", "/demo", "/privacy", "/terms", "/refund", "/contact", "/checkout", ...INDUSTRIES.map((i) => `/industries/${i.slug}`)];
  return pages.map((p) => ({ url: `${BRAND.url}${p}`, changeFrequency: "monthly", priority: p === "" ? 1 : 0.7 }));
}
