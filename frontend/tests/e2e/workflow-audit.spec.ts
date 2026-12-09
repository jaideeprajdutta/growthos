import { expect, test } from "@playwright/test";
import { activateCompany, seedCompany, seedEvidence, seedFinding, seedWorkflowAudit } from "./api";

test.use({ viewport: { width: 1280, height: 900 } });

test("shows a seeded audit, expands the workflow map and persists a finding status", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Workflow Audit ${Date.now()}`);
  await activateCompany(request, company.id);
  seedWorkflowAudit(request, company.id);

  await page.goto("/workflow-audit");
  await expect(page.getByRole("heading", { name: "Workflow Audit", exact: true })).toBeVisible();
  await expect(page.getByText("Seeded workflow audit for UI verification.")).toBeVisible();
  await expect(page.getByText("Workflow inventory")).toBeVisible();

  await page.getByRole("button", { name: /Seeded inbound qualification Supported/ }).click();
  await expect(page.getByText("Receive inbound request")).toBeVisible();
  await expect(page.getByText("Book a call")).toBeVisible();
  await expect(page.getByText("Approval point")).toBeVisible();
  await expect(page.locator("li").filter({ hasText: "Book a call" }).getByText("Inferred")).toBeVisible();
  await expect(page.locator("li").filter({ hasText: "Receive inbound request" }).getByText("Verified")).toBeVisible();

  await page.getByRole("button", { name: /Inbound requests wait for one person/ }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("Prospects wait and may choose a competitor.");
  await expect(dialog).toContainText("Root-cause hypothesis");
  await expect(dialog).toContainText("Give the inbound queue a named owner");
  await expect(dialog).toContainText("Why this priority");

  await dialog.getByLabel("Finding status").selectOption("accepted");
  await dialog.getByRole("button", { name: "Update status" }).click();
  await expect(page.getByText("Finding status updated.")).toBeVisible();
  await expect(dialog.locator("span").filter({ hasText: /^Accepted$/ })).toBeVisible();

  await dialog.getByRole("button", { name: "Close" }).last().click();
  await page.reload();
  await page.getByRole("button", { name: /Inbound requests wait for one person/ }).click();
  await expect(page.getByRole("dialog").locator("span").filter({ hasText: /^Accepted$/ })).toBeVisible();
});

test("surfaces the AI requirement when no provider is configured", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Workflow AI ${Date.now()}`);
  await activateCompany(request, company.id);
  seedEvidence(request, company.id, {
    url: "https://e2e.example/contact",
    statement: "The team replies to inbound requests by email.",
  });
  seedFinding(request, company.id, { dimension: "conversion", problem: "Inbound replies are manual." });

  await page.goto("/workflow-audit");
  await page.getByRole("button", { name: "Run audit", exact: true }).click();
  await expect(page.getByText("The workflow audit did not complete.")).toBeVisible();
  await expect(page.getByText(/No AI provider is configured/)).toBeVisible();
});

test("audits are isolated per company", async ({ page, request }) => {
  const companyA = await seedCompany(request, `E2E Audit Iso A ${Date.now()}`);
  const companyB = await seedCompany(request, `E2E Audit Iso B ${Date.now()}`);
  seedWorkflowAudit(request, companyA.id);

  await activateCompany(request, companyB.id);
  await page.goto("/workflow-audit");
  await expect(page.getByText("No workflow audit yet")).toBeVisible();

  await activateCompany(request, companyA.id);
  await page.goto("/workflow-audit");
  await expect(page.getByRole("button", { name: /Seeded inbound qualification Supported/ })).toBeVisible();
});
