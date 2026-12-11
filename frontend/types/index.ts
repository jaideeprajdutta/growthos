export interface AuthUser {
  id: string;
  email: string;
  displayName: string;
  workspaceId: string;
  isAdmin: boolean;
}

export type ProductEventType =
  | "user_registered"
  | "user_logged_in"
  | "user_returned"
  | "company_created"
  | "onboarding_completed"
  | "research_started"
  | "research_completed"
  | "evidence_viewed"
  | "diagnosis_started"
  | "diagnosis_completed"
  | "opportunity_created"
  | "opportunity_selected"
  | "experiment_created"
  | "task_completed"
  | "measurement_recorded"
  | "outcome_reviewed";

export type ProductEventMetadata = {
  companyId?: string;
  researchRunId?: string;
  diagnosticRunId?: string;
  opportunityId?: string;
  strategyId?: string;
  experimentId?: string;
  taskId?: string;
  resultId?: string;
  status?: string;
  source?: string;
  count?: number;
  step?: string;
};

export interface ProductEventAck {
  eventId: string;
  status: "recorded" | "duplicate";
}

export type FeedbackCategory = "general" | "bug" | "feature";
export type FeedbackStatus = "new" | "reviewing" | "planned" | "resolved" | "rejected";

export interface FeedbackCreate {
  category: FeedbackCategory;
  message: string;
  context?: string;
  rating?: number;
}

export interface Feedback {
  id: string;
  category: FeedbackCategory;
  message: string;
  context: string | null;
  rating: number | null;
  status: FeedbackStatus;
  createdAt: string;
  updatedAt: string;
}

export interface AdminFeedback extends Feedback {
  workspaceId: string;
  userEmail: string;
  userName: string;
}

export interface AdminAnalyticsTotals {
  registeredUsers: number;
  companiesCreated: number;
  onboardingCompletedUsers: number;
  researchStartedUsers: number;
  researchCompletedUsers: number;
  evidenceViewedUsers: number;
  diagnosisStartedUsers: number;
  diagnosisCompletedUsers: number;
  opportunitiesCreated: number;
  opportunitiesSelectedUsers: number;
  experimentsCreated: number;
  tasksCompleted: number;
  measurementsRecorded: number;
  outcomesReviewedUsers: number;
  returningUsers: number;
}

export interface AdminAnalyticsFunnelStep {
  key: string;
  label: string;
  fromEvent: string;
  toEvent: string;
  fromCount: number;
  toCount: number;
  convertedUsers: number;
  conversionPct: number | null;
  denominator: string;
}

export interface AdminAnalytics {
  rangeDays: number;
  fromDate: string;
  toDate: string;
  totals: AdminAnalyticsTotals;
  funnel: AdminAnalyticsFunnelStep[];
  daily: { date: string; events: number }[];
  notes: string[];
}

export interface AuthResponse {
  token: string;
  user: AuthUser;
}

export interface LoginInput {
  email: string;
  password: string;
}

export interface RegisterInput extends LoginInput {
  displayName: string;
}

export type CompanyBusinessModel = "saas" | "ecommerce" | "agency" | "services" | "other";

export type CompanyStage = "startup" | "growth" | "scale" | "enterprise";

export type RevenueModel = "subscription" | "transactional" | "freemium" | "sales_led" | "other";

export type GrowthObjectiveType = "revenue" | "customer_acquisition" | "conversion" | "retention" | "lead_generation" | "other";

export interface Company {
  id: string;
  name: string;
  website: string;
  isActive: boolean;
  businessModel: CompanyBusinessModel;
  industry: string;
  businessStage: CompanyStage;
  revenueModel: RevenueModel;
  companyDescription: string;
  targetAudience: string;
  mainProductOrService: string;
  primaryMarket: string;
  createdAt: string;
  updatedAt: string;
}

export interface CompanyCreate {
  name: string;
  website?: string;
  isActive?: boolean;
  businessModel?: CompanyBusinessModel;
  industry?: string;
  businessStage?: CompanyStage;
  revenueModel?: RevenueModel;
  companyDescription?: string;
  targetAudience?: string;
  mainProductOrService?: string;
  primaryMarket?: string;
}

export interface CompanyUpdate {
  name?: string;
  website?: string;
  isActive?: boolean;
  businessModel?: CompanyBusinessModel;
  industry?: string;
  businessStage?: CompanyStage;
  revenueModel?: RevenueModel;
  companyDescription?: string;
  targetAudience?: string;
  mainProductOrService?: string;
  primaryMarket?: string;
}

export interface CompanyProfileCreate {
  positioningStatement?: string;
  competitiveLandscape?: string;
  marketContext?: string;
  productDescription?: string;
}

export interface CompanyProfile {
  id: string;
  companyId: string;
  positioningStatement: string;
  competitiveLandscape: string;
  marketContext: string;
  productDescription: string;
}

export interface GrowthObjective {
  id: string;
  companyId: string;
  objectiveType: GrowthObjectiveType;
  customObjective?: string;
  isPrimary: boolean;
}

export interface ActivityLogEntry {
  id: string;
  companyId: string;
  actorId?: string;
  action: string;
  title: string;
  description: string;
  metadata?: Record<string, unknown> | null;
  createdAt: string;
}

export interface ExperimentAnalyticsSummary {
  id: string;
  name: string;
  status: ExperimentStatus;
  opportunityId: string | null;
  opportunityTitle: string | null;
  learningOutcome: LearningOutcome | null;
  latestMeasurement: ExperimentResult | null;
  tasksTotal: number;
  tasksCompleted: number;
  tasksAwaitingApproval: number;
}

export interface CompanyStats {
  companyId: string;
  opportunities: number;
  runningExperiments: number;
  objectives: number;
  totalExperiments: number;
  completedExperiments: number;
  experimentsByStatus: Record<string, number>;
  opportunitiesByStatus: Record<string, number>;
  outcomesBySource: Record<string, number>;
  tasksTotal: number;
  tasksCompleted: number;
  tasksInProgress: number;
  tasksBlocked: number;
  tasksAwaitingApproval: number;
  measurementsRecorded: number;
  successfulExperiments: number;
  unsuccessfulExperiments: number;
  inconclusiveExperiments: number;
  experimentSummaries: ExperimentAnalyticsSummary[];
}

export type OpportunityStatus = "proposed" | "prioritized" | "selected" | "in_progress" | "completed" | "rejected" | "discovered" | "reviewing" | "approved" | "experimenting" | "implemented" | "archived" | "deferred" | "invalid";

export type GrowthLever =
  | "icp_segments"
  | "positioning"
  | "acquisition"
  | "conversion"
  | "activation"
  | "retention"
  | "monetization"
  | "expansion"
  | "sales_gtm"
  | "growth_operations";

export type StrategyStatus = "proposed" | "active" | "validated" | "archived" | "superseded";

export interface StrategyPriorityFactor {
  label: string;
  raw: string;
  normalised: number;
  weight: number;
  points: number;
}

export interface StrategyPriorityBreakdown {
  score: number;
  subtotal: number;
  dependencyPenalty: number;
  dependencyCount: number;
  factors: StrategyPriorityFactor[];
  formula: string;
  notes: string;
}

export interface GrowthStrategy {
  id: string;
  companyId: string;
  diagnosticFindingId: string | null;
  title: string;
  objective: string;
  targetSegment: string;
  growthMechanism: string;
  growthLever: GrowthLever;
  supportingDiagnosis: string;
  assumptions: string[];
  dependencies: string[];
  risks: string[];
  expectedImpact: string;
  impact: number;
  confidence: number;
  urgency: number;
  effort: number;
  cost: number;
  timeToLearnDays: number;
  priorityScore: number;
  priorityBreakdown: StrategyPriorityBreakdown | null;
  status: StrategyStatus;
  source: string;
  version: number;
  evidenceIds: string[];
  experimentCount: number;
  executionTaskCount?: number;
  openExecutionTaskCount?: number;
  createdAt: string;
  updatedAt: string;
}

export interface StrategyCreate {
  title: string;
  objective?: string;
  targetSegment?: string;
  growthMechanism?: string;
  growthLever?: GrowthLever;
  supportingDiagnosis?: string;
  assumptions?: string[];
  dependencies?: string[];
  risks?: string[];
  expectedImpact?: string;
  impact?: number;
  confidence?: number;
  urgency?: number;
  effort?: number;
  cost?: number;
  timeToLearnDays?: number;
  diagnosticFindingId?: string | null;
  evidenceIds?: string[];
}

export type StrategyUpdate = Partial<Omit<StrategyCreate, "evidenceIds">> & { status?: StrategyStatus; note?: string };

export interface StrategyVersion {
  id: string;
  strategyId: string;
  version: number;
  changeReason: string;
  snapshot: Record<string, unknown> | null;
  createdAt: string;
}

export interface RejectedGenerationItem {
  kind: "strategy" | "experiment";
  title: string;
  reason: string;
}

export interface StrategyGenerationResult {
  generationId: string;
  status: "completed" | "partial" | "reused";
  created: number;
  updated: number;
  skipped: number;
  experimentsCreated: number;
  experimentsUpdated: number;
  rejected: RejectedGenerationItem[];
  strategies: GrowthStrategy[];
  model: string | null;
}

export interface ExperimentDesign {
  primaryMetric: string;
  secondaryMetrics: string[];
  measurementMethodology: string;
  durationDays: number | null;
  effortLevel: number | null;
  costLevel: number | null;
  timeToLearnDays: number | null;
  dependencies: string[];
  risks: string[];
  assumptions: string[];
  successCriteria: string;
  failureCriteria: string;
  inconclusiveCriteria: string;
  evidenceIds: string[];
  reasoning: string;
  baselineMetric?: string;
  baselineValue?: string;
  baselineEvidenceId?: string;
  baselineContext?: string;
  baselineGuidance?: string;
  baselineRejected?: string;
  priorityBreakdown?: Record<string, unknown> | null;
}

export interface StrategyDetail {
  strategy: GrowthStrategy;
  experiments: Experiment[];
  versions: StrategyVersion[];
}

export type WorkflowCategory =
  | "lead_capture_qualification"
  | "sales_pipeline"
  | "customer_onboarding"
  | "support_resolution"
  | "marketing_operations"
  | "approvals_handoffs"
  | "data_reporting"
  | "retention_success"
  | "administrative_operations";

export type WorkflowMapStatus = "supported" | "inferred" | "not_applicable" | "insufficient_evidence";
export type WorkflowFindingStatus = "proposed" | "accepted" | "rejected" | "deferred";
export type WorkflowFindingCategory =
  | "repetitive_manual_work"
  | "unnecessary_approval"
  | "slow_handoff"
  | "duplicate_data_entry"
  | "poor_tool_integration"
  | "unclear_ownership"
  | "process_gap"
  | "reporting_blind_spot"
  | "customer_friction"
  | "scalability_risk";
export type WorkflowImprovementType =
  | "process_simplification"
  | "ownership_handoff"
  | "tool_configuration"
  | "integration"
  | "automation"
  | "human_approval";

export interface WorkflowStep {
  id: string;
  workflowId: string;
  sequence: number;
  name: string;
  description: string;
  ownerRole: string;
  tools: string[];
  inputs: string[];
  outputs: string[];
  handoffTo: string;
  automationLevel: "manual" | "automated" | "semi_automated" | "unknown" | string;
  approvalPoint: boolean;
  dependencies: string[];
  bottleneckNotes: string;
  evidenceIds: string[];
  isInferred: boolean;
}

export interface WorkflowImprovement {
  id: string;
  findingId: string;
  improvementType: WorkflowImprovementType | string;
  description: string;
  expectedBenefit: string;
  benefitBasis: "hypothesis" | "measured" | string;
  requiredTools: string[];
  dependencies: string[];
  risks: string[];
  effort: number;
  requiresApproval: boolean;
  automationOpportunity: boolean;
  successMeasure: string;
}

export interface WorkflowFinding {
  id: string;
  auditId: string;
  workflowId: string;
  stepId: string | null;
  companyId: string;
  diagnosticFindingId: string | null;
  category: WorkflowFindingCategory | string;
  problem: string;
  businessImpact: string;
  affectedStakeholders: string[];
  rootCauseHypothesis: string;
  confidence: number;
  confidenceBasis: string;
  evidenceLimitations: string;
  validationMethod: string;
  dependencies: string[];
  impact: number;
  urgency: number;
  frequencyScale: number;
  effort: number;
  timeToValidateDays: number;
  priorityScore: number;
  priorityBreakdown: {
    score: number;
    factors: { label: string; raw: string; normalised: number; weight: number; points: number }[];
    formula: string;
    notes: string;
    calibration?: Record<string, unknown>;
  } | null;
  status: WorkflowFindingStatus | string;
  evidenceIds: string[];
  metadata: Record<string, unknown> | null;
  improvements: WorkflowImprovement[];
  executionTaskCount?: number;
  openExecutionTaskCount?: number;
  createdAt: string;
  updatedAt: string;
}

export interface WorkflowMap {
  id: string;
  auditId: string;
  companyId: string;
  name: string;
  category: WorkflowCategory | string;
  objective: string;
  trigger: string;
  expectedOutcome: string;
  status: WorkflowMapStatus | string;
  confidence: number;
  rationale: string;
  evidenceIds: string[];
  metadata: Record<string, unknown> | null;
  steps: WorkflowStep[];
  findingCount: number;
  createdAt: string;
  updatedAt: string;
}

export interface WorkflowAuditCounts {
  workflows: number;
  supportedWorkflows: number;
  steps: number;
  findings: number;
  improvements: number;
  automationOpportunities: number;
}

export interface WorkflowAudit {
  id: string;
  companyId: string;
  status: string;
  summary: string;
  model: string | null;
  counts: WorkflowAuditCounts;
  createdAt: string;
  updatedAt: string;
}

export interface WorkflowAuditDetail {
  audit: WorkflowAudit;
  workflows: WorkflowMap[];
  findings: WorkflowFinding[];
}

export interface RejectedAuditItem {
  kind: string;
  title: string;
  reason: string;
}

export interface WorkflowAuditGeneration {
  audit: WorkflowAudit;
  reused: boolean;
  workflows: number;
  supportedWorkflows: number;
  findings: number;
  improvements: number;
  rejected: RejectedAuditItem[];
}

export type ResearchStatus = "pending" | "running" | "paused" | "completed" | "partially_completed" | "failed";

export type ResearchAgentStatus =
  | "pending"
  | "running"
  | "completed"
  | "partially_completed"
  | "failed"
  | "skipped";

export interface ResearchAgent {
  key: string;
  label: string;
  status: ResearchAgentStatus;
  pages: number;
  external: number;
  images: number;
  detail: string | null;
  visionDetail: string | null;
  durationMs: number | null;
  startedAt: string | null;
  completedAt: string | null;
}

export interface ResearchDiscoveryProvider {
  provider: string;
  role: string | null;
  status: string;
  hits: number;
  detail: string | null;
  durationMs: number | null;
}

export interface ResearchDiscovery {
  providers: ResearchDiscoveryProvider[];
  discoveredUrls: number;
}

export interface ResearchReportStatus {
  status: string;
  reportId: string | null;
  detail: string | null;
  reason?: string | null;
  claimFingerprints?: Array<Record<string, unknown>>;
}

export interface ResearchProgress {
  agentsCompleted: number;
  agentsTotal: number;
  paused: boolean;
  resumable: boolean;
}

export interface ResearchRun {
  id: string;
  companyId: string;
  sourceUrl: string;
  status: ResearchStatus;
  pageCount: number;
  pagesScanned: number;
  errorMessage: string | null;
  startedAt: string | null;
  finishedAt: string | null;
  createdAt: string;
  updatedAt: string;
  agents: ResearchAgent[];
  discovery: ResearchDiscovery | null;
  report: ResearchReportStatus | null;
  progress: ResearchProgress;
}

export interface ResearchPage {
  id: string;
  runId: string;
  url: string;
  status: "pending" | "scanned" | "failed";
  statusDetail: string | null;
  title: string | null;
  extractedText: string | null;
  wordCount: number;
  extractedAt: string | null;
  durationMs: number | null;
  createdAt: string;
  updatedAt: string;
}

export interface Evidence {
  id: string;
  companyId: string;
  runId: string;
  sourceUrl: string;
  sourceTitle: string | null;
  sourceType: string;
  extractedStatement: string | null;
  supportingExcerpt: string | null;
  observationDate: string | null;
  collectedAt: string;
  dimension: string;
  classification: string;
  reliability: Record<string, unknown> | null;
  verificationStatus: string;
}

export interface IntelligenceProfile {
  id: string;
  companyId: string;
  version: number;
  source: string | null;
  generatedAt: string | null;
  refreshedAt: string | null;
  valueProposition: string | null;
  targetAudience: string | null;
  customerPainPoints: string | null;
  geographicMarkets: string | null;
  companySize: string | null;
  keyDifferentiators: string | null;
  pricingModel: string | null;
  mainProducts: string | null;
  customerAcquisitionChannels: string | null;
  salesConversionJourney: string | null;
  retentionApproach: string | null;
  competitors: string | null;
  strategicPriorities: string | null;
}

export interface IntelligenceFindingMetadata {
  claimType?: string;
  modelClaimType?: string;
  evidenceBasis?: string;
  whyItMatters?: string;
  missingInformation?: string;
  recommendedExperiment?: string;
  successCriteria?: string;
  modelConfidence?: number;
  confidenceCap?: number;
  downgradeReason?: string;
}

export interface IntelligenceFinding {
  id: string;
  companyId: string;
  runId: string | null;
  dimension: string;
  title: string;
  category: string;
  description: string | null;
  confidence: number | null;
  severity: string | null;
  evidenceIds: string[];
  rootCauseHypothesis: string | null;
  validationMethod: string | null;
  suggestedNextStep: string | null;
  metadata?: IntelligenceFindingMetadata | null;
  status: string;
}

export interface IntelligenceReport {
  id: string;
  companyId: string;
  runId: string | null;
  version: number;
  generatedAt: string;
  executiveSummary: string | null;
  sections: Record<string, string>;
  findings: IntelligenceFinding[];
  findingsCount: number;
  researchGaps?: string[];
  aiUsageJson: Record<string, unknown> | null;
}

export interface DiagnosticRun {
  id: string;
  companyId: string;
  runAt: string;
  model: string | null;
  aiUsage: Record<string, unknown> | null;
  inputSummary: string | null;
  summary?: string | null;
  overallConfidence?: number | null;
  dimensionAssessments?: { dimension: string; status: string; rationale: string }[];
  createdAt: string;
  updatedAt: string;
}

export interface DiagnosticFinding {
  id: string;
  runId: string;
  companyId: string;
  dimension: string;
  problemStatement: string | null;
  description: string | null;
  category: string;
  severity: number | null;
  confidence: number | null;
  evidenceIds: string[];
  rootCauseHypothesis: string | null;
  validationMethod: string | null;
  suggestedNextStep: string | null;
  impact?: number | null;
  urgency?: number | null;
  effort?: number | null;
  priorityScore?: number | null;
  evidenceBasis?: "verified_fact" | "evidence_inference" | "hypothesis" | null;
  whyItMatters?: string | null;
  confidenceBasis?: string | null;
  missingInformation?: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface OpportunityDetail {
  opportunity: Opportunity;
  evidenceIds: string[];
  diagnosticFindingId: string | null;
  experiments: Experiment[];
}

export interface LinkEvidenceOut {
  opportunityId: string;
  linkedEvidenceIds: string[];
}

export interface AIProviderStatus {
  name: string;
  capabilities: string[];
  tier?: string | null;
  circuitOpen: boolean;
  calls: number;
  failures: number;
  lastFailure: string | null;
  lastLatencyMs: number | null;
  lastError: string | null;
}

export interface AIStatus {
  configured: boolean;
  provider: string | null;
  model: string | null;
  modelSource?: string | null;
  requestedModel?: string | null;
  modelNote?: string | null;
  fallbackOrder?: string[];
  providers?: AIProviderStatus[];
}

export type ExperimentStatus = "proposed" | "approved" | "running" | "completed" | "paused" | "cancelled";
export type ExperimentTaskStatus = "pending" | "in_progress" | "completed" | "blocked";
export type TaskApprovalStatus = "not_required" | "pending" | "approved" | "rejected";
export type LearningOutcome = "successful" | "unsuccessful" | "inconclusive";
export type MeasurementDataSource = "user_entered" | "imported" | "connected_source" | "estimate";
export type MeasurementDirection = "increase" | "decrease";

export type ExecutionActionStatus = "pending" | "approved" | "scheduled" | "in_progress" | "executed" | "failed" | "paused" | "cancelled";

export type IntegrationProvider =
  | "google_analytics"
  | "google_search_console"
  | "hubspot"
  | "shopify"
  | "stripe"
  | "meta_ads"
  | "google_ads"
  | "crm"
  | "other";

export type IntegrationStatus = "configured" | "connected" | "disconnected" | "error";

export interface Opportunity {
  id: string;
  companyId: string;
  title: string;
  description: string;
  supportingEvidence: string;
  expectedImpact: string;
  confidence: number;
  effort: number;
  risk: string;
  priorityScore: number | null;
  status: OpportunityStatus;
  recommendedNextAction: string;
  lastLearningOutcome: LearningOutcome | null;
  lastLearningSummary: string | null;
  outcomeAdjustment: number | null;
  createdAt?: string;
  updatedAt?: string;
}

export interface OpportunityCreate {
  title: string;
  description?: string;
  supportingEvidence?: string;
  expectedImpact?: string;
  confidence?: number;
  effort?: number;
  risk?: string;
  priorityScore?: number | null;
  status?: OpportunityStatus;
  recommendedNextAction?: string;
}

export type OpportunityUpdate = Partial<OpportunityCreate>;

export interface ExperimentDecision {
  from: ExperimentStatus | null;
  to: ExperimentStatus;
  status: ExperimentStatus;
  actor: string;
  at: string;
  note: string;
}

export interface Experiment {
  id: string;
  companyId: string;
  opportunityId: string | null;
  strategyId: string | null;
  diagnosticFindingId: string | null;
  name: string;
  description: string;
  hypothesis: string;
  problem: string;
  action: string;
  targetAudience: string;
  successMetric: string;
  baseline: string;
  target: string;
  guardrailMetrics: string[];
  startDate: string | null;
  endDate: string | null;
  owner: string;
  status: ExperimentStatus;
  decisionHistory: ExperimentDecision[];
  approvedAt: string | null;
  approvedBy: string | null;
  completedAt: string | null;
  outcome: LearningOutcome | null;
  actualOutcome: string | null;
  source: string;
  priorityScore: number | null;
  executionTaskCount?: number;
  openExecutionTaskCount?: number;
  design: ExperimentDesign | null;
  createdAt: string;
  updatedAt: string;
}

export interface ExperimentCreate {
  name?: string;
  description?: string;
  hypothesis: string;
  problem?: string;
  action?: string;
  targetAudience?: string;
  successMetric?: string;
  baseline?: string;
  target?: string;
  guardrailMetrics?: string[];
  startDate?: string;
  endDate?: string;
  owner?: string;
  status?: ExperimentStatus;
  opportunityId?: string;
  strategyId?: string;
  diagnosticFindingId?: string;
}

export type ExperimentUpdate = Partial<ExperimentCreate> & { actualOutcome?: string };

export interface ExperimentStatusUpdate {
  status: ExperimentStatus;
  note?: string;
}

export interface ExecutionAction {
  id: string;
  companyId: string;
  title: string;
  description: string;
  status: ExecutionActionStatus;
  executedAt: string | null;
  lastError: string | null;
  createdAt: string;
}

export interface ExecutionActionCreate {
  title: string;
  description?: string;
  status?: ExecutionActionStatus;
}

export type ExecutionActionUpdate = Partial<ExecutionActionCreate>;

export interface Integration {
  id: string;
  companyId: string;
  provider: IntegrationProvider;
  status: IntegrationStatus;
  settings: Record<string, unknown> | null;
  connectedAt: string | null;
}

export interface IntegrationCreate {
  provider: IntegrationProvider;
  status?: IntegrationStatus;
  settings?: Record<string, unknown>;
  connectedAt?: string;
}

export type IntegrationUpdate = Partial<IntegrationCreate>;

export interface TaskNote {
  at: string;
  actor: string;
  kind: "status" | "note" | "approval";
  text: string;
}

export interface ExperimentTask {
  id: string;
  companyId: string;
  experimentId: string;
  title: string;
  description: string;
  owner: string;
  dueDate: string | null;
  status: ExperimentTaskStatus;
  requiresApproval: boolean;
  approvalStatus: TaskApprovalStatus;
  approvedBy: string | null;
  approvedAt: string | null;
  executedBy: string | null;
  executedAt: string | null;
  notes: TaskNote[];
  evidenceIds: string[];
  createdAt: string;
  updatedAt: string;
}

export interface ExperimentTaskCreate {
  title: string;
  description?: string;
  owner?: string;
  dueDate?: string;
  requiresApproval?: boolean;
}

export type ExperimentTaskUpdate = Partial<ExperimentTaskCreate>;

export interface TaskStatusUpdate {
  status: ExperimentTaskStatus;
  note?: string;
}

export interface TaskNoteCreate {
  note: string;
  evidenceIds?: string[];
}

export interface MeasurementRow {
  rowNumber?: number;
  baselineValue: number;
  observedValue: number;
  targetValue: number;
  direction: MeasurementDirection;
  measurementStart?: string | null;
  measurementEnd?: string | null;
  sourceName?: string;
  notes?: string;
}

export interface CsvPreview {
  headers: string[];
  rows: MeasurementRow[];
  errors: string[];
}

export interface MeasurementImport {
  rows: MeasurementRow[];
  sourceName: string;
}

export interface ExperimentResult {
  id: string;
  companyId: string;
  experimentId: string;
  outcome: string;
  metrics: Record<string, unknown> | null;
  baselineValue: number | null;
  observedValue: number | null;
  targetValue: number | null;
  direction: MeasurementDirection;
  measurementStart: string | null;
  measurementEnd: string | null;
  dataSource: MeasurementDataSource;
  sourceName: string;
  evidenceIds: string[];
  notes: string;
  interpretation: string;
  recordedBy: string;
  recordedAt: string;
  createdAt: string;
  updatedAt: string;
  absoluteChange: number | null;
  percentChange: number | null;
  targetAttainmentPct: number | null;
  metTarget: boolean | null;
}

export interface ExperimentResultCreate {
  outcome?: string;
  baselineValue?: number | null;
  observedValue?: number | null;
  targetValue?: number | null;
  direction?: MeasurementDirection;
  measurementStart?: string;
  measurementEnd?: string;
  dataSource?: MeasurementDataSource;
  sourceName?: string;
  evidenceIds?: string[];
  notes?: string;
  interpretation?: string;
}

export type ExperimentResultUpdate = Partial<ExperimentResultCreate>;

export interface ExperimentLearning {
  id: string;
  companyId: string;
  experimentId: string;
  outcome: LearningOutcome;
  metTarget: boolean | null;
  whatChanged: string;
  evidenceIds: string[];
  whatWorked: string;
  whatFailed: string;
  nextSteps: string;
  recordedBy: string;
  createdAt: string;
  updatedAt: string;
}

export interface ExperimentLearningCreate {
  outcome: LearningOutcome;
  metTarget?: boolean | null;
  whatChanged?: string;
  evidenceIds?: string[];
  whatWorked?: string;
  whatFailed?: string;
  nextSteps?: string;
}

export type ExperimentLearningUpdate = Partial<ExperimentLearningCreate>;

export interface ExperimentDetail {
  experiment: Experiment;
  tasks: ExperimentTask[];
  results: ExperimentResult[];
  learning: ExperimentLearning | null;
}

// -- Stage 5: execution -------------------------------------------------------

export type ExecutionTaskStatus = "backlog" | "ready" | "in_progress" | "blocked" | "completed" | "cancelled";
export type ExecutionSourceType = "manual" | "strategy" | "experiment" | "workflow_finding" | "workflow_improvement";

export interface EvidenceItem {
  reference: string;
  url?: string | null;
  note?: string | null;
}

export interface ExecutionActivity {
  id: string;
  taskId: string;
  actorName: string;
  kind: string;
  message: string;
  metadata: Record<string, unknown> | null;
  createdAt: string;
}

export interface ExecutionDependencySummary {
  id: string;
  title: string;
  status: ExecutionTaskStatus;
}

export interface ExecutionSourceReference {
  type: ExecutionSourceType;
  id: string | null;
  label: string;
  context: Record<string, unknown> | null;
  available: boolean;
}

export interface ExecutionTask {
  id: string;
  companyId: string;
  title: string;
  description: string;
  objective: string;
  expectedDeliverable: string;
  ownerUserId: string | null;
  ownerName: string;
  status: ExecutionTaskStatus;
  priority: number;
  priorityRationale: string;
  startDate: string | null;
  dueDate: string | null;
  estimatedEffortHours: number | null;
  actualEffortHours: number | null;
  acceptanceCriteria: string;
  progressPercent: number;
  blockerReason: string;
  completionNotes: string;
  evidence: EvidenceItem[];
  source: ExecutionSourceReference;
  dependencyIds: string[];
  dependencies: ExecutionDependencySummary[];
  dependenciesSatisfied: boolean;
  blockedBy: ExecutionDependencySummary[];
  isOverdue: boolean;
  version: number;
  createdByName: string;
  completedAt: string | null;
  cancelledAt: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface ExecutionTaskDetail {
  task: ExecutionTask;
  activity: ExecutionActivity[];
}

export interface ExecutionCounts {
  total: number;
  open: number;
  overdue: number;
  byStatus: Record<string, number>;
}

export interface ExecutionConversion {
  task: ExecutionTask;
  created: boolean;
}

export interface WorkspaceMember {
  id: string;
  displayName: string;
  isActive: boolean;
}

export interface ExecutionTaskCreate {
  title: string;
  description?: string;
  objective?: string;
  expectedDeliverable?: string;
  ownerUserId?: string | null;
  status?: "backlog" | "blocked";
  priority?: number;
  priorityRationale?: string;
  startDate?: string;
  dueDate?: string;
  estimatedEffortHours?: number | null;
  acceptanceCriteria?: string;
  dependencyIds?: string[];
}

export interface ExecutionTaskUpdate {
  title?: string;
  description?: string;
  objective?: string;
  expectedDeliverable?: string;
  ownerUserId?: string | null;
  priority?: number;
  priorityRationale?: string;
  startDate?: string;
  dueDate?: string;
  estimatedEffortHours?: number | null;
  acceptanceCriteria?: string;
  expectedVersion?: number;
}

export interface SourceTaskCreate {
  sourceType: Exclude<ExecutionSourceType, "manual">;
  sourceId: string;
  title?: string;
  description?: string;
  objective?: string;
  expectedDeliverable?: string;
  ownerUserId?: string | null;
  startDate?: string;
  dueDate?: string;
  estimatedEffortHours?: number;
  acceptanceCriteria?: string;
  priority?: number;
}

export interface ExecutionStatusChange {
  status: ExecutionTaskStatus;
  note?: string;
  blockerReason?: string;
  expectedVersion?: number;
}

export interface ExecutionProgressCreate {
  kind?: "progress" | "blocker" | "note";
  message: string;
  progressPercent?: number;
  actualEffortHours?: number;
  evidence?: EvidenceItem[];
  expectedVersion?: number;
}

export interface ExecutionCompletionCreate {
  completionNotes: string;
  actualEffortHours?: number;
  evidence?: EvidenceItem[];
  expectedVersion?: number;
}

// -- Stage 6: analytics -------------------------------------------------------

export type MetricCategory =
  | "acquisition"
  | "conversion"
  | "activation"
  | "retention"
  | "revenue"
  | "expansion"
  | "sales_pipeline"
  | "customer_success"
  | "operational_efficiency"
  | "experiment"
  | "custom";

export type MetricDirection = "increase" | "decrease";
export type MetricFrequency = "daily" | "weekly" | "monthly" | "quarterly" | "ad_hoc";
export type MetricStatus = "active" | "archived";
export type ObservationValueType = "actual" | "estimate";

export interface Metric {
  id: string;
  companyId: string;
  growthObjectiveId: string | null;
  experimentId: string | null;
  workflowImprovementId: string | null;
  name: string;
  description: string;
  category: MetricCategory | string;
  unit: string;
  direction: MetricDirection;
  definition: string;
  frequency: MetricFrequency | string;
  targetValue: number | null;
  baselineValue: number | null;
  ownerUserId: string | null;
  ownerName: string;
  status: MetricStatus | string;
  version: number;
  currentValue: number | null;
  currentPeriodEnd: string | null;
  observationCount: number;
  createdAt: string;
  updatedAt: string;
}

export interface MetricCreate {
  name: string;
  description?: string;
  category?: MetricCategory;
  unit?: string;
  direction?: MetricDirection;
  definition?: string;
  frequency?: MetricFrequency;
  targetValue?: number | null;
  baselineValue?: number | null;
  ownerUserId?: string | null;
  growthObjectiveId?: string | null;
  experimentId?: string | null;
  workflowImprovementId?: string | null;
  status?: MetricStatus;
}

export type MetricUpdate = Partial<MetricCreate> & { expectedVersion?: number };

export interface MetricObservation {
  id: string;
  metricId: string;
  companyId: string;
  periodStart: string;
  periodEnd: string;
  value: number;
  valueType: ObservationValueType | string;
  source: string;
  evidenceRef: string;
  notes: string;
  revision: number;
  supersedesId: string | null;
  supersededById: string | null;
  isCurrent: boolean;
  recordedByName: string;
  recordedAt: string;
  createdAt: string;
}

export interface MetricDetail {
  metric: Metric;
  observations: MetricObservation[];
  currentObservation: MetricObservation | null;
}

export interface ObservationCreate {
  periodStart: string;
  periodEnd: string;
  value: number;
  valueType?: ObservationValueType;
  source?: string;
  evidenceRef?: string;
  notes?: string;
}

export interface ObservationCorrection {
  value?: number;
  valueType?: ObservationValueType;
  source?: string;
  evidenceRef?: string;
  notes?: string;
}

export interface MetricOverviewItem {
  id: string;
  name: string;
  category: string;
  unit: string;
  direction: MetricDirection;
  status: string;
  currentValue: number | null;
  currentPeriodEnd: string | null;
  targetValue: number | null;
  baselineValue: number | null;
  observationCount: number;
  targetStatus: "met" | "missed" | "no_target" | "no_value";
  changeInRange: number | null;
  changePctInRange: number | null;
  growthObjectiveId: string | null;
  experimentId: string | null;
  workflowImprovementId: string | null;
}

export interface MetricTrendPoint {
  observationId: string;
  periodStart: string;
  periodEnd: string;
  value: number;
  valueType: string;
  source: string;
  recordedAt: string;
  revision: number;
}

export interface MetricTrend {
  metricId: string;
  name: string;
  unit: string;
  direction: MetricDirection;
  baselineValue: number | null;
  targetValue: number | null;
  truncated: boolean;
  points: MetricTrendPoint[];
}

export interface ExperimentAnalytics {
  experimentId: string;
  experimentName: string;
  experimentStatus: string;
  strategyId: string | null;
  strategyTitle: string | null;
  hypothesis: string;
  primaryMetric: string;
  secondaryMetrics: string[];
  guardrailMetrics: string[];
  classification: "success" | "failure" | "inconclusive";
  baselineValue: number | null;
  targetValue: number | null;
  observedValue: number | null;
  periodStart: string | null;
  periodEnd: string | null;
  evidenceIds: string[];
  confidence: number;
  limitations: string;
  latestDataSource: string | null;
  targetAttainmentPct: number | null;
  learningOutcome: string | null;
  criteria: Record<string, unknown>;
  outcomeKey: string;
  sourceResultId: string | null;
  recordedAt: string | null;
  executionTaskCount: number;
  executionCompletedCount: number;
  experimentTasksTotal: number;
  experimentTasksCompleted: number;
  persistedOutcomeId: string | null;
}

export interface StrategyPerformance {
  strategyId: string;
  title: string;
  status: string;
  priorityScore: number | null;
  experimentCount: number;
  experimentsWithOutcome: number;
  successCount: number;
  failureCount: number;
  inconclusiveCount: number;
  executionTaskCount: number;
  executionCompleted: number;
  executionOpen: number;
  executionBlocked: number;
  executionOverdue: number;
  hasOutcomeEvidence: boolean;
}

export interface ExecutionAnalytics {
  total: number;
  open: number;
  inProgress: number;
  blocked: number;
  ready: number;
  backlog: number;
  completed: number;
  cancelled: number;
  overdue: number;
  completionRate: number;
  overdueRate: number;
  averageDaysToComplete: number | null;
  estimatedHours: number;
  actualHours: number;
  effortVarianceHours: number | null;
  effortPairedCount: number;
  tasksWithSource: number;
  byStatus: Record<string, number>;
}

export interface WorkflowMetricComparison {
  metricId: string;
  name: string;
  unit: string;
  direction: MetricDirection;
  baselineValue: number | null;
  baselinePeriodEnd: string | null;
  latestValue: number | null;
  latestPeriodEnd: string | null;
  change: number | null;
  changePct: number | null;
  classification: string;
  beforeCount: number;
  afterCount: number;
  evidenceCount: number;
  limitations: string;
}

export interface WorkflowImprovementAnalytics {
  improvementId: string;
  findingId: string;
  findingProblem: string;
  findingStatus: string;
  improvementType: string;
  description: string;
  expectedBenefit: string;
  benefitBasis: string;
  automationOpportunity: boolean;
  changeDate: string;
  metrics: WorkflowMetricComparison[];
  overallClassification: string;
  attributionConfidence: string;
  limitations: string;
}

export interface MissingDataItem {
  kind: string;
  id: string;
  title: string;
  detail: string;
  href: string | null;
}

export interface Insight {
  id: string;
  kind: string;
  title: string;
  whatChanged: string;
  periodStart: string | null;
  periodEnd: string | null;
  metricId: string | null;
  metricName: string | null;
  values: { label: string; value: string }[];
  observationIds: string[];
  confidence: number;
  limitations: string;
  suggestedNextAction: string;
  evidenceType: string;
}

export interface AnalyticsDashboard {
  companyId: string;
  fromDate: string;
  toDate: string;
  generatedAt: string;
  metricOverview: MetricOverviewItem[];
  metricTrends: MetricTrend[];
  experiments: ExperimentAnalytics[];
  strategies: StrategyPerformance[];
  execution: ExecutionAnalytics;
  workflowImprovements: WorkflowImprovementAnalytics[];
  missingData: MissingDataItem[];
  insights: Insight[];
}

export interface ExperimentOutcome {
  id: string;
  companyId: string;
  experimentId: string;
  classification: "success" | "failure" | "inconclusive";
  primaryMetric: string;
  baselineValue: number | null;
  targetValue: number | null;
  observedValue: number | null;
  periodStart: string | null;
  periodEnd: string | null;
  evidenceIds: string[];
  confidence: number;
  limitations: string;
  criteria: Record<string, unknown> | null;
  sourceResultId: string | null;
  computedAt: string;
}

export interface ExperimentOutcomeSnapshot {
  outcome: ExperimentOutcome;
  created: boolean;
}
