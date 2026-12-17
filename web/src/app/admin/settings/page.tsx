import type { Metadata } from "next";

import { Upcoming } from "@/components/shell/upcoming";

export const metadata: Metadata = { title: "Flags & settings" };

export default function Page() {
  return (
    <Upcoming
      title="Flags & settings"
      description="Feature flags and platform settings."
      phase={4}
      items={[
        "Flags, platform-wide or per client",
        "Global settings",
      ]}
    />
  );
}
