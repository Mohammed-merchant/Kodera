import type { Metadata } from "next";

import { AgentSettings } from "./agent-settings";

export const metadata: Metadata = { title: "Agent settings" };

export default function Page() {
  return <AgentSettings />;
}
