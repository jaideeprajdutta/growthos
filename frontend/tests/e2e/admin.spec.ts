import { expect, test, type APIRequestContext } from "@playwright/test";
import { authHeaders } from "./auth-state";
import { grantPlatformAdmin, seedCompany, seedOpportunity } from "./api";
import type { AdminAnalytics, AdminFeedback } from "@/types";

const API = "http://localhost:8301/api/v1";
const ADMIN = {
  email: "admin@growthos.test",
  password: "AdminPassword123!",
  displayName: "E2E Product Owner",
};

async function registerOrLoginAdmin(request: APIRequestContext): Promise<string> {
  let response = await request.post(`${API}/auth/register`, { data: ADMIN });
  if (response.status() === 409) {
    response = await request.post(`${API}/auth/login`, {
      data: { email: ADMIN.email, password: ADMIN.password },
    });
  }
  expect(response.ok(), `admin authentication failed with ${response.status()}`).toBeTruthy();
  const body = (await response.json()) as { token: string; user: { id: string; isAdmin: boolean } };
  const headers = { Authorization: `Bearer ${body.token}` };
  if (!body.user.isAdmin) {
    grantPlatformAdmin(request, body.user.id);
    const verified = await request.get(`${API}/auth/me`, { headers });
    expect(verified.ok()).toBeTruthy();
    expect(((await verified.json()) as { isAdmin: boolean }).isAdmin).toBe(true);
  }
  return body.token;
}

test("admin sees real analytics and feedback and can update a submission's status", async ({ page, request }) => {
  const adminToken = await registerOrLoginAdmin(request);
  const adminHeaders = { Authorization: `Bearer ${adminToken}` };
  const stamp = Date.now();

  // Create genuine product events through the normal user's workspace.
  const company = await seedCompany(request, `E2E Admin ${stamp}`);
  await seedOpportunity(request, company.id, { title: `Admin opportunity ${stamp}` });
  const feedbackMessage = `Admin review feedback ${stamp}: the prioritisation checklist is clear.`;
  const submitted = await request.post(`${API}/feedback`, {
    headers: authHeaders(),
    data: {
      category: "general",
      message: feedbackMessage,
      context: "Checking the admin review flow.",
      rating: 5,
    },
  });
  expect(submitted.status()).toBe(201);
  const savedFeedback = (await submitted.json()) as { id: string };

  const analyticsResponse = await request.get(`${API}/admin/analytics?days=30`, { headers: adminHeaders });
  expect(analyticsResponse.ok()).toBeTruthy();
  const analytics = (await analyticsResponse.json()) as AdminAnalytics;
  expect(analytics.totals.companiesCreated).toBeGreaterThanOrEqual(1);
  expect(analytics.daily.reduce((total, point) => total + point.events, 0)).toBeGreaterThan(0);

  // Sign in through the UI so the browser session is the allowlisted admin.
  await page.goto("/");
  await page.evaluate(() => window.localStorage.removeItem("growthos_token"));
  await page.goto("/login");
  await page.getByLabel("Email", { exact: true }).fill(ADMIN.email);
  await page.getByLabel("Password", { exact: true }).fill(ADMIN.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await expect(page.getByLabel("Main navigation").getByRole("link", { name: "Admin" })).toBeVisible();

  await page.goto("/admin");
  await expect(page.getByRole("heading", { name: "Admin", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Event totals" })).toBeVisible();
  await expect(page.getByText("How these numbers are counted")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Activation funnel" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Daily product events" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Customer feedback" })).toBeVisible();

  const funnelRow = page.getByRole("row").filter({ hasText: "Registered → created a company" });
  await expect(funnelRow).toBeVisible();
  await expect(funnelRow).toContainText("Users who performed the first event in the selected date range.");

  const feedbackRow = page.getByRole("row").filter({ hasText: feedbackMessage });
  await expect(feedbackRow).toBeVisible();
  await expect(feedbackRow).toContainText("e2e@growthos.test");

  const rangeResponse = page.waitForResponse(
    (response) => response.url().includes("/admin/analytics?days=7") && response.status() === 200
  );
  await page.getByLabel("Date range").selectOption("7");
  await rangeResponse;

  await page
    .getByRole("row")
    .filter({ hasText: feedbackMessage })
    .getByLabel(/Change status for feedback/)
    .selectOption("reviewing");
  await expect(page.getByRole("row").filter({ hasText: feedbackMessage })).toContainText("Reviewing");

  const adminFeedbackResponse = await request.get(`${API}/admin/feedback?status=reviewing`, {
    headers: adminHeaders,
  });
  expect(adminFeedbackResponse.ok()).toBeTruthy();
  const reviews = (await adminFeedbackResponse.json()) as AdminFeedback[];
  expect(reviews.some((item) => item.id === savedFeedback.id)).toBe(true);

  await page.getByLabel("Status filter").selectOption("reviewing");
  await expect(page.getByRole("row").filter({ hasText: feedbackMessage })).toBeVisible();
});

test("normal users see a clear denial and cannot call admin endpoints", async ({ page, request }) => {
  let adminRequests = 0;
  page.on("request", (browserRequest) => {
    if (new URL(browserRequest.url()).pathname.startsWith("/api/v1/admin/")) adminRequests += 1;
  });

  await page.goto("/admin");
  await expect(page.getByRole("heading", { name: "Admin access required" })).toBeVisible();
  await expect(page.getByText(/This area is for product owners/)).toBeVisible();
  await expect(page.getByLabel("Main navigation").getByRole("link", { name: "Admin" })).toHaveCount(0);
  await expect(page.getByLabel("Date range")).toHaveCount(0);
  expect(adminRequests).toBe(0);

  const analytics = await request.get(`${API}/admin/analytics?days=30`, { headers: authHeaders() });
  expect(analytics.status()).toBe(403);
  const feedback = await request.get(`${API}/admin/feedback`, { headers: authHeaders() });
  expect(feedback.status()).toBe(403);
  const update = await request.patch(`${API}/admin/feedback/any-id/status`, {
    headers: authHeaders(),
    data: { status: "resolved" },
  });
  expect(update.status()).toBe(403);
});
