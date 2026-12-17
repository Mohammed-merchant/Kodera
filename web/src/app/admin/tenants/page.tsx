import type { Metadata } from "next";

import { Upcoming } from "@/components/shell/upcoming";

export const metadata: Metadata = { title: "Clients" };

export default function Page() {
  return (
    <Upcoming
      title="Clients"
      description="Every business on the platform."
      phase={4}
      items={[
        "Search, filter by status and plan",
        "Six-step onboarding wizard: business, template, number, agent, plan, invite owner",
        "Client detail: overview, agent, numbers, usage, billing, users, logs",
        "View as client, with a banner and an audit entry",
      ]}
    />
  );
}
