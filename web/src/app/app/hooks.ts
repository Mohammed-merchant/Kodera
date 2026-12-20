"use client";

import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api/client";

export function useOverview(days: number) {
  return useQuery({
    queryKey: ["tenant", "overview", days],
    queryFn: () => unwrap(api.GET("/tenant/overview", { params: { query: { days } } })),
  });
}

export const OUTCOMES = [
  { value: "booked", label: "Booked" }, { value: "lead", label: "Lead" }, { value: "message", label: "Message" },
  { value: "info", label: "Question" }, { value: "cancelled", label: "Cancelled" }, { value: "silent", label: "Silent" },
];
export const SENTIMENTS = [
  { value: "positive", label: "Positive" }, { value: "neutral", label: "Neutral" }, { value: "negative", label: "Negative" },
];
export const CONTACT_STATUSES = [
  { value: "new", label: "New" }, { value: "contacted", label: "Contacted" },
  { value: "converted", label: "Converted" }, { value: "lost", label: "Lost" },
];

/** ISO start of "N days ago" for date filters (undefined = all time). */
export function since(days: string): string | undefined {
  const n = Number(days);
  return n ? new Date(Date.now() - n * 86_400_000).toISOString() : undefined;
}
