import type { Metadata } from "next";

import { Upcoming } from "@/components/shell/upcoming";

export const metadata: Metadata = { title: "Account" };

export default function Page() {
  return (
    <Upcoming
      title="Account"
      description="Your business profile and security."
      phase={5}
      items={[
        "Business profile",
        "Change password",
        "Two-step sign-in (prepared, switched on later)",
      ]}
    />
  );
}
