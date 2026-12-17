import { z } from "zod";

// Same rules as the server (app/core/passwords.py), so the form says what is wrong before sending.
export const passwordRule = z
  .string()
  .min(10, "Use at least 10 characters.")
  .max(200, "Use at most 200 characters.")
  .refine(
    (p) => [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((r) => r.test(p)).length >= 2,
    "Mix at least two of: lower case, upper case, digits, symbols.",
  );

export const emailRule = z.string().trim().min(1, "Enter your e-mail.").email("Enter a valid e-mail address.");

/** Only paths inside the dashboards may be used as a post-sign-in destination. */
export function safeNext(next: string | null): string | null {
  return next && /^\/(admin|app)(\/|\?|$)/.test(next) ? next : null;
}
