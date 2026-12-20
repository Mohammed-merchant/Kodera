import { expect, test } from "@playwright/test";

import { CLINIC_OWNER, REALTY_VIEWER, signIn } from "./helpers";

test("a client cannot reach the admin console or another client's data", async ({ page }) => {
  await signIn(page, CLINIC_OWNER);
  const mine = await (await page.request.get("/api/v1/tenant/calls?page_size=1")).json();
  const callId = mine.items[0].id;
  expect((await page.request.get("/api/v1/admin/tenants")).status()).toBe(403);
  await page.goto("/admin");
  await expect(page).not.toHaveURL(/\/admin$/);

  await page.context().clearCookies();
  await signIn(page, REALTY_VIEWER);
  expect((await page.request.get(`/api/v1/tenant/calls/${callId}`)).status()).toBe(404);
  expect((await page.request.get(`/api/v1/tenant/calls/${callId}/recording`)).status()).toBe(404);
});

test("a viewer can read the agent but not change it", async ({ page }) => {
  await signIn(page, REALTY_VIEWER);
  await page.goto("/app/agent");
  await expect(page.getByLabel("Instructions")).toBeDisabled();
  const r = await page.request.post("/api/v1/tenant/agent", { data: { config: { greeting: "Hi" } } });
  expect(r.status()).toBe(403);
});
