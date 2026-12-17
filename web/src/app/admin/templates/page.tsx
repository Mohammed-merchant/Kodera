import type { Metadata } from "next";

import { Upcoming } from "@/components/shell/upcoming";

export const metadata: Metadata = { title: "Prompts & templates" };

export default function Page() {
  return (
    <Upcoming
      title="Prompts & templates"
      description="The platform base prompt and the industry templates."
      phase={4}
      items={[
        "Edit the base prompt (safety, etiquette, never invent facts)",
        "Industry templates: clinic, real estate, restaurant and more",
        "Versions, side-by-side diff, publish",
      ]}
    />
  );
}
