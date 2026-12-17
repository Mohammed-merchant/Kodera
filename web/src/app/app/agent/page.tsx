import type { Metadata } from "next";

import { Upcoming } from "@/components/shell/upcoming";

export const metadata: Metadata = { title: "Agent settings" };

export default function Page() {
  return (
    <Upcoming
      title="Agent settings"
      description="Tell your agent how to behave, in plain words."
      phase={6}
      items={[
        "Industry template and plain-language instructions",
        "Greeting, voice and languages, business hours",
        "FAQs and knowledge files",
        "Actions: book, take messages, capture leads, transfer to a person",
        "Versions with compare and roll back",
        "Test playground: chat with your agent before going live",
      ]}
    />
  );
}
