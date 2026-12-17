import type { Metadata } from "next";

import { Upcoming } from "@/components/shell/upcoming";

export const metadata: Metadata = { title: "Plans & limits" };

export default function Page() {
  return (
    <Upcoming
      title="Plans & limits"
      description="What each plan includes."
      phase={4}
      items={[
        "Minutes, concurrent calls and features per plan",
        "Per-client overrides",
        "Soft warning and hard limit settings",
      ]}
    />
  );
}
