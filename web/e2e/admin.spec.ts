import { expect, test } from "@playwright/test";

import { ADMIN, signIn, watchConsole } from "./helpers";

test("super admin: overview, new client wizard, client detail, platform pages", async ({ page }) => {
  const consoleLog = watchConsole(page);
  await signIn(page, ADMIN);
  await expect(page.getByRole("heading", { name: "Calls per client" })).toBeVisible();

  const stamp = Date.now().toString().slice(-6);
  await page.goto("/admin/tenants");
  await page.getByRole("link", { name: "New client" }).click();
  await page.getByRole("button", { name: /Next/ }).click();
  await expect(page.getByText("Enter the business name.")).toBeVisible();
  await page.getByLabel("Business name").fill(`E2E Dental ${stamp}`);
  await page.getByRole("button", { name: /Next/ }).click();
  await page.getByRole("radio", { name: /Clinic/ }).click();
  await page.getByRole("button", { name: /Next/ }).click();
  await page.getByRole("button", { name: /Next/ }).click(); // assign a number later
  await page.getByLabel("Greeting").fill("Thank you for calling E2E Dental. How can I help?");
  await page.getByLabel("Instructions").fill("Offer the earliest slot first.");
  await page.getByRole("button", { name: /Next/ }).click();
  await page.getByRole("button", { name: /Next/ }).click();
  await page.getByLabel("Owner's e-mail").fill(`owner${stamp}@e2e.example`);
  await page.getByRole("button", { name: "Create client" }).click();
  await expect(page.getByText("Client created")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByLabel("Owner's invitation link")).toHaveValue(/\/invite\?token=/);
  await page.getByRole("button", { name: "Open client" }).click();

  await expect(page.getByText("Minutes this month")).toBeVisible();
  await page.getByRole("tab", { name: "Agent" }).click();
  await expect(page.getByLabel("Greeting")).toHaveValue(/E2E Dental/);
  for (const tab of ["Users", "Usage", "Billing", "Logs"]) await page.getByRole("tab", { name: tab }).click();
  await expect(page.getByText("tenant.created").first()).toBeVisible();

  await page.goto("/admin/templates");
  await expect(page.getByText("Built-in rules")).toBeVisible();
  await page.getByRole("tab", { name: "Real estate", exact: true }).click();
  await expect(page.getByLabel("Role and rules for this industry")).toHaveValue(/real-estate agency/);

  for (const [path, text] of [
    ["/admin/numbers", "Phone numbers"],
    ["/admin/live", "Live calls"],
    ["/admin/plans", "Plans"],
    ["/admin/usage", "Usage"],
    ["/admin/health", "System health"],
    ["/admin/audit", "Audit log"],
  ] as const) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toContainText(text);
  }
  consoleLog.assertClean();
});
