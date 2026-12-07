import { expect, test } from "@playwright/test";
import { seedCompany, activateCompany } from "./api";

test("a failed profile read disables saving instead of wiping the stored profile", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Profile Safety ${Date.now()}`);
  await activateCompany(request, company.id);

  await page.route("**/api/v1/companies/*/profile", (route) => {
    if (route.request().method() === "GET") return route.abort();
    return route.continue();
  });

  await page.goto("/bi");

  await expect(
    page.getByRole("alert").filter({ hasText: "Could not load the saved intelligence profile" })
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Save changes" })).toBeDisabled();
});
