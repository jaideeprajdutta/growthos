/** Shared helpers for GrowthOS Playwright E2E tests: seeding via the live API and via the E2E database helper. */

import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { expect, type APIRequestContext } from "@playwright/test";
import type { Evidence, GrowthObjective, GrowthStrategy, Metric, MetricObservation, Opportunity, OpportunityStatus, ResearchRun } from "@/types";
import { authHeaders } from "./auth-state";

const BACKEND = "http://localhost:8301/api/v1";
const BACKEND_DIR = path.resolve(__dirname, "../../../backend");
const SEED_SCRIPT = path.join(__dirname, "seed.py");

function getPython(): string {
  const venv = path.join(BACKEND_DIR, ".venv", "Scripts", "python.exe");
  return fs.existsSync(venv) ? venv : "python";
}

function runSeedScript(args: string[]): string {
  const result = spawnSync(getPython(), [SEED_SCRIPT, ...args], { encoding: "utf8", timeout: 60_000 });
  expect(result.status, `seed.py ${args.join(" ")} failed: ${result.stderr ?? ""}`).toBe(0);
  return (result.stdout ?? "").trim();
}

async function postJson<T>(request: APIRequestContext, pathName: string, body?: unknown): Promise<T> {
  const response = await request.post(`${BACKEND}${pathName}`, { headers: authHeaders(), ...(body ? { data: body } : {}) });
  expect(response.ok(), `POST ${pathName} failed with ${response.status()}`).toBeTruthy();
  return response.json() as Promise<T>;
}

async function putJson<T>(request: APIRequestContext, pathName: string, body?: unknown): Promise<T> {
  const response = await request.put(`${BACKEND}${pathName}`, { headers: authHeaders(), ...(body ? { data: body } : {}) });
  expect(response.status()).toBeLessThan(400);
  return response.json() as Promise<T>;
}

export async function seedCompany(
  request: APIRequestContext,
  name: string,
  opts: { website?: string; businessModel?: string; isActive?: boolean } = {}
): Promise<{ id: string; name: string }> {
  return postJson(request, "/companies", {
    name,
    website: opts.website ?? "",
    businessModel: opts.businessModel ?? "other",
    isActive: opts.isActive ?? true,
  });
}

export async function activateCompany(request: APIRequestContext, companyId: string): Promise<void> {
  const list = (await (await request.get(`${BACKEND}/companies`, { headers: authHeaders() })).json()) as { id: string; isActive: boolean }[];
  for (const company of list) {
    const isActive = company.id === companyId;
    if (company.isActive !== isActive) {
      const response = await request.put(`${BACKEND}/companies/${company.id}`, {
        headers: authHeaders(),
        data: { isActive },
      });
      expect(response.ok()).toBeTruthy();
    }
  }
}

export async function seedObjective(
  request: APIRequestContext,
  companyId: string,
  objectiveType: string,
  opts: { isPrimary?: boolean } = {}
): Promise<GrowthObjective> {
  return postJson(request, `/companies/${companyId}/growth-objectives`, {
    objectiveType,
    isPrimary: opts.isPrimary ?? true,
  });
}

export async function seedOpportunity(
  request: APIRequestContext,
  companyId: string,
  data: { title: string; confidence?: number; effort?: number; status?: OpportunityStatus }
): Promise<Opportunity> {
  return postJson(request, `/companies/${companyId}/opportunities`, {
    title: data.title,
    confidence: data.confidence ?? 80,
    effort: data.effort ?? 3,
    status: data.status ?? "discovered",
  });
}

export async function seedExperiment(
  request: APIRequestContext,
  companyId: string,
  data: { name: string; hypothesis?: string; strategyId?: string }
): Promise<{ id: string; name: string }> {
  return postJson(request, `/companies/${companyId}/experiments`, {
    name: data.name,
    hypothesis: data.hypothesis ?? "A seeded experiment for layout verification.",
    status: "proposed",
    ...(data.strategyId ? { strategyId: data.strategyId } : {}),
  });
}

export async function seedStrategy(
  request: APIRequestContext,
  companyId: string,
  data: { title: string; objective?: string; growthLever?: string; diagnosticFindingId?: string }
): Promise<GrowthStrategy> {
  return postJson(request, `/companies/${companyId}/strategies`, {
    title: data.title,
    objective: data.objective ?? "A seeded strategy objective for layout verification.",
    targetSegment: "Seeded segment",
    growthMechanism: "Seeded mechanism.",
    growthLever: data.growthLever ?? "growth_operations",
    supportingDiagnosis: "Seeded diagnosis.",
    expectedImpact: "Measured, not projected.",
    impact: 4,
    confidence: 0.6,
    urgency: 4,
    effort: 2,
    cost: 1,
    timeToLearnDays: 14,
    ...(data.diagnosticFindingId ? { diagnosticFindingId: data.diagnosticFindingId } : {}),
  });
}

export async function seedExecutionTask(
  request: APIRequestContext,
  companyId: string,
  data: { title: string; status?: string; priority?: number; dueDate?: string; ownerUserId?: string; dependsOn?: string[] }
): Promise<{ id: string; title: string; status: string; version: number }> {
  const created = await postJson<{ id: string; title: string; status: string; version: number }>(
    request,
    `/companies/${companyId}/execution-tasks`,
    {
      title: data.title,
      description: `Seeded execution task: ${data.title}`,
      priority: data.priority ?? 3,
      ...(data.status ? { status: data.status } : {}),
      ...(data.dueDate ? { dueDate: data.dueDate } : {}),
      ...(data.ownerUserId ? { ownerUserId: data.ownerUserId } : {}),
      ...(data.dependsOn ? { dependencyIds: data.dependsOn } : {}),
    }
  );
  return created;
}

export async function getExecutionTasks(request: APIRequestContext, companyId: string): Promise<{ id: string; title: string; status: string }[]> {
  const response = await request.get(`${BACKEND}/companies/${companyId}/execution-tasks`, { headers: authHeaders() });
  expect(response.ok()).toBeTruthy();
  return response.json();
}

export async function getOpportunities(request: APIRequestContext, companyId: string): Promise<Opportunity[]> {
  const response = await request.get(`${BACKEND}/companies/${companyId}/opportunities`, { headers: authHeaders() });
  expect(response.ok()).toBeTruthy();
  return response.json() as Promise<Opportunity[]>;
}

export async function getEvidenceList(request: APIRequestContext, companyId: string): Promise<Evidence[]> {
  const response = await request.get(`${BACKEND}/companies/${companyId}/evidence`, { headers: authHeaders() });
  expect(response.ok()).toBeTruthy();
  return response.json() as Promise<Evidence[]>;
}

export async function linkEvidence(
  request: APIRequestContext,
  companyId: string,
  opportunityId: string,
  evidenceIds: string[]
): Promise<void> {
  const response = await request.post(`${BACKEND}/companies/${companyId}/opportunities/${opportunityId}/evidence`, {
    headers: authHeaders(),
    data: { evidenceIds },
  });
  expect(response.ok()).toBeTruthy();
}

/** Grant platform-admin access to a user in the E2E database. */
export function grantPlatformAdmin(request: APIRequestContext, userId: string): string {
  return runSeedScript(["platform-admin", "--user-id", userId]);
}

/** Seed a diagnostic finding via the E2E database helper; returns nothing. */
export function seedFinding(
  request: APIRequestContext,
  companyId: string,
  finding: { dimension: string; problem: string; severity?: number; category?: string }
): void {
  runSeedScript([
    "finding",
    "--company-id",
    companyId,
    "--dimension",
    finding.dimension,
    "--problem",
    finding.problem,
    "--severity",
    String(finding.severity ?? 4),
    "--category",
    finding.category ?? "confirmed_issue",
  ]);
}

/** Seed a company-level intelligence report; returns its id. */
export function seedIntelligenceReport(
  request: APIRequestContext,
  companyId: string,
  payload: Record<string, unknown>
): string {
  const output = runSeedScript([
    "intelligence-report",
    "--company-id",
    companyId,
    "--json",
    JSON.stringify(payload),
  ]);
  expect(output.length).toBeGreaterThan(0);
  return output;
}

/** Seed a completed workflow audit via the E2E database helper; returns its id. */
export function seedWorkflowAudit(request: APIRequestContext, companyId: string): string {
  const output = runSeedScript(["audit", "--company-id", companyId]);
  expect(output.length).toBeGreaterThan(0);
  return output;
}

/** Seed research run + pages via the E2E database helper; returns the run id. */
export function runSeed(args: string[]): string {
  return runSeedScript(args);
}

/** Read a company's research runs through the real API. */
export async function getResearchRuns(request: APIRequestContext, companyId: string): Promise<ResearchRun[]> {
  const response = await request.get(`${BACKEND}/companies/${companyId}/research/runs`, { headers: authHeaders() });
  expect(response.ok()).toBeTruthy();
  return response.json() as Promise<ResearchRun[]>;
}

/** Seed a research evidence row; returns the new evidence id. */
export function seedEvidence(
  request: APIRequestContext,
  companyId: string,
  evidence: { url: string; statement: string; title?: string }
): string {
  const output = runSeedScript([
    "evidence",
    "--company-id",
    companyId,
    "--url",
    evidence.url,
    "--statement",
    evidence.statement,
    ...(evidence.title ? ["--title", evidence.title] : []),
  ]);
  expect(output.length).toBeGreaterThan(0);
  return output;
}

export async function seedMetric(
  request: APIRequestContext,
  companyId: string,
  data: { name: string; unit?: string; direction?: string; targetValue?: number; baselineValue?: number; category?: string }
): Promise<Metric> {
  return postJson(request, `/companies/${companyId}/metrics`, {
    name: data.name,
    category: data.category ?? "custom",
    unit: data.unit ?? "",
    direction: data.direction ?? "increase",
    definition: "E2E measurement definition.",
    frequency: "monthly",
    ...(data.targetValue !== undefined ? { targetValue: data.targetValue } : {}),
    ...(data.baselineValue !== undefined ? { baselineValue: data.baselineValue } : {}),
  });
}

export async function seedObservation(
  request: APIRequestContext,
  companyId: string,
  metricId: string,
  data: { periodStart: string; periodEnd: string; value: number; valueType?: string; source?: string }
): Promise<MetricObservation> {
  return postJson(request, `/companies/${companyId}/metrics/${metricId}/observations`, {
    periodStart: data.periodStart,
    periodEnd: data.periodEnd,
    value: data.value,
    valueType: data.valueType ?? "actual",
    source: data.source ?? "E2E source",
  });
}

export async function seedExperimentResult(
  request: APIRequestContext,
  companyId: string,
  experimentId: string,
  data: { baselineValue?: number; observedValue: number; targetValue?: number; direction?: string }
): Promise<Record<string, unknown>> {
  return postJson(request, `/companies/${companyId}/experiments/${experimentId}/results`, {
    baselineValue: data.baselineValue ?? 10,
    observedValue: data.observedValue,
    targetValue: data.targetValue ?? 20,
    direction: data.direction ?? "increase",
    measurementStart: "2026-01-01T00:00:00Z",
    measurementEnd: "2026-01-31T00:00:00Z",
    dataSource: "user_entered",
  });
}
