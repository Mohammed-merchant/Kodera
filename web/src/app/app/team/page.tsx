import type { Metadata } from "next";

import { Upcoming } from "@/components/shell/upcoming";

export const metadata: Metadata = { title: "Team" };

export default function Page() {
  return (
    <Upcoming
      title="Team"
      description="People who can use this dashboard."
      phase={5}
      items={[
        "Invite by e-mail",
        "Roles: owner, manager, viewer",
        "Disable or remove",
      ]}
    />
  );
}
