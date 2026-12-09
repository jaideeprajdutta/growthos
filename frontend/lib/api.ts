import type {
  ActivityLogEntry,
  AIStatus,
  AdminAnalytics,
  AdminFeedback,
  AnalyticsDashboard,
  AuthResponse,
  AuthUser,
  Feedback,
  FeedbackCreate,
  FeedbackStatus,
  ProductEventAck,
  ProductEventMetadata,
  ProductEventType,
  Company,
  CompanyCreate,
  CompanyProfile,
  CompanyProfileCreate,
  CompanyStats,
  CompanyUpdate,
  DiagnosticFinding,
  DiagnosticRun,
  Evidence,
  ExecutionAction,
  ExecutionActionCreate,
  ExecutionActionUpdate,
  ExecutionCompletionCreate,
  ExecutionConversion,
  ExecutionCounts,
  ExecutionProgressCreate,
  ExecutionStatusChange,
  ExecutionTask,
  ExecutionTaskCreate,
  ExecutionTaskDetail,
  ExecutionTaskUpdate,
  CsvPreview,
  Experiment,
  ExperimentAnalytics,
  ExperimentCreate,
  ExperimentDetail,
  ExperimentLearning,
  ExperimentLearningCreate,
  ExperimentLearningUpdate,
  ExperimentOutcome,
  ExperimentOutcomeSnapshot,
  ExperimentResult,
  ExperimentResultCreate,
  ExperimentResultUpdate,
  ExperimentStatusUpdate,
  ExperimentTask,
  ExperimentTaskCreate,
  ExperimentTaskUpdate,
  ExperimentUpdate,
  GrowthObjective,
  GrowthObjectiveType,
  GrowthStrategy,
  Insight,
  Integration,
  IntegrationCreate,
  IntegrationUpdate,
  IntelligenceProfile,
  IntelligenceReport,
  LinkEvidenceOut,
  LoginInput,
  MeasurementImport,
  Metric,
  MetricCreate,
  MetricDetail,
  MetricObservation,
  MetricUpdate,
  ObservationCorrection,
  ObservationCreate,
  Opportunity,
  OpportunityCreate,
  OpportunityDetail,
  OpportunityUpdate,
  RegisterInput,
  ResearchPage,
  ResearchRun,
  SourceTaskCreate,
  StrategyCreate,
  StrategyDetail,
  StrategyGenerationResult,
  StrategyUpdate,
  StrategyVersion,
  TaskNoteCreate,
  TaskStatusUpdate,
  WorkflowAudit,
  WorkflowAuditDetail,
  WorkflowAuditGeneration,
  WorkflowFinding,
  WorkflowImprovementAnalytics,
  WorkflowMap,
  WorkspaceMember,
} from "@/types";

import { clearToken, getToken, UNAUTHORIZED_EVENT } from "@/lib/auth-token";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8300";

export class ApiError extends Error {
  status?: number;

  constructor(message: string, init?: { status?: number }) {
    super(message);
    this.name = "ApiError";
    this.status = init?.status;
  }
}

/**
 * Short-lived cache for successful GETs plus in-flight de-duplication.
 *
 * The shell, the active-company hook and several selectors all ask for the
 * same lists when a page mounts; without this they produce identical parallel
 * requests. Entries are scoped per token, never shared across accounts,
 * dropped on logout/401 and invalidated by any successful mutation.
 */
const GET_CACHE_TTL_MS = 15_000;
const REQUEST_TIMEOUT_MS = 120_000;
const RETRY_DELAYS_MS = [1_000, 2_500, 5_000];

let cacheGeneration = 0;
const getCache = new Map<string, { generation: number; at: number; value: unknown }>();
const inFlight = new Map<string, Promise<unknown>>();

export function clearApiCache(): void {
  cacheGeneration += 1;
  getCache.clear();
  inFlight.clear();
}

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

function isRetryable(status: number): boolean {
  return status === 502 || status === 503 || status === 504;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const method = (init?.method ?? "GET").toUpperCase();
  const token = getToken();
  const cacheKey = `${token ?? ""}:${path}`;
  // `cache: "no-store"` opts a read out entirely (used by pollers).
  const cacheable = method === "GET" && init?.cache !== "no-store";

  if (cacheable) {
    const cached = getCache.get(cacheKey);
    if (cached && cached.generation === cacheGeneration && Date.now() - cached.at < GET_CACHE_TTL_MS) {
      return cached.value as T;
    }
    const pending = inFlight.get(cacheKey);
    if (pending) return pending as Promise<T>;
  }

  const generation = cacheGeneration;
  const run = (async (): Promise<T> => {
    for (let attempt = 0; ; attempt++) {
      let response: Response;
      try {
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
        try {
          response = await fetch(`${API_BASE}/api/v1${path}`, {
            ...init,
            signal: controller.signal,
            headers: {
              "Content-Type": "application/json",
              ...(token ? { Authorization: `Bearer ${token}` } : {}),
              ...(init?.headers ?? {}),
            },
          });
        } finally {
          clearTimeout(timer);
        }
      } catch (error) {
        // Network failures on a sleeping free-tier backend are worth retrying.
        if (cacheable && attempt < RETRY_DELAYS_MS.length) {
          await sleep(RETRY_DELAYS_MS[attempt]);
          continue;
        }
        const aborted = error instanceof DOMException && error.name === "AbortError";
        throw new ApiError(
          aborted
            ? "The request timed out. The workspace may still be waking up."
            : "Couldn't reach GrowthOS. Check your connection and try again.",
          { status: aborted ? 408 : 0 }
        );
      }

      if (!response.ok) {
        if (cacheable && isRetryable(response.status) && attempt < RETRY_DELAYS_MS.length) {
          await sleep(RETRY_DELAYS_MS[attempt]);
          continue;
        }
        let detail: string | undefined;
        try {
          const body = await response.json();
          if (typeof body?.detail === "string") {
            detail = body.detail;
          } else if (Array.isArray(body?.detail)) {
            detail = body.detail
              .map((issue: { loc?: unknown[]; msg?: string }) => {
                const field = Array.isArray(issue.loc)
                  ? issue.loc.filter((part) => part !== "body" && part !== "query").join(".")
                  : "";
                const message = issue.msg ?? "Invalid value";
                return field ? `${field}: ${message}` : message;
              })
              .filter(Boolean)
              .join("; ");
          }
        } catch {
          /* body is not JSON */
        }
        if (response.status === 401) {
          clearApiCache();
          if (!path.startsWith("/auth/") && typeof window !== "undefined") {
            clearToken();
            window.dispatchEvent(new CustomEvent(UNAUTHORIZED_EVENT));
          }
        }
        throw new ApiError(detail ?? "The request could not be completed. Please try again.", { status: response.status });
      }

      if (response.status === 204) return undefined as T;
      return (await response.json()) as T;
    }
  })();

  if (!cacheable) {
    const value = await run;
    // A write invalidates every cached read.
    clearApiCache();
    return value;
  }

  inFlight.set(cacheKey, run);
  try {
    const value = await run;
    if (generation === cacheGeneration) {
      getCache.set(cacheKey, { generation, at: Date.now(), value });
    }
    return value;
  } finally {
    inFlight.delete(cacheKey);
  }
}

export const growthosApi = {
  health: (): Promise<{ status: string }> => request("/health"),
  register: (input: RegisterInput): Promise<AuthResponse> =>
    request("/auth/register", { method: "POST", body: JSON.stringify(input) }),
  login: (input: LoginInput): Promise<AuthResponse> =>
    request("/auth/login", { method: "POST", body: JSON.stringify(input) }),
  me: (): Promise<AuthUser> => request("/auth/me"),
  logout: (): Promise<void> => request("/auth/logout", { method: "POST" }),
  listCompanies: (): Promise<Company[]> => request("/companies"),
  getCompany: (id: string): Promise<Company> => request(`/companies/${encodeURIComponent(id)}`),
  createCompany: (company: CompanyCreate): Promise<Company> => request("/companies", { method: "POST", body: JSON.stringify(company) }),
  updateCompany: (id: string, company: CompanyUpdate): Promise<Company> =>
    request(`/companies/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify(company) }),
  deleteCompany: (id: string): Promise<void> => request(`/companies/${encodeURIComponent(id)}`, { method: "DELETE" }),

  getCompanyProfile: (id: string): Promise<CompanyProfile | null> =>
    request(`/companies/${encodeURIComponent(id)}/profile`),
  upsertCompanyProfile: (companyId: string, profile: CompanyProfileCreate): Promise<CompanyProfile> =>
    request(`/companies/${encodeURIComponent(companyId)}/profile`, { method: "POST", body: JSON.stringify(profile) }),

  listGrowthObjectives: (companyId: string): Promise<GrowthObjective[]> =>
    request(`/companies/${encodeURIComponent(companyId)}/growth-objectives`),
  createGrowthObjective: (
    companyId: string,
    objective: { objectiveType: GrowthObjectiveType; customObjective?: string; isPrimary?: boolean }
  ): Promise<GrowthObjective> =>
    request(`/companies/${encodeURIComponent(companyId)}/growth-objectives`, {
      method: "POST",
      body: JSON.stringify(objective),
    }),
  deleteGrowthObjective: (companyId: string, objectiveId: string): Promise<void> =>
    request(`/companies/${encodeURIComponent(companyId)}/growth-objectives/${encodeURIComponent(objectiveId)}`, { method: "DELETE" }),

  listActivity: (companyId: string, limit = 50): Promise<ActivityLogEntry[]> =>
    request(`/companies/${encodeURIComponent(companyId)}/activity?limit=${limit}`),

  getCompanyStats: (id: string): Promise<CompanyStats> => request(`/companies/${encodeURIComponent(id)}/stats`),

  listOpportunities: (companyId: string): Promise<Opportunity[]> => request(`/companies/${encodeURIComponent(companyId)}/opportunities`),
  createOpportunity: (companyId: string, opportunity: OpportunityCreate): Promise<Opportunity> =>
    request(`/companies/${encodeURIComponent(companyId)}/opportunities`, { method: "POST", body: JSON.stringify(opportunity) }),
  updateOpportunity: (companyId: string, opportunityId: string, opportunity: OpportunityUpdate): Promise<Opportunity> =>
    request(`/companies/${encodeURIComponent(companyId)}/opportunities/${encodeURIComponent(opportunityId)}`, { method: "PUT", body: JSON.stringify(opportunity) }),
  deleteOpportunity: (companyId: string, opportunityId: string): Promise<void> =>
    request(`/companies/${encodeURIComponent(companyId)}/opportunities/${encodeURIComponent(opportunityId)}`, { method: "DELETE" }),

  listExperiments: (companyId: string): Promise<Experiment[]> => request(`/companies/${encodeURIComponent(companyId)}/experiments`),
  createExperiment: (companyId: string, experiment: ExperimentCreate): Promise<Experiment> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments`, { method: "POST", body: JSON.stringify(experiment) }),
  updateExperiment: (companyId: string, experimentId: string, experiment: ExperimentUpdate): Promise<Experiment> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments/${encodeURIComponent(experimentId)}`, { method: "PUT", body: JSON.stringify(experiment) }),
  deleteExperiment: (companyId: string, experimentId: string): Promise<void> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments/${encodeURIComponent(experimentId)}`, { method: "DELETE" }),

  getExperimentDetail: (companyId: string, experimentId: string): Promise<ExperimentDetail> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments/${encodeURIComponent(experimentId)}`),
  changeExperimentStatus: (companyId: string, experimentId: string, update: ExperimentStatusUpdate): Promise<Experiment> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments/${encodeURIComponent(experimentId)}/status`, {
      method: "POST",
      body: JSON.stringify(update),
    }),

  listTasks: (companyId: string, experimentId: string): Promise<ExperimentTask[]> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments/${encodeURIComponent(experimentId)}/tasks`),
  createTask: (companyId: string, experimentId: string, task: ExperimentTaskCreate): Promise<ExperimentTask> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments/${encodeURIComponent(experimentId)}/tasks`, {
      method: "POST",
      body: JSON.stringify(task),
    }),
  updateTask: (companyId: string, experimentId: string, taskId: string, task: ExperimentTaskUpdate): Promise<ExperimentTask> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments/${encodeURIComponent(experimentId)}/tasks/${encodeURIComponent(taskId)}`, {
      method: "PUT",
      body: JSON.stringify(task),
    }),
  deleteTask: (companyId: string, experimentId: string, taskId: string): Promise<void> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments/${encodeURIComponent(experimentId)}/tasks/${encodeURIComponent(taskId)}`, {
      method: "DELETE",
    }),
  changeTaskStatus: (
    companyId: string,
    experimentId: string,
    taskId: string,
    update: TaskStatusUpdate
  ): Promise<ExperimentTask> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments/${encodeURIComponent(experimentId)}/tasks/${encodeURIComponent(taskId)}/status`, {
      method: "POST",
      body: JSON.stringify(update),
    }),
  approveTask: (companyId: string, experimentId: string, taskId: string, note?: string): Promise<ExperimentTask> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments/${encodeURIComponent(experimentId)}/tasks/${encodeURIComponent(taskId)}/approve`, {
      method: "POST",
      body: JSON.stringify({ note: note ?? "" }),
    }),
  rejectTask: (companyId: string, experimentId: string, taskId: string, note?: string): Promise<ExperimentTask> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments/${encodeURIComponent(experimentId)}/tasks/${encodeURIComponent(taskId)}/reject`, {
      method: "POST",
      body: JSON.stringify({ note: note ?? "" }),
    }),
  addTaskNote: (companyId: string, experimentId: string, taskId: string, note: TaskNoteCreate): Promise<ExperimentTask> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments/${encodeURIComponent(experimentId)}/tasks/${encodeURIComponent(taskId)}/notes`, {
      method: "POST",
      body: JSON.stringify(note),
    }),

  createMeasurement: (
    companyId: string,
    experimentId: string,
    result: ExperimentResultCreate
  ): Promise<ExperimentResult> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments/${encodeURIComponent(experimentId)}/results`, {
      method: "POST",
      body: JSON.stringify(result),
    }),
  listMeasurements: (companyId: string, experimentId: string): Promise<ExperimentResult[]> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments/${encodeURIComponent(experimentId)}/results`),
  updateMeasurement: (
    companyId: string,
    experimentId: string,
    resultId: string,
    result: ExperimentResultUpdate
  ): Promise<ExperimentResult> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments/${encodeURIComponent(experimentId)}/results/${encodeURIComponent(resultId)}`, {
      method: "PUT",
      body: JSON.stringify(result),
    }),
  deleteMeasurement: (companyId: string, experimentId: string, resultId: string): Promise<void> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments/${encodeURIComponent(experimentId)}/results/${encodeURIComponent(resultId)}`, {
      method: "DELETE",
    }),
  previewMeasurementCsv: (companyId: string, experimentId: string, csv: string): Promise<CsvPreview> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments/${encodeURIComponent(experimentId)}/results/preview-csv`, {
      method: "POST",
      body: JSON.stringify({ csv }),
    }),
  importMeasurements: (
    companyId: string,
    experimentId: string,
    importData: MeasurementImport
  ): Promise<ExperimentResult[]> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments/${encodeURIComponent(experimentId)}/results/import`, {
      method: "POST",
      body: JSON.stringify(importData),
    }),

  getLearning: (companyId: string, experimentId: string): Promise<ExperimentLearning | null> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments/${encodeURIComponent(experimentId)}/learning`),
  createLearning: (companyId: string, experimentId: string, learning: ExperimentLearningCreate): Promise<ExperimentLearning> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments/${encodeURIComponent(experimentId)}/learning`, {
      method: "POST",
      body: JSON.stringify(learning),
    }),
  updateLearning: (
    companyId: string,
    experimentId: string,
    learning: ExperimentLearningUpdate
  ): Promise<ExperimentLearning> =>
    request(`/companies/${encodeURIComponent(companyId)}/experiments/${encodeURIComponent(experimentId)}/learning`, {
      method: "PUT",
      body: JSON.stringify(learning),
    }),

  listExecutionActions: (companyId: string): Promise<ExecutionAction[]> =>
    request(`/companies/${encodeURIComponent(companyId)}/execution-actions`),
  createExecutionAction: (companyId: string, action: ExecutionActionCreate): Promise<ExecutionAction> =>
    request(`/companies/${encodeURIComponent(companyId)}/execution-actions`, { method: "POST", body: JSON.stringify(action) }),
  updateExecutionAction: (companyId: string, actionId: string, action: ExecutionActionUpdate): Promise<ExecutionAction> =>
    request(`/companies/${encodeURIComponent(companyId)}/execution-actions/${encodeURIComponent(actionId)}`, { method: "PUT", body: JSON.stringify(action) }),
  deleteExecutionAction: (companyId: string, actionId: string): Promise<void> =>
    request(`/companies/${encodeURIComponent(companyId)}/execution-actions/${encodeURIComponent(actionId)}`, { method: "DELETE" }),

  listIntegrations: (companyId: string): Promise<Integration[]> => request(`/companies/${encodeURIComponent(companyId)}/integrations`),
  createIntegration: (companyId: string, integration: IntegrationCreate): Promise<Integration> =>
    request(`/companies/${encodeURIComponent(companyId)}/integrations`, { method: "POST", body: JSON.stringify(integration) }),
  updateIntegration: (companyId: string, integrationId: string, integration: IntegrationUpdate): Promise<Integration> =>
    request(`/companies/${encodeURIComponent(companyId)}/integrations/${encodeURIComponent(integrationId)}`, { method: "PUT", body: JSON.stringify(integration) }),
  deleteIntegration: (companyId: string, integrationId: string): Promise<void> =>
    request(`/companies/${encodeURIComponent(companyId)}/integrations/${encodeURIComponent(integrationId)}`, { method: "DELETE" }),

  getAIStatus: (): Promise<AIStatus> => request("/ai/status"),

  startResearch: (companyId: string, sourceUrl: string): Promise<ResearchRun> =>
    request(`/companies/${encodeURIComponent(companyId)}/research`, { method: "POST", body: JSON.stringify({ source_url: sourceUrl }) }),
  listResearchRuns: (companyId: string, opts?: { fresh?: boolean }): Promise<ResearchRun[]> =>
    request(`/companies/${encodeURIComponent(companyId)}/research/runs`, opts?.fresh ? { cache: "no-store" } : undefined),
  listResearchPages: (companyId: string, runId: string): Promise<ResearchPage[]> =>
    request(`/companies/${encodeURIComponent(companyId)}/research/runs/${encodeURIComponent(runId)}/pages`),
  retryResearchPage: (companyId: string, pageId: string): Promise<ResearchPage> =>
    request(`/companies/${encodeURIComponent(companyId)}/research/pages/${encodeURIComponent(pageId)}/retry`, { method: "POST" }),
  resumeResearch: (companyId: string, runId: string): Promise<ResearchRun> =>
    request(`/companies/${encodeURIComponent(companyId)}/research/runs/${encodeURIComponent(runId)}/resume`, { method: "POST" }),

  listEvidence: (companyId: string): Promise<Evidence[]> => request(`/companies/${encodeURIComponent(companyId)}/evidence`),
  getEvidence: (companyId: string, evidenceId: string): Promise<Evidence> =>
    request(`/companies/${encodeURIComponent(companyId)}/evidence/${encodeURIComponent(evidenceId)}`),

  getIntelligenceProfile: (companyId: string): Promise<IntelligenceProfile | null> =>
    request(`/companies/${encodeURIComponent(companyId)}/intelligence`),
  generateIntelligenceReport: (companyId: string, forceRefresh = false): Promise<IntelligenceReport> =>
    request(`/companies/${encodeURIComponent(companyId)}/intelligence/generate?force_refresh=${forceRefresh}`, { method: "POST" }),
  listIntelligenceReports: (companyId: string): Promise<IntelligenceReport[]> =>
    request(`/companies/${encodeURIComponent(companyId)}/reports`),

  listDiagnosticRuns: (companyId: string): Promise<DiagnosticRun[]> =>
    request(`/companies/${encodeURIComponent(companyId)}/diagnostic-runs`),
  listDiagnosticFindings: (companyId: string): Promise<DiagnosticFinding[]> =>
    request(`/companies/${encodeURIComponent(companyId)}/diagnostic-findings`),
  generateDiagnostics: (companyId: string): Promise<DiagnosticRun> =>
    request(`/companies/${encodeURIComponent(companyId)}/diagnostics/generate`, { method: "POST" }),

  generateOpportunities: (companyId: string): Promise<Opportunity[]> =>
    request(`/companies/${encodeURIComponent(companyId)}/opportunities/generate`, { method: "POST" }),

  getOpportunityDetail: (companyId: string, opportunityId: string): Promise<OpportunityDetail> =>
    request(`/companies/${encodeURIComponent(companyId)}/opportunities/${encodeURIComponent(opportunityId)}`),
  updateOpportunityStatus: (companyId: string, opportunityId: string, status: Opportunity["status"]): Promise<Opportunity> =>
    request(`/companies/${encodeURIComponent(companyId)}/opportunities/${encodeURIComponent(opportunityId)}/status`, { method: "PUT", body: JSON.stringify({ status }) }),
  createExperimentForOpportunity: (companyId: string, opportunityId: string): Promise<Experiment> =>
    request(`/companies/${encodeURIComponent(companyId)}/opportunities/${encodeURIComponent(opportunityId)}/experiments`, { method: "POST" }),
  linkEvidenceToOpportunity: (companyId: string, opportunityId: string, evidenceIds: string[]): Promise<LinkEvidenceOut> =>
    request(`/companies/${encodeURIComponent(companyId)}/opportunities/${encodeURIComponent(opportunityId)}/evidence`, { method: "POST", body: JSON.stringify({ evidenceIds }) }),

  listStrategies: (companyId: string): Promise<GrowthStrategy[]> =>
    request(`/companies/${encodeURIComponent(companyId)}/strategies`),
  createStrategy: (companyId: string, strategy: StrategyCreate): Promise<GrowthStrategy> =>
    request(`/companies/${encodeURIComponent(companyId)}/strategies`, { method: "POST", body: JSON.stringify(strategy) }),
  generateStrategies: (companyId: string, force = false): Promise<StrategyGenerationResult> =>
    request(`/companies/${encodeURIComponent(companyId)}/strategies/generate?force=${force}`, { method: "POST" }),
  getStrategyDetail: (companyId: string, strategyId: string): Promise<StrategyDetail> =>
    request(`/companies/${encodeURIComponent(companyId)}/strategies/${encodeURIComponent(strategyId)}`),
  updateStrategy: (companyId: string, strategyId: string, strategy: StrategyUpdate): Promise<GrowthStrategy> =>
    request(`/companies/${encodeURIComponent(companyId)}/strategies/${encodeURIComponent(strategyId)}`, { method: "PUT", body: JSON.stringify(strategy) }),
  deleteStrategy: (companyId: string, strategyId: string): Promise<void> =>
    request(`/companies/${encodeURIComponent(companyId)}/strategies/${encodeURIComponent(strategyId)}`, { method: "DELETE" }),
  listStrategyVersions: (companyId: string, strategyId: string): Promise<StrategyVersion[]> =>
    request(`/companies/${encodeURIComponent(companyId)}/strategies/${encodeURIComponent(strategyId)}/versions`),
  createExperimentForStrategy: (
    companyId: string,
    strategyId: string,
    overrides: Record<string, unknown> = {}
  ): Promise<Experiment> =>
    request(`/companies/${encodeURIComponent(companyId)}/strategies/${encodeURIComponent(strategyId)}/experiments`, {
      method: "POST",
      body: JSON.stringify(overrides),
    }),

  listWorkflowAudits: (companyId: string): Promise<WorkflowAudit[]> =>
    request(`/companies/${encodeURIComponent(companyId)}/workflow-audits`),
  generateWorkflowAudit: (companyId: string, force = false): Promise<WorkflowAuditGeneration> =>
    request(`/companies/${encodeURIComponent(companyId)}/workflow-audits/generate?force=${force}`, { method: "POST" }),
  getWorkflowAuditDetail: (companyId: string, auditId: string): Promise<WorkflowAuditDetail> =>
    request(`/companies/${encodeURIComponent(companyId)}/workflow-audits/${encodeURIComponent(auditId)}`),
  listWorkflowMaps: (companyId: string, auditId: string): Promise<WorkflowMap[]> =>
    request(`/companies/${encodeURIComponent(companyId)}/workflow-audits/${encodeURIComponent(auditId)}/workflows`),
  listWorkflowFindings: (companyId: string, auditId: string): Promise<WorkflowFinding[]> =>
    request(`/companies/${encodeURIComponent(companyId)}/workflow-audits/${encodeURIComponent(auditId)}/findings`),
  getWorkflowFinding: (companyId: string, auditId: string, findingId: string): Promise<WorkflowFinding> =>
    request(`/companies/${encodeURIComponent(companyId)}/workflow-audits/${encodeURIComponent(auditId)}/findings/${encodeURIComponent(findingId)}`),
  updateWorkflowFindingStatus: (
    companyId: string,
    auditId: string,
    findingId: string,
    status: WorkflowFinding["status"]
  ): Promise<WorkflowFinding> =>
    request(`/companies/${encodeURIComponent(companyId)}/workflow-audits/${encodeURIComponent(auditId)}/findings/${encodeURIComponent(findingId)}`, {
      method: "PUT",
      body: JSON.stringify({ status }),
    }),

  listWorkspaceMembers: (): Promise<WorkspaceMember[]> => request("/workspace/members"),

  listExecutionTasks: (
    companyId: string,
    filters: { status?: string; ownerUserId?: string; sourceType?: string; sourceId?: string; overdue?: boolean; search?: string } = {}
  ): Promise<ExecutionTask[]> => {
    const params = new URLSearchParams();
    if (filters.status) params.set("status", filters.status);
    if (filters.ownerUserId) params.set("owner_user_id", filters.ownerUserId);
    if (filters.sourceType) params.set("source_type", filters.sourceType);
    if (filters.sourceId) params.set("source_id", filters.sourceId);
    if (filters.overdue) params.set("overdue", "true");
    if (filters.search) params.set("search", filters.search);
    const query = params.toString();
    return request(`/companies/${encodeURIComponent(companyId)}/execution-tasks${query ? `?${query}` : ""}`);
  },
  getExecutionSummary: (companyId: string): Promise<ExecutionCounts> =>
    request(`/companies/${encodeURIComponent(companyId)}/execution-tasks/summary`),
  createExecutionTask: (companyId: string, task: ExecutionTaskCreate): Promise<ExecutionTask> =>
    request(`/companies/${encodeURIComponent(companyId)}/execution-tasks`, { method: "POST", body: JSON.stringify(task) }),
  createExecutionTaskFromSource: (companyId: string, data: SourceTaskCreate): Promise<ExecutionConversion> =>
    request(`/companies/${encodeURIComponent(companyId)}/execution-tasks/from-source`, {
      method: "POST",
      body: JSON.stringify(data),
    }),
  getExecutionTask: (companyId: string, taskId: string): Promise<ExecutionTaskDetail> =>
    request(`/companies/${encodeURIComponent(companyId)}/execution-tasks/${encodeURIComponent(taskId)}`),
  updateExecutionTask: (companyId: string, taskId: string, task: ExecutionTaskUpdate): Promise<ExecutionTask> =>
    request(`/companies/${encodeURIComponent(companyId)}/execution-tasks/${encodeURIComponent(taskId)}`, {
      method: "PUT",
      body: JSON.stringify(task),
    }),
  changeExecutionTaskStatus: (
    companyId: string,
    taskId: string,
    change: ExecutionStatusChange
  ): Promise<ExecutionTask> =>
    request(`/companies/${encodeURIComponent(companyId)}/execution-tasks/${encodeURIComponent(taskId)}/status`, {
      method: "POST",
      body: JSON.stringify(change),
    }),
  recordExecutionProgress: (
    companyId: string,
    taskId: string,
    progress: ExecutionProgressCreate
  ): Promise<ExecutionTask> =>
    request(`/companies/${encodeURIComponent(companyId)}/execution-tasks/${encodeURIComponent(taskId)}/progress`, {
      method: "POST",
      body: JSON.stringify(progress),
    }),
  completeExecutionTask: (
    companyId: string,
    taskId: string,
    completion: ExecutionCompletionCreate
  ): Promise<ExecutionTask> =>
    request(`/companies/${encodeURIComponent(companyId)}/execution-tasks/${encodeURIComponent(taskId)}/complete`, {
      method: "POST",
      body: JSON.stringify(completion),
    }),
  addExecutionDependency: (
    companyId: string,
    taskId: string,
    dependsOnTaskId: string,
    expectedVersion?: number
  ): Promise<ExecutionTask> =>
    request(`/companies/${encodeURIComponent(companyId)}/execution-tasks/${encodeURIComponent(taskId)}/dependencies`, {
      method: "POST",
      body: JSON.stringify({ dependsOnTaskId, expectedVersion }),
    }),
  removeExecutionDependency: (
    companyId: string,
    taskId: string,
    dependsOnTaskId: string,
    expectedVersion?: number
  ): Promise<ExecutionTask> =>
    request(
      `/companies/${encodeURIComponent(companyId)}/execution-tasks/${encodeURIComponent(taskId)}/dependencies/${encodeURIComponent(dependsOnTaskId)}${expectedVersion !== undefined ? `?expected_version=${expectedVersion}` : ""}`,
      { method: "DELETE" }
    ),
  deleteExecutionTask: (companyId: string, taskId: string): Promise<void> =>
    request(`/companies/${encodeURIComponent(companyId)}/execution-tasks/${encodeURIComponent(taskId)}`, { method: "DELETE" }),

  listMetrics: (
    companyId: string,
    filters: { status?: string; category?: string } = {}
  ): Promise<Metric[]> => {
    const params = new URLSearchParams();
    if (filters.status) params.set("status", filters.status);
    if (filters.category) params.set("category", filters.category);
    const query = params.toString();
    return request(`/companies/${encodeURIComponent(companyId)}/metrics${query ? `?${query}` : ""}`);
  },
  createMetric: (companyId: string, metric: MetricCreate): Promise<Metric> =>
    request(`/companies/${encodeURIComponent(companyId)}/metrics`, { method: "POST", body: JSON.stringify(metric) }),
  getMetric: (companyId: string, metricId: string, includeHistory = false): Promise<MetricDetail> =>
    request(`/companies/${encodeURIComponent(companyId)}/metrics/${encodeURIComponent(metricId)}?includeHistory=${includeHistory}`),
  updateMetric: (companyId: string, metricId: string, metric: MetricUpdate): Promise<Metric> =>
    request(`/companies/${encodeURIComponent(companyId)}/metrics/${encodeURIComponent(metricId)}`, { method: "PUT", body: JSON.stringify(metric) }),
  archiveMetric: (companyId: string, metricId: string, expectedVersion?: number): Promise<Metric> =>
    request(`/companies/${encodeURIComponent(companyId)}/metrics/${encodeURIComponent(metricId)}/archive${expectedVersion !== undefined ? `?expectedVersion=${expectedVersion}` : ""}`, { method: "POST" }),
  listMetricObservations: (
    companyId: string,
    metricId: string,
    filters: { from?: string; to?: string; includeHistory?: boolean } = {}
  ): Promise<MetricObservation[]> => {
    const params = new URLSearchParams();
    if (filters.from) params.set("from", filters.from);
    if (filters.to) params.set("to", filters.to);
    if (filters.includeHistory) params.set("includeHistory", "true");
    const query = params.toString();
    return request(`/companies/${encodeURIComponent(companyId)}/metrics/${encodeURIComponent(metricId)}/observations${query ? `?${query}` : ""}`);
  },
  createMetricObservation: (companyId: string, metricId: string, observation: ObservationCreate): Promise<MetricObservation> =>
    request(`/companies/${encodeURIComponent(companyId)}/metrics/${encodeURIComponent(metricId)}/observations`, { method: "POST", body: JSON.stringify(observation) }),
  correctMetricObservation: (
    companyId: string,
    metricId: string,
    observationId: string,
    correction: ObservationCorrection
  ): Promise<MetricObservation> =>
    request(`/companies/${encodeURIComponent(companyId)}/metrics/${encodeURIComponent(metricId)}/observations/${encodeURIComponent(observationId)}/corrections`, { method: "POST", body: JSON.stringify(correction) }),

  getAnalyticsDashboard: (
    companyId: string,
    filters: { from?: string; to?: string; metricIds?: string[] } = {}
  ): Promise<AnalyticsDashboard> => {
    const params = new URLSearchParams();
    if (filters.from) params.set("from", filters.from);
    if (filters.to) params.set("to", filters.to);
    for (const metricId of filters.metricIds ?? []) params.append("metric_ids", metricId);
    const query = params.toString();
    return request(`/companies/${encodeURIComponent(companyId)}/analytics/dashboard${query ? `?${query}` : ""}`);
  },
  listAnalyticsExperiments: (companyId: string): Promise<ExperimentAnalytics[]> =>
    request(`/companies/${encodeURIComponent(companyId)}/analytics/experiments`),
  snapshotExperimentOutcome: (companyId: string, experimentId: string): Promise<ExperimentOutcomeSnapshot> =>
    request(`/companies/${encodeURIComponent(companyId)}/analytics/experiments/${encodeURIComponent(experimentId)}/outcome`, { method: "POST" }),
  listExperimentOutcomes: (companyId: string, experimentId: string): Promise<ExperimentOutcome[]> =>
    request(`/companies/${encodeURIComponent(companyId)}/analytics/experiments/${encodeURIComponent(experimentId)}/outcomes`),
  listWorkflowImprovementAnalytics: (companyId: string, changeDate?: string): Promise<WorkflowImprovementAnalytics[]> =>
    request(`/companies/${encodeURIComponent(companyId)}/analytics/workflow-improvements${changeDate ? `?changeDate=${encodeURIComponent(changeDate)}` : ""}`),
  listAnalyticsInsights: (companyId: string, filters: { from?: string; to?: string } = {}): Promise<Insight[]> => {
    const params = new URLSearchParams();
    if (filters.from) params.set("from", filters.from);
    if (filters.to) params.set("to", filters.to);
    const query = params.toString();
    return request(`/companies/${encodeURIComponent(companyId)}/analytics/insights${query ? `?${query}` : ""}`);
  },

  recordProductEvent: (
    eventType: ProductEventType,
    eventId: string,
    metadata: ProductEventMetadata = {}
  ): Promise<ProductEventAck> =>
    request("/product-events", {
      method: "POST",
      body: JSON.stringify({ eventType, eventId, metadata }),
    }),
  submitFeedback: (input: FeedbackCreate): Promise<Feedback> =>
    request("/feedback", { method: "POST", body: JSON.stringify(input) }),
  listFeedback: (): Promise<Feedback[]> => request("/feedback"),
  getAdminAnalytics: (days: number): Promise<AdminAnalytics> =>
    request(`/admin/analytics?days=${days}`),
  listAdminFeedback: (filters?: { status?: FeedbackStatus; category?: Feedback["category"] }): Promise<AdminFeedback[]> => {
    const params = new URLSearchParams();
    if (filters?.status) params.set("status", filters.status);
    if (filters?.category) params.set("category", filters.category);
    const query = params.toString();
    return request(`/admin/feedback${query ? `?${query}` : ""}`);
  },
  updateAdminFeedbackStatus: (id: string, status: FeedbackStatus): Promise<AdminFeedback> =>
    request(`/admin/feedback/${encodeURIComponent(id)}/status`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
};
