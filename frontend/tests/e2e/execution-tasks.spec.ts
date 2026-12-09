import { expect, test, type APIRequestContext } from "@playwright/test";
import { activateCompany, getExecutionTasks, seedCompany, seedExecutionTask, seedExperiment } from "./api";
import { authHeaders } from "./auth-state";

const API = "http://localhost:8301/api/v1";

async function apiStatus(request: APIRequestContext, companyId: string, taskId: string, status: string, expectedVersion: number) {
  const response = await request.post(`${API}/companies/${companyId}/execution-tasks/${taskId}/status`, {
    headers: authHeaders(),
    data: { status, expectedVersion, note: status === "completed" ? "Delivered upstream work." : undefined },
  });
  expect(response.ok(), `status ${status} failed: ${await response.text()}`).toBeTruthy();
  return response.json();
}

test.use({ viewport: { width: 1280, height: 900 } });

test("creates a work item, moves it through delivery and records completion", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Execution ${Date.now()}`);
  await activateCompany(request, company.id);

  await page.goto("/execution");
  await page.getByRole("button", { name: "New work item" }).first().click();
  const createDialog = page.getByRole("dialog");
  await createDialog.getByLabel("Title").fill("E2E execution item");
  await createDialog.getByLabel("Priority").fill("4");
  await createDialog.getByRole("button", { name: "Create work item" }).click();
  await expect(page.getByText("Work item created.")).toBeVisible();

  await page.getByRole("button", { name: /E2E execution item/ }).first().click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();

  await dialog.getByLabel("New task status").selectOption("ready");
  await dialog.getByRole("button", { name: "Update status" }).click();
  await expect(page.getByText("Status changed to Ready.")).toBeVisible();
  await expect(dialog).toContainText("v2");

  await dialog.getByLabel("New task status").selectOption("in_progress");
  await dialog.getByRole("button", { name: "Update status" }).click();
  await expect(page.getByText("Status changed to In progress.")).toBeVisible();
  await expect(dialog).toContainText("v3");

  await dialog.getByLabel("Progress message").fill("Mapped the current flow and drafted the change.");
  await dialog.getByLabel("Progress percent").fill("60");
  await dialog.getByRole("button", { name: "Save progress" }).click();
  await expect(page.getByText("Progress recorded.")).toBeVisible();
  await expect(dialog).toContainText("v4");

  await dialog.getByLabel("Completion notes (required)").fill("Delivered the reviewed flow and recorded the evidence.");
  await dialog.getByLabel("Completion evidence reference").fill("Reviewed flow");
  await dialog.getByRole("button", { name: "Complete task" }).click();
  await expect(page.getByText("Delivery recorded. Business impact is not implied.")).toBeVisible();

  const tasks = await getExecutionTasks(request, company.id);
  expect(tasks.find((task) => task.title === "E2E execution item")?.status).toBe("completed");
});

test("an incomplete dependency blocks Ready and explains why", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Dependency ${Date.now()}`);
  await activateCompany(request, company.id);
  const upstream = await seedExecutionTask(request, company.id, { title: "E2E upstream prerequisite" });
  await seedExecutionTask(request, company.id, {
    title: "E2E downstream work",
    dependsOn: [upstream.id],
  });

  await page.goto("/execution");
  await page.getByRole("button", { name: /E2E downstream work/ }).first().click();
  let dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("E2E upstream prerequisite");
  await expect(dialog).toContainText("blocks this task");

  await dialog.getByLabel("New task status").selectOption("ready");
  await dialog.getByRole("button", { name: "Update status" }).click();
  await expect(dialog.getByText(/depends on incomplete work/)).toBeVisible();
  await dialog.getByRole("button", { name: "Close" }).last().click();

  const ready = await apiStatus(request, company.id, upstream.id, "ready", 1);
  const started = await apiStatus(request, company.id, upstream.id, "in_progress", ready.version);
  const completed = await apiStatus(request, company.id, upstream.id, "completed", started.version);
  expect(completed.status).toBe("completed");

  await page.reload();
  await page.getByRole("button", { name: /E2E downstream work/ }).first().click();
  dialog = page.getByRole("dialog");
  await expect(dialog).not.toContainText("blocks this task");
  await dialog.getByLabel("New task status").selectOption("ready");
  await dialog.getByRole("button", { name: "Update status" }).click();
  await expect(page.getByText("Status changed to Ready.")).toBeVisible();
});

test("board view, filters and company isolation work", async ({ page, request }) => {
  const companyA = await seedCompany(request, `E2E Board A ${Date.now()}`);
  const companyB = await seedCompany(request, `E2E Board B ${Date.now()}`);
  await seedExecutionTask(request, companyA.id, { title: "E2E backlog card", priority: 2 });
  const inProgress = await seedExecutionTask(request, companyA.id, { title: "E2E active card", priority: 4 });
  await apiStatus(request, companyA.id, inProgress.id, "ready", 1);

  await activateCompany(request, companyA.id);
  await page.goto("/execution");
  await page.getByRole("button", { name: "Board view" }).click();
  await expect(page.getByRole("heading", { name: "Backlog" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Completed" })).toBeVisible();
  await expect(page.getByText("E2E backlog card")).toBeVisible();
  await expect(page.getByText("E2E active card")).toBeVisible();

  await page.getByLabel("Filter by status").selectOption("ready");
  await expect(page.getByText("E2E active card")).toBeVisible();
  await expect(page.getByText("E2E backlog card")).toHaveCount(0);

  await activateCompany(request, companyB.id);
  await page.goto("/execution");
  await expect(page.getByText("No work items yet")).toBeVisible();
});

test("converts an experiment into execution work without duplicating it", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Source ${Date.now()}`);
  await activateCompany(request, company.id);
  const experiment = await seedExperiment(request, company.id, { name: "E2E source experiment" });

  await page.goto(`/experiments/${experiment.id}`);
  await page.getByRole("button", { name: "Create execution task" }).click();
  await expect(page.getByText("Execution work item created from the experiment.")).toBeVisible();
  await expect(page.getByRole("button", { name: /Execution \(1\)/ })).toBeVisible();

  await page.goto("/execution");
  await expect(page.getByRole("button", { name: /E2E source experiment/ }).first()).toBeVisible();
});

test("surfaces an execution list error state", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Execution Error ${Date.now()}`);
  await activateCompany(request, company.id);
  await page.route("**/api/v1/companies/**/execution-tasks", (route) => route.abort());
  await page.goto("/execution");
  await expect(page.getByText("Couldn't load execution work")).toBeVisible();
});
