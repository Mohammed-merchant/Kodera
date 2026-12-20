import { expect, test } from "@playwright/test";

import { CLINIC_OWNER, signIn } from "./helpers";

test("client dashboard on a phone", async ({ page }) => {
  await signIn(page, CLINIC_OWNER);
  await expect(page.getByText("Calls, last 30 days").first()).toBeVisible();
  await page.goto("/app/agent");
  await expect(page.getByRole("tab", { name: "Behaviour" })).toBeVisible();
  await page.goto("/app/integrations");
  await expect(page.getByRole("heading", { name: "Coming soon" })).toBeVisible();
});
