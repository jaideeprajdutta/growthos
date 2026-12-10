"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useActiveCompany } from "@/hooks/use-active-company";
import { useApi } from "@/hooks/use-api";
import { useMediaQuery } from "@/hooks/use-media-query";
import { growthosApi } from "@/lib/api";
import { EXECUTION_ACTION_STATUSES, executionActionSchema } from "@/lib/validation";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/layout/page-header";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusBadge } from "@/components/shared/status-badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useToast } from "@/components/ui/toast";
import { TaskActions } from "@/components/growth/task-actions";
import { TaskFormDialog } from "@/components/growth/task-form-dialog";
import { ExecutionWorkbench } from "@/components/execution/execution-workbench";
import { formatDate, formatTimestamp, humanLabel } from "@/lib/utils";
import type {
  ExecutionAction,
  ExecutionActionCreate,
  ExecutionActionStatus,
  ExecutionActionUpdate,
  ExperimentDetail,
  ExperimentTask,
  ExperimentTaskStatus,
} from "@/types";

const EXECUTION_ACTION_STATUS_LABELS: Record<string, string> = {
  pending: "Pending",
  approved: "Approved",
  scheduled: "Scheduled",
  in_progress: "In progress",
  executed: "Executed",
  failed: "Failed",
  paused: "Paused",
  cancelled: "Cancelled",
};

const STATUS_OPTIONS = EXECUTION_ACTION_STATUSES.map((status) => ({ value: status, label: EXECUTION_ACTION_STATUS_LABELS[status] ?? status }));

const BOARD_COLUMNS: { status: ExperimentTaskStatus; title: string; description: string }[] = [
  { status: "pending", title: "Pending", description: "Ready once approval is satisfied" },
  { status: "in_progress", title: "In progress", description: "Work currently underway" },
  { status: "blocked", title: "Blocked", description: "Waiting on a dependency" },
  { status: "completed", title: "Completed", description: "Manually marked as done" },
];

const ACTION_FILTERS = [
  { key: "all", label: "All actions" },
  { key: "pending", label: "Pending" },
  { key: "scheduled", label: "Scheduled" },
  { key: "executed", label: "Executed" },
  { key: "failed", label: "Failed" },
] as const;

type ActionFilter = (typeof ACTION_FILTERS)[number]["key"];

const ACTION_DEFAULTS = { title: "", description: "", status: "pending" as const };

function TaskCard({
  task,
  experiment,
  companyId,
  experimentId,
  onChange,
}: {
  task: ExperimentTask;
  experiment: { id: string; name: string };
  companyId: string;
  experimentId: string;
  onChange: () => void;
}) {
  return (
    <article className="rounded-md border border-line bg-bg-raised p-3 transition-colors hover:border-line-strong">
      <Link
        href={`/experiments/${experimentId}`}
        className="font-mono text-[10px] uppercase tracking-[0.06em] text-accent transition-colors hover:text-accent-hover"
      >
        {experiment.name}
      </Link>
      <p className="mt-1.5 text-[13px] font-medium leading-snug text-fg">{task.title}</p>
      {task.description ? <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-fg-muted">{task.description}</p> : null}

      <div className="mt-2.5 flex flex-wrap items-center gap-x-2 gap-y-1.5">
        <Badge color={task.requiresApproval && task.approvalStatus !== "approved" ? "amber" : "default"}>
          {task.requiresApproval ? humanLabel(task.approvalStatus) : "No approval"}
        </Badge>
        {task.owner ? <span className="text-[11px] text-fg-muted">{task.owner}</span> : null}
        {task.dueDate ? <span className="font-mono text-[10px] text-fg-subtle">Due {formatDate(task.dueDate)}</span> : null}
      </div>

      {task.notes.length > 0 || task.evidenceIds.length > 0 ? (
        <p className="mt-2 font-mono text-[10px] text-fg-subtle">
          {task.notes.length} note{task.notes.length === 1 ? "" : "s"} · {task.evidenceIds.length} evidence link{task.evidenceIds.length === 1 ? "" : "s"}
        </p>
      ) : null}

      <div className="mt-3 border-t border-line pt-2.5">
        <TaskActions companyId={companyId} experimentId={experimentId} task={task} onChange={onChange} />
      </div>
    </article>
  );
}

export default function ExecutionPage() {
  const toast = useToast();
  const isWide = useMediaQuery("(min-width: 1024px)");
  const { company: activeCompany, loading: loadingCompany, error: companyError } = useActiveCompany();
  const companyId = activeCompany?.id ?? "";
  const [refreshKey, setRefreshKey] = useState(0);
  const details = useApi<ExperimentDetail[]>(
    companyId
      ? async () => {
          const experiments = await growthosApi.listExperiments(companyId);
          return Promise.all(experiments.map((item) => growthosApi.getExperimentDetail(companyId, item.id)));
        }
      : null,
    `execution-details-${companyId}-${refreshKey}`
  );
  const { data: actions, loading, error } = useApi<ExecutionAction[]>(
    companyId ? () => growthosApi.listExecutionActions(companyId) : null,
    `execution-actions-${companyId}-${refreshKey}`
  );

  const [taskDialogOpen, setTaskDialogOpen] = useState(false);
  const [selectedExperimentId, setSelectedExperimentId] = useState("");
  const [actionDialogOpen, setActionDialogOpen] = useState(false);
  const [editingAction, setEditingAction] = useState<ExecutionAction | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [actionFilter, setActionFilter] = useState<ActionFilter>("all");
  const actionForm = useForm({ resolver: zodResolver(executionActionSchema), mode: "onChange", defaultValues: ACTION_DEFAULTS });

  const refresh = () => setRefreshKey((key) => key + 1);
  const allTasks = (details.data ?? []).flatMap((detail) =>
    detail.tasks.map((task) => ({ task, experiment: detail.experiment }))
  );
  const experiments = (details.data ?? []).map((detail) => detail.experiment);

  const actionCounts = useMemo(() => {
    const list = actions ?? [];
    return {
      all: list.length,
      pending: list.filter((action) => action.status === "pending").length,
      scheduled: list.filter((action) => action.status === "scheduled").length,
      executed: list.filter((action) => action.status === "executed").length,
      failed: list.filter((action) => action.status === "failed").length,
    } as Record<ActionFilter, number>;
  }, [actions]);

  const visibleActions = useMemo(() => {
    const sorted = [...(actions ?? [])].sort((a, b) => (a.createdAt < b.createdAt ? 1 : -1));
    return actionFilter === "all" ? sorted : sorted.filter((action) => action.status === actionFilter);
  }, [actions, actionFilter]);

  const taskCounts = useMemo(() => {
    const counts = { pending: 0, in_progress: 0, blocked: 0, completed: 0 } as Record<ExperimentTaskStatus, number>;
    for (const item of allTasks) counts[item.task.status] += 1;
    return counts;
  }, [allTasks]);

  async function saveAction(values: Record<string, unknown>) {
    if (submitting) return;
    setSubmitting(true);
    try {
      if (editingAction) {
        await growthosApi.updateExecutionAction(companyId, editingAction.id, values as unknown as ExecutionActionUpdate);
        toast.success("Action updated");
      } else {
        await growthosApi.createExecutionAction(companyId, values as unknown as ExecutionActionCreate);
        toast.success("Action recorded");
      }
      setActionDialogOpen(false);
      setEditingAction(null);
      actionForm.reset(ACTION_DEFAULTS);
      refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to save the action.");
    } finally {
      setSubmitting(false);
    }
  }

  async function deleteAction(actionId: string) {
    setDeleting(true);
    try {
      await growthosApi.deleteExecutionAction(companyId, actionId);
      toast.success("Action deleted");
      setConfirmDeleteId(null);
      refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to delete the action.");
    } finally {
      setDeleting(false);
    }
  }

  function editAction(action: ExecutionAction) {
    setEditingAction(action);
    actionForm.reset({ title: action.title, description: action.description, status: action.status });
    setActionDialogOpen(true);
  }

  return (
    <div className="space-y-7">
      <PageHeader
        eyebrow="Stage 05 · Execute"
        title="Execution"
        description="The manual, approval-gated work that carries approved experiments into the real world."
        actions={
          <div className="flex flex-wrap gap-2">
            <Button
              variant="secondary"
              aria-label="Add task"
              disabled={experiments.length === 0}
              onClick={() => {
                // Keep an explicit user choice; only fall back when it is stale or empty.
                if (!experiments.some((item) => item.id === selectedExperimentId)) {
                  setSelectedExperimentId(experiments[0]?.id ?? "");
                }
                setTaskDialogOpen(true);
              }}
            >
              <Plus className="h-4 w-4" aria-hidden="true" /> Add task
            </Button>
            <Button
              variant="primary"
              aria-label="Record action"
              onClick={() => {
                setEditingAction(null);
                actionForm.reset(ACTION_DEFAULTS);
                setActionDialogOpen(true);
              }}
            >
              <Plus className="h-4 w-4" aria-hidden="true" /> Record action
            </Button>
          </div>
        }
      />

      {companyId ? <ExecutionWorkbench companyId={companyId} /> : null}

      <section className="space-y-5 border-t border-line pt-7" aria-labelledby="supporting-execution-heading">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <p className="eyebrow">Stage 05 · Supporting surfaces</p>
            <h2 id="supporting-execution-heading" className="mt-1 font-display text-xl leading-tight text-fg">
              Experiment tasks &amp; recorded actions
            </h2>
            <p className="mt-1 max-w-2xl text-xs leading-relaxed text-fg-muted">
              Approval-gated tasks created from experiments and the manual action ledger remain available here,
              alongside the work items above.
            </p>
          </div>
        </div>

      <div className="flex flex-col gap-3 border-b border-line pb-4 sm:flex-row sm:items-center sm:justify-between">
        <p className="max-w-2xl text-xs leading-relaxed text-fg-muted">
          Approval and completion record the actor and time. GrowthOS does not contact external systems on your behalf.
        </p>
        {!loadingCompany && activeCompany && !details.loading && !loading ? (
          <div className="flex flex-wrap items-center gap-x-5 gap-y-1">
            <p className="meta"><span className="text-fg">{allTasks.length}</span> tasks</p>
            <p className="meta"><span className="text-fg">{taskCounts.completed}</span> done</p>
            <p className="meta"><span className="text-fg">{taskCounts.blocked}</span> blocked</p>
            <p className="meta"><span className="text-fg">{actionCounts.all}</span> actions</p>
          </div>
        ) : null}
      </div>

      {loadingCompany ? (
        <Skeleton className="h-40 w-full" />
      ) : companyError ? (
        <EmptyState title="Couldn't load the workspace" description={companyError} />
      ) : !activeCompany ? (
        <EmptyState
          title="No active company yet"
          description="Add a company first — execution tasks are recorded per company."
          action={<Link href="/companies/onboarding"><Button>Add a company</Button></Link>}
        />
      ) : details.loading || loading ? (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
          {[1, 2, 3, 4].map((index) => <Skeleton key={index} className="h-48 w-full" />)}
        </div>
      ) : details.error ? (
        <EmptyState title="Couldn't load execution tasks" description={details.error} />
      ) : error ? (
        <EmptyState title="Couldn't load execution actions" description={error} />
      ) : (
        <div className="space-y-9">
          <section aria-labelledby="task-board-heading">
            <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
              <div>
                <h2 id="task-board-heading" className="font-display text-xl leading-tight text-fg">Task board</h2>
                <p className="mt-1 text-xs text-fg-muted">Live tasks from every experiment, grouped by status.</p>
              </div>
              {experiments.length > 0 ? (
                <div className="w-full sm:w-72">
                  <Select
                    id="task-experiment"
                    label="Experiment for new task"
                    value={selectedExperimentId}
                    onChange={setSelectedExperimentId}
                    options={experiments.map((item) => ({ value: item.id, label: item.name }))}
                  />
                </div>
              ) : null}
            </div>

            {experiments.length === 0 ? (
              <EmptyState
                title="No experiments to execute"
                description="Create an experiment first, then add execution tasks to its plan."
                action={<Link href="/experiments"><Button>Go to experiments</Button></Link>}
              />
            ) : allTasks.length === 0 ? (
              <EmptyState title="No tasks yet" description="Add a task to an experiment to start its execution plan." />
            ) : (
              <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
                {BOARD_COLUMNS.map((column, index) => {
                  const columnTasks = allTasks.filter((item) => item.task.status === column.status);
                  return (
                    <section
                      key={column.status}
                      aria-label={`${column.title} tasks`}
                      className="flex flex-col rounded-lg border border-line bg-bg-muted/30"
                    >
                      <div className="flex items-start justify-between gap-2 border-b border-line px-3 py-2.5">
                        <div>
                          <p className="font-mono text-[10px] uppercase tracking-[0.1em] text-fg-subtle">{String(index + 1).padStart(2, "0")}</p>
                          <h3 className="mt-0.5 text-[13px] font-medium text-fg">{column.title}</h3>
                          <p className="mt-0.5 text-[11px] leading-snug text-fg-muted">{column.description}</p>
                        </div>
                        <span className="font-mono text-xs tabular-nums text-fg-muted">{columnTasks.length}</span>
                      </div>
                      <div className="flex flex-1 flex-col gap-2 p-2">
                        {columnTasks.length === 0 ? (
                          <p className="rounded-md border border-dashed border-line-strong px-3 py-6 text-center text-[11px] text-fg-subtle">
                            No tasks here.
                          </p>
                        ) : (
                          columnTasks.map(({ task, experiment }) => (
                            <TaskCard
                              key={task.id}
                              task={task}
                              experiment={experiment}
                              companyId={companyId}
                              experimentId={experiment.id}
                              onChange={refresh}
                            />
                          ))
                        )}
                      </div>
                    </section>
                  );
                })}
              </div>
            )}
          </section>

          <section aria-labelledby="action-log-heading">
            <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
              <div>
                <h2 id="action-log-heading" className="font-display text-xl leading-tight text-fg">Action log</h2>
                <p className="mt-1 max-w-2xl text-xs leading-relaxed text-fg-muted">
                  Legacy action records kept for a complete audit trail. These are user-recorded, not executed by an integration.
                </p>
              </div>
            </div>

            <div className="mb-3 flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter actions by status">
              {ACTION_FILTERS.map((filter) => {
                const active = actionFilter === filter.key;
                return (
                  <button
                    key={filter.key}
                    type="button"
                    aria-pressed={active}
                    onClick={() => setActionFilter(filter.key)}
                    className={
                      active
                        ? "inline-flex items-center gap-1.5 rounded-sm border border-fg bg-fg px-2.5 py-1.5 font-mono text-[10px] uppercase tracking-[0.06em] text-bg transition-colors"
                        : "inline-flex items-center gap-1.5 rounded-sm border border-line bg-bg-raised px-2.5 py-1.5 font-mono text-[10px] uppercase tracking-[0.06em] text-fg-muted transition-colors hover:border-line-strong hover:text-fg"
                    }
                  >
                    {filter.label}
                    <span className={active ? "tabular-nums text-bg/70" : "tabular-nums text-fg-subtle"}>{actionCounts[filter.key]}</span>
                  </button>
                );
              })}
            </div>

            <Card className="overflow-hidden">
              {visibleActions.length === 0 ? (
                <div className="p-5">
                  <EmptyState
                    title={actionFilter === "all" ? "No actions recorded" : `No ${actionFilter} actions`}
                    description={
                      actionFilter === "all"
                        ? "Record an action to keep a manual audit trail alongside the task board."
                        : "Choose another status or record a new action."
                    }
                  />
                </div>
              ) : (
                <>
                {isWide ? (
                <div className="scroll-x">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Action</TableHead>
                        <TableHead>Status</TableHead>
                        <TableHead className="hidden lg:table-cell">Recorded</TableHead>
                        <TableHead className="hidden lg:table-cell">Executed</TableHead>
                        <TableHead className="text-right">Manage</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {visibleActions.map((action) => (
                        <TableRow key={action.id}>
                          <TableCell className="max-w-sm">
                            <p className="font-medium text-fg">{action.title}</p>
                            {action.description ? <p className="mt-0.5 line-clamp-1 text-xs text-fg-muted">{action.description}</p> : null}
                            {action.lastError ? <p className="mt-1 text-xs text-destructive">{action.lastError}</p> : null}
                          </TableCell>
                          <TableCell><StatusBadge status={action.status} /></TableCell>
                          <TableCell className="hidden whitespace-nowrap text-[11px] text-fg-subtle lg:table-cell">
                            {formatTimestamp(action.createdAt)}
                          </TableCell>
                          <TableCell className="hidden whitespace-nowrap text-[11px] text-fg-subtle lg:table-cell">
                            {action.executedAt ? formatTimestamp(action.executedAt) : "—"}
                          </TableCell>
                          <TableCell>
                            <div className="flex items-center justify-end gap-0.5">
                              <button
                                type="button"
                                aria-label={`Edit ${action.title}`}
                                onClick={() => editAction(action)}
                                className="rounded-md p-1.5 text-fg-subtle transition-colors hover:bg-bg-muted hover:text-fg"
                              >
                                <Pencil className="h-4 w-4" aria-hidden="true" />
                              </button>
                              <button
                                type="button"
                                aria-label={`Delete ${action.title}`}
                                onClick={() => setConfirmDeleteId(action.id)}
                                className="rounded-md p-1.5 text-fg-subtle transition-colors hover:bg-destructive-soft hover:text-destructive"
                              >
                                <Trash2 className="h-4 w-4" aria-hidden="true" />
                              </button>
                            </div>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
                ) : (
                <div className="space-y-3 p-4">
                  {visibleActions.map((action) => (
                    <article key={action.id} className="rounded-[var(--radius-card)] border border-line bg-bg-muted/30 p-4">
                      <div className="flex items-start justify-between gap-3">
                        <p className="text-[13px] font-semibold leading-snug text-fg">{action.title}</p>
                        <StatusBadge status={action.status} className="shrink-0" />
                      </div>
                      {action.description ? (
                        <p className="mt-1.5 line-clamp-2 text-[12px] leading-relaxed text-fg-muted">{action.description}</p>
                      ) : null}
                      {action.lastError ? <p className="mt-1.5 text-[12px] text-destructive">{action.lastError}</p> : null}
                      <p className="mt-2 text-[10px] uppercase tracking-[0.1em] text-fg-subtle">
                        Recorded {formatTimestamp(action.createdAt)}
                      </p>
                      <div className="mt-2 flex justify-end gap-0.5 border-t border-line pt-2">
                        <button
                          type="button"
                          aria-label={`Edit ${action.title}`}
                          onClick={() => editAction(action)}
                          className="flex h-9 w-9 items-center justify-center rounded-[0.3rem] text-fg-subtle transition-colors hover:bg-bg-muted hover:text-fg"
                        >
                          <Pencil className="h-4 w-4" aria-hidden="true" />
                        </button>
                        <button
                          type="button"
                          aria-label={`Delete ${action.title}`}
                          onClick={() => setConfirmDeleteId(action.id)}
                          className="flex h-9 w-9 items-center justify-center rounded-[0.3rem] text-fg-subtle transition-colors hover:bg-destructive-soft hover:text-destructive"
                        >
                          <Trash2 className="h-4 w-4" aria-hidden="true" />
                        </button>
                      </div>
                    </article>
                  ))}
                </div>
                )}
                </>
              )}
            </Card>
          </section>
        </div>
      )}
      </section>

      {selectedExperimentId ? (
        <TaskFormDialog
          open={taskDialogOpen}
          onClose={() => setTaskDialogOpen(false)}
          companyId={companyId}
          experimentId={selectedExperimentId}
          onSaved={refresh}
        />
      ) : null}

      <Dialog open={actionDialogOpen} onClose={() => setActionDialogOpen(false)} title={editingAction ? "Edit action" : "Record an action"}>
        <form className="space-y-4" onSubmit={(event) => void actionForm.handleSubmit((values) => void saveAction(values as Record<string, unknown>))(event)}>
          <Input label="Action" {...actionForm.register("title")} error={actionForm.formState.errors.title?.message} />
          <Input label="Description" {...actionForm.register("description")} />
          <Select
            label="Status"
            value={actionForm.watch("status") ?? "pending"}
            onChange={(value) => actionForm.setValue("status", value as ExecutionActionStatus)}
            options={STATUS_OPTIONS}
            error={actionForm.formState.errors.status?.message}
          />
          <div className="flex justify-end gap-2 border-t border-line pt-4">
            <Button variant="secondary" onClick={() => setActionDialogOpen(false)} disabled={submitting}>Cancel</Button>
            <Button type="submit" variant="primary" disabled={submitting}>{submitting ? "Saving…" : editingAction ? "Update action" : "Record action"}</Button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={Boolean(confirmDeleteId)}
        onClose={() => setConfirmDeleteId(null)}
        title="Delete action"
        description={`Delete ${actions?.find((item) => item.id === confirmDeleteId)?.title ?? "this action"}? This cannot be undone.`}
      >
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirmDeleteId(null)} disabled={deleting}>Cancel</Button>
          <Button variant="destructive" disabled={deleting} onClick={() => void deleteAction(confirmDeleteId!)}>{deleting ? "Deleting…" : "Delete"}</Button>
        </div>
      </Dialog>
    </div>
  );
}
