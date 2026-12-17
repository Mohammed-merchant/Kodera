import type { Metadata } from "next";

import { Upcoming } from "@/components/shell/upcoming";

export const metadata: Metadata = { title: "Phone numbers" };

export default function Page() {
  return (
    <Upcoming
      title="Phone numbers"
      description="Number inventory across carriers and regions."
      phase={4}
      items={[
        "Every number with its client, provider, region and status",
        "Add, assign and release numbers",
        "Exotel first, Twilio and SIP alongside",
      ]}
    />
  );
}
