import type { Metadata } from "next";

import { Upcoming } from "@/components/shell/upcoming";

export const metadata: Metadata = { title: "Billing & usage" };

export default function Page() {
  return (
    <Upcoming
      title="Billing & usage"
      description="Your plan and what you used."
      phase={5}
      items={[
        "Current plan and included minutes",
        "Minutes used this month",
        "Invoices",
      ]}
    />
  );
}
