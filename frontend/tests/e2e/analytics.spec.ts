import { expect, test } from "@playwright/test";
import {
  activateCompany,
  seedCompany,
  seedExecutionTask,
  seedExperiment,
  seedExperimentResult,
  seedMetric,
  seedObservation,
} from "./api";

test.use({ viewport: { width: 1280, height: 900 } });

test("defines a metric and records an observation through the UI", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Analytics ${Date.now()}`);
  await activateCompany(request, company.id);

  await page.goto("/analytics");
  await page.getByRole("button", { name: "Add metric" }).first().click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name").fill("E2E active teams");
  await dialog.getByLabel("Unit").fill("teams");
  await dialog.getByLabel("Target").fill("50");
  await dialog.getByRole("button", { name: "Create metric" }).click();
  await expect(page.getByText("Metric created.")).toBeVisible();

  await page.getByRole("button", { name: "View E2E active teams" }).click();
  const detail = page.getByRole("dialog");
  await detail.getByLabel("Period start").fill("2026-11-01");
  await detail.getByLabel("Period end").fill("2026-11-30");
  await detail.getByLabel("Observation value").fill("42");
  await detail.getByLabel("Observation source").fill("E2E product database");
  await detail.getByRole("button", { name: "Record observation" }).click();
  await expect(page.getByText("Observation recorded.")).toBeVisible();
  await expect(detail.getByRole("img", { name: /Line chart/ })).toBeVisible();

  await detail.getByRole("button", { name: "Close" }).last().click();
  await page.reload();
  await page.getByRole("button", { name: "View E2E active teams" }).click();
  await expect(page.getByRole("dialog")).toContainText("42");
});

test("shows deterministic experiment criteria and separates execution", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Outcome ${Date.now()}`);
  await activateCompany(request, company.id);
  const experiment = await seedExperiment(request, company.id, { name: "E2E outcome experiment" });
  await seedExperimentResult(request, company.id, experiment.id, { observedValue: 25, targetValue: 20 });

  await page.goto("/analytics");
  await expect(page.getByRole("link", { name: "E2E outcome experiment" })).toBeVisible();
  await expect(page.getByText("Success").first()).toBeVisible();
  await page.getByRole("button", { name: "Details" }).first().click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("The observed value met the recorded target.");
  await expect(dialog).toContainText("No statistical significance test was performed");
  await expect(dialog).toContainText("Execution tasks");
});

test("labels execution progress as operational, never impact", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Execution Analytics ${Date.now()}`);
  await activateCompany(request, company.id);
  await seedExecutionTask(request, company.id, { title: "E2E blocked analytics task", status: "blocked" });

  await page.goto("/analytics");
  await expect(page.getByRole("heading", { name: "Execution progress" })).toBeVisible();
  await expect(page.getByText(/It is not business impact/)).toBeVisible();
  await expect(page.getByText("Execution is delayed")).toBeVisible();
  await expect(page.getByText(/Operational/).first()).toBeVisible();
});

test("shows honest empty states when no measurement data exists", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Empty Analytics ${Date.now()}`);
  await activateCompany(request, company.id);
  await page.goto("/analytics");
  await expect(page.getByRole("heading", { name: "No metrics defined" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "No experiments yet" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "No insights yet" })).toBeVisible();
});

test("surfaces an analytics API error state", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Analytics Error ${Date.now()}`);
  await activateCompany(request, company.id);
  await page.route("**/api/v1/companies/**/analytics/dashboard*", (route) => route.abort());
  await page.goto("/analytics");
  await expect(page.getByText("Couldn't load analytics")).toBeVisible();
});

test("renders a metric with a seeded observation and target status", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Seeded Analytics ${Date.now()}`);
  await activateCompany(request, company.id);
  const metric = await seedMetric(request, company.id, { name: "E2E seeded metric", unit: "users", targetValue: 30 });
  await seedObservation(request, company.id, metric.id, {
    periodStart: "2026-11-01T00:00:00Z",
    periodEnd: "2026-11-30T00:00:00Z",
    value: 35,
  });

  await page.goto("/analytics");
  await expect(page.getByText("E2E seeded metric").first()).toBeVisible();
  await expect(page.getByText("Target met").first()).toBeVisible();
});
