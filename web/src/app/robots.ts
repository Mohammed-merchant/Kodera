import type { MetadataRoute } from "next";

import { BRAND } from "@/content/brand";

// The website is public; the dashboards and the API are not for search engines.
export default function robots(): MetadataRoute.Robots {
  return {
    rules: { userAgent: "*", allow: "/", disallow: ["/admin", "/app", "/api", "/login", "/invite", "/reset-password", "/forgot-password"] },
    sitemap: `${BRAND.url}/sitemap.xml`,
  };
}
