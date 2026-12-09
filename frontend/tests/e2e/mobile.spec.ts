import { expect, test } from "@playwright/test";
import { seedCompany, seedExperiment, activateCompany } from "./api";

test("mobile layout renders pages and opens the navigation drawer", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Mobile ${Date.now()}`);
  await activateCompany(request, company.id);
  const experiment = await seedExperiment(request, company.id, {
    name: `Mobile analytics ${Date.now()}`,
  });

  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/opportunities");
  await expect(page.getByRole("heading", { name: "Opportunities" })).toBeVisible();

  await page.getByRole("button", { name: "Open menu" }).click();
  const menu = page.getByRole("dialog", { name: "Navigation" });
  await expect(menu).toBeVisible();
  await menu.getByRole("link", { name: "Growth Diagnosis" }).click();
  await expect(page).toHaveURL(new RegExp("/diagnosis$"));
  await expect(page.getByRole("heading", { name: "Growth Diagnosis", exact: true })).toBeVisible();

  // Analytics renders a real experiment summary table; it must scroll inside its card,
  // not stretch the app shell and create a horizontal page scrollbar.
  await page.goto("/analytics");
  await expect(page.getByRole("heading", { name: "Analytics" })).toBeVisible();
  await expect(page.getByText(experiment.name).first()).toBeVisible();
  const widths = await page.evaluate(() => ({
    viewport: document.documentElement.clientWidth,
    scroll: document.documentElement.scrollWidth,
  }));
  expect(widths.scroll).toBeLessThanOrEqual(widths.viewport);

  // Overview also renders several dense tables; they must scroll inside their cards.
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  const overviewWidths = await page.evaluate(() => ({
    viewport: document.documentElement.clientWidth,
    scroll: document.documentElement.scrollWidth,
  }));
  expect(overviewWidths.scroll).toBeLessThanOrEqual(overviewWidths.viewport);

  // The desktop sidebar is hidden on mobile; the drawer navigates fine.
  await expect(page.getByLabel("Main navigation")).toHaveCSS("display", "none");
});
