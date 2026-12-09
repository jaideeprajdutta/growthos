"use client";

import { useState } from "react";
import { GitBranch, LayoutGrid, List, Plus, Search } from "lucide-react";
import { useApi } from "@/hooks/use-api";
import { growthosApi } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusBadge } from "@/components/shared/status-badge";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { ExecutionTaskDialog } from "@/components/execution/execution-task-dialog";
import { formatDate, humanLabel } from "@/lib/utils";
import type { ExecutionTask, ExecutionTaskDetail, WorkspaceMember } from "@/types";

const BOARD_COLUMNS: { status: ExecutionTask["status"]; title: string; description: string }[] = [
  { status: "backlog", title: "Backlog", description: "Captured, not ready yet" },
  { status: "ready", title: "Ready", description: "Unblocked and next" },
  { status: "in_progress", title: "In progress", description: "Actively being delivered" },
  { status: "blocked", title: "Blocked", description: "Waiting on a blocker or dependency" },
  { status: "completed", title: "Completed", description: "Delivery recorded, not impact verified" },
];

const SOURCE_OPTIONS = [
  { value: "manual", label: "Manual" },
  { value: "strategy", label: "Strategy" },
  { value: "experiment", label: "Experiment" },
  { value: "workflow_finding", label: "Workflow finding" },
  { value: "workflow_improvement", label: "Workflow improvement" },
];

const CREATE_DEFAULTS = {
  title: "",
  description: "",
  objective: "",
  expectedDeliverable: "",
  ownerUserId: "",
  priority: 3,
  dueDate: "",
  estimatedEffortHours: "",
  acceptanceCriteria: "",
};

function PriorityBadge({ value }: { value: number }) {
  const color = value >= 5 ? "red" : value >= 4 ? "amber" : value >= 3 ? "blue" : "default";
  return <Badge color={color}>P{value}</Badge>;
}

function TaskMeta({ task }: { task: ExecutionTask }) {
  return (
    <span className="flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[10px] uppercase tracking-[0.08em] text-fg-subtle">
      {task.ownerName ? <span>{task.ownerName}</span> : <span>Unassigned</span>}
      {task.dueDate ? (
        <span className={task.isOverdue ? "text-destructive" : undefined}>
          Due {formatDate(task.dueDate)}{task.isOverdue ? " · overdue" : ""}
        </span>
      ) : null}
      <span className="inline-flex items-center gap-1"><GitBranch className="h-3 w-3" aria-hidden="true" />{task.dependencies.length} dep{task.dependencies.length === 1 ? "" : "s"}</span>
      <span>{humanLabel(task.source.type)}</span>
    </span>
  );
}

function TaskSummaryButton({ task, onOpen }: { task: ExecutionTask; onOpen: () => void }) {
  return (
    <button
      type="button"
      onClick={onOpen}
      className="w-full rounded-[var(--radius-card)] border border-line bg-bg-raised p-4 text-left transition-colors hover:border-line-strong"
    >
      <span className="flex items-start justify-between gap-3">
        <span className="min-w-0">
          <span className="block truncate text-[13px] font-semibold text-fg">{task.title}</span>
          <span className="mt-1 block truncate text-[11px] text-fg-muted">{task.source.label}</span>
        </span>
        <span className="flex shrink-0 items-center gap-1.5">
          <PriorityBadge value={task.priority} />
          <StatusBadge status={task.status} />
        </span>
      </span>
      <span className="mt-2.5 flex items-center justify-between gap-3">
        <TaskMeta task={task} />
        <span className="h-1.5 w-16 shrink-0 overflow-hidden rounded-full bg-line" aria-hidden="true">
          <span className="block h-full rounded-full bg-accent" style={{ width: `${task.progressPercent}%` }} />
        </span>
      </span>
      {task.blockedBy.length > 0 ? (
        <span className="mt-2 block text-[11px] text-destructive">Blocked by {task.blockedBy.map((item) => item.title).join(", ")}</span>
      ) : null}
    </button>
  );
}

function BoardCard({ task, onOpen }: { task: ExecutionTask; onOpen: () => void }) {
  return (
    <button
      type="button"
      onClick={onOpen}
      className="w-full rounded-[0.5rem] border border-line bg-bg-raised p-3 text-left transition-colors hover:border-line-strong"
    >
      <div className="flex items-start justify-between gap-2">
        <p className="min-w-0 flex-1 text-[12px] font-semibold leading-snug text-fg">{task.title}</p>
        <PriorityBadge value={task.priority} />
      </div>
      <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-fg-muted">{task.source.label}</p>
      <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-[9px] uppercase tracking-[0.08em] text-fg-subtle">
        {task.ownerName ? <span>{task.ownerName}</span> : <span>Unassigned</span>}
        {task.dueDate ? <span className={task.isOverdue ? "text-destructive" : undefined}>{formatDate(task.dueDate)}</span> : null}
        {task.dependencies.length > 0 ? <span>{task.dependencies.length} dep</span> : null}
      </div>
      {task.blockedBy.length > 0 ? <p className="mt-1.5 text-[10px] text-destructive">Blocked</p> : null}
    </button>
  );
}

export function ExecutionWorkbench({ companyId }: { companyId: string }) {
  const toast = useToast();
  const [refreshKey, setRefreshKey] = useState(0);
  const tasks = useApi(
    companyId ? () => growthosApi.listExecutionTasks(companyId) : null,
    `execution-tasks-${companyId}-${refreshKey}`
  );
  const members = useApi<WorkspaceMember[]>(
    companyId ? () => growthosApi.listWorkspaceMembers() : null,
    `execution-members-${companyId}`
  );

  const [view, setView] = useState<"queue" | "board">("queue");
  const [statusFilter, setStatusFilter] = useState("");
  const [ownerFilter, setOwnerFilter] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [overdueOnly, setOverdueOnly] = useState(false);
  const [search, setSearch] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [form, setForm] = useState(CREATE_DEFAULTS);
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [detailKey, setDetailKey] = useState(0);
  const detail = useApi<ExecutionTaskDetail>(
    companyId && selectedTaskId
      ? () => growthosApi.getExecutionTask(companyId, selectedTaskId)
      : null,
    `execution-detail-${companyId}-${selectedTaskId}-${detailKey}`
  );

  const taskList = tasks.data ?? [];
  const counts = {
    open: taskList.filter((task) => ["backlog", "ready", "in_progress", "blocked"].includes(task.status)).length,
    inProgress: taskList.filter((task) => task.status === "in_progress").length,
    blocked: taskList.filter((task) => task.status === "blocked").length,
    overdue: taskList.filter((task) => task.isOverdue).length,
    completed: taskList.filter((task) => task.status === "completed").length,
  };
  const filtered = taskList.filter((task) => {
    if (statusFilter && task.status !== statusFilter) return false;
    if (ownerFilter && task.ownerUserId !== ownerFilter) return false;
    if (sourceFilter && task.source.type !== sourceFilter) return false;
    if (overdueOnly && !task.isOverdue) return false;
    if (search) {
      const needle = search.toLowerCase();
      if (!task.title.toLowerCase().includes(needle) && !task.description.toLowerCase().includes(needle)) return false;
    }
    return true;
  });
  const memberOptions = (members.data ?? []).map((member) => ({ value: member.id, label: member.displayName }));

  function refresh() {
    setRefreshKey((key) => key + 1);
    setDetailKey((key) => key + 1);
  }

  async function createTask() {
    if (creating || !form.title.trim()) return;
    setCreating(true);
    setCreateError(null);
    try {
      await growthosApi.createExecutionTask(companyId, {
        title: form.title.trim(),
        description: form.description,
        objective: form.objective,
        expectedDeliverable: form.expectedDeliverable,
        ownerUserId: form.ownerUserId || null,
        priority: Number(form.priority),
        dueDate: form.dueDate ? new Date(`${form.dueDate}T12:00:00`).toISOString() : undefined,
        estimatedEffortHours: form.estimatedEffortHours === "" ? undefined : Number(form.estimatedEffortHours),
        acceptanceCriteria: form.acceptanceCriteria,
      });
      toast.success("Work item created.");
      setForm(CREATE_DEFAULTS);
      setCreateOpen(false);
      refresh();
    } catch (error) {
      setCreateError(error instanceof Error ? error.message.replace(/^\d+:\s*/, "") : "The work item could not be created.");
    } finally {
      setCreating(false);
    }
  }

  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-4 sm:px-6">
        <div>
          <p className="eyebrow">Stage 05 · Execute</p>
          <h2 className="mt-1 font-display text-xl leading-tight text-fg">Execution work</h2>
          <p className="mt-1 max-w-2xl text-xs leading-relaxed text-fg-muted">
            Human-controlled delivery: assign real work, manage dependencies, record blockers and evidence, and
            complete with history. Completion records delivery, never business impact.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-[0.4rem] border border-line p-0.5">
            <button type="button" aria-label="Queue view" onClick={() => setView("queue")} className={`rounded-[0.3rem] px-2.5 py-1.5 text-[11px] font-medium ${view === "queue" ? "bg-bg-muted text-fg" : "text-fg-muted hover:text-fg"}`}><List className="h-3.5 w-3.5" aria-hidden="true" /></button>
            <button type="button" aria-label="Board view" onClick={() => setView("board")} className={`rounded-[0.3rem] px-2.5 py-1.5 text-[11px] font-medium ${view === "board" ? "bg-bg-muted text-fg" : "text-fg-muted hover:text-fg"}`}><LayoutGrid className="h-3.5 w-3.5" aria-hidden="true" /></button>
          </div>
          <Button size="sm" variant="primary" onClick={() => setCreateOpen(true)} disabled={!companyId}>
            <Plus className="h-4 w-4" aria-hidden="true" /> New work item
          </Button>
        </div>
      </div>

      <div className="space-y-5 px-5 py-5 sm:px-6">
        <dl className="grid grid-cols-2 gap-4 border-b border-line pb-4 sm:grid-cols-5">
          {[
            ["Open", counts.open],
            ["In progress", counts.inProgress],
            ["Blocked", counts.blocked],
            ["Overdue", counts.overdue],
            ["Completed", counts.completed],
          ].map(([label, value]) => (
            <div key={String(label)}>
              <dt className="eyebrow">{label}</dt>
              <dd className="mt-1 font-display text-2xl leading-none text-fg tabular-nums">{value}</dd>
            </div>
          ))}
        </dl>

        <div className="flex flex-col gap-3 lg:flex-row lg:flex-wrap lg:items-end">
          <div className="lg:w-56"><Input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search work items…" aria-label="Search work items" startIcon={<Search className="h-4 w-4" />} /></div>
          <div className="lg:w-40"><Select value={statusFilter} onChange={setStatusFilter} options={["backlog", "ready", "in_progress", "blocked", "completed", "cancelled"].map((status) => ({ value: status, label: humanLabel(status) }))} placeholder="All statuses" aria-label="Filter by status" /></div>
          <div className="lg:w-44"><Select value={ownerFilter} onChange={setOwnerFilter} options={memberOptions} placeholder="All assignees" aria-label="Filter by assignee" /></div>
          <div className="lg:w-44"><Select value={sourceFilter} onChange={setSourceFilter} options={SOURCE_OPTIONS} placeholder="All sources" aria-label="Filter by source" /></div>
          <div className="pb-1"><Checkbox label="Overdue only" checked={overdueOnly} onChange={setOverdueOnly} /></div>
          <p className="meta lg:ml-auto">{filtered.length} of {taskList.length} shown</p>
        </div>

        {tasks.loading ? (
          <div className="space-y-3">
            {[1, 2, 3].map((index) => (
              <div key={index} className="rounded-[var(--radius-card)] border border-line p-4">
                <Skeleton className="h-4 w-2/5" />
                <Skeleton className="mt-2 h-3 w-3/5" />
              </div>
            ))}
          </div>
        ) : tasks.error ? (
          <EmptyState title="Couldn't load execution work" description={tasks.error} />
        ) : taskList.length === 0 ? (
          <EmptyState
            title="No work items yet"
            description="Create one manually, or convert a strategy, experiment, workflow finding or improvement into execution work."
            action={<Button variant="primary" onClick={() => setCreateOpen(true)}><Plus className="h-4 w-4" aria-hidden="true" /> New work item</Button>}
          />
        ) : filtered.length === 0 ? (
          <EmptyState title="No work items match those filters" description="Try a different status, assignee, source or search." />
        ) : view === "queue" ? (
          <div className="space-y-2.5">
            {filtered.map((task) => <TaskSummaryButton key={task.id} task={task} onOpen={() => setSelectedTaskId(task.id)} />)}
          </div>
        ) : (
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-5">
            {BOARD_COLUMNS.map((column) => {
              const items = filtered.filter((task) => task.status === column.status);
              return (
                <section key={column.status} className="rounded-[0.5rem] border border-line bg-bg-muted/20 p-2.5">
                  <div className="flex items-baseline justify-between gap-2 px-1 pb-2">
                    <h3 className="text-[12px] font-semibold text-fg">{column.title}</h3>
                    <span className="font-mono text-[10px] text-fg-subtle">{items.length}</span>
                  </div>
                  <p className="px-1 pb-2 text-[10px] leading-relaxed text-fg-subtle">{column.description}</p>
                  <div className="space-y-2">
                    {items.length === 0 ? <p className="px-1 py-3 text-[11px] text-fg-subtle">Nothing here.</p> : items.map((task) => <BoardCard key={task.id} task={task} onOpen={() => setSelectedTaskId(task.id)} />)}
                  </div>
                </section>
              );
            })}
          </div>
        )}
      </div>

      <Dialog open={createOpen} onClose={() => setCreateOpen(false)} title="New work item" description="Manual task. Source-linked tasks are created from their strategy, experiment or workflow record." className="max-w-2xl">
        <div className="space-y-4">
          <Input id="execution-title" label="Title" value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} />
          <Textarea label="Description" rows={2} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} />
          <div className="grid gap-4 sm:grid-cols-2">
            <Textarea label="Objective" rows={2} value={form.objective} onChange={(event) => setForm({ ...form, objective: event.target.value })} />
            <Textarea label="Expected deliverable" rows={2} value={form.expectedDeliverable} onChange={(event) => setForm({ ...form, expectedDeliverable: event.target.value })} />
          </div>
          <div className="grid gap-4 sm:grid-cols-4">
            <Select label="Assignee" aria-label="Assignee" value={form.ownerUserId} onChange={(value) => setForm({ ...form, ownerUserId: value })} options={memberOptions} placeholder="Unassigned" />
            <Input type="number" min={1} max={5} label="Priority (1-5)" aria-label="Priority" value={form.priority} onChange={(event) => setForm({ ...form, priority: Number(event.target.value) })} />
            <Input type="date" label="Due date" aria-label="Due date" value={form.dueDate} onChange={(event) => setForm({ ...form, dueDate: event.target.value })} />
            <Input type="number" min={0} label="Estimate (hours)" aria-label="Estimate hours" value={form.estimatedEffortHours} onChange={(event) => setForm({ ...form, estimatedEffortHours: event.target.value })} />
          </div>
          <Textarea label="Acceptance criteria" rows={2} value={form.acceptanceCriteria} onChange={(event) => setForm({ ...form, acceptanceCriteria: event.target.value })} />
          {createError ? <p role="alert" className="text-xs text-destructive">{createError}</p> : null}
          <div className="flex justify-end gap-2 border-t border-line pt-4">
            <Button variant="secondary" onClick={() => setCreateOpen(false)} disabled={creating}>Cancel</Button>
            <Button variant="primary" onClick={() => void createTask()} disabled={creating || !form.title.trim()}>{creating ? "Creating…" : "Create work item"}</Button>
          </div>
        </div>
      </Dialog>

      {detail.data ? (
        <ExecutionTaskDialog
          key={`${detail.data.task.id}-${detail.data.task.version}`}
          companyId={companyId}
          task={detail.data.task}
          activity={detail.data.activity}
          allTasks={taskList}
          members={members.data ?? []}
          onChanged={refresh}
          onClose={() => setSelectedTaskId(null)}
        />
      ) : null}
    </Card>
  );
}
