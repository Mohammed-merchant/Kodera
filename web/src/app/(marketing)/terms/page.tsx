import type { Metadata } from "next";

import { LegalPage } from "@/components/marketing/legal";
import { BRAND } from "@/content/brand";

export const metadata: Metadata = { title: "Terms of service" };

export default function TermsPage() {
  const n = BRAND.name;
  return (
    <LegalPage title="Terms of service" updated="25 December 2026" sections={[
      ["The service", [`${n} answers your business's phone calls with an AI agent, following the business details and instructions you give it in the dashboard, and shows you each call's outcome, transcript and recording.`]],
      ["Your account", ["Keep your sign-in private and give each team member their own account. You are responsible for what is done with your account and for the instructions you give the agent."]],
      ["Using it fairly", ["Use the agent for your own business calls, follow the laws on calling and recording where you operate, and tell callers when calls are recorded. Do not use it for spam, unsolicited sales calls or anything unlawful."]],
      ["Plans and payment", ["Plans are billed monthly for the minutes included, with extra minutes at your plan's rate. You can change or cancel your plan; it ends at the close of the billing month."]],
      ["The AI's limits", ["The agent is an assistant, not a professional adviser. It can misunderstand a caller. It does not give medical, legal or financial advice, and urgent calls should always have a person to reach."]],
      ["Your data", [`Your call data belongs to you. We use it only to run the service for you, as described in our privacy policy, and you can export or delete it.`]],
      ["Contact", [`Questions about these terms: ${BRAND.salesEmail}.`]],
    ]} />
  );
}
