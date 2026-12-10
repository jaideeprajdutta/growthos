"use client";

import { Suspense, use, useState } from "react";
import Link from "next/link";
import { ArrowLeft, ArrowUpRight, Plus, Trash2 } from "lucide-react";
import { useActiveCompany } from "@/hooks/use-active-company";
import { useApi } from "@/hooks/use-api";
import { growthosApi } from "@/lib/api";
import { EXPERIMENT_TRANSITIONS } from "@/lib/validation";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/layout/page-header";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusBadge } from "@/components/shared/status-badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { Breadcrumbs } from "@/components/layout/page-header";
import { CsvImportDialog } from "@/components/growth/csv-import-dialog";
import { ExperimentFormDialog } from "@/components/growth/experiment-form-dialog";
import { LearningFormDialog } from "@/components/growth/learning-form-dialog";
import { MeasurementFormDialog } from "@/components/growth/measurement-form-dialog";
import { TaskActions } from "@/components/growth/task-actions";
import { TaskFormDialog } from "@/components/growth/task-form-dialog";
import { formatDate, formatNumber, formatPercent, formatTimestamp, humanLabel } from "@/lib/utils";
import type {
  DiagnosticFinding,
  ExperimentResult,
  ExperimentStatus,
  ExperimentTask,
  GrowthStrategy,
  Opportunity,
} from "@/types";

const STATUS_ACTION_LABELS: Record<string, string> = {
  approved: "Approve",
  running: "Start",
  paused: "Pause",
  completed: "Complete",
  cancelled: "Cancel",
};

const STATUS_PAST_LABELS: Record<string, string> = {
  approved: "approved",
  running: "started",
  paused: "paused",
  completed: "completed",
  cancelled: "cancelled",
};

function DetailRow({ label, value }: { label: string; value: string | number | null | undefined }) {
  return (
    <div className="min-w-0 space-y-1">
      <p className="font-mono text-[10px] uppercase tracking-[0.08em] text-fg-subtle">{label}</p>
      <p className="text-sm leading-relaxed text-fg">{value === null || value === undefined || value === "" ? "—" : value}</p>
    </div>
  );
}

function SectionHeading({ title, description, action }: { title: string; description: string; action?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-4 sm:px-6">
      <div>
        <h2 className="font-display text-lg leading-tight text-fg">{title}</h2>
        <p className="mt-1 max-w-2xl text-xs leading-relaxed text-fg-muted">{description}</p>
      </div>
      {action}
    </div>
  );
}

export default function ExperimentDetailPage({ params }: { params: Promise<{ experimentId: string }> }) {
  return (
    <Suspense
      fallback={
        <Card className="p-6">
          <Skeleton className="h-6 w-64" />
          <Skeleton className="mt-3 h-4 w-full" />
          <Skeleton className="mt-2 h-4 w-3/4" />
        </Card>
      }
    >
      <ExperimentDetailWorkspace params={params} />
    </Suspense>
  );
}

function ExperimentDetailWorkspace({ params }: { params: Promise<{ experimentId: string }> }) {
  const { experimentId } = use(params);
  const toast = useToast();
  const { company: activeCompany, loading: loadingCompany, error: companyError } = useActiveCompany();
  const companyId = activeCompany?.id ?? "";
  const [refreshKey, setRefreshKey] = useState(0);
  const detail = useApi(
    companyId ? () => growthosApi.getExperimentDetail(companyId, experimentId) : null,
    `experiment-detail-${companyId}-${experimentId}-${refreshKey}`
  );
  const opportunities = useApi<Opportunity[]>(
    companyId ? () => growthosApi.listOpportunities(companyId) : null,
    `detail-opportunities-${companyId}`
  );
  const findings = useApi<DiagnosticFinding[]>(
    companyId ? () => growthosApi.listDiagnosticFindings(companyId) : null,
    `detail-findings-${companyId}`
  );
  const strategies = useApi<GrowthStrategy[]>(
    companyId ? () => growthosApi.listStrategies(companyId) : null,
    `detail-strategies-${companyId}`
  );

  const [statusTarget, setStatusTarget] = useState<ExperimentStatus | null>(null);
  const [statusNote, setStatusNote] = useState("");
  const [statusBusy, setStatusBusy] = useState(false);
  const [editOpen, setEditOpen] = useState(false);
  const [taskDialogOpen, setTaskDialogOpen] = useState(false);
  const [editingTask, setEditingTask] = useState<ExperimentTask | null>(null);
  const [measurementOpen, setMeasurementOpen] = useState(false);
  const [editingResult, setEditingResult] = useState<ExperimentResult | null>(null);
  const [csvOpen, setCsvOpen] = useState(false);
  const [learningOpen, setLearningOpen] = useState(false);
  const [deletingResultId, setDeletingResultId] = useState<string | null>(null);
  const [deletingResult, setDeletingResult] = useState(false);
  const [deletingTaskId, setDeletingTaskId] = useState<string | null>(null);
  const [deletingTask, setDeletingTask] = useState(false);
  const [convertingExecution, setConvertingExecution] = useState(false);

  const refresh = () => setRefreshKey((key) => key + 1);
  const experiment = detail.data?.experiment;
  const tasks = detail.data?.tasks ?? [];
  const results = detail.data?.results ?? [];
  const learning = detail.data?.learning ?? null;
  const latestResult = results[0] ?? null;
  const opportunityTitle = opportunities.data?.find((item) => item.id === experiment?.opportunityId)?.title;
  const findingTitle = findings.data?.find((item) => item.id === experiment?.diagnosticFindingId)?.problemStatement;
  const strategyTitle = strategies.data?.find((item) => item.id === experiment?.strategyId)?.title;

  async function changeStatus() {
    if (!companyId || !statusTarget || statusBusy) return;
    setStatusBusy(true);
    try {
      await growthosApi.changeExperimentStatus(companyId, experimentId, { status: statusTarget, note: statusNote || undefined });
      toast.success(`Experiment ${STATUS_PAST_LABELS[statusTarget] ?? statusTarget}`);
      setStatusTarget(null);
      setStatusNote("");
      refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "The status could not be changed.");
    } finally {
      setStatusBusy(false);
    }
  }

  async function createExecutionTask() {
    if (!companyId || convertingExecution) return;
    setConvertingExecution(true);
    try {
      const result = await growthosApi.createExecutionTaskFromSource(companyId, {
        sourceType: "experiment",
        sourceId: experimentId,
      });
      toast.success(
        result.created
          ? "Execution work item created from the experiment."
          : "An execution work item already exists for this experiment."
      );
      refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to create the execution work item.");
    } finally {
      setConvertingExecution(false);
    }
  }

  async function deleteTask() {
    if (!companyId || !deletingTaskId || deletingTask) return;
    setDeletingTask(true);
    try {
      await growthosApi.deleteTask(companyId, experimentId, deletingTaskId);
      toast.success("Task deleted");
      setDeletingTaskId(null);
      refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to delete the task.");
    } finally {
      setDeletingTask(false);
    }
  }

  async function deleteMeasurement() {
    if (!companyId || !deletingResultId) return;
    setDeletingResult(true);
    try {
      await growthosApi.deleteMeasurement(companyId, experimentId, deletingResultId);
      toast.success("Measurement deleted");
      setDeletingResultId(null);
      refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to delete the measurement.");
    } finally {
      setDeletingResult(false);
    }
  }

  if (loadingCompany) {
    return <Card className="p-6"><Skeleton className="h-6 w-48" /><Skeleton className="mt-3 h-4 w-full" /></Card>;
  }
  if (companyError) {
    return <EmptyState title="Couldn't load the workspace" description={companyError} />;
  }
  if (!activeCompany) {
    return <EmptyState title="No active company yet" description="Add a company before opening an experiment." action={<Link href="/companies/onboarding"><Button>Add a company</Button></Link>} />;
  }
  if (detail.loading) {
    return <Card className="p-6"><Skeleton className="h-6 w-64" /><Skeleton className="mt-3 h-4 w-full" /><Skeleton className="mt-2 h-4 w-3/4" /></Card>;
  }
  if (detail.error || !experiment) {
    return (
      <div className="space-y-4">
        <Link href="/experiments" className="inline-flex items-center gap-1 text-sm text-fg-muted hover:text-fg"><ArrowLeft className="h-4 w-4" aria-hidden="true" /> Back to experiments</Link>
        <EmptyState title="Experiment unavailable" description={detail.error ?? "This experiment does not exist for the active company."} />
      </div>
    );
  }

  const transitions = EXPERIMENT_TRANSITIONS[experiment.status] ?? [];
  const tasksDone = tasks.filter((task) => task.status === "completed").length;
  const tasksBlocked = tasks.filter((task) => task.status === "blocked").length;
  const awaitingApproval = tasks.filter((task) => task.requiresApproval && task.approvalStatus !== "approved" && task.status !== "completed").length;

  return (
    <div className="space-y-6">
      <Breadcrumbs items={[{ label: "Experiments", href: "/experiments" }, { label: experiment.name }]} />
      <PageHeader
        eyebrow="Stage 03 · Experiment"
        title={experiment.name}
        description={experiment.hypothesis}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={experiment.status} />
            {transitions.map((target) => {
              const next = target as ExperimentStatus;
              return (
                <Button
                  key={next}
                  size="sm"
                  variant={next === "cancelled" ? "ghost" : next === "approved" || next === "running" ? "primary" : "secondary"}
                  aria-label={`${STATUS_ACTION_LABELS[next] ?? humanLabel(next)} experiment`}
                  onClick={() => { setStatusTarget(next); setStatusNote(""); }}
                >
                  {STATUS_ACTION_LABELS[next] ?? humanLabel(next)}
                </Button>
              );
            })}
            <Button size="sm" variant="secondary" aria-label="Edit experiment details" onClick={() => setEditOpen(true)}>Edit</Button>
            {(experiment.executionTaskCount ?? 0) > 0 ? (
              <Link href="/execution">
                <Button size="sm" variant="secondary">Execution ({experiment.executionTaskCount})</Button>
              </Link>
            ) : (
              <Button size="sm" variant="secondary" onClick={() => void createExecutionTask()} disabled={convertingExecution}>
                {convertingExecution ? "Creating…" : "Create execution task"}
              </Button>
            )}
          </div>
        }
      />

      <div className="grid gap-4 border-b border-line pb-5 sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <p className="eyebrow">Latest measurement</p>
          <p className="mt-1.5 font-display text-2xl leading-none text-fg tabular-nums">
            {latestResult ? `${formatNumber(latestResult.baselineValue)} → ${formatNumber(latestResult.observedValue)}` : "—"}
          </p>
          <p className="meta mt-1.5">{latestResult ? `${formatPercent(latestResult.targetAttainmentPct)} attainment` : "Not recorded yet"}</p>
        </div>
        <div>
          <p className="eyebrow">Tasks complete</p>
          <p className="mt-1.5 font-display text-2xl leading-none text-fg tabular-nums">{tasks.length ? `${tasksDone}/${tasks.length}` : "—"}</p>
          <p className="meta mt-1.5">{tasksBlocked} blocked · {awaitingApproval} awaiting approval</p>
        </div>
        <div>
          <p className="eyebrow">Owner</p>
          <p className="mt-1.5 truncate text-sm text-fg">{experiment.owner || "—"}</p>
          <p className="meta mt-1.5">{formatDate(experiment.startDate)} → {formatDate(experiment.endDate)}</p>
        </div>
        <div>
          <p className="eyebrow">Outcome</p>
          <p className="mt-1.5 text-sm capitalize text-fg">{learning ? humanLabel(learning.outcome) : experiment.outcome ? humanLabel(experiment.outcome) : "Not recorded"}</p>
          <p className="meta mt-1.5">{experiment.approvedBy ? `Approved by ${experiment.approvedBy}` : "Awaiting approval"}</p>
        </div>
      </div>

      <Card className="overflow-hidden">
        <SectionHeading title="Experiment brief" description="All fields below were entered by a user — nothing is inferred by AI." />
        <CardContent className="grid gap-5 p-5 sm:grid-cols-2 sm:p-6 lg:grid-cols-3">
          <DetailRow label="Owner" value={experiment.owner} />
          <DetailRow label="Target audience" value={experiment.targetAudience} />
          <DetailRow label="Success metric" value={experiment.successMetric} />
          <DetailRow label="Baseline" value={experiment.baseline} />
          <DetailRow label="Target" value={experiment.target} />
          <DetailRow label="Period" value={`${formatDate(experiment.startDate)} → ${formatDate(experiment.endDate)}`} />
          <DetailRow label="Linked opportunity" value={opportunityTitle ?? (experiment.opportunityId ? "Linked opportunity" : "—")} />
          <DetailRow label="Linked strategy" value={strategyTitle ?? (experiment.strategyId ? "Linked strategy" : "—")} />
          <DetailRow label="Linked diagnosis" value={findingTitle ?? (experiment.diagnosticFindingId ? "Linked finding" : "—")} />
          <DetailRow label="Source" value={experiment.source === "ai" ? "AI-designed from strategy" : experiment.source === "regenerated" ? "Regenerated design" : "Recorded manually"} />
          <DetailRow label="Priority" value={experiment.priorityScore === null ? "—" : `${experiment.priorityScore}/100 (deterministic)`} />
          <DetailRow label="Approved by" value={experiment.approvedBy ? `${experiment.approvedBy} · ${formatTimestamp(experiment.approvedAt!)}` : "—"} />
          <div className="sm:col-span-2 lg:col-span-3"><DetailRow label="Problem" value={experiment.problem} /></div>
          <div className="sm:col-span-2 lg:col-span-3"><DetailRow label="Intervention" value={experiment.action} /></div>
          <div className="sm:col-span-2 lg:col-span-3"><DetailRow label="Description" value={experiment.description} /></div>
          <div className="sm:col-span-2 lg:col-span-3">
            <p className="font-mono text-[10px] uppercase tracking-[0.08em] text-fg-subtle">Guardrail metrics</p>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {experiment.guardrailMetrics.length === 0 ? <span className="text-sm text-fg">—</span> : experiment.guardrailMetrics.map((item) => <Badge key={item}>{item}</Badge>)}
            </div>
          </div>
        </CardContent>
      </Card>

      {experiment.design ? (
        <Card className="overflow-hidden">
          <SectionHeading
            title="Experiment design"
            description="Generated with the strategy. Baselines appear only when recorded; targets are targets, never guarantees."
          />
          <CardContent className="grid gap-5 p-5 sm:grid-cols-2 sm:p-6 lg:grid-cols-3">
            <DetailRow label="Primary metric" value={experiment.design.primaryMetric} />
            <DetailRow label="Secondary metrics" value={experiment.design.secondaryMetrics.join(", ")} />
            <DetailRow label="Time to learn" value={experiment.design.timeToLearnDays ? `${experiment.design.timeToLearnDays} days` : "—"} />
            <DetailRow label="Duration" value={experiment.design.durationDays ? `${experiment.design.durationDays} days` : "—"} />
            <DetailRow label="Effort / cost" value={`${experiment.design.effortLevel ?? "—"}/5 effort · ${experiment.design.costLevel ?? "—"}/5 cost`} />
            <DetailRow label="Evidence links" value={experiment.design.evidenceIds.length ? `${experiment.design.evidenceIds.length} record(s)` : "None"} />
            <div className="sm:col-span-2 lg:col-span-3"><DetailRow label="Measurement methodology" value={experiment.design.measurementMethodology} /></div>
            <div className="sm:col-span-2 lg:col-span-3"><DetailRow label="Baseline guidance" value={experiment.design.baselineGuidance} /></div>
            <div className="sm:col-span-2 lg:col-span-3"><DetailRow label="Baseline context" value={experiment.design.baselineContext} /></div>
            <div className="sm:col-span-2 lg:col-span-3"><DetailRow label="Success criteria" value={experiment.design.successCriteria} /></div>
            <div className="sm:col-span-2 lg:col-span-3"><DetailRow label="Failure criteria" value={experiment.design.failureCriteria} /></div>
            <div className="sm:col-span-2 lg:col-span-3"><DetailRow label="Inconclusive criteria" value={experiment.design.inconclusiveCriteria} /></div>
            <div className="sm:col-span-2 lg:col-span-3"><DetailRow label="Dependencies" value={experiment.design.dependencies.join("; ")} /></div>
            <div className="sm:col-span-2 lg:col-span-3"><DetailRow label="Risks" value={experiment.design.risks.join("; ")} /></div>
            <div className="sm:col-span-2 lg:col-span-3"><DetailRow label="Assumptions" value={experiment.design.assumptions.join("; ")} /></div>
            <div className="sm:col-span-2 lg:col-span-3"><DetailRow label="Reasoning" value={experiment.design.reasoning} /></div>
          </CardContent>
        </Card>
      ) : null}

      <Card className="overflow-hidden">
        <SectionHeading
          title="Execution plan"
          description="Manual tasks only. Approvals and completions are recorded with actor and time; no external tool is contacted."
          action={<Button size="sm" aria-label="Add task" onClick={() => { setEditingTask(null); setTaskDialogOpen(true); }}><Plus className="h-4 w-4" aria-hidden="true" /> Add task</Button>}
        />
        <CardContent className="thin-scroll overflow-x-auto p-0 sm:p-0">
          {tasks.length === 0 ? (
            <div className="p-5 sm:p-6">
              <EmptyState title="No execution tasks yet" description="Break the experiment into owned tasks. Tasks requiring approval cannot start until explicitly approved." />
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Task</TableHead>
                  <TableHead>Owner</TableHead>
                  <TableHead>Due</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Approval</TableHead>
                  <TableHead>Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {tasks.map((task) => (
                  <TableRow key={task.id}>
                    <TableCell className="max-w-xs">
                      <p className="font-medium text-fg">{task.title}</p>
                      {task.description ? <p className="mt-0.5 line-clamp-2 text-xs text-fg-muted">{task.description}</p> : null}
                      <p className="mt-1 font-mono text-[10px] text-fg-subtle">
                        {task.notes.length} note{task.notes.length === 1 ? "" : "s"} · {task.evidenceIds.length} evidence link{task.evidenceIds.length === 1 ? "" : "s"}
                      </p>
                      {task.executedBy ? <p className="mt-1 text-xs text-fg-muted">Completed by {task.executedBy} · {formatTimestamp(task.executedAt!)}</p> : null}
                    </TableCell>
                    <TableCell className="text-fg-muted">{task.owner || "—"}</TableCell>
                    <TableCell className="whitespace-nowrap font-mono text-[11px] text-fg-subtle">{formatDate(task.dueDate)}</TableCell>
                    <TableCell><StatusBadge status={task.status} /></TableCell>
                    <TableCell>
                      {task.requiresApproval ? <Badge color={task.approvalStatus === "approved" ? "green" : task.approvalStatus === "rejected" ? "red" : "amber"}>{humanLabel(task.approvalStatus)}</Badge> : <Badge>Not required</Badge>}
                    </TableCell>
                    <TableCell>
                      <div className="flex flex-col items-start gap-2">
                        <TaskActions companyId={companyId} experimentId={experimentId} task={task} onChange={refresh} />
                        <div className="flex gap-1">
                          <Button size="sm" variant="ghost" aria-label={`Edit task ${task.title}`} onClick={() => { setEditingTask(task); setTaskDialogOpen(true); }}>Edit</Button>
                          <Button size="sm" variant="ghost" aria-label={`Delete task ${task.title}`} onClick={() => setDeletingTaskId(task.id)}>
                            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                          </Button>
                        </div>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Card className="overflow-hidden">
        <SectionHeading
          title="Measurements"
          description="Change and attainment are calculated from recorded numbers. Sources are always labelled."
          action={
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="secondary" aria-label="Import measurements from CSV" onClick={() => setCsvOpen(true)}>Import CSV</Button>
              <Button size="sm" variant="primary" aria-label="Add measurement" onClick={() => { setEditingResult(null); setMeasurementOpen(true); }}><Plus className="h-4 w-4" aria-hidden="true" /> Add measurement</Button>
            </div>
          }
        />
        <CardContent className="thin-scroll overflow-x-auto p-0 sm:p-0">
          {results.length === 0 ? (
            <div className="p-5 sm:p-6">
              <EmptyState title="No measurements recorded" description="Enter a result or import a previewed CSV. Estimates, user-entered values and imports are shown separately." />
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Recorded</TableHead>
                  <TableHead>Values</TableHead>
                  <TableHead>Change</TableHead>
                  <TableHead>Attainment</TableHead>
                  <TableHead>Source</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {results.map((result) => (
                  <TableRow key={result.id}>
                    <TableCell className="whitespace-nowrap font-mono text-[11px] text-fg-subtle">{formatTimestamp(result.recordedAt)}<br />{result.recordedBy}</TableCell>
                    <TableCell>
                      <p className="text-sm text-fg">
                        {formatNumber(result.baselineValue)} → {formatNumber(result.observedValue)} <span className="text-fg-muted">/ target {formatNumber(result.targetValue)}</span>
                      </p>
                      {result.outcome ? <p className="mt-0.5 line-clamp-1 text-xs text-fg-muted">{result.outcome}</p> : null}
                      {result.interpretation ? <p className="mt-0.5 line-clamp-1 text-xs text-fg-muted">{result.interpretation}</p> : null}
                    </TableCell>
                    <TableCell>
                      <p className="text-sm text-fg">{result.absoluteChange === null ? "—" : `${result.absoluteChange > 0 ? "+" : ""}${formatNumber(result.absoluteChange)}`}</p>
                      <p className="text-xs text-fg-muted">{formatPercent(result.percentChange)}</p>
                    </TableCell>
                    <TableCell>
                      <p className="text-sm text-fg">{formatPercent(result.targetAttainmentPct)}</p>
                      <p className="text-xs text-fg-muted">{result.metTarget === null ? "Not calculable" : result.metTarget ? "Target met" : "Below target"}</p>
                    </TableCell>
                    <TableCell>
                      <Badge color={result.dataSource === "imported" ? "blue" : result.dataSource === "estimate" ? "amber" : "default"}>{humanLabel(result.dataSource)}</Badge>
                      {result.sourceName ? <p className="mt-1 max-w-[10rem] truncate text-xs text-fg-muted">{result.sourceName}</p> : null}
                    </TableCell>
                    <TableCell>
                      <div className="flex justify-end gap-1">
                        <Button size="sm" variant="ghost" aria-label={`Edit measurement ${result.id}`} onClick={() => { setEditingResult(result); setMeasurementOpen(true); }}>Edit</Button>
                        <Button size="sm" variant="ghost" aria-label={`Delete measurement ${result.id}`} onClick={() => setDeletingResultId(result.id)}><Trash2 className="h-3.5 w-3.5" aria-hidden="true" /></Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Card className="overflow-hidden">
        <SectionHeading
          title="Outcome review"
          description="Recorded by you after the experiment is complete; feeds the linked opportunity and intelligence profile."
          action={
            experiment.status === "completed" ? (
              <Button size="sm" variant="primary" aria-label={learning ? "Edit outcome review" : "Record outcome review"} onClick={() => setLearningOpen(true)}>
                {learning ? "Edit review" : "Record review"}
              </Button>
            ) : undefined
          }
        />
        <CardContent className="p-5 sm:p-6">
          {experiment.status !== "completed" ? (
            <EmptyState title="Available after completion" description="Complete the experiment before recording what you learned." />
          ) : learning ? (
            <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
              <DetailRow label="Outcome" value={humanLabel(learning.outcome)} />
              <DetailRow label="Target met" value={learning.metTarget === null ? "—" : learning.metTarget ? "Yes" : "No"} />
              <DetailRow label="Recorded by" value={`${learning.recordedBy} · ${formatTimestamp(learning.createdAt)}`} />
              <div className="sm:col-span-3"><DetailRow label="What changed" value={learning.whatChanged} /></div>
              <div className="sm:col-span-3"><DetailRow label="What worked" value={learning.whatWorked} /></div>
              <div className="sm:col-span-3"><DetailRow label="What did not work" value={learning.whatFailed} /></div>
              <div className="sm:col-span-3"><DetailRow label="Next step" value={learning.nextSteps} /></div>
            </div>
          ) : (
            <EmptyState title="No review recorded" description="Capture what changed, what worked, what failed and the next step." />
          )}
        </CardContent>
      </Card>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <Card className="overflow-hidden">
          <div className="border-b border-line px-5 py-4 sm:px-6">
            <h2 className="font-display text-lg leading-tight text-fg">Decision history</h2>
            <p className="mt-1 text-xs text-fg-muted">Every lifecycle change with actor, timestamp and optional note.</p>
          </div>
          <CardContent className="p-5 sm:p-6">
            {experiment.decisionHistory.length === 0 ? (
              <EmptyState title="No decisions recorded" description="Lifecycle changes appear here." />
            ) : (
              <ol className="space-y-0">
                {experiment.decisionHistory.map((entry, index) => (
                  <li key={`${entry.at}-${index}`} className="relative border-l border-line pb-4 pl-4 last:pb-0">
                    <span className="absolute -left-[3px] top-1.5 h-1.5 w-1.5 rounded-full bg-line-strong" aria-hidden="true" />
                    <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                      <p className="text-sm font-medium text-fg">
                        {entry.from ? `${humanLabel(entry.from)} → ${humanLabel(entry.to)}` : `Created as ${humanLabel(entry.to)}`}
                      </p>
                      <p className="meta">{formatTimestamp(entry.at)}</p>
                    </div>
                    <p className="mt-0.5 text-xs leading-relaxed text-fg-muted">{entry.note || "No note recorded."}{entry.actor ? ` · ${entry.actor}` : ""}</p>
                  </li>
                ))}
              </ol>
            )}
          </CardContent>
        </Card>

        <Card className="p-5">
          <p className="eyebrow">Next step</p>
          <p className="mt-2 text-sm leading-relaxed text-fg-muted">
            Outcomes feed the linked opportunity and the intelligence profile, so the next experiment starts from evidence.
          </p>
          <Link href="/analytics" className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline">
            Open analytics <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
          </Link>
        </Card>
      </div>

      <Dialog open={Boolean(statusTarget)} onClose={() => setStatusTarget(null)} title={`${STATUS_ACTION_LABELS[statusTarget ?? ""] ?? "Change"} experiment`} description="This transition is validated and added to the decision history.">
        <div className="space-y-4">
          <Textarea id="status-note" label="Note (optional)" value={statusNote} onChange={(event) => setStatusNote(event.target.value)} placeholder="Why are you making this change?" />
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setStatusTarget(null)} disabled={statusBusy}>Cancel</Button>
            <Button aria-label={`Confirm ${STATUS_ACTION_LABELS[statusTarget ?? ""] ?? "status change"}`} disabled={statusBusy} onClick={() => void changeStatus()}>{statusBusy ? "Saving…" : "Confirm"}</Button>
          </div>
        </div>
      </Dialog>

      {editOpen ? <ExperimentFormDialog key={experiment.id} open onClose={() => setEditOpen(false)} companyId={companyId} experiment={experiment} onSaved={refresh} /> : null}
      {taskDialogOpen ? <TaskFormDialog key={editingTask?.id ?? "new"} open onClose={() => setTaskDialogOpen(false)} companyId={companyId} experimentId={experimentId} task={editingTask} onSaved={refresh} /> : null}
      {measurementOpen ? <MeasurementFormDialog key={editingResult?.id ?? "new"} open onClose={() => setMeasurementOpen(false)} companyId={companyId} experimentId={experimentId} result={editingResult} onSaved={refresh} /> : null}
      {csvOpen ? <CsvImportDialog open onClose={() => setCsvOpen(false)} companyId={companyId} experimentId={experimentId} onImported={refresh} /> : null}
      {learningOpen ? <LearningFormDialog key={learning?.id ?? "new"} open onClose={() => setLearningOpen(false)} companyId={companyId} experimentId={experimentId} learning={learning} latestResult={latestResult} onSaved={refresh} /> : null}
      <Dialog
        open={Boolean(deletingTaskId)}
        onClose={() => setDeletingTaskId(null)}
        title="Delete task"
        description={`Delete “${tasks.find((task) => task.id === deletingTaskId)?.title ?? "this task"}”? This cannot be undone.`}
      >
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setDeletingTaskId(null)} disabled={deletingTask}>Cancel</Button>
          <Button variant="destructive" disabled={deletingTask} onClick={() => void deleteTask()}>{deletingTask ? "Deleting…" : "Delete"}</Button>
        </div>
      </Dialog>
      <Dialog open={Boolean(deletingResultId)} onClose={() => setDeletingResultId(null)} title="Delete measurement" description="Remove this recorded measurement from the experiment?">
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setDeletingResultId(null)} disabled={deletingResult}>Cancel</Button>
          <Button variant="destructive" disabled={deletingResult} onClick={() => void deleteMeasurement()}>{deletingResult ? "Deleting…" : "Delete"}</Button>
        </div>
      </Dialog>
    </div>
  );
}
