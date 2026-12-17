import type { Metadata } from "next";

import { Upcoming } from "@/components/shell/upcoming";

export const metadata: Metadata = { title: "Contacts" };

export default function Page() {
  return (
    <Upcoming
      title="Contacts"
      description="Everyone who called, and people you added."
      phase={5}
      items={[
        "Pipeline: new, contacted, converted, lost",
        "Notes and tags",
        "Export",
      ]}
    />
  );
}
