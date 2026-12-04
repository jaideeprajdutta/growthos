"use client";

import Link from "next/link";
import { useState, type ReactNode } from "react";
import { ArrowRight, Check, CircleAlert, ChevronRight } from "lucide-react";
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

interface Stage {
  label: string;
  href: string;
  done: boolean;
}

function StageRail({ stages, loading }: { stages: Stage[]; loading: boolean }) {
  return (
    <div className="-mx-1 overflow-x-auto px-1 pb-1 thin-scroll" aria-label="Growth workflow">
      <ol className="flex min-w-max items-stretch">
        {stages.map((stage, index) => {
          const current = !stage.done && stages.findIndex((entry) => !entry.done) === index;
          return (
            <li key={stage.label} className="flex items-center">
              <Link
                href={stage.href}
                className={cn(
                  "group flex min-w-[7.25rem] flex-col gap-1 rounded-md border px-3 py-2.5 transition-colors",
                  current
                    ? "border-accent/40 bg-accent-soft"
                    : "border-transparent hover:border-line hover:bg-bg-raised"
                )}
              >
                <span className={cn("font-mono text-[10px] uppercase tracking-[0.14em]", current ? "text-accent" : "text-fg-subtle")}>
                  {String(index + 1).padStart(2, "0")}
                </span>
                <span className="flex items-center gap-1.5 text-xs font-medium text-fg">
                  {stage.label}
                  {loading ? (
                    <Skeleton className="h-3 w-3 rounded-full" />
                  ) : stage.done ? (
                    <Check className="h-3 w-3 text-success" aria-label="complete" />
                  ) : null}
                </span>
              </Link>
              {index < stages.length - 1 ? (
                <ChevronRight className="mx-0.5 h-3.5 w-3.5 shrink-0 text-line-strong" aria-hidden="true" />
              ) : null}
            </li>
          );
        })}
      </ol>
    </div>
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
        <Skeleton className="h-4 w-2/3" />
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
    <Card className="flex flex-col overflow-hidden">
      <CardHeader className="flex-row flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-4">
        <div className="min-w-0">
          <h2 className="font-display text-lg leading-tight text-fg">{title}</h2>
          {description ? <p className="mt-1 text-xs leading-relaxed text-fg-muted">{description}</p> : null}
        </div>
        {href ? (
          <Link
            href={href}
            className="group inline-flex shrink-0 items-center gap-1 text-xs font-medium text-fg-muted transition-colors hover:text-accent"
          >
            {linkLabel ?? "View all"}
            <ArrowRight className="h-3 w-3 transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
          </Link>
        ) : null}
      </CardHeader>
      <CardContent className="flex-1 p-5">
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

function Metric({
  label,
  value,
  detail,
  href,
}: {
  label: string;
  value: number;
  detail: string;
  href: string;
}) {
  return (
    <Link
      href={href}
      className="group flex items-center justify-between gap-3 border-b border-line py-3 last:border-0"
    >
      <span className="min-w-0">
        <span className="block truncate text-sm font-medium text-fg">{label}</span>
        <span className="mt-0.5 block truncate text-[11px] text-fg-subtle">{detail}</span>
      </span>
      <span className="flex items-center gap-2">
        <span className="font-display text-2xl leading-none text-fg tabular-nums transition-colors group-hover:text-accent">
          {value}
        </span>
        <ChevronRight className="h-3.5 w-3.5 text-line-strong transition-transform group-hover:translate-x-0.5 group-hover:text-accent" aria-hidden="true" />
      </span>
    </Link>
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
  const selectedOpportunities = opportunityList.filter((opportunity) => opportunity.status === "selected");
  const primaryObjectives = objectiveList.filter((objective) => objective.isPrimary);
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

  const researchDone = researchList.some((run) => run.status === "completed" || run.status === "partially_completed");
  const stages: Stage[] = [
    { label: "Research", href: "/bi", done: researchDone && evidenceList.length > 0 },
    { label: "Diagnose", href: "/diagnosis", done: diagnosticList.length > 0 },
    { label: "Prioritise", href: "/opportunities", done: opportunityList.length > 0 },
    { label: "Experiment", href: "/experiments", done: experimentList.length > 0 },
    {
      label: "Execute",
      href: "/execution",
      done: runningExperiments.length > 0 || completedExperiments.length > 0,
    },
    { label: "Measure", href: "/analytics", done: experimentsWithOutcomes.length > 0 },
    { label: "Learn", href: "/opportunities", done: feedbackOpportunities.length > 0 },
  ];

  const checklist = [
    {
      label: "Company and primary objective set",
      done: Boolean(activeCompany?.website.trim()) && primaryObjectives.length > 0,
      href: activeCompany ? `/companies/${activeCompany.id}` : "/companies/onboarding",
    },
    {
      label: "Research completed",
      done: researchDone,
      href: "/bi",
    },
    {
      label: "Evidence and diagnosis recorded",
      done: evidenceList.length > 0 && diagnosticList.length > 0,
      href: "/diagnosis",
    },
    {
      label: "Opportunity selected",
      done: selectedOpportunities.length > 0,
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
        <PageHeader title="Overview" description="Loading your workspace…" eyebrow="Workspace" />
        <Skeleton className="h-16 w-full" />
        <div className="grid gap-4 lg:grid-cols-[1.65fr_1fr]">
          <Skeleton className="h-64 w-full" />
          <Skeleton className="h-64 w-full" />
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Overview"
        eyebrow={activeCompany ? `Workspace · ${activeCompany.name}` : "Workspace"}
        description={
          activeCompany
            ? "Where the business stands, what needs attention and the single next step."
            : "Set up a company to start the growth loop."
        }
      />

      {companyError ? (
        <EmptyState title="Couldn't load the workspace" description={companyError} />
      ) : !activeCompany ? (
        <EmptyState
          title="No active company yet"
          description="Add a company to start the GrowthOS workflow: Research → Diagnose → Prioritise → Experiment → Execute → Measure → Learn."
          action={<Link href="/companies/onboarding"><Button variant="primary">Add a company</Button></Link>}
        />
      ) : (
        <>
          <StageRail stages={stages} loading={sectionsLoading} />

          <section className="animate-rise overflow-hidden rounded-lg border border-accent/30 bg-bg-raised">
            <div className="grid gap-0 lg:grid-cols-[1.7fr_1fr]">
              <div className="p-5 sm:p-7">
                <p className="eyebrow text-accent">Next step</p>
                {sectionsLoading ? (
                  <div className="mt-3 space-y-2">
                    <Skeleton className="h-7 w-64 max-w-full" />
                    <Skeleton className="h-4 w-80 max-w-full" />
                  </div>
                ) : sectionsError ? (
                  <>
                    <h2 className="mt-2.5 font-display text-2xl leading-tight text-fg sm:text-[1.75rem]">
                      A recommendation needs a complete picture
                    </h2>
                    <p role="alert" className="mt-2 max-w-xl text-sm leading-relaxed text-fg-muted">{sectionsError}</p>
                  </>
                ) : (
                  <>
                    <h2 className="mt-2.5 max-w-2xl font-display text-2xl leading-tight text-fg sm:text-[1.75rem]">
                      {nextAction.title}
                    </h2>
                    <p className="mt-2 max-w-xl text-sm leading-relaxed text-fg-muted">{nextAction.description}</p>
                  </>
                )}
                <div className="mt-5 flex flex-wrap items-center gap-3">
                  {sectionsError ? (
                    <Button onClick={retry}>Retry loading</Button>
                  ) : sectionsLoading ? null : (
                    <Link href={nextAction.href}>
                      <Button variant="primary">
                        {nextAction.cta} <ArrowRight className="h-4 w-4" aria-hidden="true" />
                      </Button>
                    </Link>
                  )}
                  <span className="text-[11px] text-fg-subtle">
                    Derived from recorded company data only
                  </span>
                </div>
              </div>
              <div className="border-t border-line bg-bg-muted/40 p-5 sm:p-6 lg:border-l lg:border-t-0">
                <p className="eyebrow">Workflow</p>
                <p className="mt-2 font-display text-4xl leading-none text-fg tabular-nums">
                  {sectionsLoading ? "—" : `${stages.filter((stage) => stage.done).length}`}
                  <span className="text-base text-fg-subtle">/7</span>
                </p>
                <p className="mt-2 text-xs leading-relaxed text-fg-muted">
                  stages have recorded activity. Each stage builds on the evidence captured before it.
                </p>
                <div className="mt-4 flex gap-1" aria-hidden="true">
                  {stages.map((stage) => (
                    <span
                      key={stage.label}
                      className={cn("h-1 flex-1 rounded-full", stage.done ? "bg-success" : "bg-line-strong")}
                    />
                  ))}
                </div>
              </div>
            </div>
          </section>

          <ContextualTip id="overview-next-action" title="How this is chosen">
            This step is calculated from the research, evidence, opportunities and experiments recorded for this
            company. It changes as new data arrives.
          </ContextualTip>

          <div className="grid gap-4 lg:grid-cols-[1.65fr_1fr]">
            <div className="space-y-4">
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
                <ul className="divide-y divide-line">
                  {attention.slice(0, 8).map((item, index) => (
                    <li key={item.id}>
                      <Link href={item.href} className="group flex items-start gap-3 py-3 first:pt-0 last:pb-0">
                        <span
                          className={cn(
                            "mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border font-mono text-[10px]",
                            index === 0
                              ? "border-warning/40 bg-warning-soft text-warning"
                              : "border-line bg-bg-muted text-fg-subtle"
                          )}
                        >
                          {index + 1}
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block text-sm font-medium text-fg group-hover:text-accent">{item.title}</span>
                          <span className="mt-0.5 block line-clamp-2 text-xs leading-relaxed text-fg-muted">{item.detail}</span>
                        </span>
                        <ArrowRight className="mt-1 h-3.5 w-3.5 shrink-0 text-line-strong transition-transform group-hover:translate-x-0.5 group-hover:text-accent" aria-hidden="true" />
                      </Link>
                    </li>
                  ))}
                </ul>
              </SectionCard>

              <SectionCard
                title="Running experiments"
                description="Tests currently in progress."
                href="/experiments"
                linkLabel="All experiments"
                loading={experiments.loading}
                error={experiments.error}
                onRetry={retry}
                isEmpty={runningExperiments.length === 0}
                emptyTitle="No running experiments"
                emptyDescription="Start an experiment from a selected opportunity to see it here."
              >
                <div className="thin-scroll -mx-1 overflow-x-auto px-1">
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
                          <TableCell className="max-w-[16rem] truncate font-medium text-fg">{experiment.name || experiment.hypothesis}</TableCell>
                          <TableCell><StatusBadge status={experiment.status} /></TableCell>
                          <TableCell className="text-fg-muted">{experiment.successMetric || "—"}</TableCell>
                          <TableCell className="max-w-[12rem] truncate text-fg-muted">
                            {experiment.opportunityId ? opportunityTitles.get(experiment.opportunityId) || "—" : "—"}
                          </TableCell>
                          <TableCell>
                            <Link href={`/experiments/${experiment.id}`} className="text-xs font-medium text-accent hover:underline">
                              Open
                            </Link>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              </SectionCard>
            </div>

            <div className="space-y-4">
              <Card>
                <CardHeader className="border-b border-line px-5 py-4">
                  <h2 className="font-display text-lg leading-tight text-fg">At a glance</h2>
                  <p className="mt-1 text-xs text-fg-muted">Recorded counts for this company.</p>
                </CardHeader>
                <CardContent className="px-5 py-1">
                  {sectionsLoading ? (
                    <div className="space-y-3 py-3">
                      {[1, 2, 3, 4].map((index) => (
                        <Skeleton key={index} className="h-10 w-full" />
                      ))}
                    </div>
                  ) : (
                    <>
                      <Metric
                        label="Objectives"
                        value={objectiveList.length}
                        detail={`${primaryObjectives.length} primary`}
                        href={`/companies/${activeCompany.id}`}
                      />
                      <Metric
                        label="Opportunities"
                        value={opportunityList.length}
                        detail={`${selectedOpportunities.length} selected`}
                        href="/opportunities"
                      />
                      <Metric
                        label="Running experiments"
                        value={runningExperiments.length}
                        detail={`${completedExperiments.length} completed`}
                        href="/experiments"
                      />
                      <Metric
                        label="Actions to review"
                        value={pendingActions.length}
                        detail={`${failedActions.length} failed`}
                        href="/execution"
                      />
                    </>
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="flex-row items-center justify-between border-b border-line px-5 py-4">
                  <div>
                    <h2 className="font-display text-lg leading-tight text-fg">Setup checklist</h2>
                    <p className="mt-1 text-xs text-fg-muted">Reflects data already recorded.</p>
                  </div>
                  {ready ? (
                    <span className="font-mono text-xs text-fg-muted tabular-nums">
                      {checklist.filter((item) => item.done).length}/{checklist.length}
                    </span>
                  ) : null}
                </CardHeader>
                <CardContent className="p-3">
                  {sectionsLoading ? (
                    <div className="space-y-3 py-3">
                      {[1, 2, 3, 4, 5, 6].map((index) => (
                        <Skeleton key={index} className="h-9 w-full" />
                      ))}
                    </div>
                  ) : (
                    <ul className="space-y-0.5">
                      {checklist.map((item) => (
                        <li key={item.label}>
                          <Link
                            href={item.href}
                            className="group flex items-center gap-2.5 rounded-md px-2 py-2 text-sm transition-colors hover:bg-bg-muted"
                          >
                            <span
                              className={cn(
                                "flex h-4.5 w-4.5 shrink-0 items-center justify-center rounded-full border",
                                item.done ? "border-success bg-success-soft text-success" : "border-line-strong text-transparent"
                              )}
                              aria-hidden="true"
                            >
                              <Check className="h-2.5 w-2.5" />
                            </span>
                            <span className={cn("min-w-0 flex-1 text-[13px]", item.done ? "text-fg-muted" : "text-fg")}>
                              {item.label}
                            </span>
                            <span className="sr-only">{item.done ? "complete" : "not complete"}</span>
                          </Link>
                        </li>
                      ))}
                    </ul>
                  )}
                </CardContent>
              </Card>
            </div>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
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
                <div className="flex items-baseline justify-between gap-3">
                  <p className="text-sm text-fg">
                    <span className="font-display text-2xl text-fg tabular-nums">{evidenceList.length}</span>
                    <span className="ml-1.5 text-fg-muted">evidence item{evidenceList.length === 1 ? "" : "s"} captured</span>
                  </p>
                  <Link href="/bi" className="text-xs font-medium text-accent hover:underline">Review</Link>
                </div>
                {intelligence.data ? (
                  <div className="border-t border-line pt-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="eyebrow">Intelligence profile</h3>
                      <p className="meta">
                        v{intelligence.data.version}
                        {intelligence.data.refreshedAt ? ` · ${formatDate(intelligence.data.refreshedAt)}` : ""}
                      </p>
                    </div>
                    {profileFields.length > 0 ? (
                      <dl className="mt-2.5 space-y-2 text-sm">
                        {profileFields.map(([label, value]) => (
                          <div key={label} className="grid gap-0.5 sm:grid-cols-[10rem_minmax(0,1fr)] sm:gap-3">
                            <dt className="text-xs text-fg-subtle">{label}</dt>
                            <dd className="leading-relaxed text-fg">{value}</dd>
                          </div>
                        ))}
                      </dl>
                    ) : (
                      <p className="mt-2 text-sm text-fg-muted">The profile has no narrative fields yet.</p>
                    )}
                  </div>
                ) : (
                  <p className="border-t border-line pt-4 text-sm text-fg-muted">No intelligence profile has been generated yet.</p>
                )}
                {diagnosticList.length > 0 ? (
                  <div className="border-t border-line pt-4">
                    <h3 className="eyebrow">Latest diagnosis findings</h3>
                    <ul className="mt-2 space-y-2.5">
                      {diagnosticList.slice(0, 3).map((finding) => (
                        <li key={finding.id} className="text-sm">
                          <p className="leading-snug text-fg">{finding.problemStatement || finding.description || finding.dimension}</p>
                          <p className="meta mt-0.5">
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
              title="Recorded results"
              description="Experiment outcomes and learning feedback."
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
                  <div className="thin-scroll -mx-1 overflow-x-auto px-1">
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>Experiment</TableHead>
                          <TableHead>Outcome</TableHead>
                          <TableHead>Completed</TableHead>
                          <TableHead />
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {experimentsWithOutcomes.slice(0, 5).map((experiment) => (
                          <TableRow key={experiment.id}>
                            <TableCell className="max-w-[14rem] truncate font-medium text-fg">{experiment.name || experiment.hypothesis}</TableCell>
                            <TableCell>{experiment.outcome ? <StatusBadge status={experiment.outcome} /> : "—"}</TableCell>
                            <TableCell className="whitespace-nowrap font-mono text-[11px] text-fg-subtle">{formatDate(experiment.completedAt)}</TableCell>
                            <TableCell>
                              <Link href={`/experiments/${experiment.id}`} className="text-xs font-medium text-accent hover:underline">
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
                  <div className="border-t border-line pt-4">
                    <h3 className="eyebrow">Learning feedback</h3>
                    <ul className="mt-2.5 space-y-2.5">
                      {feedbackOpportunities.slice(0, 5).map((opportunity) => (
                        <li key={opportunity.id} className="text-sm">
                          <div className="flex flex-wrap items-center gap-2">
                            <Link href="/opportunities" className="font-medium text-fg hover:text-accent hover:underline">{opportunity.title}</Link>
                            {opportunity.lastLearningOutcome ? <StatusBadge status={opportunity.lastLearningOutcome} /> : null}
                          </div>
                          {opportunity.lastLearningSummary ? (
                            <p className="mt-0.5 text-xs leading-relaxed text-fg-muted">{opportunity.lastLearningSummary}</p>
                          ) : null}
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}
              </div>
            </SectionCard>
          </div>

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
            <div className="thin-scroll -mx-1 overflow-x-auto px-1">
              <Table>
                <TableHeader>
                  <TableRow><TableHead>Activity</TableHead><TableHead>Type</TableHead><TableHead>When</TableHead></TableRow>
                </TableHeader>
                <TableBody>
                  {activityList.slice(0, 6).map((entry) => (
                    <TableRow key={entry.id}>
                      <TableCell className="max-w-[24rem] truncate text-fg">{entry.title}</TableCell>
                      <TableCell className="text-fg-muted">{entry.action}</TableCell>
                      <TableCell className="whitespace-nowrap font-mono text-[11px] text-fg-subtle">{formatTimestamp(entry.createdAt)}</TableCell>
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
