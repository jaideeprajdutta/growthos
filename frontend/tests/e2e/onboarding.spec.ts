import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { authHeaders } from "./auth-state";

const API = "http://localhost:8301/api/v1";
const DRAFT_KEY = "growthos:onboarding:draft:v1";
const WEBSITE = "https://e2e-onboarding.example";
const INDUSTRY = "B2B software";
const TARGET_CUSTOMER = "Operations leads at 50–200 person agencies who manage client reporting manually";

interface CompanyRecord {
  id: string;
  name: string;
  website: string;
  isActive: boolean;
  businessModel: string;
  industry: string;
  targetAudience: string;
}

interface ObjectiveRecord {
  id: string;
  objectiveType: string;
  customObjective?: string;
  isPrimary: boolean;
}

async function apiGet<T>(request: APIRequestContext, pathName: string): Promise<T> {
  const response = await request.get(`${API}${pathName}`, { headers: authHeaders() });
  expect(response.ok(), `GET ${pathName} failed with ${response.status()}`).toBeTruthy();
  return response.json() as Promise<T>;
}

async function fillCompanyStep(page: Page, companyName: string) {
  await page.goto("/companies/onboarding");
  await expect(page.getByRole("heading", { name: "Set up your company" })).toBeVisible();
  await page.getByLabel("Company name").fill(companyName);
  await page.getByLabel("Website").fill(WEBSITE);
  await page.getByLabel("Business model").selectOption("saas");
  await page.getByLabel("Industry").fill(INDUSTRY);
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByLabel("Primary growth objective")).toBeVisible();
}

test("collects only the six onboarding fields", async ({ page }) => {
  await page.goto("/companies/onboarding");

  await expect(page.getByLabel("Company name")).toBeVisible();
  await expect(page.getByLabel("Website")).toBeVisible();
  await expect(page.getByLabel("Business model")).toBeVisible();
  await expect(page.getByLabel("Industry")).toBeVisible();
  await expect(page.getByText("Why this matters.", { exact: false })).toHaveCount(4);

  await page.getByLabel("Company name").fill(`E2E Onboarding Fields ${Date.now()}`);
  await page.getByLabel("Website").fill(WEBSITE);
  await page.getByLabel("Business model").selectOption("saas");
  await page.getByLabel("Industry").fill(INDUSTRY);
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByLabel("Primary growth objective")).toBeVisible();
  await expect(page.getByLabel("Target customer description")).toBeVisible();
  await expect(page.getByLabel("Business stage")).toHaveCount(0);
  await expect(page.getByLabel("Revenue model")).toHaveCount(0);
  expect(
    await page.locator('[name="businessStage"], [name="revenueModel"]').count()
  ).toBe(0);

  await page.getByLabel("Primary growth objective").selectOption("other");
  await expect(page.getByLabel("Custom objective")).toBeVisible();
  await expect(page.getByText("Why this matters.", { exact: false })).toHaveCount(3);
});

test("persists a draft and clears it on start over", async ({ page }) => {
  const companyName = `E2E Onboarding Draft ${Date.now()}`;
  await fillCompanyStep(page, companyName);
  await page.getByLabel("Primary growth objective").selectOption("conversion");
  await page.getByLabel("Target customer description").fill(TARGET_CUSTOMER);

  await expect.poll(() => page.evaluate((key) => window.localStorage.getItem(key), DRAFT_KEY)).toContain(companyName);

  await page.reload();
  await expect(page.getByLabel("Company name")).toHaveValue(companyName);
  await expect(page.getByLabel("Website")).toHaveValue(WEBSITE);
  await expect(page.getByLabel("Business model")).toHaveValue("saas");
  await expect(page.getByLabel("Industry")).toHaveValue(INDUSTRY);

  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByLabel("Primary growth objective")).toHaveValue("conversion");
  await expect(page.getByLabel("Target customer description")).toHaveValue(TARGET_CUSTOMER);

  await page.getByRole("button", { name: "Start over" }).click();
  await expect(page.getByLabel("Company name")).toHaveValue("");
  expect(await page.evaluate((key) => window.localStorage.getItem(key), DRAFT_KEY)).toBeNull();
});

test("validates the objectives and creates one primary objective on the overview", async ({ page, request }) => {
  const companyName = `E2E Onboarding Success ${Date.now()}`;
  const customObjective = "Grow enterprise trials by 25%";

  await fillCompanyStep(page, companyName);

  // A primary objective is required before moving past the growth focus step.
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByText("Choose a primary growth objective.")).toBeVisible();

  // Selecting "other" requires a custom description.
  await page.getByLabel("Primary growth objective").selectOption("other");
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByText("Describe your custom objective.")).toBeVisible();

  await page.getByLabel("Custom objective").fill(customObjective);
  await page.getByLabel("Target customer description").fill(TARGET_CUSTOMER);
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByText("Review your answers")).toBeVisible();
  await page.getByRole("button", { name: "Confirm and create company" }).click();

  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await expect(page.getByText("Company created", { exact: true })).toBeVisible();
  await expect(page.getByText(`${companyName} is ready.`)).toBeVisible();
  expect(await page.evaluate((key) => window.localStorage.getItem(key), DRAFT_KEY)).toBeNull();

  const companies = await apiGet<CompanyRecord[]>(request, "/companies");
  const company = companies.find((entry) => entry.name === companyName);
  if (!company) throw new Error(`Company ${companyName} was not created.`);
  expect(company).toMatchObject({
    website: WEBSITE,
    isActive: true,
    businessModel: "saas",
    industry: INDUSTRY,
    targetAudience: TARGET_CUSTOMER,
  });

  const objectives = await apiGet<ObjectiveRecord[]>(request, `/companies/${company.id}/growth-objectives`);
  expect(objectives).toHaveLength(1);
  expect(objectives[0]).toMatchObject({
    objectiveType: "other",
    customObjective,
    isPrimary: true,
  });
});
