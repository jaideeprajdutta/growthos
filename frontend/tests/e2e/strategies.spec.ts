import { expect, test } from "@playwright/test";
import { activateCompany, seedCompany, seedExperiment, seedFinding, seedStrategy } from "./api";
import { authHeaders } from "./auth-state";

test.use({ viewport: { width: 1280, height: 900 } });

test("records a strategy, shows deterministic priority and persists it", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Strategy ${Date.now()}`);
  await activateCompany(request, company.id);

  await page.goto("/opportunities");
  await page.getByRole("button", { name: "Record strategy" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("Title").fill("E2E Strategy manual");
  await dialog.getByLabel("Objective").fill("E2E objective recorded by the founder.");
  await dialog.getByRole("button", { name: "Record strategy" }).click();
  await expect(page.getByText("Strategy recorded.")).toBeVisible();

  const strategy = page.locator("article").filter({ hasText: "E2E Strategy manual" });
  await expect(strategy).toBeVisible();
  await expect(strategy).toContainText("Proposed");
  await expect(strategy).toContainText("Impact 3/5");

  await page.reload();
  await expect(page.getByText("E2E Strategy manual")).toBeVisible();
});

test("opens a strategy, changes status and keeps version history", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Strategy Status ${Date.now()}`);
  await activateCompany(request, company.id);
  const strategy = await seedStrategy(request, company.id, { title: "E2E Strategy status" });

  await page.goto("/opportunities");
  await page.getByRole("button", { name: "E2E Strategy status", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("New strategy status").selectOption("active");
  await dialog.getByLabel("Status note").fill("E2E review complete");
  await dialog.getByRole("button", { name: "Update status" }).click();
  await expect(page.getByText("Strategy status updated.")).toBeVisible();
  await expect(dialog.locator("li").filter({ hasText: "E2E review complete" })).toBeVisible();

  const detail = await request.get(`http://localhost:8301/api/v1/companies/${company.id}/strategies/${strategy.id}`, {
    headers: authHeaders(),
  });
  expect(detail.ok()).toBeTruthy();
  const body = await detail.json();
  expect(body.strategy.status).toBe("active");
  expect(body.versions.length).toBeGreaterThanOrEqual(1);
});

test("creates an experiment from a strategy", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Strategy Experiment ${Date.now()}`);
  await activateCompany(request, company.id);
  await seedStrategy(request, company.id, { title: "E2E Strategy to experiment" });

  await page.goto("/opportunities");
  await page.getByRole("button", { name: "E2E Strategy to experiment", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Create experiment" }).click();
  await expect(page.getByText("Experiment created and linked to the strategy.")).toBeVisible();
  await expect(dialog.locator("article")).toContainText("Proposed");
});

test("strategy generation surfaces the AI requirement when unavailable", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Strategy Generate ${Date.now()}`);
  await activateCompany(request, company.id);
  seedFinding(request, company.id, { dimension: "conversion", problem: "E2E diagnosis before generation." });

  await page.goto("/opportunities");
  await page.getByRole("button", { name: /Generate strategies/ }).first().click();
  await expect(page.getByText("Strategy generation did not complete.")).toBeVisible();
  await expect(page.getByText(/No AI provider is configured/)).toBeVisible();
});

test("compares experiments side by side", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Compare ${Date.now()}`);
  await activateCompany(request, company.id);
  await seedExperiment(request, company.id, { name: "E2E Compare A", hypothesis: "A will move the primary metric." });
  await seedExperiment(request, company.id, { name: "E2E Compare B", hypothesis: "B will move the primary metric." });

  await page.goto("/experiments");
  await page.getByRole("button", { name: "Compare" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(/E2E Compare A/).check();
  await dialog.getByLabel(/E2E Compare B/).check();
  await expect(dialog.getByRole("table")).toContainText("Hypothesis");
  await expect(dialog.getByRole("table")).toContainText("A will move the primary metric.");
  await expect(dialog.getByRole("table")).toContainText("B will move the primary metric.");
  await expect(dialog.getByRole("table")).toContainText("Baseline (recorded only)");
});

test("the experiments list shows the originating strategy", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Strategy Column ${Date.now()}`);
  await activateCompany(request, company.id);
  const strategy = await seedStrategy(request, company.id, { title: "E2E Strategy column" });
  await seedExperiment(request, company.id, { name: "E2E Linked experiment", strategyId: strategy.id });

  await page.goto("/experiments");
  await expect(page.getByRole("table")).toContainText("E2E Strategy column");
  await expect(page.getByRole("table")).toContainText("E2E Linked experiment");
});
