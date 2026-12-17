import type { Metadata } from "next";

import { Upcoming } from "@/components/shell/upcoming";

export const metadata: Metadata = { title: "Analytics" };

export default function Page() {
  return (
    <Upcoming
      title="Analytics"
      description="How calls are going over time."
      phase={5}
      items={[
        "Call volume and peak hours",
        "Outcomes and conversion",
        "Top questions callers ask",
        "Why calls were missed",
      ]}
    />
  );
}
