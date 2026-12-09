"use client";

import { useState } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowUpRight, CheckCircle2, GitBranch, Link2, Trash2 } from "lucide-react";
import { growthosApi } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { formatDate, formatTimestamp, humanLabel } from "@/lib/utils";
import type {
  ExecutionActivity,
  ExecutionTask,
  ExecutionTaskStatus,
  WorkspaceMember,
} from "@/types";

const STATUS_OPTIONS = ["backlog", "ready", "in_progress", "blocked", "completed", "cancelled"] as const;

const STATUS_COLORS: Record<string, "default" | "blue" | "green" | "amber" | "red"> = {
  backlog: "default",
  ready: "blue",
  in_progress: "amber",
  blocked: "red",
  completed: "green",
  cancelled: "default",
};

const STATUS_LABELS: Record<string, string> = {
  backlog: "Backlog",
  ready: "Ready",
  in_progress: "In progress",
  blocked: "Blocked",
  completed: "Completed",
  cancelled: "Cancelled",
};

function ErrorText({ error }: { error: string | null }) {
  return error ? <p role="alert" className="text-xs text-destructive">{error}</p> : null;
}

function Field({ label, value }: { label: string; value: string | number | null | undefined }) {
  if (value === null || value === undefined || value === "") return null;
  return (
    <div className="min-w-0">
      <p className="font-mono text-[10px] uppercase tracking-[0.08em] text-fg-subtle">{label}</p>
      <p className="mt-0.5 whitespace-pre-wrap text-[12px] leading-relaxed text-fg">{value}</p>
    </div>
  );
}

function sourceHref(task: ExecutionTask): string | null {
  if (!task.source.available || !task.source.id) return null;
  if (task.source.type === "experiment") return `/experiments/${task.source.id}`;
  if (task.source.type === "strategy") return "/opportunities";
  if (task.source.type === "workflow_finding" || task.source.type === "workflow_improvement") return "/workflow-audit";
  return null;
}

function isDeleteAllowed(task: ExecutionTask, activity: ExecutionActivity[]): boolean {
  return (
    (task.status === "backlog" || task.status === "cancelled") &&
    task.progressPercent === 0 &&
    task.evidence.length === 0 &&
    activity.filter((entry) => entry.kind !== "created").length === 0
  );
}

export function ExecutionTaskDialog({
  companyId,
  task,
  activity,
  allTasks,
  members,
  onChanged,
  onClose,
}: {
  companyId: string;
  task: ExecutionTask;
  activity: ExecutionActivity[];
  allTasks: ExecutionTask[];
  members: WorkspaceMember[];
  onChanged: () => void;
  onClose: () => void;
}) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(task.title);
  const [description, setDescription] = useState(task.description);
  const [objective, setObjective] = useState(task.objective);
  const [deliverable, setDeliverable] = useState(task.expectedDeliverable);
  const [owner, setOwner] = useState(task.ownerUserId ?? "");
  const [priority, setPriority] = useState(task.priority);
  const [dueDate, setDueDate] = useState(task.dueDate ? task.dueDate.slice(0, 10) : "");
  const [estimatedEffort, setEstimatedEffort] = useState(task.estimatedEffortHours ?? "");
  const [acceptance, setAcceptance] = useState(task.acceptanceCriteria);

  const [statusDraft, setStatusDraft] = useState<ExecutionTaskStatus>(task.status);
  const [statusNote, setStatusNote] = useState("");
  const [blockerReason, setBlockerReason] = useState(task.blockerReason);

  const [progressMessage, setProgressMessage] = useState("");
  const [progressPercent, setProgressPercent] = useState(task.progressPercent);
  const [actualEffort, setActualEffort] = useState(task.actualEffortHours ?? "");

  const [completionNotes, setCompletionNotes] = useState("");
  const [completionEffort, setCompletionEffort] = useState(task.actualEffortHours ?? "");
  const [evidenceReference, setEvidenceReference] = useState("");
  const [evidenceUrl, setEvidenceUrl] = useState("");
  const [evidenceNote, setEvidenceNote] = useState("");

  const [dependencyId, setDependencyId] = useState("");
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const terminal = task.status === "completed" || task.status === "cancelled";
  const memberOptions = members.map((member) => ({ value: member.id, label: member.displayName }));
  const href = sourceHref(task);
  const evidencePayload = evidenceReference.trim()
    ? [{ reference: evidenceReference.trim(), url: evidenceUrl.trim() || null, note: evidenceNote.trim() || null }]
    : [];
  const dependencyOptions = allTasks
    .filter((item) => item.id !== task.id && !task.dependencyIds.includes(item.id))
    .map((item) => ({ value: item.id, label: `${item.title} (${humanLabel(item.status)})` }));

  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(err instanceof Error ? err.message.replace(/^\d+:\s*/, "") : "The action failed.");
    } finally {
      setBusy(false);
    }
  }

  function saveEdit() {
    void run(async () => {
      await growthosApi.updateExecutionTask(companyId, task.id, {
        title,
        description,
        objective,
        expectedDeliverable: deliverable,
        ownerUserId: owner,
        priority,
        dueDate: dueDate ? new Date(`${dueDate}T12:00:00`).toISOString() : undefined,
        estimatedEffortHours: estimatedEffort === "" ? undefined : Number(estimatedEffort),
        acceptanceCriteria: acceptance,
        expectedVersion: task.version,
      });
      setEditing(false);
      toast.success("Work item updated.");
      onChanged();
    });
  }

  function updateStatus() {
    void run(async () => {
      await growthosApi.changeExecutionTaskStatus(companyId, task.id, {
        status: statusDraft,
        note: statusNote || undefined,
        blockerReason: statusDraft === "blocked" ? blockerReason || undefined : undefined,
        expectedVersion: task.version,
      });
      toast.success(`Status changed to ${STATUS_LABELS[statusDraft] ?? statusDraft}.`);
      setStatusNote("");
      onChanged();
    });
  }

  function saveProgress(kind: "progress" | "blocker" | "note") {
    void run(async () => {
      await growthosApi.recordExecutionProgress(companyId, task.id, {
        kind,
        message: progressMessage,
        progressPercent: kind === "progress" ? progressPercent : undefined,
        actualEffortHours: actualEffort === "" ? undefined : Number(actualEffort),
        evidence: evidencePayload,
        expectedVersion: task.version,
      });
      toast.success(kind === "blocker" ? "Blocker recorded." : "Progress recorded.");
      setProgressMessage("");
      setEvidenceReference("");
      setEvidenceUrl("");
      setEvidenceNote("");
      onChanged();
    });
  }

  function complete() {
    void run(async () => {
      await growthosApi.completeExecutionTask(companyId, task.id, {
        completionNotes,
        actualEffortHours: completionEffort === "" ? undefined : Number(completionEffort),
        evidence: evidencePayload,
        expectedVersion: task.version,
      });
      toast.success("Delivery recorded. Business impact is not implied.");
      setCompletionNotes("");
      setEvidenceReference("");
      setEvidenceUrl("");
      setEvidenceNote("");
      onChanged();
    });
  }

  function addDependency() {
    if (!dependencyId) return;
    void run(async () => {
      await growthosApi.addExecutionDependency(companyId, task.id, dependencyId, task.version);
      toast.success("Dependency added.");
      setDependencyId("");
      onChanged();
    });
  }

  function removeDependency(id: string) {
    void run(async () => {
      await growthosApi.removeExecutionDependency(companyId, task.id, id, task.version);
      toast.success("Dependency removed.");
      onChanged();
    });
  }

  function cancelTask() {
    void run(async () => {
      await growthosApi.changeExecutionTaskStatus(companyId, task.id, {
        status: "cancelled",
        note: "Cancelled by the owner.",
        expectedVersion: task.version,
      });
      setConfirmCancel(false);
      toast.success("Work item cancelled.");
      onChanged();
    });
  }

  function deleteTask() {
    void run(async () => {
      await growthosApi.deleteExecutionTask(companyId, task.id);
      setConfirmDelete(false);
      toast.success("Work item deleted.");
      onChanged();
      onClose();
    });
  }

  return (
    <Dialog open onClose={onClose} title={task.title} description={task.source.label} className="max-w-4xl">
      <div className="space-y-6">
        <div className="flex flex-wrap items-center gap-2">
          <Badge color={STATUS_COLORS[task.status] ?? "default"}>{STATUS_LABELS[task.status] ?? humanLabel(task.status)}</Badge>
          <Badge color="default">Priority {task.priority}/5</Badge>
          {task.isOverdue ? <Badge color="red">Overdue</Badge> : null}
          {task.blockedBy.length > 0 ? <Badge color="red">{task.blockedBy.length} blocking dependenc{task.blockedBy.length === 1 ? "y" : "ies"}</Badge> : null}
          <span className="meta">v{task.version} · {task.createdByName} · {formatTimestamp(task.createdAt)}</span>
          <div className="ml-auto flex gap-1">
            {!terminal ? <Button size="sm" variant="secondary" onClick={() => setEditing((value) => !value)}>{editing ? "Close edit" : "Edit"}</Button> : null}
            {!terminal ? <Button size="sm" variant="ghost" onClick={() => setConfirmCancel(true)}>Cancel task</Button> : null}
            {isDeleteAllowed(task, activity) ? <Button size="sm" variant="ghost" onClick={() => setConfirmDelete(true)}><Trash2 className="h-3.5 w-3.5" aria-hidden="true" /> Delete</Button> : null}
          </div>
        </div>

        <ErrorText error={error} />

        {editing ? (
          <div className="space-y-4 rounded-[0.5rem] border border-line p-4">
            <Input label="Title" value={title} onChange={(event) => setTitle(event.target.value)} />
            <Textarea label="Description" rows={3} value={description} onChange={(event) => setDescription(event.target.value)} />
            <div className="grid gap-4 sm:grid-cols-2">
              <Textarea label="Objective" rows={2} value={objective} onChange={(event) => setObjective(event.target.value)} />
              <Textarea label="Expected deliverable" rows={2} value={deliverable} onChange={(event) => setDeliverable(event.target.value)} />
            </div>
            <div className="grid gap-4 sm:grid-cols-4">
              <Select label="Assignee" value={owner} onChange={setOwner} options={memberOptions} placeholder="Unassigned" />
              <Input type="number" min={1} max={5} label="Priority (1-5)" value={priority} onChange={(event) => setPriority(Number(event.target.value))} />
              <Input type="date" label="Due date" value={dueDate} onChange={(event) => setDueDate(event.target.value)} />
              <Input type="number" min={0} label="Estimate (hours)" value={estimatedEffort} onChange={(event) => setEstimatedEffort(event.target.value)} />
            </div>
            <Textarea label="Acceptance criteria" rows={2} value={acceptance} onChange={(event) => setAcceptance(event.target.value)} />
            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setEditing(false)} disabled={busy}>Cancel</Button>
              <Button variant="primary" onClick={saveEdit} disabled={busy || !title.trim()}>{busy ? "Saving…" : "Save changes"}</Button>
            </div>
          </div>
        ) : null}

        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          <Field label="Objective" value={task.objective} />
          <Field label="Expected deliverable" value={task.expectedDeliverable} />
          <Field label="Owner" value={task.ownerName || "Unassigned"} />
          <Field label="Start" value={formatDate(task.startDate)} />
          <Field label="Due" value={formatDate(task.dueDate)} />
          <Field label="Effort (est. / actual)" value={`${task.estimatedEffortHours ?? "—"} / ${task.actualEffortHours ?? "—"} hours`} />
          <Field label="Priority rationale" value={task.priorityRationale} />
          <Field label="Acceptance criteria" value={task.acceptanceCriteria} />
          <Field label="Progress" value={`${task.progressPercent}%`} />
        </div>

        {task.description ? (
          <div className="border-t border-line pt-4"><Field label="Description" value={task.description} /></div>
        ) : null}

        <div className="border-t border-line pt-4">
          <p className="eyebrow">Source</p>
          <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[12px]">
            <Badge color="default">{humanLabel(task.source.type)}</Badge>
            <span className="text-fg">{task.source.label}</span>
            {!task.source.available ? <span className="text-fg-subtle">(source record no longer available; the reference is preserved)</span> : null}
            {href ? <Link href={href} className="inline-flex items-center gap-1 text-accent hover:underline">Open source <ArrowUpRight className="h-3 w-3" aria-hidden="true" /></Link> : null}
          </div>
        </div>

        <div className="border-t border-line pt-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="eyebrow">Dependencies</p>
            <div className="flex items-end gap-2">
              <div className="w-64"><Select value={dependencyId} onChange={setDependencyId} options={dependencyOptions} placeholder="Add a dependency…" aria-label="Add dependency" /></div>
              <Button size="sm" variant="secondary" onClick={addDependency} disabled={busy || !dependencyId}>Add</Button>
            </div>
          </div>
          {task.dependencies.length === 0 ? (
            <p className="mt-2 text-[12px] text-fg-muted">No dependencies. This task can move to Ready freely.</p>
          ) : (
            <ul className="mt-2 space-y-1.5">
              {task.dependencies.map((dependency) => (
                <li key={dependency.id} className="flex flex-wrap items-center gap-2 rounded-[0.4rem] border border-line px-3 py-2 text-[12px]">
                  <GitBranch className="h-3.5 w-3.5 text-fg-subtle" aria-hidden="true" />
                  <span className="text-fg">{dependency.title}</span>
                  <Badge color={STATUS_COLORS[dependency.status] ?? "default"}>{STATUS_LABELS[dependency.status] ?? humanLabel(dependency.status)}</Badge>
                  {dependency.status !== "completed" ? <span className="text-fg-subtle">blocks this task</span> : null}
                  {!terminal ? <button type="button" className="ml-auto text-[11px] text-fg-subtle hover:text-destructive" onClick={() => removeDependency(dependency.id)} disabled={busy}>Remove</button> : null}
                </li>
              ))}
            </ul>
          )}
          {!task.dependenciesSatisfied ? (
            <p className="mt-2 inline-flex items-start gap-1.5 text-[11px] leading-relaxed text-amber-500">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              Blocked by: {task.blockedBy.map((item) => item.title).join(", ")}. Ready, In progress and Completed are rejected until these are complete.
            </p>
          ) : null}
        </div>

        {!terminal ? (
          <div className="grid gap-4 border-t border-line pt-4 lg:grid-cols-2">
            <div className="space-y-3 rounded-[0.5rem] border border-line p-3.5">
              <p className="eyebrow">Status transition</p>
              <Select value={statusDraft} onChange={(value) => setStatusDraft(value as ExecutionTaskStatus)} options={STATUS_OPTIONS.map((status) => ({ value: status, label: STATUS_LABELS[status] }))} aria-label="New task status" />
              {statusDraft === "blocked" ? <Input label="Blocker reason" value={blockerReason} onChange={(event) => setBlockerReason(event.target.value)} /> : null}
              <Input label="Note (optional)" aria-label="Status note" value={statusNote} onChange={(event) => setStatusNote(event.target.value)} />
              <Button size="sm" variant="secondary" onClick={updateStatus} disabled={busy}>Update status</Button>
            </div>
            <div className="space-y-3 rounded-[0.5rem] border border-line p-3.5">
              <p className="eyebrow">Record progress</p>
              <Textarea rows={2} aria-label="Progress message" placeholder="What moved forward?" value={progressMessage} onChange={(event) => setProgressMessage(event.target.value)} />
              <div className="grid gap-3 sm:grid-cols-2">
                <Input type="number" min={0} max={100} label="Progress %" aria-label="Progress percent" value={progressPercent} onChange={(event) => setProgressPercent(Number(event.target.value))} />
                <Input type="number" min={0} label="Actual effort (h)" aria-label="Actual effort" value={actualEffort} onChange={(event) => setActualEffort(event.target.value)} />
              </div>
              <div className="grid gap-2 sm:grid-cols-3">
                <Input placeholder="Evidence reference" value={evidenceReference} onChange={(event) => setEvidenceReference(event.target.value)} aria-label="Evidence reference" />
                <Input placeholder="Evidence URL" value={evidenceUrl} onChange={(event) => setEvidenceUrl(event.target.value)} aria-label="Evidence URL" />
                <Input placeholder="Evidence note" value={evidenceNote} onChange={(event) => setEvidenceNote(event.target.value)} aria-label="Evidence note" />
              </div>
              <div className="flex flex-wrap gap-2">
                <Button size="sm" onClick={() => saveProgress("progress")} disabled={busy || !progressMessage.trim()}>Save progress</Button>
                <Button size="sm" variant="secondary" onClick={() => saveProgress("blocker")} disabled={busy || !progressMessage.trim()}>Record blocker</Button>
                <Button size="sm" variant="ghost" onClick={() => saveProgress("note")} disabled={busy || !progressMessage.trim()}>Add note</Button>
              </div>
            </div>
          </div>
        ) : null}

        {task.status === "in_progress" ? (
          <div className="space-y-3 border-t border-line pt-4">
            <p className="eyebrow">Record completion</p>
            <Textarea rows={2} id="completion-notes" label="Completion notes (required)" value={completionNotes} onChange={(event) => setCompletionNotes(event.target.value)} />
            <div className="grid gap-3 sm:grid-cols-2">
              <Input type="number" min={0} label="Actual effort (h)" aria-label="Completion effort" value={completionEffort} onChange={(event) => setCompletionEffort(event.target.value)} />
              <Input label="Evidence reference" aria-label="Completion evidence reference" value={evidenceReference} onChange={(event) => setEvidenceReference(event.target.value)} />
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <Input label="Evidence URL" value={evidenceUrl} onChange={(event) => setEvidenceUrl(event.target.value)} />
              <Input label="Evidence note" value={evidenceNote} onChange={(event) => setEvidenceNote(event.target.value)} />
            </div>
            <p className="text-[11px] leading-relaxed text-fg-subtle">
              Completing a task records delivery only. It does not mark an experiment successful or verify business impact.
            </p>
            <Button size="sm" variant="primary" onClick={complete} disabled={busy || !completionNotes.trim()}>
              <CheckCircle2 className="h-4 w-4" aria-hidden="true" /> Complete task
            </Button>
          </div>
        ) : null}

        {task.evidence.length > 0 ? (
          <div className="border-t border-line pt-4">
            <p className="eyebrow">Evidence</p>
            <ul className="mt-2 space-y-1.5">
              {task.evidence.map((item, index) => (
                <li key={`${item.reference}-${index}`} className="rounded-[0.4rem] border border-line px-3 py-2 text-[12px]">
                  <span className="inline-flex items-center gap-1 text-fg"><Link2 className="h-3 w-3" aria-hidden="true" />{item.reference}</span>
                  {item.url ? <a href={item.url} target="_blank" rel="noreferrer" className="ml-2 text-accent hover:underline">{item.url}</a> : null}
                  {item.note ? <p className="mt-0.5 text-fg-muted">{item.note}</p> : null}
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {task.completionNotes ? (
          <div className="border-t border-line pt-4">
            <Field label="Completion notes" value={task.completionNotes} />
            {task.completedAt ? <p className="meta mt-1">Completed {formatTimestamp(task.completedAt)}</p> : null}
          </div>
        ) : null}

        <div className="border-t border-line pt-4">
          <p className="eyebrow">Activity history ({activity.length})</p>
          {activity.length === 0 ? (
            <p className="mt-2 text-[12px] text-fg-muted">No activity recorded.</p>
          ) : (
            <ol className="mt-2">
              {activity.map((entry) => (
                <li key={entry.id} className="relative border-l border-line pb-3 pl-4 last:pb-0">
                  <span className="absolute -left-[3px] top-1.5 h-1.5 w-1.5 rounded-full bg-line-strong" aria-hidden="true" />
                  <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                    <p className="text-[12px] font-medium text-fg">{humanLabel(entry.kind)}</p>
                    <p className="meta">{formatTimestamp(entry.createdAt)} · {entry.actorName}</p>
                  </div>
                  <p className="mt-0.5 text-[11px] leading-relaxed text-fg-muted">{entry.message}</p>
                </li>
              ))}
            </ol>
          )}
        </div>

        {confirmCancel ? (
          <div className="rounded-[0.5rem] border border-destructive/30 bg-destructive-soft px-4 py-3">
            <p className="text-[12px] font-medium text-destructive">Cancel this work item?</p>
            <p className="mt-1 text-[11px] leading-relaxed text-destructive/80">The task and all activity history are preserved; it cannot be resumed.</p>
            <div className="mt-2 flex justify-end gap-2">
              <Button size="sm" variant="secondary" onClick={() => setConfirmCancel(false)} disabled={busy}>Keep it open</Button>
              <Button size="sm" variant="destructive" onClick={cancelTask} disabled={busy}>{busy ? "Cancelling…" : "Cancel task"}</Button>
            </div>
          </div>
        ) : null}

        {confirmDelete ? (
          <div className="rounded-[0.5rem] border border-destructive/30 bg-destructive-soft px-4 py-3">
            <p className="text-[12px] font-medium text-destructive">Delete this work item?</p>
            <p className="mt-1 text-[11px] leading-relaxed text-destructive/80">Only tasks without recorded history can be deleted. This cannot be undone.</p>
            <div className="mt-2 flex justify-end gap-2">
              <Button size="sm" variant="secondary" onClick={() => setConfirmDelete(false)} disabled={busy}>Keep it</Button>
              <Button size="sm" variant="destructive" onClick={deleteTask} disabled={busy}>{busy ? "Deleting…" : "Delete"}</Button>
            </div>
          </div>
        ) : null}

        <div className="flex justify-end border-t border-line pt-4">
          <Button variant="secondary" onClick={onClose}>Close</Button>
        </div>
      </div>
    </Dialog>
  );
}
