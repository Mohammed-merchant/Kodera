import type { Metadata } from "next";

import { Upcoming } from "@/components/shell/upcoming";

export const metadata: Metadata = { title: "Appointments" };

export default function Page() {
  return (
    <Upcoming
      title="Appointments"
      description="Bookings made by your agent and your team."
      phase={5}
      items={[
        "Day, week and month calendar, plus a list",
        "Confirmed, cancelled, rescheduled",
        "Link to the call that made each booking",
        "Create and edit by hand",
      ]}
    />
  );
}
