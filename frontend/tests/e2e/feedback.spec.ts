import { expect, test, type Page } from "@playwright/test";
import { authHeaders } from "./auth-state";
import type { Feedback } from "@/types";

const API = "http://localhost:8301/api/v1";

async function openFeedbackDialog(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "Send feedback" }).click();
  return page.getByRole("dialog", { name: "Send feedback" });
}

test("submits feedback, confirms it, and persists it only in the sender's workspace", async ({ page, request }) => {
  const stamp = Date.now();
  const message = `E2E feedback ${stamp}: the prioritisation view helped me choose my first experiment.`;
  const dialog = await openFeedbackDialog(page);

  await dialog.getByLabel("Category").selectOption("feature");
  await dialog.getByLabel("Feedback message").fill(message);
  await dialog.getByLabel("What were you trying to accomplish? (optional)").fill(
    "I wanted to understand which growth opportunity to run first."
  );
  await dialog.getByLabel("Rating (optional)").selectOption("4");
  await dialog.getByRole("button", { name: "Submit feedback" }).click();

  await expect(dialog.getByRole("heading", { name: "Feedback received" })).toBeVisible();
  await expect(dialog.getByText(/We saved your feature request in your workspace/)).toBeVisible();

  const response = await request.get(`${API}/feedback`, { headers: authHeaders() });
  expect(response.ok()).toBeTruthy();
  const items = (await response.json()) as Feedback[];
  const saved = items.find((item) => item.message === message);
  if (!saved) throw new Error("Submitted feedback was not returned by the feedback API.");
  expect(saved.category).toBe("feature");
  expect(saved.rating).toBe(4);
  expect(saved.context).toContain("growth opportunity");
  expect(saved.status).toBe("new");

  // A second account in a different workspace must not see the submission.
  const outsider = await request.post(`${API}/auth/register`, {
    data: {
      email: `feedback-outsider-${stamp}-${Math.random().toString(36).slice(2, 8)}@growthos.test`,
      password: "OutsiderPassword123!",
      displayName: "Feedback Outsider",
    },
  });
  expect(outsider.ok()).toBeTruthy();
  const { token } = (await outsider.json()) as { token: string };
  const scopedResponse = await request.get(`${API}/feedback`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  expect(scopedResponse.ok()).toBeTruthy();
  const outsiderItems = (await scopedResponse.json()) as Feedback[];
  expect(outsiderItems.some((item) => item.id === saved.id)).toBe(false);
});

test("validates short messages and out-of-range ratings before calling the API", async ({ page }) => {
  const dialog = await openFeedbackDialog(page);
  let submissions = 0;
  page.on("request", (request) => {
    if (request.method() === "POST" && request.url().includes("/api/v1/feedback")) submissions += 1;
  });

  await dialog.getByLabel("Feedback message").fill("Too short");
  await dialog.getByRole("button", { name: "Submit feedback" }).click();
  await expect(dialog.getByText("Add at least 10 characters so we can understand the feedback.")).toBeVisible();

  await dialog.getByLabel("Feedback message").fill("This feedback message is long enough to be accepted.");
  const rating = dialog.getByLabel("Rating (optional)");
  await rating.evaluate((element) => {
    const select = element as HTMLSelectElement;
    const option = document.createElement("option");
    option.value = "6";
    option.textContent = "6";
    select.append(option);
  });
  await rating.selectOption("6");
  await dialog.getByRole("button", { name: "Submit feedback" }).click();

  await expect(dialog.getByText("Choose a rating between 1 and 5.")).toBeVisible();
  expect(submissions).toBe(0);
});

test("offers feedback from the mobile navigation drawer", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/");
  await page.getByRole("button", { name: "Open menu" }).click();
  const menu = page.getByRole("dialog", { name: "Navigation" });
  await expect(menu.getByRole("button", { name: "Send feedback" })).toBeVisible();
  await menu.getByRole("button", { name: "Send feedback" }).click();

  await expect(page.getByRole("dialog", { name: "Send feedback" })).toBeVisible();
  await expect(page.getByRole("dialog", { name: "Navigation" })).toHaveCount(0);
});
