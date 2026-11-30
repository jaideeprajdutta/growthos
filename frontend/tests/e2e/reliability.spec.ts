import { expect, test } from "@playwright/test";
import { activateCompany, seedCompany, seedExperiment, seedOpportunity } from "./api";
import { authHeaders } from "./auth-state";

const API = "http://localhost:8301/api/v1";

test("a sanitised ?next target is honoured after login", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Reliability Redirect ${Date.now()}`);
  await activateCompany(request, company.id);

  await page.goto("/");
  await page.evaluate(() => window.localStorage.removeItem("growthos_token"));
  await page.goto("/login?next=%2Fanalytics");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();

  await page.getByLabel("Email", { exact: true }).fill("e2e@growthos.test");
  await page.getByLabel("Password", { exact: true }).fill("E2EPassword123!");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();

  await expect(page).toHaveURL(/\/analytics$/);
  await expect(page.getByRole("heading", { name: "Analytics" })).toBeVisible();
});

test("an external ?next target falls back to the overview", async ({ page }) => {
  await page.goto("/");
  await page.evaluate(() => window.localStorage.removeItem("growthos_token"));
  await page.goto("/login?next=https%3A%2F%2Fevil.example%2Fsteal");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();

  await page.getByLabel("Email", { exact: true }).fill("e2e@growthos.test");
  await page.getByLabel("Password", { exact: true }).fill("E2EPassword123!");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();

  await expect(page).toHaveURL("http://localhost:3101/");
  await expect(page).not.toHaveURL(/evil\.example/);
});

test("research validates the website URL before starting a run", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Reliability Research ${Date.now()}`);
  await activateCompany(request, company.id);
  await page.goto("/bi");
  await expect(page.getByText("No research yet")).toBeVisible();

  await page.getByLabel("Website URL").fill("not-a-url");
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page.getByText("Enter a valid http(s) website URL, e.g. https://example.com")).toBeVisible();
  await expect(page.getByText("No research yet")).toBeVisible();

  await page.getByLabel("Website URL").fill("https://e2e-research.example");
  await expect(page.getByText("Enter a valid http(s) website URL, e.g. https://example.com")).toHaveCount(0);
});

test("an opportunity without a description does not crash the list", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Reliability Opportunity ${Date.now()}`);
  await activateCompany(request, company.id);
  const title = "E2E opportunity with no description";
  await seedOpportunity(request, company.id, { title });

  await page.goto("/opportunities");
  await expect(page.getByRole("table")).toContainText(title);
  await page.getByLabel("Search opportunities").fill("no description");
  await expect(page.getByRole("table")).toContainText(title);
});

test("Add task keeps the selected experiment", async ({ page, request }) => {
  const suffix = Date.now();
  const company = await seedCompany(request, `E2E Reliability Execution ${suffix}`);
  await activateCompany(request, company.id);
  const first = await seedExperiment(request, company.id, { name: `E2E first experiment ${suffix}` });
  const second = await seedExperiment(request, company.id, { name: `E2E second experiment ${suffix}` });

  await page.goto("/execution");
  const experimentSelect = page.getByLabel("Experiment for new task");
  await expect(experimentSelect).toBeVisible();
  await experimentSelect.selectOption(second.id);
  await page.getByRole("button", { name: "Add task", exact: true }).first().click();

  const dialog = page.getByRole("dialog", { name: "Add execution task" });
  await expect(dialog).toBeVisible();
  const title = `E2E task for second experiment ${suffix}`;
  await dialog.getByLabel("Task").fill(title);
  await dialog.getByRole("button", { name: "Add task", exact: true }).click();

  await expect.poll(async () => {
    const response = await request.get(`${API}/companies/${company.id}/experiments/${second.id}/tasks`, { headers: authHeaders() });
    const tasks = (await response.json()) as { title: string }[];
    return tasks.some((task) => task.title === title);
  }).toBeTruthy();

  const firstResponse = await request.get(`${API}/companies/${company.id}/experiments/${first.id}/tasks`, { headers: authHeaders() });
  const firstTasks = (await firstResponse.json()) as { title: string }[];
  expect(firstTasks.some((task) => task.title === title)).toBeFalsy();
});

test("integrations validate JSON settings and offer every status", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Reliability Integrations ${Date.now()}`);
  await activateCompany(request, company.id);
  await page.goto("/integrations");
  await expect(page.getByText("Provider catalog")).toBeVisible();
  await expect(page.getByText("Not connected").first()).toBeVisible();

  await page.getByRole("button", { name: "Record integration" }).first().click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.locator("select").nth(1).locator("option[value='connected']")).toHaveCount(1);

  await dialog.getByPlaceholder("{}").fill("not json");
  await dialog.getByRole("button", { name: "Record integration" }).click();
  await expect(dialog.getByText("Settings must be a valid JSON object, e.g. {}.")).toBeVisible();

  await dialog.getByPlaceholder("{}").fill("{}");
  await dialog.getByRole("button", { name: "Record integration" }).click();
  await expect(dialog).toHaveCount(0);
});

test("creating a second experiment for one opportunity shows a clear error", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Reliability Duplicate Experiment ${Date.now()}`);
  await activateCompany(request, company.id);
  const opportunity = await seedOpportunity(request, company.id, { title: "E2E duplicate experiment opportunity" });

  await page.goto("/opportunities");
  await page.getByRole("button", { name: `View ${opportunity.title}` }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Create experiment" }).click();
  await expect(dialog.getByRole("table")).toBeVisible();
  await dialog.getByRole("button", { name: "Create experiment" }).click();
  await expect(dialog.getByText("An experiment already exists for this opportunity.")).toBeVisible();
});
