import type { Metadata } from "next";

import { Upcoming } from "@/components/shell/upcoming";

export const metadata: Metadata = { title: "Usage & costs" };

export default function Page() {
  return (
    <Upcoming
      title="Usage & costs"
      description="Minutes, costs and margin per client."
      phase={4}
      items={[
        "Per-call cost: telephony, speech-to-text, model, voice",
        "Margin per client",
        "Monthly statements as CSV",
      ]}
    />
  );
}
