import type { Metadata } from "next";

import { Upcoming } from "@/components/shell/upcoming";

export const metadata: Metadata = { title: "Audit log" };

export default function Page() {
  return (
    <Upcoming
      title="Audit log"
      description="Who changed what, and when."
      phase={4}
      items={[
        "Every change in both dashboards",
        "Filter by client, person and action",
        "Changes made while viewing as a client are marked",
      ]}
    />
  );
}
