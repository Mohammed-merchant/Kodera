import { expect, type Page } from "@playwright/test";

export const PASSWORD = process.env.E2E_PASSWORD ?? "Kodera-demo-2026";
export const ADMIN = "admin@kodera.dev";
export const CLINIC_OWNER = "owner@sunrise-clinic.example";
export const RESTAURANT_OWNER = "owner@spice-route-kitchen.example";
export const REALTY_VIEWER = "viewer@skyline-realty.example";

/** Sign in through the form, like a person, and wait for the home page of the account. */
export async function signIn(page: Page, email: string) {
  await page.goto("/login");
  await page.getByLabel("E-mail").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL(/\/(admin|app)$/);
}

/** Fail the test on errors the app logs (not the expected 401/503 answers). */
export function watchConsole(page: Page) {
  const problems: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error" && !/401|403|404|503|Failed to load resource/.test(m.text())) problems.push(m.text());
  });
  page.on("pageerror", (e) => problems.push(e.message));
  return { assertClean: () => expect(problems, problems.join("\n")).toEqual([]) };
}
