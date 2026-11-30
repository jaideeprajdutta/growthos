"use client";

import Link from "next/link";
import { useState, type ReactNode } from "react";
import { ArrowRight, Check, CircleAlert } from "lucide-react";
import { useActiveCompany } from "@/hooks/use-active-company";
import { useApi } from "@/hooks/use-api";
import { growthosApi } from "@/lib/api";
import type {
  ActivityLogEntry,
  Company,
  DiagnosticFinding,
  Evidence,
  ExecutionAction,
  Experiment,
  GrowthObjective,
  IntelligenceProfile,
  Opportunity,
  ResearchRun,
} from "@/types";
import { PageHeader } from "@/components/layout/page-header";
import { ContextualTip } from "@/components/shared/contextual-tip";
import { StatusBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { cn, formatDate, formatTimestamp } from "@/lib/utils";

interface NextAction {
  title: string;
  description: string;
  cta: string;
  href: string;
}

interface NextActionInput {
  company: Company | null;
  objectives: GrowthObjective[];
  opportunities: Opportunity[];
  experiments: Experiment[];
  researchRuns: ResearchRun[];
  evidence: Evidence[];
  diagnostics: DiagnosticFinding[];
}

/** Single recommendation derived only from recorded, company-scoped data. */
function nextActionFor(input: NextActionInput): NextAction {
  if (!input.company) {
    return {
      title: "Add your first company",
      description: "A company is required before GrowthOS can record research, opportunities or experiments.",
      cta: "Add a company",
      href: "/companies/onboarding",
    };
  }
  if (!input.company.website.trim()) {
    return {
      title: "Add your company website",
      description: "The website gives research a concrete starting point.",
      cta: "Update company",
      href: `/companies/${input.company.id}`,
    };
  }
  if (input.researchRuns.length === 0) {
    return {
      title: "Start your first research run",
      description: "Research collects the evidence that every later recommendation is based on.",
      cta: "Go to Business Intelligence",
      href: "/bi",
    };
  }
  if (!input.researchRuns.some((run) => run.status === "completed" || run.status === "partially_completed")) {
    return {
      title: "Check the research run",
      description: "The latest research has not finished yet. Review its status before moving on.",
      cta: "Review research",
      href: "/bi",
    };
  }
  if (input.evidence.length === 0) {
    return {
      title: "Review the captured evidence",
      description: "Research finished, but no evidence has been recorded for this company yet.",
      cta: "Review evidence",
      href: "/bi",
    };
  }
  if (input.diagnostics.length === 0) {
    return {
      title: "Run a growth diagnosis",
      description: "Evidence is available — turn it into findings before choosing opportunities.",
      cta: "Go to Growth Diagnosis",
      href: "/diagnosis",
    };
  }
  if (input.objectives.length === 0 || !input.objectives.some((objective) => objective.isPrimary)) {
    return {
      title: "Set a primary growth objective",
      description: "A single objective keeps the next experiments focused.",
      cta: "Update objectives",
      href: `/companies/${input.company.id}`,
    };
  }
  if (input.opportunities.length === 0) {
    return {
      title: "Record an opportunity",
      description: "Use your findings to record the first opportunity worth pursuing.",
      cta: "Go to Opportunities",
      href: "/opportunities",
    };
  }
  if (!input.opportunities.some((opportunity) => opportunity.status === "selected")) {
    return {
      title: "Select an opportunity",
      description: "Choose which opportunity to work on before creating an experiment.",
      cta: "Select an opportunity",
      href: "/opportunities",
    };
  }
  if (input.experiments.length === 0) {
    return {
      title: "Create your first experiment",
      description: "Turn the selected opportunity into a testable hypothesis.",
      cta: "Create an experiment",
      href: "/experiments",
    };
  }
  const running = input.experiments.find((experiment) => experiment.status === "running");
  if (running) {
    return {
      title: "Continue the running experiment",
      description: running.name || running.hypothesis,
      cta: "Open experiment",
      href: `/experiments/${running.id}`,
    };
  }
  const awaitingOutcome = input.experiments.find(
    (experiment) => experiment.status === "completed" && !experiment.outcome
  );
  if (awaitingOutcome) {
    return {
      title: "Record the experiment outcome",
      description: awaitingOutcome.name || awaitingOutcome.hypothesis,
      cta: "Review outcome",
      href: `/experiments/${awaitingOutcome.id}`,
    };
  }
  return {
    title: "Review recorded results",
    description: "Every stage has recorded activity. Check the results and choose what to test next.",
    cta: "Go to Analytics",
    href: "/analytics",
  };
}

function StatCard({ title, count, detail, href }: { title: string; count: number; detail: string; href: string }) {
  return (
    <Link href={href} className="group">
      <Card className="h-full p-5 transition-colors group-hover:border-accent/50">
        <p className="text-xs font-medium uppercase tracking-wide text-fg-muted">{title}</p>
        <p className="mt-2 text-2xl font-semibold text-fg">{count}</p>
        <p className="mt-1 text-xs text-fg-muted">{detail}</p>
        <p className="mt-3 flex items-center gap-1 text-xs text-fg-muted group-hover:text-accent">
          See details <ArrowRight className="h-3 w-3" aria-hidden="true" />
        </p>
      </Card>
    </Link>
  );
}

function ContentState({
  loading,
  error,
  onRetry,
  isEmpty,
  emptyTitle,
  emptyDescription,
  emptyAction,
  children,
}: {
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  isEmpty: boolean;
  emptyTitle: string;
  emptyDescription: string;
  emptyAction?: ReactNode;
  children: ReactNode;
}) {
  if (loading) {
    return (
      <div className="space-y-3" aria-label="Loading">
        <Skeleton className="h-4 w-3/4" />
        <Skeleton className="h-4 w-1/2" />
      </div>
    );
  }
  if (error) {
    return (
      <div role="alert" className="space-y-3">
        <p className="flex items-start gap-2 text-sm text-destructive">
          <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          {error}
        </p>
        <Button size="sm" onClick={onRetry}>Retry</Button>
      </div>
    );
  }
  if (isEmpty) {
    return <EmptyState title={emptyTitle} description={emptyDescription} action={emptyAction} />;
  }
  return <>{children}</>;
}

function SectionCard({
  title,
  description,
  href,
  linkLabel,
  loading,
  error,
  onRetry,
  isEmpty,
  emptyTitle,
  emptyDescription,
  emptyAction,
  children,
}: {
  title: string;
  description?: string;
  href?: string;
  linkLabel?: string;
} & Omit<Parameters<typeof ContentState>[0], "children"> & { children: ReactNode }) {
  return (
    <Card className="overflow-hidden">
      <CardHeader className="border-b border-border px-5 py-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-fg">{title}</h2>
            {description ? <p className="mt-1 text-xs text-fg-muted">{description}</p> : null}
          </div>
          {href ? (
            <Link href={href} className="flex items-center gap-1 text-xs text-fg-muted transition-colors hover:text-accent">
              {linkLabel ?? "View all"} <ArrowRight className="h-3 w-3" aria-hidden="true" />
            </Link>
          ) : null}
        </div>
      </CardHeader>
      <CardContent className="p-5">
        <ContentState
          loading={loading}
          error={error}
          onRetry={onRetry}
          isEmpty={isEmpty}
          emptyTitle={emptyTitle}
          emptyDescription={emptyDescription}
          emptyAction={emptyAction}
        >
          {children}
        </ContentState>
      </CardContent>
    </Card>
  );
}

export default function OverviewPage() {
  const { company: activeCompany, loading: loadingCompany, error: companyError } = useActiveCompany();
  const companyId = activeCompany?.id ?? "";
  const [reloadKey, setReloadKey] = useState(0);
  const retry = () => setReloadKey((key) => key + 1);

  const objectives = useApi<GrowthObjective[]>(
    companyId ? () => growthosApi.listGrowthObjectives(companyId) : null,
    `overview:objectives:${companyId}:${reloadKey}`
  );
  const opportunities = useApi<Opportunity[]>(
    companyId ? () => growthosApi.listOpportunities(companyId) : null,
    `overview:opportunities:${companyId}:${reloadKey}`
  );
  const experiments = useApi<Experiment[]>(
    companyId ? () => growthosApi.listExperiments(companyId) : null,
    `overview:experiments:${companyId}:${reloadKey}`
  );
  const researchRuns = useApi<ResearchRun[]>(
    companyId ? () => growthosApi.listResearchRuns(companyId) : null,
    `overview:research:${companyId}:${reloadKey}`
  );
  const evidence = useApi<Evidence[]>(
    companyId ? () => growthosApi.listEvidence(companyId) : null,
    `overview:evidence:${companyId}:${reloadKey}`
  );
  const diagnostics = useApi<DiagnosticFinding[]>(
    companyId ? () => growthosApi.listDiagnosticFindings(companyId) : null,
    `overview:diagnostics:${companyId}:${reloadKey}`
  );
  const intelligence = useApi<IntelligenceProfile | null>(
    companyId ? () => growthosApi.getIntelligenceProfile(companyId) : null,
    `overview:intelligence:${companyId}:${reloadKey}`
  );
  const activity = useApi<ActivityLogEntry[]>(
    companyId ? () => growthosApi.listActivity(companyId) : null,
    `overview:activity:${companyId}:${reloadKey}`
  );
  const actions = useApi<ExecutionAction[]>(
    companyId ? () => growthosApi.listExecutionActions(companyId) : null,
    `overview:actions:${companyId}:${reloadKey}`
  );

  const objectiveList = objectives.data ?? [];
  const opportunityList = opportunities.data ?? [];
  const experimentList = experiments.data ?? [];
  const researchList = researchRuns.data ?? [];
  const evidenceList = evidence.data ?? [];
  const diagnosticList = diagnostics.data ?? [];
  const activityList = activity.data ?? [];
  const actionsList = actions.data ?? [];

  const runningExperiments = experimentList.filter((experiment) => experiment.status === "running");
  const completedExperiments = experimentList.filter((experiment) => experiment.status === "completed");
  const experimentsWithOutcomes = experimentList.filter((experiment) => experiment.outcome || experiment.actualOutcome?.trim());
  const feedbackOpportunities = opportunityList.filter((opportunity) => opportunity.lastLearningOutcome);
  const pendingActions = actionsList.filter((action) => action.status === "pending");
  const failedActions = actionsList.filter((action) => action.status === "failed");
  const opportunityTitles = new Map(opportunityList.map((opportunity) => [opportunity.id, opportunity.title]));

  const allSections = [objectives, opportunities, experiments, researchRuns, evidence, diagnostics, intelligence, activity, actions];
  const sectionsLoading = Boolean(companyId) && allSections.some((section) => section.loading);
  const sectionsError = Boolean(companyId) ? allSections.find((section) => section.error)?.error ?? null : null;
  const ready = Boolean(companyId) && !sectionsLoading && !sectionsError;
  const nextAction = nextActionFor({
    company: activeCompany,
    objectives: objectiveList,
    opportunities: opportunityList,
    experiments: experimentList,
    researchRuns: researchList,
    evidence: evidenceList,
    diagnostics: diagnosticList,
  });

  const checklist = [
    {
      label: "Company and primary objective set",
      done: Boolean(activeCompany?.website.trim()) && objectiveList.some((objective) => objective.isPrimary),
      href: activeCompany ? `/companies/${activeCompany.id}` : "/companies/onboarding",
    },
    {
      label: "Research completed",
      done: researchList.some((run) => run.status === "completed" || run.status === "partially_completed"),
      href: "/bi",
    },
    {
      label: "Evidence and diagnosis recorded",
      done: evidenceList.length > 0 && diagnosticList.length > 0,
      href: "/diagnosis",
    },
    {
      label: "Opportunity selected",
      done: opportunityList.some((opportunity) => opportunity.status === "selected"),
      href: "/opportunities",
    },
    {
      label: "Experiment created",
      done: experimentList.length > 0,
      href: "/experiments",
    },
    {
      label: "Outcome recorded",
      done: experimentList.some((experiment) => Boolean(experiment.outcome)),
      href: "/analytics",
    },
  ];

  const attention: { id: string; title: string; detail: string; href: string }[] = [];
  for (const run of researchList.filter((entry) => entry.status === "failed" || entry.status === "partially_completed")) {
    attention.push({
      id: `research-${run.id}`,
      title: "Research needs attention",
      detail: run.errorMessage || `Run ended with status ${run.status.replace(/_/g, " ")}.`,
      href: "/bi",
    });
  }
  if (pendingActions.length > 0) {
    attention.push({
      id: "pending-actions",
      title: `${pendingActions.length} execution action${pendingActions.length === 1 ? "" : "s"} awaiting review`,
      detail: pendingActions[0].title,
      href: "/execution",
    });
  }
  for (const action of failedActions) {
    attention.push({
      id: `action-${action.id}`,
      title: "Execution action failed",
      detail: action.lastError || action.title,
      href: "/execution",
    });
  }
  for (const opportunity of opportunityList.filter(
    (entry) => entry.status === "selected" && !experimentList.some((experiment) => experiment.opportunityId === entry.id)
  )) {
    attention.push({
      id: `opportunity-${opportunity.id}`,
      title: "Selected opportunity has no experiment",
      detail: opportunity.title,
      href: "/opportunities",
    });
  }
  for (const experiment of experimentList.filter((entry) => entry.status === "completed" && !entry.outcome)) {
    attention.push({
      id: `outcome-${experiment.id}`,
      title: "Outcome review needed",
      detail: experiment.name || experiment.hypothesis,
      href: `/experiments/${experiment.id}`,
    });
  }

  const profileFields: [string, string][] = [
    ["Value proposition", intelligence.data?.valueProposition],
    ["Target audience", intelligence.data?.targetAudience],
    ["Customer pain points", intelligence.data?.customerPainPoints],
    ["Key differentiators", intelligence.data?.keyDifferentiators],
  ].filter((entry): entry is [string, string] => Boolean(entry[1]?.trim()));

  if (loadingCompany || (sectionsLoading && !activeCompany && !companyError)) {
    return (
      <div className="space-y-6">
        <PageHeader title="Overview" description="Loading your workspace…" />
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {[1, 2, 3, 4].map((index) => (
            <Card key={index} className="p-5">
              <Skeleton className="h-4 w-24" />
              <Skeleton className="mt-3 h-8 w-16" />
            </Card>
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Overview"
        description={activeCompany ? `What is happening, what GrowthOS learned and the next step for ${activeCompany.name}.` : undefined}
      />

      {companyError ? (
        <EmptyState title="Couldn't load the workspace" description={companyError} />
      ) : !activeCompany ? (
        <EmptyState
          title="No active company yet"
          description="Add a company to start the GrowthOS workflow: Research → Diagnose → Prioritise → Experiment → Execute → Measure → Learn."
          action={<Link href="/companies/onboarding"><Button>Add a company</Button></Link>}
        />
      ) : (
        <>
          <Card className="border-accent/40 bg-accent/5 p-5 sm:p-6">
            <div className="flex flex-col gap-5 lg:flex-row lg:items-center lg:justify-between">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-accent">Continue where you left off</p>
                {sectionsLoading ? (
                  <div className="mt-3 space-y-2">
                    <Skeleton className="h-5 w-64" />
                    <Skeleton className="h-4 w-80 max-w-full" />
                  </div>
                ) : sectionsError ? (
                  <>
                    <h2 className="mt-2 text-lg font-semibold text-fg">A recommendation needs a complete picture</h2>
                    <p role="alert" className="mt-1 max-w-xl text-sm text-fg-muted">{sectionsError}</p>
                  </>
                ) : (
                  <>
                    <h2 className="mt-2 text-lg font-semibold text-fg">{nextAction.title}</h2>
                    <p className="mt-1 max-w-xl text-sm text-fg-muted">{nextAction.description}</p>
                  </>
                )}
              </div>
              {sectionsError ? (
                <Button onClick={retry}>Retry loading</Button>
              ) : sectionsLoading ? null : (
                <Link href={nextAction.href}>
                  <Button variant="primary" size="lg">
                    {nextAction.cta} <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </Button>
                </Link>
              )}
            </div>
            <ContextualTip id="overview-next-action" title="How this is chosen" className="mt-5">
              This step is calculated from the research, evidence, opportunities and experiments recorded for this company. It changes as new data arrives.
            </ContextualTip>
          </Card>

          {sectionsLoading ? (
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {[1, 2, 3, 4].map((index) => (
                <Card key={index} className="p-5"><Skeleton className="h-4 w-24" /><Skeleton className="mt-3 h-8 w-16" /></Card>
              ))}
            </div>
          ) : sectionsError ? null : (
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <StatCard
                title="Objectives"
                count={objectiveList.length}
                detail={`${objectiveList.filter((objective) => objective.isPrimary).length} primary`}
                href={`/companies/${activeCompany.id}`}
              />
              <StatCard
                title="Opportunities"
                count={opportunityList.length}
                detail={`${opportunityList.filter((opportunity) => opportunity.status === "selected").length} selected`}
                href="/opportunities"
              />
              <StatCard
                title="Running experiments"
                count={runningExperiments.length}
                detail={`${completedExperiments.length} completed`}
                href="/experiments"
              />
              <StatCard
                title="Actions to review"
                count={pendingActions.length}
                detail={`${failedActions.length} failed`}
                href="/execution"
              />
            </div>
          )}

          <Card>
            <CardHeader className="border-b border-border px-5 py-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2 className="text-sm font-semibold text-fg">First-session checklist</h2>
                  <p className="mt-1 text-xs text-fg-muted">Completion reflects data already recorded for this company.</p>
                </div>
                {ready ? (
                  <span className="text-xs font-medium text-fg-muted">
                    {checklist.filter((item) => item.done).length} of {checklist.length} complete
                  </span>
                ) : null}
              </div>
            </CardHeader>
            <CardContent className="p-5">
              <ContentState
                loading={sectionsLoading}
                error={sectionsError}
                onRetry={retry}
                isEmpty={false}
                emptyTitle=""
                emptyDescription=""
              >
                <ul className="grid gap-2 sm:grid-cols-2">
                  {checklist.map((item) => (
                    <li key={item.label}>
                      <Link
                        href={item.href}
                        className={cn(
                          "flex items-center gap-3 rounded-lg border border-border px-3 py-2.5 text-sm transition-colors hover:border-accent/50",
                          item.done ? "text-fg" : "text-fg-muted"
                        )}
                      >
                        <span
                          className={cn(
                            "flex h-5 w-5 shrink-0 items-center justify-center rounded-full border",
                            item.done ? "border-success bg-success/10 text-success" : "border-line text-fg-muted"
                          )}
                          aria-hidden="true"
                        >
                          {item.done ? <Check className="h-3 w-3" /> : null}
                        </span>
                        <span className="min-w-0 flex-1">{item.label}</span>
                        <span className="text-xs">{item.done ? "Done" : "Open"}</span>
                        <span className="sr-only">{item.done ? "complete" : "not complete"}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </ContentState>
            </CardContent>
          </Card>

          <SectionCard
            title="What GrowthOS learned"
            description="Evidence, intelligence and diagnosis recorded for this company."
            href="/bi"
            linkLabel="Business Intelligence"
            loading={intelligence.loading || evidence.loading || diagnostics.loading}
            error={intelligence.error ?? evidence.error ?? diagnostics.error}
            onRetry={retry}
            isEmpty={!intelligence.data && evidenceList.length === 0 && diagnosticList.length === 0}
            emptyTitle="Nothing learned yet"
            emptyDescription="Research and diagnosis populate this section with real evidence and findings."
          >
            <div className="space-y-4">
              <p className="text-sm text-fg-muted">
                {evidenceList.length} evidence item{evidenceList.length === 1 ? "" : "s"} captured.
              </p>
              {intelligence.data ? (
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-xs font-semibold uppercase tracking-wide text-fg-muted">Intelligence profile</h3>
                    <p className="text-xs text-fg-muted">
                      Version {intelligence.data.version}
                      {intelligence.data.refreshedAt ? ` · updated ${formatDate(intelligence.data.refreshedAt)}` : ""}
                    </p>
                  </div>
                  {profileFields.length > 0 ? (
                    <dl className="mt-2 space-y-1.5 text-sm">
                      {profileFields.map(([label, value]) => (
                        <div key={label} className="grid gap-1 sm:grid-cols-[11rem_minmax(0,1fr)] sm:gap-3">
                          <dt className="text-fg-muted">{label}</dt>
                          <dd className="text-fg">{value}</dd>
                        </div>
                      ))}
                    </dl>
                  ) : (
                    <p className="mt-2 text-sm text-fg-muted">The profile has no narrative fields yet.</p>
                  )}
                </div>
              ) : (
                <p className="text-sm text-fg-muted">No intelligence profile has been generated yet.</p>
              )}
              {diagnosticList.length > 0 ? (
                <div className="border-t border-border pt-4">
                  <h3 className="text-xs font-semibold uppercase tracking-wide text-fg-muted">Latest diagnosis findings</h3>
                  <ul className="mt-2 space-y-2">
                    {diagnosticList.slice(0, 3).map((finding) => (
                      <li key={finding.id} className="text-sm">
                        <p className="text-fg">{finding.problemStatement || finding.description || finding.dimension}</p>
                        <p className="text-xs text-fg-muted">
                          {finding.severity !== null ? `Severity ${finding.severity}` : finding.dimension}
                        </p>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </div>
          </SectionCard>

          <SectionCard
            title="Needs attention"
            description="Issues and decisions that came from recorded data."
            href="/execution"
            linkLabel="Execution"
            loading={researchRuns.loading || actions.loading || opportunities.loading || experiments.loading}
            error={researchRuns.error ?? actions.error ?? opportunities.error ?? experiments.error}
            onRetry={retry}
            isEmpty={attention.length === 0}
            emptyTitle="Nothing needs attention"
            emptyDescription="No failed research, pending actions, untested selections or missing outcomes."
          >
            <ul className="space-y-3">
              {attention.slice(0, 8).map((item) => (
                <li key={item.id} className="rounded-lg border border-border px-4 py-3">
                  <p className="text-sm font-medium text-fg">{item.title}</p>
                  <p className="mt-0.5 line-clamp-2 text-sm text-fg-muted">{item.detail}</p>
                  <Link href={item.href} className="mt-2 inline-flex items-center gap-1 text-xs text-accent hover:underline">
                    Review <ArrowRight className="h-3 w-3" aria-hidden="true" />
                  </Link>
                </li>
              ))}
            </ul>
          </SectionCard>

          <SectionCard
            title="Running experiments"
            description="Experiments currently in progress."
            href="/experiments"
            linkLabel="All experiments"
            loading={experiments.loading}
            error={experiments.error}
            onRetry={retry}
            isEmpty={runningExperiments.length === 0}
            emptyTitle="No running experiments"
            emptyDescription="Start an experiment from a selected opportunity to see it here."
          >
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Experiment</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Success metric</TableHead>
                    <TableHead>Opportunity</TableHead>
                    <TableHead />
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {runningExperiments.slice(0, 5).map((experiment) => (
                    <TableRow key={experiment.id}>
                      <TableCell className="max-w-sm truncate font-medium text-fg">{experiment.name || experiment.hypothesis}</TableCell>
                      <TableCell><StatusBadge status={experiment.status} /></TableCell>
                      <TableCell className="text-fg-muted">{experiment.successMetric || "—"}</TableCell>
                      <TableCell className="text-fg-muted">
                        {experiment.opportunityId ? opportunityTitles.get(experiment.opportunityId) || "—" : "—"}
                      </TableCell>
                      <TableCell>
                        <Link href={`/experiments/${experiment.id}`} className="text-xs text-accent hover:underline">
                          Open
                        </Link>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </SectionCard>

          <SectionCard
            title="Recorded results"
            description="Experiment outcomes and learning feedback on opportunities."
            href="/analytics"
            linkLabel="Analytics"
            loading={experiments.loading || opportunities.loading}
            error={experiments.error ?? opportunities.error}
            onRetry={retry}
            isEmpty={experimentsWithOutcomes.length === 0 && feedbackOpportunities.length === 0}
            emptyTitle="No outcomes recorded yet"
            emptyDescription="Complete an experiment and record its outcome to build the results history."
          >
            <div className="space-y-5">
              {experimentsWithOutcomes.length > 0 ? (
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Experiment</TableHead>
                        <TableHead>Outcome</TableHead>
                        <TableHead>Actual result</TableHead>
                        <TableHead>Completed</TableHead>
                        <TableHead />
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {experimentsWithOutcomes.slice(0, 5).map((experiment) => (
                        <TableRow key={experiment.id}>
                          <TableCell className="max-w-sm truncate font-medium text-fg">{experiment.name || experiment.hypothesis}</TableCell>
                          <TableCell>{experiment.outcome ? <StatusBadge status={experiment.outcome} /> : "—"}</TableCell>
                          <TableCell className="max-w-sm truncate text-fg-muted">{experiment.actualOutcome || "—"}</TableCell>
                          <TableCell className="text-xs text-fg-muted">{formatDate(experiment.completedAt)}</TableCell>
                          <TableCell>
                            <Link href={`/experiments/${experiment.id}`} className="text-xs text-accent hover:underline">
                              Open
                            </Link>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              ) : null}
              {feedbackOpportunities.length > 0 ? (
                <div className="border-t border-border pt-4">
                  <h3 className="text-xs font-semibold uppercase tracking-wide text-fg-muted">Learning feedback</h3>
                  <ul className="mt-2 space-y-2">
                    {feedbackOpportunities.slice(0, 5).map((opportunity) => (
                      <li key={opportunity.id} className="text-sm">
                        <Link href="/opportunities" className="font-medium text-fg hover:underline">{opportunity.title}</Link>
                        {opportunity.lastLearningOutcome ? (
                          <StatusBadge status={opportunity.lastLearningOutcome} className="ml-2" />
                        ) : null}
                        {opportunity.lastLearningSummary ? (
                          <p className="mt-0.5 text-fg-muted">{opportunity.lastLearningSummary}</p>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </div>
          </SectionCard>

          <SectionCard
            title="Recent activity"
            description="The latest recorded changes for this company."
            loading={activity.loading}
            error={activity.error}
            onRetry={retry}
            isEmpty={activityList.length === 0}
            emptyTitle="No activity yet"
            emptyDescription="Activity entries appear as company data changes — research, opportunities and experiments all record events."
          >
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow><TableHead>Activity</TableHead><TableHead>Type</TableHead><TableHead>When</TableHead></TableRow>
                </TableHeader>
                <TableBody>
                  {activityList.slice(0, 6).map((entry) => (
                    <TableRow key={entry.id}>
                      <TableCell className="max-w-sm truncate text-fg">{entry.title}</TableCell>
                      <TableCell className="text-fg-muted">{entry.action}</TableCell>
                      <TableCell className="whitespace-nowrap text-xs text-fg-muted">{formatTimestamp(entry.createdAt)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </SectionCard>
        </>
      )}
    </div>
  );
}
