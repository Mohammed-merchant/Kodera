// The product's public name. Not final yet: change it here and every marketing page follows.
// Avaaz, at avaaz.io.
export const BRAND = {
  name: "Avaaz",
  tagline: "The AI receptionist that answers every call.",
  description:
    "Avaaz answers your business phone 24/7 with a natural AI voice: it books appointments, takes messages, captures leads and calls customers back, in English, Hindi and Gujarati.",
  url: "https://avaaz.io",
  salesEmail: "hello@avaaz.io",
  // Shown on the Contact page (Razorpay's KYC asks for a phone and an address). Fill in.
  phone: "" as string,
  address: "" as string,
  legalName: "" as string, // the registered business name, as on the KYC documents
  year: 2026, // the footer's copyright year (pages are prebuilt: no clock at render time)
} as const;
