import type { Metadata } from "next";

import { Upcoming } from "@/components/shell/upcoming";

export const metadata: Metadata = { title: "Notifications & integrations" };

export default function Page() {
  return (
    <Upcoming
      title="Notifications & integrations"
      description="Where call summaries go."
      phase={7}
      items={[
        "E-mail summary after each call",
        "Webhooks, signed, with delivery log",
        "SMS, WhatsApp, Google Calendar and CRM export (marked as coming soon)",
      ]}
    />
  );
}
