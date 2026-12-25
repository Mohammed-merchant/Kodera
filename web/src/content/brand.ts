// The product's public name. Not final yet: change it here and every marketing page follows.
// (answer + oro; answoro.com and answoro.ai were free when chosen.)
export const BRAND = {
  name: "Answoro",
  tagline: "The AI receptionist that answers every call.",
  description:
    "Answoro answers your business phone 24/7 with a natural AI voice: it books appointments, takes messages, captures leads and calls customers back, in English, Hindi and Gujarati.",
  url: "https://answoro.com",
  salesEmail: "hello@answoro.com",
  // Shown on the Contact page (Razorpay's KYC asks for a phone and an address). Fill in.
  phone: "" as string,
  address: "" as string,
  legalName: "" as string, // the registered business name, as on the KYC documents
  year: 2026, // the footer's copyright year (pages are prebuilt: no clock at render time)
} as const;
