import type { Metadata } from "next";

import { Upcoming } from "@/components/shell/upcoming";

export const metadata: Metadata = { title: "Overview" };

export default function Page() {
  return (
    <Upcoming
      title="Overview"
      description="The whole platform at a glance."
      phase={4}
      items={[
        "Clients, calls live now, calls today and this week",
        "Minutes used, cost against revenue, error rate",
        "System health strip and calls chart",
        "Clients close to their plan limits",
      ]}
    />
  );
}
