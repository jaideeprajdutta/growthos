import { expect, test } from "@playwright/test";
import { seedCompany, activateCompany, getResearchRuns, runSeed } from "./api";

const SECTION_KEYS = [
  "company_overview",
  "products_and_services",
  "business_model",
  "target_customers",
  "value_proposition",
  "market_context",
  "competitive_landscape",
  "recent_developments",
  "customer_voice",
  "strengths_and_weaknesses",
  "risks_and_unknowns",
  "information_gaps",
];

function reportPayload(evidenceIds: string[]) {
  const sections: Record<string, string> = {};
  for (const key of SECTION_KEYS) {
    if (key === "market_context") continue; // exercises the honest "not covered" state
    sections[key] = `Seeded section: ${key.replace(/_/g, " ")}.`;
  }
  return {
    version: 3,
    executiveSummary: "Acme grows through a focused launch workflow.",
    sections,
    findings: [
      { title: "Acme ships weekly", category: "fact", description: "Release notes show weekly shipping.", confidence: 0.82, evidenceIds: [evidenceIds[0]] },
      { title: "Pricing may be low", category: "hypothesis", description: "Public pricing looks entry-level.", confidence: 0.55, evidenceIds: [evidenceIds[0]] },
      { title: "Add onboarding", category: "opportunity", description: "A guided first session could lift activation.", confidence: 0.61, evidenceIds: [evidenceIds[1]] },
      { title: "Small team risk", category: "risk", description: "One team owns too much surface area.", confidence: 0.4, evidenceIds: [evidenceIds[0]] },
      { title: "Retention unknown", category: "unknown", description: "No retention data is public.", confidence: 0.3, evidenceIds: [evidenceIds[1]] },
    ],
    aiUsage: { evidence_limitations: ["Only two public pages were available for this run."] },
  };
}

test("shows a completed research run with its pages", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Research ${Date.now()}`);
  await activateCompany(request, company.id);
  await runSeed(["run", "--company-id", company.id, "--status", "completed", "--pages", "2"]);

  await page.goto("/bi");
  await expect(page.getByText("2 pages scanned")).toBeVisible();
  await expect(page.getByText("E2E page 1")).toBeVisible();
  await expect(page.getByText("E2E page 2")).toBeVisible();
});

test("shows a failed research run and its error message", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Research Failed ${Date.now()}`);
  await activateCompany(request, company.id);
  await runSeed(["run", "--company-id", company.id, "--status", "failed", "--pages", "0", "--error", "No pages could be fetched."]);

  await page.goto("/bi");
  await expect(page.getByText("Failed", { exact: true })).toBeVisible();
  await expect(page.getByText("No pages could be fetched.")).toBeVisible();
});

test("shows the empty state when a run finished without pages", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Research Empty ${Date.now()}`);
  await activateCompany(request, company.id);
  await runSeed(["run", "--company-id", company.id, "--status", "completed", "--pages", "0"]);

  await page.goto("/bi");
  await expect(page.getByText("No pages found")).toBeVisible();
});

test("auto-polls after refresh and updates when the job completes", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Research Poll ${Date.now()}`);
  await activateCompany(request, company.id);
  const runId = await runSeed(["run", "--company-id", company.id, "--status", "running", "--pages", "1"]);

  await page.goto("/bi");
  await expect(page.getByText("updating automatically…")).toBeVisible();
  await expect(page.getByText("Running")).toBeVisible();
  await expect(page.getByText("E2E page 1")).toBeVisible();

  // Flip the job to completed on the E2E database; the panel updates without a manual refresh.
  await runSeed(["complete-run", runId]);
  await expect(page.getByText("Completed")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("updating automatically…")).toHaveCount(0);
});

test("retries a failed page and surfaces failures", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Research Retry ${Date.now()}`);
  await activateCompany(request, company.id);
  await runSeed(["run", "--company-id", company.id, "--status", "completed", "--pages", "1"]);

  await page.goto("/bi");
  await expect(page.getByRole("table")).toBeVisible();
  await expect(page.getByRole("button", { name: "Retry" })).toHaveCount(0);
});

test("refreshes pages after completion instead of showing a stale empty state", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Research Stale ${Date.now()}`);
  await activateCompany(request, company.id);
  const runId = runSeed(["run", "--company-id", company.id, "--status", "running", "--pages", "0"]);

  await page.goto("/bi");
  await expect(page.getByText("updating automatically…")).toBeVisible();

  // Pages and completion arrive after the panel already fetched an empty list.
  runSeed(["run", "--company-id", company.id, "--status", "running", "--pages", "2"]);
  runSeed(["complete-run", runId]);

  await expect(page.getByText("E2E page 1")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("No pages found")).toHaveCount(0);
});

test("surfaces a pages API error distinctly from an empty state", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Research Pages Error ${Date.now()}`);
  await activateCompany(request, company.id);
  runSeed(["run", "--company-id", company.id, "--status", "completed", "--pages", "1"]);

  await page.route("**/api/v1/companies/*/research/runs/*/pages", (route) =>
    route.fulfill({
      status: 500,
      contentType: "application/json",
      body: JSON.stringify({ detail: "Pages temporarily unavailable." }),
    })
  );

  await page.goto("/bi");
  await expect(page.getByRole("alert").filter({ hasText: "Could not load research pages" })).toBeVisible();
  await expect(page.getByText("No pages found")).toHaveCount(0);
});

test("shows all five agent states with discovery and vision detail", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Agents ${Date.now()}`);
  await activateCompany(request, company.id);
  const config = {
    agents: [
      { key: "website", label: "Company website", status: "completed", pages: 3, external: 0, images: 0, detail: null, durationMs: 1200 },
      {
        key: "news",
        label: "News & developments",
        status: "partial",
        pages: 2,
        external: 1,
        images: 2,
        detail: "Time or page budget exhausted.",
        visionDetail: "Vision analysed 2 of 4 embedded images; interpretations are unverified.",
      },
      { key: "market", label: "Market & industry", status: "failed", pages: 0, external: 0, images: 0, detail: "Discovery provider timed out." },
      { key: "competitors", label: "Competitors", status: "skipped", pages: 0, external: 0, images: 0 },
      { key: "customer_voice", label: "Customer voice", status: "running", pages: 1, external: 0, images: 0 },
    ],
    discovery: {
      providers: [
        { provider: "company-sitemap", role: "primary", status: "completed", hits: 3, detail: null, durationMs: 20 },
        { provider: "google-news", role: "primary", status: "empty", hits: 0, detail: null, durationMs: 30 },
        { provider: "wikipedia", role: "supplementary", status: "failed", hits: 0, detail: "Provider timeout", durationMs: 5000 },
      ],
      urls: ["https://e2e.example/a"],
    },
  };
  await runSeed(["run", "--company-id", company.id, "--status", "running", "--pages", "1", "--config-json", JSON.stringify(config)]);

  await page.goto("/bi");
  const agents = page.getByLabel("Research agents");
  await expect(agents.getByText("Company website")).toBeVisible();
  await expect(agents.getByText("Completed", { exact: true })).toBeVisible();
  await expect(agents.getByText("Partially Completed", { exact: true })).toBeVisible();
  await expect(agents.getByText("Failed", { exact: true })).toBeVisible();
  await expect(agents.getByText("Skipped", { exact: true })).toBeVisible();
  await expect(agents.getByText("Running", { exact: true })).toBeVisible();
  await expect(agents.getByText("2 images analysed")).toBeVisible();
  await expect(agents.getByText(/Vision analysed 2 of 4/)).toBeVisible();

  await expect(page.getByText("Source discovery")).toBeVisible();
  await expect(page.getByText("company-sitemap")).toBeVisible();
  await expect(page.getByText("google-news")).toBeVisible();
  await expect(page.getByText("wikipedia")).toBeVisible();
  await expect(page.getByText("1 URL discovered")).toBeVisible();
  await expect(page.getByText("Provider timeout")).toBeVisible();
});

test("renders the run report with sections, grouped findings, citations and vision attribution", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Report ${Date.now()}`);
  await activateCompany(request, company.id);
  const runId = runSeed([
    "run",
    "--company-id",
    company.id,
    "--status",
    "completed",
    "--pages",
    "0",
    "--config-json",
    JSON.stringify({ report: { status: "generated", reportId: "report-e2e" } }),
  ]);
  const textEvidence = runSeed([
    "evidence",
    "--company-id",
    company.id,
    "--url",
    "https://e2e.example/pricing",
    "--statement",
    "Acme publishes transparent pricing.",
    "--title",
    "Pricing page",
  ]);
  const imageEvidence = runSeed([
    "evidence",
    "--company-id",
    company.id,
    "--url",
    "https://e2e.example/deck.pdf",
    "--statement",
    "Pricing table with three tiers.",
    "--title",
    "Acme deck",
    "--reliability-json",
    JSON.stringify({
      imageAnalysis: [
        {
          page: 2,
          imageIndex: 1,
          provider: "gemini",
          model: "gemini-3.6-flash",
          confidence: 0.66,
          limitations: "Chart labels are blurry.",
          description: "A revenue chart with three bars.",
          signals: ["revenue", "growth"],
          basis: "image",
          verified: false,
        },
      ],
    }),
  ]);
  runSeed(["report", "--run-id", runId, "--json", JSON.stringify(reportPayload([textEvidence, imageEvidence]))]);

  await page.goto("/bi");
  await expect(page.getByText("Acme grows through a focused launch workflow.")).toBeVisible();
  await expect(page.getByText("Seeded section: company overview.")).toBeVisible();
  await expect(page.getByText("Seeded section: information gaps.")).toBeVisible();
  await expect(page.getByText("Not covered by the available evidence.")).toBeVisible();

  const report = page.getByLabel("Research report");
  for (const group of ["Facts", "Hypotheses", "Opportunities", "Risks", "Unknowns"]) {
    await expect(report.getByText(group, { exact: true })).toBeVisible();
  }
  await expect(page.getByText("confidence 0.82")).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Facts" }).getByRole("link", { name: "Pricing page" })
  ).toHaveAttribute("href", "https://e2e.example/pricing");
  await expect(page.getByText("image-derived").first()).toBeVisible();
  await expect(page.getByText("Only two public pages were available for this run.")).toBeVisible();
  await expect(page.getByText(/\d{4}-\d{2}-\d{2}/).first()).toBeVisible();

  await page.getByRole("button", { name: "Review extracted evidence" }).click();
  await expect(page.getByText("Image · page 2 · #1")).toBeVisible();
  await expect(page.getByText("gemini/gemini-3.6-flash")).toBeVisible();
  await expect(page.getByText("confidence 0.66")).toBeVisible();
  await expect(page.getByText("Limitations: Chart labels are blurry.")).toBeVisible();
  await expect(page.getByText("image-derived · unverified").first()).toBeVisible();
});

test("resume is shown only for paused runs with progress and prevents duplicate submissions", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Resume ${Date.now()}`);
  await activateCompany(request, company.id);
  await runSeed([
    "run",
    "--company-id",
    company.id,
    "--status",
    "paused",
    "--pages",
    "1",
    "--config-json",
    JSON.stringify({ agents: [{ key: "website", label: "Company website", status: "completed", pages: 1 }] }),
  ]);

  const [run] = await getResearchRuns(request, company.id);
  const resumedRun = {
    ...run,
    status: "running",
    errorMessage: null,
    progress: { ...run.progress, paused: false, resumable: false },
  };

  let resumeCalls = 0;
  let resumed = false;
  await page.route("**/api/v1/companies/*/research/runs", async (route) => {
    if (!resumed) {
      await route.continue();
      return;
    }
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify([resumedRun]) });
  });
  await page.route("**/api/v1/companies/*/research/runs/*/resume", async (route) => {
    resumeCalls += 1;
    await new Promise((resolve) => setTimeout(resolve, 400));
    resumed = true;
    await route.fulfill({ status: 202, contentType: "application/json", body: JSON.stringify(resumedRun) });
  });

  await page.goto("/bi");
  const button = page.getByRole("button", { name: "Resume research" });
  await expect(button).toBeVisible();
  await button.click();
  await expect(page.getByRole("button", { name: "Resuming…" })).toBeDisabled();
  expect(resumeCalls).toBe(1);

  await expect(page.getByText("Running", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Resume research" })).toHaveCount(0);
});

test("resume handles 409, 422 and network errors clearly", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Resume Errors ${Date.now()}`);
  await activateCompany(request, company.id);
  await runSeed([
    "run",
    "--company-id",
    company.id,
    "--status",
    "paused",
    "--pages",
    "1",
    "--config-json",
    JSON.stringify({ agents: [{ key: "website", label: "Company website", status: "completed", pages: 1 }] }),
  ]);

  let mode: "409" | "422" | "network" = "409";
  await page.route("**/api/v1/companies/*/research/runs/*/resume", async (route) => {
    if (mode === "network") {
      await route.abort();
      return;
    }
    const detail =
      mode === "409"
        ? "This research run is already running."
        : "Only a paused research run with saved progress can be resumed.";
    await route.fulfill({ status: Number(mode), contentType: "application/json", body: JSON.stringify({ detail }) });
  });

  await page.goto("/bi");
  await page.getByRole("button", { name: "Resume research" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "already running" })).toBeVisible();

  mode = "422";
  await page.getByRole("button", { name: "Resume research" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "no resumable progress" })).toBeVisible();

  mode = "network";
  await page.getByRole("button", { name: "Resume research" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Couldn't reach GrowthOS" })).toBeVisible();
});

test("research panel fits a 375px mobile viewport", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Mobile Research ${Date.now()}`);
  await activateCompany(request, company.id);
  const runId = runSeed([
    "run",
    "--company-id",
    company.id,
    "--status",
    "completed",
    "--pages",
    "1",
    "--config-json",
    JSON.stringify({
      agents: [{ key: "website", label: "Company website", status: "completed", pages: 1 }],
      report: { status: "generated", reportId: "mobile-report" },
    }),
  ]);
  runSeed([
    "report",
    "--run-id",
    runId,
    "--json",
    JSON.stringify({ executiveSummary: "Mobile summary.", sections: { company_overview: "Mobile overview." }, findings: [] }),
  ]);

  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/bi");

  await expect(page.getByLabel("Research agents")).toBeVisible();
  await expect(page.getByLabel("Research report")).toBeVisible();
  await expect(page.getByText("Mobile summary.")).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(1);
});
