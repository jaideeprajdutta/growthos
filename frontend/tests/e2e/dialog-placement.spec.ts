import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { activateCompany, seedCompany, seedOpportunity } from "./api";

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

test("opening a dialog does not shift the page horizontally", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Scrollbar ${Date.now()}`);
  await activateCompany(request, company.id);
  await page.setViewportSize({ width: 1280, height: 300 });
  await page.goto("/opportunities");

  const header = page.locator("header").first();
  const before = (await header.boundingBox())!;
  const scrollbar = await page.evaluate(() => window.innerWidth - document.documentElement.clientWidth);

  await page.getByRole("button", { name: "Record opportunity" }).first().click();
  await expect(page.getByRole("dialog", { name: "Record a new opportunity" })).toBeVisible();

  const after = (await header.boundingBox())!;
  expect(Math.abs(after.x - before.x)).toBeLessThan(1);
  expect(Math.abs(after.width - before.width)).toBeLessThan(1);
  const padding = await page.evaluate(() => document.body.style.paddingRight);
  expect(padding).toBe(scrollbar > 0 ? `${scrollbar}px` : "");

  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "Record a new opportunity" })).toBeHidden();
  expect(await page.evaluate(() => document.body.style.paddingRight)).toBe("");

  // Same guarantee at a phone width (overlay scrollbars report zero width).
  await page.setViewportSize({ width: 375, height: 500 });
  const mobileBefore = (await header.boundingBox())!;
  const mobileScrollbar = await page.evaluate(() => window.innerWidth - document.documentElement.clientWidth);
  await page.getByRole("button", { name: "Record opportunity" }).first().click();
  await expect(page.getByRole("dialog", { name: "Record a new opportunity" })).toBeVisible();
  const mobileAfter = (await header.boundingBox())!;
  expect(Math.abs(mobileAfter.x - mobileBefore.x)).toBeLessThan(1);
  expect(await page.evaluate(() => document.body.style.paddingRight)).toBe(
    mobileScrollbar > 0 ? `${mobileScrollbar}px` : ""
  );
  await page.keyboard.press("Escape");
});

test("nested dialogs stack explicitly and close one at a time", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Nested ${Date.now()}`);
  await activateCompany(request, company.id);
  const opportunity = await seedOpportunity(request, company.id, { title: "E2E Nested opportunity" });
  await page.goto("/opportunities");

  await page.getByRole("button", { name: "Record opportunity" }).first().click();
  const first = page.getByRole("dialog", { name: "Record a new opportunity" });
  await expect(first).toBeVisible();

  // Open a second real dialog over the first through the app's own state.
  await page
    .getByRole("button", { name: `View ${opportunity.title}` })
    .evaluate((element) => (element as HTMLElement).click());
  const second = page.getByRole("dialog", { name: opportunity.title });
  await expect(second).toBeVisible();

  const layers = await page.evaluate(() =>
    Array.from(document.querySelectorAll('[role="dialog"]')).map((element) => ({
      label: element.getAttribute("aria-label"),
      z: Number(getComputedStyle(element).zIndex),
    }))
  );
  const firstZ = layers.find((layer) => layer.label === "Record a new opportunity")!.z;
  const secondZ = layers.find((layer) => layer.label === opportunity.title)!.z;
  // Same nesting depth: both share the explicit base layer, and the later
  // portal wins the paint order. A dialog nested in another dialog's children
  // gets depth + 1 and therefore a strictly higher z-index.
  expect(secondZ).toBeGreaterThanOrEqual(firstZ);
  expect(layers.map((layer) => layer.label).indexOf(opportunity.title)).toBeGreaterThan(
    layers.map((layer) => layer.label).indexOf("Record a new opportunity")
  );

  // Escape closes only the topmost dialog; the scroll lock survives.
  await page.keyboard.press("Escape");
  await expect(second).toBeHidden();
  await expect(first).toBeVisible();
  expect(await page.evaluate(() => document.body.style.overflow)).toBe("hidden");

  await page.keyboard.press("Escape");
  await expect(first).toBeHidden();
  expect(await page.evaluate(() => document.body.style.overflow)).not.toBe("hidden");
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
