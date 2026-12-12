import { expect, test } from "@playwright/test";
import { activateCompany, seedCompany } from "./api";
import { authHeaders } from "./auth-state";

test.use({ viewport: { width: 375, height: 812 } });

test("companies page never overflows horizontally with a long industry label", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Overflow ${Date.now()}`);
  const industry = "B2B SaaS / AI-powered Website Management & Marketing Technology";
  const updated = await request.put(`http://localhost:8301/api/v1/companies/${company.id}`, {
    headers: authHeaders(),
    data: { industry },
  });
  expect(updated.ok()).toBeTruthy();
  await activateCompany(request, company.id);

  await page.goto("/companies");
  await expect(page.getByText(industry)).toBeVisible();

  // The badge wraps inside the card instead of widening the document.
  const report = await page.evaluate(() => {
    const vw = window.innerWidth;
    const offenders = [];
    for (const el of document.querySelectorAll("body *")) {
      const style = getComputedStyle(el);
      if (style.display === "none" || style.visibility === "hidden") continue;
      const rect = el.getBoundingClientRect();
      if (rect.width > 0 && (rect.right > vw + 1 || el.scrollWidth > el.clientWidth + 1)) {
        offenders.push({
          tag: el.tagName.toLowerCase(),
          cls: String(el.className || "").slice(0, 80),
          text: (el.textContent || "").trim().slice(0, 50),
          right: Math.round(rect.right),
          sw: el.scrollWidth,
          cw: el.clientWidth,
        });
      }
    }
    return {
      overflow: document.documentElement.scrollWidth - vw,
      offenders: offenders.slice(-8),
    };
  });
  expect(report.overflow, JSON.stringify(report.offenders)).toBeLessThanOrEqual(1);
});
