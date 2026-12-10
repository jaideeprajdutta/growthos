import { expect, test } from "@playwright/test";
import { activateCompany, seedCompany, seedEvidence, seedIntelligenceReport } from "./api";

test.use({ viewport: { width: 1280, height: 900 } });

test("renders the complete saved intelligence report with version compatibility", async ({ page, request }) => {
  const company = await seedCompany(request, `E2E Intelligence ${Date.now()}`);
  await activateCompany(request, company.id);
  const evidenceId = seedEvidence(request, company.id, {
    url: "https://e2e.example/onboarding",
    statement: "The help centre describes a five-step onboarding flow.",
  });

  const legacyId = seedIntelligenceReport(request, company.id, {
    version: 1,
    executiveSummary: "Legacy summary only.",
    sections: { market_context: "Legacy market context." },
    aiUsage: { model: "legacy-model" },
  });

  seedIntelligenceReport(request, company.id, {
    version: 2,
    executiveSummary: "Grounded summary rebuilt from validated sections.",
    sections: {
      market_context: "The market context is grounded.",
      competitive_landscape: "Competitors are described only where evidence names them.",
      growth_diagnosis: "Activation is the main recorded constraint.",
      strategic_recommendations: "Run a measurable onboarding experiment.",
      risks_and_assumptions: "This section was withheld: the generated text contained claims not supported by the recorded evidence.",
    },
    researchGaps: ["No churn data was recorded.", "Enterprise pricing is unknown."],
    model: "e2e-gemini",
    aiUsage: {
      model: "e2e-gemini",
      evidence_count: 12,
      invalid_evidence_references: [],
      grounding: {
        unsupportedClaimCount: 2,
        summaryWithheld: true,
        summaryFallbackFromSections: true,
        withheldSections: ["risks_and_assumptions"],
        rejectedFindingCount: 0,
        clearedProfileFields: ["pricing_model"],
        claimFingerprints: [
          { scope: "profile:pricing_model", claimClass: "numeric", numericTokens: ["49|yr"] },
        ],
        epistemicDowngrades: [
          { scope: "finding:0", from: "verified_fact", to: "hypothesis", reason: "No valid evidence" },
        ],
        rejectedResearchGaps: 1,
      },
    },
    findings: [
      {
        title: "Evidence-backed onboarding finding",
        dimension: "conversion",
        category: "weakness",
        description: "Onboarding has a recorded friction point.",
        confidence: 0.8,
        evidenceIds: [evidenceId],
        metadata: {
          claimType: "verified_fact",
          whyItMatters: "It affects activation.",
          evidenceBasis: "The help centre describes the flow.",
          missingInformation: "No cohort data.",
          recommendedExperiment: "Run a shorter onboarding test.",
          successCriteria: "Activation improves.",
          confidenceCap: 0.9,
          modelConfidence: 0.95,
        },
      },
    ],
  });

  await page.goto("/diagnosis");
  await expect(page.getByRole("heading", { name: "Business intelligence report" })).toBeVisible();
  await expect(page.getByText("Version 2", { exact: false }).first()).toBeVisible();

  for (const label of ["Market context", "Competitive landscape", "Growth diagnosis", "Recommendations", "Risks & assumptions"]) {
    await expect(page.getByRole("heading", { name: label, level: 3 })).toBeVisible();
  }
  await expect(page.getByText("The market context is grounded.")).toBeVisible();
  await expect(page.getByText("Run a measurable onboarding experiment.")).toBeVisible();
  await expect(page.getByText("No churn data was recorded.")).toBeVisible();
  await expect(page.getByText("Enterprise pricing is unknown.")).toBeVisible();

  await expect(page.getByText("Evidence-backed onboarding finding")).toBeVisible();
  await expect(page.getByText("Verified fact", { exact: true })).toBeVisible();
  await expect(page.getByText("It affects activation.")).toBeVisible();
  await expect(page.getByText("Run a shorter onboarding test.")).toBeVisible();
  await expect(page.getByText("Activation improves.")).toBeVisible();
  await expect(page.getByText("The help centre describes a five-step onboarding flow.")).toBeVisible();
  await expect(page.getByText("https://e2e.example/onboarding")).toBeVisible();

  await expect(page.getByText("Some generated claims were withheld.")).toBeVisible();
  await expect(page.getByText(/rebuilt only from grounded sections/)).toBeVisible();

  await page.getByText("Grounding audit and generation metadata").click();
  await expect(page.getByText(/profile:pricing_model/)).toBeVisible();
  await expect(page.getByText(/Verified Fact → Hypothesis/)).toBeVisible();
  await expect(page.getByText(/Model: e2e-gemini/)).toBeVisible();
  await expect(page.getByText(/Evidence used: 12/)).toBeVisible();

  await page.getByLabel("Report version").selectOption(legacyId);
  await expect(page.getByText("Legacy summary only.")).toBeVisible();
  await expect(page.getByText("Legacy market context.")).toBeVisible();
  await expect(page.getByText("The market context is grounded.")).toHaveCount(0);
  await expect(page.getByText("Not recorded for this report.").first()).toBeVisible();
  await expect(page.getByText("No findings were recorded with this report.")).toBeVisible();
});
