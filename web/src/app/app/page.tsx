import type { Metadata } from "next";

import { Upcoming } from "@/components/shell/upcoming";

export const metadata: Metadata = { title: "Home" };

export default function Page() {
  return (
    <Upcoming
      title="Home"
      description="What your agent did today."
      phase={5}
      items={[
        "Agent status: on air or paused",
        "Today's calls, answered and missed, bookings, new leads",
        "Average duration, sentiment trend, minutes against your plan",
        "Recent calls as they happen",
      ]}
    />
  );
}
