import { expect, test } from "@playwright/test";
import { activateCompany, seedCompany } from "./api";

const CONFIGURED = {
  configured: true,
  provider: "gemini",
  model: "gemini-3.6-flash",
  modelSource: "env",
  requestedModel: "gemini-2.5-flash",
  modelNote:
    "The configured Gemini model gemini-2.5-flash is retired for new API keys; GrowthOS uses gemini-3.6-flash instead.",
  fallbackOrder: ["gemini"],
  providers: [
    {
      name: "gemini",
      capabilities: ["text", "vision"],
      tier: "production",
      circuitOpen: false,
      calls: 5,
      failures: 3,
      lastFailure: "timeout",
      lastLatencyMs: 39024.8,
      lastError: "Gemini request timed out after 31.77s.",
    },
  ],
};

test("settings reflects the real AI status instead of a hardcoded warning", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Settings AI ${Date.now()}`);
  await activateCompany(request, company.id);
  await page.route("**/api/v1/ai/status", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(CONFIGURED) })
  );
  await page.goto("/settings");
  await expect(page.getByText("AI configured · gemini")).toBeVisible();
  await expect(page.getByText("gemini-3.6-flash", { exact: true })).toBeVisible();
  await expect(page.getByText(/retired for new API keys/)).toBeVisible();
  await expect(page.getByText(/No fallback provider is configured/)).toBeVisible();
  await expect(page.getByText("Gemini request timed out after 31.77s.")).toBeVisible();
  await expect(page.getByText("No AI provider configured")).toHaveCount(0);
});

test("settings shows an honest unconfigured state when no provider exists", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Settings AI Off ${Date.now()}`);
  await activateCompany(request, company.id);
  await page.route("**/api/v1/ai/status", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ configured: false, provider: null, model: null, fallbackOrder: [], providers: [] }),
    })
  );
  await page.goto("/settings");
  await expect(page.getByText("No AI provider configured")).toBeVisible();
});

test("settings surfaces an AI status API failure with a retry", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Settings AI Error ${Date.now()}`);
  await activateCompany(request, company.id);
  await page.route("**/api/v1/ai/status", (route) => route.abort());
  await page.goto("/settings");
  await expect(page.getByText("Couldn't load AI status")).toBeVisible();
  await expect(page.getByRole("button", { name: "Retry" })).toBeVisible();
});
