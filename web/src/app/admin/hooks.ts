"use client";

import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api/client";

/** All clients (tens, not thousands: one page of 100 is enough for now). */
export function useTenants(q = "") {
  return useQuery({
    queryKey: ["admin", "tenants", q],
    queryFn: () => unwrap(api.GET("/admin/tenants", { params: { query: { q, page_size: 100, sort: "name" } } })),
  });
}

const label = (v: string) => v.replace("_", " ").replace(/^\w/, (c) => c.toUpperCase());
export const INDUSTRIES = ["clinic", "dental", "real_estate", "restaurant", "salon", "education", "hotel",
  "insurance", "ecommerce", "automotive", "legal", "other"].map((v) => ({ value: v, label: label(v) }));
export const PLANS = ["trial", "starter", "growth", "enterprise"].map((v) => ({ value: v, label: label(v) }));
