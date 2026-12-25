import type { Metadata } from "next";

import { LegalPage } from "@/components/marketing/legal";
import { BRAND } from "@/content/brand";

export const metadata: Metadata = { title: "Refunds and cancellation" };

export default function RefundPage() {
  return (
    <LegalPage title="Refunds and cancellation" updated="25 December 2026" sections={[
      ["Monthly plans", [`${BRAND.name} plans are billed monthly in advance and renew automatically until you cancel.`]],
      ["Cancelling", [`You can cancel any time by writing to ${BRAND.salesEmail}. Your plan stays active until the end of the month you have paid for, and you are not charged again.`]],
      ["Refunds", [
        `If you are not happy within 7 days of your first payment, write to ${BRAND.salesEmail} and we refund that first month in full.`,
        "After that, payments for months already started are not refunded. A payment charged by mistake (for example, twice) is always refunded.",
        "Refunds go back to the original payment method, usually within 5 to 7 working days.",
      ]],
      ["Failed payments", ["If a renewal fails, the payment is retried for a few days. If it still fails, your agent only takes messages until the payment goes through; your data stays safe."]],
    ]} />
  );
}
