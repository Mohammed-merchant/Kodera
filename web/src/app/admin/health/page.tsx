import type { Metadata } from "next";

import { Upcoming } from "@/components/shell/upcoming";

export const metadata: Metadata = { title: "System health" };

export default function Page() {
  return (
    <Upcoming
      title="System health"
      description="The services every call depends on."
      phase={4}
      items={[
        "Service status and queue depth",
        "Speech-to-text, model and voice latency",
        "Failed calls and the error log",
      ]}
    />
  );
}
