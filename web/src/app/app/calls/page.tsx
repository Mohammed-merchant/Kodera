import type { Metadata } from "next";

import { Upcoming } from "@/components/shell/upcoming";

export const metadata: Metadata = { title: "Calls" };

export default function Page() {
  return (
    <Upcoming
      title="Calls"
      description="Every call your agent answered."
      phase={5}
      items={[
        "Filters: date, status, outcome, sentiment, keyword",
        "Recording with waveform; transcript follows the audio, click a line to jump",
        "Summary, extracted details, sentiment, actions taken",
        "Tags, mark reviewed, export",
      ]}
    />
  );
}
