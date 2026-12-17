import type { Metadata } from "next";

import { Upcoming } from "@/components/shell/upcoming";

export const metadata: Metadata = { title: "Team" };

export default function Page() {
  return (
    <Upcoming
      title="Team"
      description="People who run the platform."
      phase={4}
      items={[
        "Super admins and read-only support staff",
        "Add, change role, disable",
      ]}
    />
  );
}
