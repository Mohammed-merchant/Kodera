import type { Metadata } from "next";

import { Upcoming } from "@/components/shell/upcoming";

export const metadata: Metadata = { title: "Live calls" };

export default function Page() {
  return (
    <Upcoming
      title="Live calls"
      description="Calls in progress on every client."
      phase={4}
      items={[
        "Active calls with a live waveform",
        "Live transcript in a side panel",
        "End a call",
      ]}
    />
  );
}
