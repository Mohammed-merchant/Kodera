import type { Metadata } from "next";

import { LegalPage } from "@/components/marketing/legal";
import { BRAND } from "@/content/brand";

export const metadata: Metadata = { title: "Privacy policy" };

export default function PrivacyPage() {
  const n = BRAND.name;
  return (
    <LegalPage title="Privacy policy" updated="25 December 2026" sections={[
      ["Who we are", [`${n} provides an AI phone agent that answers calls for businesses ("our clients"). This policy explains what we do with information on this website and in the calls our agent answers.`]],
      ["On this website", ["When you book a demo we keep the details you type (name, e-mail, phone, business, industry, message) and the page you came from, only to contact you about the demo. We do not sell them or use them for advertising."]],
      ["In calls we answer for our clients", [
        "When someone calls one of our clients, the agent hears the call, writes a transcript and a short summary, and records it unless the client switches recording off (callers hear that the call may be recorded). Bookings, messages and contact details are saved for that client.",
        "We process this information on our client's behalf and only to provide the service. Each client sees only their own calls.",
      ]],
      ["How we protect it", ["Recordings, backups and stored keys are encrypted (AES-256). Access needs a personal account, with two-step sign-in available, automatic sign-out and roles. Every look at a call, recording or patient record is logged. The AI runs on our own servers: calls are not sent to an outside AI company."]],
      ["How long we keep it", ["Each client chooses how long recordings and call details are kept; older data is deleted automatically every night. A client can also delete everything about one caller at once. Demo requests are kept until the conversation with you is over."]],
      ["Your choices", [`You can ask us to see, correct or delete your information. If you called one of our clients, contact that business first; we help them answer. Write to ${BRAND.salesEmail}.`]],
      ["Changes", ["We will update this page when our practices change, with the new date at the top."]],
    ]} />
  );
}
