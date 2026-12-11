import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { activateCompany, seedCompany } from "./api";

/**
 * Regression coverage for the shared Dialog primitive.
 *
 * The page-transition wrapper keeps a CSS transform (even an identity one),
 * which used to make every inline `position: fixed` dialog size itself to the
 * page content box instead of the viewport. Dialogs are now portaled to body.
 */
test.use({ viewport: { width: 1280, height: 900 } });

async function openCreateDialog(page: Page, request: APIRequestContext) {
  const company = await seedCompany(request, `E2E Dialog ${Date.now()}`);
  await activateCompany(request, company.id);
  await page.goto("/opportunities");
  const trigger = page.getByRole("button", { name: "Record opportunity" }).first();
  await trigger.click();
  const dialog = page.getByRole("dialog", { name: "Record a new opportunity" });
  await expect(dialog).toBeVisible();
  return { trigger, dialog };
}

test("dialogs portal to the viewport and restore scroll and focus", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Dialog ${Date.now()}`);
  await activateCompany(request, company.id);
  await page.goto("/opportunities");

  const trigger = page.getByRole("button", { name: "Record opportunity" }).first();
  await trigger.click();
  const dialog = page.getByRole("dialog", { name: "Record a new opportunity" });
  await expect(dialog).toBeVisible();

  // Portaled out of the transformed page wrapper.
  expect(await dialog.evaluate((element) => element.parentElement?.tagName)).toBe("BODY");

  const panel = dialog.locator('[tabindex="-1"]');
  await expect(panel).toBeVisible();

  const viewport = page.viewportSize()!;
  const box = (await panel.boundingBox())!;
  expect(box.x).toBeGreaterThanOrEqual(0);
  expect(box.y).toBeGreaterThanOrEqual(0);
  expect(box.x + box.width).toBeLessThanOrEqual(viewport.width + 1);
  expect(box.y + box.height).toBeLessThanOrEqual(viewport.height + 1);
  // Centered within the scroll container's content box (a classic scrollbar
  // narrows it by ~15px, which is not a positioning bug).
  const containerBox = (await dialog.locator(".overflow-y-auto").first().boundingBox())!;
  expect(Math.abs(box.x + box.width / 2 - (containerBox.x + containerBox.width / 2))).toBeLessThan(2);

  // Background scroll is locked while the dialog is open.
  expect(await page.evaluate(() => document.body.style.overflow)).toBe("hidden");

  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  expect(await page.evaluate(() => document.body.style.overflow)).not.toBe("hidden");
  await expect(trigger).toBeFocused();
});

test("an open dialog stays inside the viewport when resized to a phone", async ({ page, request }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const { dialog } = await openCreateDialog(page, request);
  const panel = dialog.locator('[tabindex="-1"]');

  await page.setViewportSize({ width: 375, height: 700 });
  const box = (await panel.boundingBox())!;
  expect(box.x).toBeGreaterThanOrEqual(0);
  expect(box.x + box.width).toBeLessThanOrEqual(376);
  expect(box.y + box.height).toBeLessThanOrEqual(701);

  await dialog.getByRole("button", { name: "Close" }).click();
  await expect(dialog).toBeHidden();
});

test("closing the mobile drawer does not unlock scroll under an open dialog", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 700 });
  await page.goto("/");

  await page.getByRole("button", { name: "Open menu" }).click();
  await page.getByRole("button", { name: "Send feedback" }).click();

  const dialog = page.getByRole("dialog", { name: "Send feedback" });
  await expect(dialog).toBeVisible();
  // The drawer closed in the same interaction; the dialog's lock must survive.
  await expect(page.getByRole("dialog", { name: "Navigation" })).toBeHidden();
  expect(await page.evaluate(() => document.body.style.overflow)).toBe("hidden");

  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  expect(await page.evaluate(() => document.body.style.overflow)).toBe("");
});
