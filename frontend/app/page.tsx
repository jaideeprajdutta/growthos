"use client";

import Link from "next/link";
import { useState, type ReactNode } from "react";
import { ArrowRight, Check, CircleAlert, ChevronRight } from "lucide-react";
import { useActiveCompany } from "@/hooks/use-active-company";
import { useApi } from "@/hooks/use-api";
import { useMediaQuery } from "@/hooks/use-media-query";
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
import { ContextualTip } from "@/components/shared/contextual-tip";
import { StatusBadge } from "@/components/shared/status-badge";
import { Button, buttonClasses } from "@/components/ui/button";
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
    <div className="scroll-x -mx-4 mt-7 px-4 pb-1 sm:-mx-6 sm:px-6 lg:-mx-10 lg:px-10" aria-label="Growth workflow">
      <ol className="flex min-w-max items-stretch">
        {stages.map((stage, index) => {
          const current = !stage.done && stages.findIndex((entry) => !entry.done) === index;
          return (
            <li key={stage.label} className="flex shrink-0 items-center">
              <Link
                href={stage.href}
                aria-current={current ? "step" : undefined}
                className={cn(
                  "group flex w-[8.75rem] shrink-0 flex-col gap-1.5 border-t-2 px-0 pr-5 pt-2.5 transition-colors",
                  current
                    ? "border-accent"
                    : stage.done
                      ? "border-fg/60"
                      : "border-line hover:border-line-strong"
                )}
              >
                <span className="flex items-center gap-1.5 text-[9.5px] font-semibold uppercase tracking-[0.16em] text-fg-subtle">
                  {String(index + 1).padStart(2, "0")}
                  {loading ? (
                    <Skeleton className="h-2.5 w-2.5" />
                  ) : stage.done ? (
                    <Check className="h-3 w-3 text-success" aria-label="complete" />
                  ) : current ? (
                    <span className="h-1.5 w-1.5 rounded-full bg-accent" aria-hidden="true" />
                  ) : null}
                </span>
                <span
                  className={cn(
                    "text-[11.5px] font-semibold uppercase tracking-[0.06em] transition-colors",
                    current ? "text-fg" : stage.done ? "text-fg-muted" : "text-fg-subtle group-hover:text-fg"
                  )}
                >
                  {stage.label}
                </span>
              </Link>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

function Panel({
  title,
  description,
  href,
  linkLabel,
  count,
  className,
  children,
}: {
  title: string;
  description?: string;
  href?: string;
  linkLabel?: string;
  count?: number;
  className?: string;
  children: ReactNode;
}) {
  return (
    <section className={cn("overflow-hidden rounded-[var(--radius-card)] border border-line bg-bg-raised", className)}>
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-4">
        <div className="min-w-0">
          <div className="flex items-baseline gap-2.5">
            <h2 className="font-display text-[1.4rem] leading-none text-fg">{title}</h2>
            {count !== undefined ? (
              <span className="rounded-[3px] bg-bg-muted px-1.5 py-0.5 text-[10px] font-semibold tabular-nums text-fg-muted">
                {count}
              </span>
            ) : null}
          </div>
          {description ? (
            <p className="mt-2 text-[12.5px] leading-relaxed text-fg-muted">{description}</p>
          ) : null}
        </div>
        {href ? (
          <Link
            href={href}
            className="group inline-flex shrink-0 items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-fg-muted transition-colors hover:text-fg"
          >
            {linkLabel ?? "View all"}
            <ArrowRight className="h-3 w-3 transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
          </Link>
        ) : null}
      </div>
      <div className="p-5">{children}</div>
    </section>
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
        <Skeleton className="h-3 w-3/4" />
        <Skeleton className="h-3 w-1/2" />
        <Skeleton className="h-3 w-2/3" />
      </div>
    );
  }
  if (error) {
    return (
      <div role="alert" className="space-y-3">
        <p className="flex items-start gap-2 text-[13px] text-destructive">
          <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          {error}
        </p>
        <Button size="sm" onClick={onRetry}>
          Retry
        </Button>
      </div>
    );
  }
  if (isEmpty) {
    return <EmptyState title={emptyTitle} description={emptyDescription} action={emptyAction} className="border-0 bg-transparent px-0 py-6" />;
  }
  return <>{children}</>;
}

function LedgerRow({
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
      className="group flex items-center justify-between gap-4 border-b border-line py-4 first:pt-0 last:border-0 last:pb-0"
    >
      <span className="min-w-0">
        <span className="block text-[10px] font-semibold uppercase tracking-[0.14em] text-fg-subtle">{label}</span>
        <span className="mt-1.5 block truncate text-[11.5px] text-fg-muted">{detail}</span>
      </span>
      <span className="flex items-center gap-3">
        <span className="font-display text-[2.5rem] leading-[0.8] text-fg data transition-colors group-hover:text-accent-text">
          {value}
        </span>
        <ChevronRight
          className="h-4 w-4 text-line-strong transition-transform group-hover:translate-x-0.5 group-hover:text-accent-text"
          aria-hidden="true"
        />
      </span>
    </Link>
  );
}

export default function OverviewPage() {
  const { company: activeCompany, loading: loadingCompany, error: companyError } = useActiveCompany();
  const companyId = activeCompany?.id ?? "";
  const [reloadKey, setReloadKey] = useState(0);
  const isWide = useMediaQuery("(min-width: 1024px)");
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

  const doneCount = stages.filter((stage) => stage.done).length;

  if (loadingCompany || (sectionsLoading && !activeCompany && !companyError)) {
    return (
      <div className="space-y-8" aria-busy="true">
        <div className="space-y-4 border-b border-line pb-8">
          <Skeleton className="h-3 w-32" />
          <Skeleton className="h-16 w-3/4 max-w-xl" />
          <Skeleton className="h-3 w-2/3 max-w-md" />
        </div>
        <Skeleton className="h-44 w-full rounded-t-[1.75rem]" />
        <div className="grid gap-4 lg:grid-cols-[1.7fr_1fr]">
          <Skeleton className="h-72 w-full" />
          <Skeleton className="h-72 w-full" />
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-8 sm:space-y-10">
      {/* Editorial masthead: the company is the headline, not a page label. */}
      <header className="animate-rise">
        <div className="flex flex-col gap-8 border-b border-line pb-7 lg:flex-row lg:items-end lg:justify-between">
          <div className="min-w-0">
            <p className="flex items-center gap-3">
              <span className="h-px w-7 shrink-0 bg-accent" aria-hidden="true" />
              <span className="eyebrow text-fg-muted">
                {activeCompany ? `Workspace · ${activeCompany.name}` : "Workspace"}
              </span>
            </p>
            <h1 className="mt-4 max-w-[18ch] break-words font-display text-[clamp(2.25rem,7vw,5.25rem)] leading-[0.86] text-fg">
              <span className="sr-only">Overview — </span>
              {activeCompany ? activeCompany.name : "Your growth loop"}
            </h1>
            <p className="mt-4 max-w-xl text-[13.5px] leading-relaxed text-fg-muted">
              {activeCompany
                ? "Where the business stands, what needs attention and the single next step."
                : "Set up a company to start the growth loop."}
            </p>
          </div>
          {activeCompany ? (
            <div className="flex shrink-0 items-end gap-8 border-t border-line pt-5 lg:border-0 lg:pt-0">
              <div>
                <p className="eyebrow">Loop progress</p>
                <p className="mt-2 font-display text-[3.75rem] leading-[0.75] text-fg data">
                  {sectionsLoading ? "—" : doneCount}
                  <span className="ml-1 text-[1.15rem] text-fg-subtle">/ 7</span>
                </p>
              </div>
              <div>
                <p className="eyebrow">Evidence</p>
                <p className="mt-2 font-display text-[3.75rem] leading-[0.75] text-fg data">
                  {sectionsLoading ? "—" : evidenceList.length}
                </p>
              </div>
            </div>
          ) : null}
        </div>
        {activeCompany ? <StageRail stages={stages} loading={sectionsLoading} /> : null}
      </header>

      {companyError ? (
        <EmptyState title="Couldn't load the workspace" description={companyError} />
      ) : !activeCompany ? (
        <section className="sheet animate-sheet px-5 py-10 sm:px-10 sm:py-14">
          <p className="text-[10px] font-semibold uppercase tracking-[0.19em] text-[var(--accent-text-on-sheet)]">
            Start here
          </p>
          <h2 className="mt-4 max-w-[20ch] font-display text-[clamp(2rem,5vw,3.5rem)] leading-[0.9] text-[var(--fg-on-sheet)]">
            One company is all it takes to begin.
          </h2>
          <p className="mt-5 max-w-xl text-[13.5px] leading-relaxed text-[var(--fg-on-sheet-muted)]">
            Add a company and GrowthOS builds the loop: Research → Diagnose → Prioritise → Experiment → Execute →
            Measure → Learn. No demo metrics, no invented results.
          </p>
          <div className="mt-8">
            <Link href="/companies/onboarding">
              <Button variant="primary" size="lg">
                Add a company <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Button>
            </Link>
          </div>
        </section>
      ) : (
        <>
          {/* The one cream sheet on the page: the next move, shouted. */}
          <section className="sheet animate-sheet relative overflow-hidden px-5 py-8 sm:px-9 sm:py-10">
            <div className="flex flex-col gap-7 lg:flex-row lg:items-end lg:justify-between">
              <div className="min-w-0 max-w-3xl">
                <p className="text-[10px] font-semibold uppercase tracking-[0.19em] text-[var(--accent-text-on-sheet)]">
                  Next move
                </p>
                {sectionsLoading ? (
                  <div className="mt-4 space-y-3">
                    <Skeleton className="h-10 w-full max-w-lg bg-line-ink/60" />
                    <Skeleton className="h-4 w-4/5 max-w-md bg-line-ink/60" />
                  </div>
                ) : sectionsError ? (
                  <>
                    <h2 className="mt-4 max-w-[24ch] font-display text-[clamp(1.9rem,4vw,3rem)] leading-[0.9] text-[var(--fg-on-sheet)]">
                      A recommendation needs a complete picture
                    </h2>
                    <p role="alert" className="mt-4 max-w-xl text-[13.5px] leading-relaxed text-[var(--destructive)]">
                      {sectionsError}
                    </p>
                  </>
                ) : (
                  <>
                    <h2 className="mt-4 max-w-[24ch] font-display text-[clamp(1.9rem,4vw,3rem)] leading-[0.9] text-[var(--fg-on-sheet)]">
                      {nextAction.title}
                    </h2>
                    <p className="mt-4 max-w-xl text-[13.5px] leading-relaxed text-[var(--fg-on-sheet-muted)]">
                      {nextAction.description}
                    </p>
                  </>
                )}
              </div>
              <div className="shrink-0 lg:pb-1">
                {sectionsError ? (
                  <Button onClick={retry}>Retry loading</Button>
                ) : sectionsLoading ? null : (
                  <Link
                    href={nextAction.href}
                    className={buttonClasses({
                      variant: "primary",
                      size: "lg",
                      className: "w-full whitespace-normal px-4 text-center leading-snug sm:w-auto sm:px-6",
                    })}
                  >
                    {nextAction.cta} <ArrowRight className="h-4 w-4 shrink-0" aria-hidden="true" />
                  </Link>
                )}
              </div>
            </div>
            <div className="mt-8 flex flex-wrap items-center gap-x-8 gap-y-2 border-t border-[var(--line-ink)] pt-4">
              <p className="text-[9.5px] font-semibold uppercase tracking-[0.16em] text-[var(--fg-on-sheet-muted)]">
                Derived from recorded company data only
              </p>
              {ready ? (
                <p className="text-[9.5px] font-semibold uppercase tracking-[0.16em] text-[var(--fg-on-sheet-muted)]">
                  Setup {checklist.filter((item) => item.done).length}/{checklist.length}
                </p>
              ) : null}
            </div>
          </section>

          <ContextualTip id="overview-next-action" title="How this is chosen">
            This step is calculated from the research, evidence, opportunities and experiments recorded for this
            company. It changes as new data arrives.
          </ContextualTip>

          <div className="grid gap-5 lg:grid-cols-[1.65fr_1fr]">
            <div className="space-y-5">
              <Panel
                title="Needs attention"
                description="Issues and decisions that came from recorded data."
                href="/execution"
                linkLabel="Execution"
                count={attention.length}
              >
                <ContentState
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
                        <Link href={item.href} className="group flex items-start gap-3.5 py-3.5 first:pt-0 last:pb-0">
                          <span
                            className={cn(
                              "mt-0.5 shrink-0 font-display text-[1.35rem] leading-none data",
                              index === 0 ? "text-accent-text" : "text-fg-subtle"
                            )}
                            aria-hidden="true"
                          >
                            {String(index + 1).padStart(2, "0")}
                          </span>
                          <span className="min-w-0 flex-1">
                            <span className="block text-[13px] font-semibold text-fg transition-colors group-hover:text-accent-text">
                              {item.title}
                            </span>
                            <span className="mt-1 block line-clamp-2 text-[12px] leading-relaxed text-fg-muted">
                              {item.detail}
                            </span>
                          </span>
                          <ArrowRight
                            className="mt-1 h-3.5 w-3.5 shrink-0 text-line-strong transition-transform group-hover:translate-x-0.5 group-hover:text-accent-text"
                            aria-hidden="true"
                          />
                        </Link>
                      </li>
                    ))}
                  </ul>
                </ContentState>
              </Panel>

              <Panel
                title="Running experiments"
                description="Tests currently in progress."
                href="/experiments"
                linkLabel="All experiments"
                count={runningExperiments.length}
              >
                <ContentState
                  loading={experiments.loading}
                  error={experiments.error}
                  onRetry={retry}
                  isEmpty={runningExperiments.length === 0}
                  emptyTitle="No running experiments"
                  emptyDescription="Start an experiment from a selected opportunity to see it here."
                >
                  {isWide ? (
                  <div className="scroll-x -mx-1 px-1">
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>Experiment</TableHead>
                          <TableHead>Status</TableHead>
                          <TableHead>Success metric</TableHead>
                          <TableHead />
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {runningExperiments.slice(0, 5).map((experiment) => (
                          <TableRow key={experiment.id}>
                            <TableCell className="max-w-[16rem] truncate font-medium text-fg">
                              {experiment.name || experiment.hypothesis}
                            </TableCell>
                            <TableCell>
                              <StatusBadge status={experiment.status} />
                            </TableCell>
                            <TableCell className="max-w-[20rem] text-fg-muted">{experiment.successMetric || "—"}</TableCell>
                            <TableCell>
                              <Link
                                href={`/experiments/${experiment.id}`}
                                className="text-[10px] font-semibold uppercase tracking-[0.12em] text-accent-text hover:underline"
                              >
                                Open
                              </Link>
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                  ) : (
                  <ul className="space-y-3">
                    {runningExperiments.slice(0, 5).map((experiment) => (
                      <li key={experiment.id}>
                        <Link
                          href={`/experiments/${experiment.id}`}
                          className="block rounded-[0.6rem] border border-line bg-bg-muted/30 p-3.5"
                        >
                          <div className="flex items-start justify-between gap-3">
                            <span className="text-[13px] font-semibold leading-snug text-fg">
                              {experiment.name || experiment.hypothesis}
                            </span>
                            <StatusBadge status={experiment.status} className="shrink-0" />
                          </div>
                          <p className="mt-2 text-[11px] leading-relaxed text-fg-muted">
                            {experiment.successMetric || "No success metric recorded"}
                          </p>
                          {experiment.opportunityId ? (
                            <p className="mt-1 text-[10px] uppercase tracking-[0.1em] text-fg-subtle">
                              {opportunityTitles.get(experiment.opportunityId) ?? "Linked opportunity"}
                            </p>
                          ) : null}
                        </Link>
                      </li>
                    ))}
                  </ul>
                  )}
                </ContentState>
              </Panel>
            </div>

            <div className="space-y-5">
              <section className="rounded-[var(--radius-card)] border border-line bg-bg-raised p-5">
                <div className="mb-4 flex items-baseline justify-between gap-3 border-b border-line pb-3">
                  <h2 className="font-display text-[1.4rem] leading-none text-fg">At a glance</h2>
                  <p className="eyebrow">Recorded</p>
                </div>
                {sectionsLoading ? (
                  <div className="space-y-3">
                    {[1, 2, 3, 4].map((index) => (
                      <Skeleton key={index} className="h-12 w-full" />
                    ))}
                  </div>
                ) : (
                  <>
                    <LedgerRow
                      label="Objectives"
                      value={objectiveList.length}
                      detail={`${primaryObjectives.length} primary`}
                      href={`/companies/${activeCompany.id}`}
                    />
                    <LedgerRow
                      label="Opportunities"
                      value={opportunityList.length}
                      detail={`${selectedOpportunities.length} selected`}
                      href="/opportunities"
                    />
                    <LedgerRow
                      label="Running experiments"
                      value={runningExperiments.length}
                      detail={`${completedExperiments.length} completed`}
                      href="/experiments"
                    />
                    <LedgerRow
                      label="Actions to review"
                      value={pendingActions.length}
                      detail={`${failedActions.length} failed`}
                      href="/execution"
                    />
                  </>
                )}
              </section>

              <section className="rounded-[var(--radius-card)] border border-line bg-bg-raised p-5">
                <div className="mb-3 flex items-baseline justify-between gap-3 border-b border-line pb-3">
                  <h2 className="font-display text-[1.4rem] leading-none text-fg">Setup checklist</h2>
                  {ready ? (
                    <span className="text-[10px] font-semibold tabular-nums tracking-[0.1em] text-fg-muted">
                      {checklist.filter((item) => item.done).length}/{checklist.length}
                    </span>
                  ) : null}
                </div>
                {sectionsLoading ? (
                  <div className="space-y-2.5">
                    {[1, 2, 3, 4, 5, 6].map((index) => (
                      <Skeleton key={index} className="h-8 w-full" />
                    ))}
                  </div>
                ) : (
                  <ul>
                    {checklist.map((item) => (
                      <li key={item.label}>
                        <Link
                          href={item.href}
                          className="group flex items-center gap-3 border-b border-line py-2.5 last:border-0"
                        >
                          <span
                            className={cn(
                              "flex h-4 w-4 shrink-0 items-center justify-center rounded-full border",
                              item.done
                                ? "border-success bg-success-soft text-success"
                                : "border-line-strong text-transparent"
                            )}
                            aria-hidden="true"
                          >
                            <Check className="h-2.5 w-2.5" />
                          </span>
                          <span
                            className={cn(
                              "min-w-0 flex-1 text-[12px] leading-snug",
                              item.done ? "text-fg-muted" : "text-fg group-hover:text-accent-text"
                            )}
                          >
                            {item.label}
                          </span>
                          <span className="sr-only">{item.done ? "complete" : "not complete"}</span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>
          </div>

          <div className="grid gap-5 lg:grid-cols-2">
            <Panel
              title="What GrowthOS learned"
              description="Evidence, intelligence and diagnosis recorded for this company."
              href="/bi"
              linkLabel="Business Intelligence"
            >
              <ContentState
                loading={intelligence.loading || evidence.loading || diagnostics.loading}
                error={intelligence.error ?? evidence.error ?? diagnostics.error}
                onRetry={retry}
                isEmpty={!intelligence.data && evidenceList.length === 0 && diagnosticList.length === 0}
                emptyTitle="Nothing learned yet"
                emptyDescription="Research and diagnosis populate this section with real evidence and findings."
              >
                <div className="space-y-5">
                  <div className="flex items-baseline justify-between gap-3 border-b border-line pb-4">
                    <p className="text-[12px] text-fg-muted">
                      <span className="font-display text-[2rem] leading-none text-fg data">{evidenceList.length}</span>
                      <span className="ml-2">evidence item{evidenceList.length === 1 ? "" : "s"} captured</span>
                    </p>
                    <Link
                      href="/bi"
                      className="text-[10px] font-semibold uppercase tracking-[0.12em] text-accent-text hover:underline"
                    >
                      Review
                    </Link>
                  </div>
                  {intelligence.data ? (
                    <div>
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <h3 className="eyebrow">Intelligence profile</h3>
                        <p className="meta">
                          v{intelligence.data.version}
                          {intelligence.data.refreshedAt ? ` · ${formatDate(intelligence.data.refreshedAt)}` : ""}
                        </p>
                      </div>
                      {profileFields.length > 0 ? (
                        <dl className="mt-3 space-y-3 text-[13px]">
                          {profileFields.map(([label, value]) => (
                            <div key={label} className="grid gap-0.5 sm:grid-cols-[9.5rem_minmax(0,1fr)] sm:gap-4">
                              <dt className="text-[10px] font-semibold uppercase tracking-[0.12em] text-fg-subtle">
                                {label}
                              </dt>
                              <dd className="leading-relaxed text-fg">{value}</dd>
                            </div>
                          ))}
                        </dl>
                      ) : (
                        <p className="mt-2 text-[13px] text-fg-muted">The profile has no narrative fields yet.</p>
                      )}
                    </div>
                  ) : (
                    <p className="border-t border-line pt-4 text-[13px] text-fg-muted">
                      No intelligence profile has been generated yet.
                    </p>
                  )}
                  {diagnosticList.length > 0 ? (
                    <div className="border-t border-line pt-4">
                      <h3 className="eyebrow">Latest diagnosis findings</h3>
                      <ul className="mt-3 space-y-3">
                        {diagnosticList.slice(0, 3).map((finding) => (
                          <li key={finding.id} className="text-[13px]">
                            <p className="leading-snug text-fg">
                              {finding.problemStatement || finding.description || finding.dimension}
                            </p>
                            <p className="meta mt-1">
                              {finding.severity !== null ? `Severity ${finding.severity}` : finding.dimension}
                            </p>
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                </div>
              </ContentState>
            </Panel>

            <Panel
              title="Recorded results"
              description="Experiment outcomes and learning feedback."
              href="/analytics"
              linkLabel="Analytics"
            >
              <ContentState
                loading={experiments.loading || opportunities.loading}
                error={experiments.error ?? opportunities.error}
                onRetry={retry}
                isEmpty={experimentsWithOutcomes.length === 0 && feedbackOpportunities.length === 0}
                emptyTitle="No outcomes recorded yet"
                emptyDescription="Complete an experiment and record its outcome to build the results history."
              >
                <div className="space-y-5">
                  {isWide ? (
                    <div className="scroll-x -mx-1 px-1">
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
                              <TableCell className="max-w-[14rem] truncate font-medium text-fg">
                                {experiment.name || experiment.hypothesis}
                              </TableCell>
                              <TableCell>
                                {experiment.outcome ? <StatusBadge status={experiment.outcome} /> : "—"}
                              </TableCell>
                              <TableCell className="whitespace-nowrap text-[11px] text-fg-subtle">
                                {formatDate(experiment.completedAt)}
                              </TableCell>
                              <TableCell>
                                <Link
                                  href={`/experiments/${experiment.id}`}
                                  className="text-[10px] font-semibold uppercase tracking-[0.12em] text-accent-text hover:underline"
                                >
                                  Open
                                </Link>
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </div>
                    ) : (
                    <ul className="space-y-2.5">
                      {experimentsWithOutcomes.slice(0, 5).map((experiment) => (
                        <li key={experiment.id}>
                          <Link
                            href={`/experiments/${experiment.id}`}
                            className="flex items-start justify-between gap-3 rounded-[0.6rem] border border-line bg-bg-muted/30 p-3.5"
                          >
                            <span className="min-w-0">
                              <span className="block text-[13px] font-semibold leading-snug text-fg">
                                {experiment.name || experiment.hypothesis}
                              </span>
                              <span className="mt-1 block text-[10px] uppercase tracking-[0.1em] text-fg-subtle">
                                {formatDate(experiment.completedAt)}
                              </span>
                            </span>
                            {experiment.outcome ? <StatusBadge status={experiment.outcome} className="shrink-0" /> : null}
                          </Link>
                        </li>
                      ))}
                    </ul>
                  )}
                  {feedbackOpportunities.length > 0 ? (
                    <div className="border-t border-line pt-4">
                      <h3 className="eyebrow">Learning feedback</h3>
                      <ul className="mt-3 space-y-3">
                        {feedbackOpportunities.slice(0, 5).map((opportunity) => (
                          <li key={opportunity.id} className="text-[13px]">
                            <div className="flex flex-wrap items-center gap-2">
                              <Link
                                href="/opportunities"
                                className="font-semibold text-fg hover:text-accent-text hover:underline"
                              >
                                {opportunity.title}
                              </Link>
                              {opportunity.lastLearningOutcome ? (
                                <StatusBadge status={opportunity.lastLearningOutcome} />
                              ) : null}
                            </div>
                            {opportunity.lastLearningSummary ? (
                              <p className="mt-1 text-[12px] leading-relaxed text-fg-muted">
                                {opportunity.lastLearningSummary}
                              </p>
                            ) : null}
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                </div>
              </ContentState>
            </Panel>
          </div>

          <Panel title="Recent activity" description="The latest recorded changes for this company.">
            <ContentState
              loading={activity.loading}
              error={activity.error}
              onRetry={retry}
              isEmpty={activityList.length === 0}
              emptyTitle="No activity yet"
              emptyDescription="Activity entries appear as company data changes — research, opportunities and experiments all record events."
            >
              {isWide ? (
                <div className="scroll-x -mx-1 px-1">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Activity</TableHead>
                        <TableHead>Type</TableHead>
                        <TableHead>When</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {activityList.slice(0, 6).map((entry) => (
                        <TableRow key={entry.id}>
                          <TableCell className="max-w-[24rem] truncate text-fg">{entry.title}</TableCell>
                          <TableCell className="text-fg-muted">{entry.action}</TableCell>
                          <TableCell className="whitespace-nowrap text-[11px] text-fg-subtle">
                            {formatTimestamp(entry.createdAt)}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              ) : (
                <ul className="divide-y divide-line">
                  {activityList.slice(0, 6).map((entry) => (
                    <li key={entry.id} className="flex items-start justify-between gap-3 py-3 first:pt-0 last:pb-0">
                      <span className="min-w-0">
                        <span className="block truncate text-[13px] text-fg">{entry.title}</span>
                        <span className="mt-0.5 block text-[9px] uppercase tracking-[0.14em] text-fg-subtle">
                          {entry.action}
                        </span>
                      </span>
                      <span className="shrink-0 text-[10px] text-fg-subtle">
                        {formatTimestamp(entry.createdAt)}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </ContentState>
          </Panel>
        </>
      )}
    </div>
  );
}
