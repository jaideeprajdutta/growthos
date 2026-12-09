"use client";

import { useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  GitBranch,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import { useActiveCompany } from "@/hooks/use-active-company";
import { useApi } from "@/hooks/use-api";
import { ApiError, growthosApi } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/layout/page-header";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusBadge } from "@/components/shared/status-badge";
import { useToast } from "@/components/ui/toast";
import { formatTimestamp, humanLabel } from "@/lib/utils";
import type {
  Evidence,
  WorkflowAuditDetail,
  WorkflowAuditGeneration,
  WorkflowFinding,
  WorkflowMap,
  WorkflowStep,
} from "@/types";

const CATEGORY_LABELS: Record<string, string> = {
  lead_capture_qualification: "Lead capture & qualification",
  sales_pipeline: "Sales & pipeline",
  customer_onboarding: "Customer onboarding",
  support_resolution: "Support & issue resolution",
  marketing_operations: "Marketing operations",
  approvals_handoffs: "Approvals & handoffs",
  data_reporting: "Data & reporting",
  retention_success: "Retention & success",
  administrative_operations: "Administrative operations",
};

const WORKFLOW_STATUSES = ["supported", "inferred", "not_applicable", "insufficient_evidence"];
const FINDING_STATUSES = ["proposed", "accepted", "rejected", "deferred"];

const AUTOMATION_LABELS: Record<string, string> = {
  manual: "Manual",
  automated: "Automated",
  semi_automated: "Semi-automated",
  unknown: "Automation unknown",
};

function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message.replace(/^\d+:\s*/, "") || fallback;
  return error instanceof Error ? error.message : fallback;
}

function workflowStatusColor(status: string): "green" | "amber" | "default" {
  if (status === "supported") return "green";
  if (status === "inferred") return "amber";
  return "default";
}

function FindingStatusBadge({ status }: { status: string }) {
  const color = status === "accepted" ? "green" : status === "rejected" ? "red" : status === "deferred" ? "amber" : "default";
  return <Badge color={color}>{humanLabel(status)}</Badge>;
}

function Metric({ label, value, detail }: { label: string; value: string | number; detail?: string }) {
  return (
    <div>
      <p className="eyebrow">{label}</p>
      <p className="mt-1 font-display text-2xl leading-none text-fg tabular-nums">{value}</p>
      {detail ? <p className="meta mt-1.5">{detail}</p> : null}
    </div>
  );
}

function EvidenceList({ ids, evidenceById }: { ids: string[]; evidenceById: Map<string, Evidence> }) {
  if (ids.length === 0) return <p className="text-xs text-fg-subtle">No evidence linked.</p>;
  return (
    <ul className="space-y-2">
      {ids.map((id) => {
        const evidence = evidenceById.get(id);
        return (
          <li key={id} className="rounded-[0.4rem] border border-line px-3 py-2">
            <p className="font-mono text-[10px] text-fg-subtle">{id}</p>
            {evidence ? (
              <>
                <p className="mt-0.5 text-[12px] leading-relaxed text-fg">
                  {evidence.extractedStatement || evidence.supportingExcerpt || "No statement recorded."}
                </p>
                <p className="mt-1 truncate text-[10px] text-fg-subtle">{evidence.sourceUrl}</p>
              </>
            ) : (
              <p className="mt-0.5 text-[12px] text-fg-muted">Evidence is not available in this view.</p>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function StepTimeline({ steps }: { steps: WorkflowStep[] }) {
  if (steps.length === 0) {
    return <p className="text-sm text-fg-muted">No workflow steps were mapped for this area.</p>;
  }
  return (
    <ol className="space-y-0">
      {steps.map((step, index) => (
        <li key={step.id} className="relative border-l border-line pb-5 pl-5 last:pb-0">
          <span className="absolute -left-[5px] top-1 flex h-2.5 w-2.5 items-center justify-center rounded-full border border-line-strong bg-bg-raised" aria-hidden="true" />
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-[10px] uppercase tracking-[0.08em] text-fg-subtle">Step {step.sequence}</span>
            <p className="text-[13px] font-semibold text-fg">{step.name}</p>
            <Badge color={step.automationLevel === "automated" ? "green" : step.automationLevel === "manual" ? "amber" : "default"}>
              {AUTOMATION_LABELS[step.automationLevel] ?? humanLabel(step.automationLevel)}
            </Badge>
            {step.approvalPoint ? <Badge color="blue">Approval point</Badge> : null}
            {step.isInferred ? <Badge color="amber">Inferred</Badge> : <Badge color="green">Verified</Badge>}
          </div>
          {step.description ? <p className="mt-1 text-[12px] leading-relaxed text-fg-muted">{step.description}</p> : null}
          <dl className="mt-2 grid gap-x-5 gap-y-1.5 text-[11px] sm:grid-cols-2">
            <div className="flex gap-2"><dt className="shrink-0 text-fg-subtle">Owner</dt><dd className="text-fg-muted">{step.ownerRole || "Unclear"}</dd></div>
            <div className="flex gap-2"><dt className="shrink-0 text-fg-subtle">Handoff</dt><dd className="text-fg-muted">{step.handoffTo || "None recorded"}</dd></div>
            <div className="flex gap-2"><dt className="shrink-0 text-fg-subtle">Tools</dt><dd className="text-fg-muted">{step.tools.join(", ") || "Not recorded"}</dd></div>
            <div className="flex gap-2"><dt className="shrink-0 text-fg-subtle">Inputs</dt><dd className="text-fg-muted">{step.inputs.join(", ") || "Not recorded"}</dd></div>
            <div className="flex gap-2"><dt className="shrink-0 text-fg-subtle">Outputs</dt><dd className="text-fg-muted">{step.outputs.join(", ") || "Not recorded"}</dd></div>
            <div className="flex gap-2"><dt className="shrink-0 text-fg-subtle">Evidence</dt><dd className="text-fg-muted">{step.evidenceIds.length} record{step.evidenceIds.length === 1 ? "" : "s"}</dd></div>
          </dl>
          {step.bottleneckNotes ? (
            <p className="mt-2 border-l-2 border-amber-500/40 pl-2 text-[11px] leading-relaxed text-fg-muted">
              Bottleneck: {step.bottleneckNotes}
            </p>
          ) : null}
          {index < steps.length - 1 && step.handoffTo ? (
            <p className="mt-2 inline-flex items-center gap-1 font-mono text-[10px] uppercase tracking-[0.08em] text-fg-subtle">
              <GitBranch className="h-3 w-3" aria-hidden="true" /> handoff to {step.handoffTo}
            </p>
          ) : null}
        </li>
      ))}
    </ol>
  );
}

function WorkflowCard({
  workflow,
  evidenceById,
  expanded,
  onToggle,
}: {
  workflow: WorkflowMap;
  evidenceById: Map<string, Evidence>;
  expanded: boolean;
  onToggle: () => void;
}) {
  return (
    <article className="rounded-[var(--radius-card)] border border-line bg-bg-raised">
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={expanded}
        className="flex w-full items-start gap-3 p-4 text-left"
      >
        <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-[0.35rem] border border-line bg-bg-deep text-fg-muted">
          {expanded ? <ChevronDown className="h-4 w-4" aria-hidden="true" /> : <ChevronRight className="h-4 w-4" aria-hidden="true" />}
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-2">
            <span className="text-[14px] font-semibold leading-snug text-fg">{workflow.name}</span>
            <Badge color={workflowStatusColor(workflow.status)}>{humanLabel(workflow.status)}</Badge>
            <span className="meta">{CATEGORY_LABELS[workflow.category] ?? humanLabel(workflow.category)}</span>
          </span>
          <span className="mt-1 flex flex-wrap gap-x-4 gap-y-1 font-mono text-[10px] uppercase tracking-[0.08em] text-fg-subtle">
            <span>{Math.round(workflow.confidence * 100)}% confidence</span>
            <span>{workflow.steps.length} step{workflow.steps.length === 1 ? "" : "s"}</span>
            <span>{workflow.findingCount} finding{workflow.findingCount === 1 ? "" : "s"}</span>
            <span>{workflow.evidenceIds.length} evidence link{workflow.evidenceIds.length === 1 ? "" : "s"}</span>
          </span>
          {!expanded && workflow.rationale ? (
            <span className="mt-1.5 line-clamp-2 block text-[11px] leading-relaxed text-fg-muted">{workflow.rationale}</span>
          ) : null}
        </span>
      </button>
      {expanded ? (
        <div className="space-y-5 border-t border-line px-4 py-4 sm:px-5">
          {workflow.rationale ? <p className="text-[12px] leading-relaxed text-fg-muted">{workflow.rationale}</p> : null}
          <dl className="grid gap-4 sm:grid-cols-3">
            <div><dt className="eyebrow">Objective</dt><dd className="mt-1 text-[12px] leading-relaxed text-fg">{workflow.objective || "Not recorded"}</dd></div>
            <div><dt className="eyebrow">Trigger</dt><dd className="mt-1 text-[12px] leading-relaxed text-fg">{workflow.trigger || "Not recorded"}</dd></div>
            <div><dt className="eyebrow">Expected outcome</dt><dd className="mt-1 text-[12px] leading-relaxed text-fg">{workflow.expectedOutcome || "Not recorded"}</dd></div>
          </dl>
          <div>
            <p className="eyebrow mb-2">Process map</p>
            <StepTimeline steps={workflow.steps} />
          </div>
          <div>
            <p className="eyebrow mb-2">Workflow evidence</p>
            <EvidenceList ids={workflow.evidenceIds} evidenceById={evidenceById} />
          </div>
        </div>
      ) : null}
    </article>
  );
}

function FindingCard({ finding, workflowName, onOpen }: { finding: WorkflowFinding; workflowName: string; onOpen: () => void }) {
  const improvementTypes = Array.from(new Set(finding.improvements.map((item) => item.improvementType)));
  return (
    <button
      type="button"
      onClick={onOpen}
      className="w-full rounded-[var(--radius-card)] border border-line bg-bg-raised p-4 text-left transition-colors hover:border-line-strong"
    >
      <div className="flex items-start gap-4">
        <span className="flex w-11 shrink-0 flex-col items-center border-r border-line pr-3">
          <span className="font-display text-xl leading-none text-fg tabular-nums">{finding.priorityScore}</span>
          <span className="mt-1 font-mono text-[9px] uppercase tracking-[0.1em] text-fg-subtle">priority</span>
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-2">
            <span className="text-[13px] font-semibold leading-snug text-fg">{humanLabel(finding.category)}</span>
            <FindingStatusBadge status={finding.status} />
            {finding.improvements.some((item) => item.automationOpportunity) ? <Badge color="blue">Automation candidate</Badge> : null}
            {finding.improvements.some((item) => item.requiresApproval) ? <Badge color="amber">Needs approval</Badge> : null}
          </span>
          <span className="mt-1 block text-[12px] leading-relaxed text-fg-muted">{finding.problem}</span>
          <span className="mt-2 flex flex-wrap gap-x-4 gap-y-1 font-mono text-[10px] uppercase tracking-[0.08em] text-fg-subtle">
            <span className="inline-flex items-center gap-1"><GitBranch className="h-3 w-3" aria-hidden="true" />{workflowName}</span>
            <span>Impact {finding.impact}/5</span>
            <span>Confidence {Math.round(finding.confidence * 100)}%</span>
            <span>Effort {finding.effort}/5</span>
            <span>{finding.timeToValidateDays}d to validate</span>
            {improvementTypes.map((type) => <span key={type}>{humanLabel(type)}</span>)}
          </span>
        </span>
      </div>
    </button>
  );
}

export default function WorkflowAuditPage() {
  const { company: activeCompany, loading: loadingCompany, error: companyError } = useActiveCompany();
  const companyId = activeCompany?.id ?? "";
  const toast = useToast();

  const [listKey, setListKey] = useState(0);
  const audits = useApi(
    companyId ? () => growthosApi.listWorkflowAudits(companyId) : null,
    `workflow-audits-${companyId}-${listKey}`
  );
  const [selectedOverride, setSelectedOverride] = useState("");
  const auditList = audits.data ?? [];
  const selectedAuditId =
    selectedOverride && auditList.some((audit) => audit.id === selectedOverride)
      ? selectedOverride
      : auditList[0]?.id ?? "";

  const [detailKey, setDetailKey] = useState(0);
  const detail = useApi<WorkflowAuditDetail>(
    companyId && selectedAuditId
      ? () => growthosApi.getWorkflowAuditDetail(companyId, selectedAuditId)
      : null,
    `workflow-audit-detail-${companyId}-${selectedAuditId}-${detailKey}`
  );
  const evidence = useApi<Evidence[]>(
    companyId ? () => growthosApi.listEvidence(companyId) : null,
    `workflow-audit-evidence-${companyId}`
  );
  const evidenceById = new Map((evidence.data ?? []).map((item) => [item.id, item]));

  const [generating, setGenerating] = useState(false);
  const [generation, setGeneration] = useState<WorkflowAuditGeneration | null>(null);
  const [generateError, setGenerateError] = useState<string | null>(null);
  const [confirmRegenerate, setConfirmRegenerate] = useState(false);
  const [expandedWorkflowId, setExpandedWorkflowId] = useState<string | null>(null);
  const [workflowStatusFilter, setWorkflowStatusFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [findingStatusFilter, setFindingStatusFilter] = useState("");
  const [findingDetail, setFindingDetail] = useState<WorkflowFinding | null>(null);
  const [findingStatusDraft, setFindingStatusDraft] = useState("proposed");
  const [updatingFinding, setUpdatingFinding] = useState(false);
  const [convertingSource, setConvertingSource] = useState<string | null>(null);

  async function runAudit(force: boolean) {
    if (!companyId || generating) return;
    setGenerating(true);
    setGeneration(null);
    setGenerateError(null);
    try {
      const result = await growthosApi.generateWorkflowAudit(companyId, force);
      setGeneration(result);
      setSelectedOverride(result.audit.id);
      setListKey((key) => key + 1);
      setDetailKey((key) => key + 1);
      if (result.reused) {
        toast.info("This audit is already saved for the current inputs.");
      } else if (result.rejected.length > 0) {
        toast.success("Audit completed with some items rejected.");
      } else {
        toast.success("Workflow audit completed.");
      }
    } catch (error) {
      setGenerateError(errorMessage(error, "The workflow audit could not be run."));
    } finally {
      setGenerating(false);
      setConfirmRegenerate(false);
    }
  }

  function openFinding(finding: WorkflowFinding) {
    setFindingDetail(finding);
    setFindingStatusDraft(finding.status);
  }

  async function convertSource(
    sourceType: "workflow_finding" | "workflow_improvement",
    sourceId: string
  ) {
    if (convertingSource) return;
    const key = `${sourceType}:${sourceId}`;
    setConvertingSource(key);
    try {
      const result = await growthosApi.createExecutionTaskFromSource(companyId, { sourceType, sourceId });
      toast.success(
        result.created
          ? "Execution work item created."
          : "An execution work item already exists for this source."
      );
      setDetailKey((value) => value + 1);
    } catch (error) {
      toast.error(errorMessage(error, "Could not create the execution work item."));
    } finally {
      setConvertingSource(null);
    }
  }

  async function saveFindingStatus() {
    if (!findingDetail || updatingFinding) return;
    setUpdatingFinding(true);
    try {
      const updated = await growthosApi.updateWorkflowFindingStatus(
        companyId,
        findingDetail.auditId,
        findingDetail.id,
        findingStatusDraft as WorkflowFinding["status"]
      );
      setFindingDetail(updated);
      setDetailKey((key) => key + 1);
      toast.success("Finding status updated.");
    } catch (error) {
      toast.error(errorMessage(error, "The finding could not be updated."));
    } finally {
      setUpdatingFinding(false);
    }
  }

  const workflows = detail.data?.workflows ?? [];
  const findings = detail.data?.findings ?? [];
  const workflowNames = new Map(workflows.map((workflow) => [workflow.id, workflow.name]));
  const categoryOptions = Array.from(new Set(workflows.map((workflow) => workflow.category))).map((category) => ({
    value: category,
    label: CATEGORY_LABELS[category] ?? humanLabel(category),
  }));
  const filteredWorkflows = workflows.filter((workflow) => {
    if (workflowStatusFilter && workflow.status !== workflowStatusFilter) return false;
    if (categoryFilter && workflow.category !== categoryFilter) return false;
    return true;
  });
  const filteredFindings = findings.filter((finding) => !findingStatusFilter || finding.status === findingStatusFilter);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Stage 04 · Workflow Audit"
        title="Workflow Audit"
        description="How the business actually operates: mapped workflows, grounded bottlenecks and prioritised improvements. Nothing is executed."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {auditList.length > 0 ? (
              <Button variant="secondary" onClick={() => setConfirmRegenerate(true)} disabled={generating || !companyId}>
                <RefreshCw className="h-4 w-4" aria-hidden="true" /> Regenerate
              </Button>
            ) : null}
            <Button variant="primary" onClick={() => void runAudit(false)} disabled={generating || !companyId}>
              <Sparkles className="h-4 w-4" aria-hidden="true" /> {generating ? "Auditing…" : "Run audit"}
            </Button>
          </div>
        }
      />

      <p className="max-w-3xl text-xs leading-relaxed text-fg-muted">
        The audit reads existing research evidence and diagnoses. It never repeats research or invents process
        detail; unsupported areas are marked insufficient evidence. AI analysis is required, and the API returns a
        clear error when no provider is configured.
      </p>

      {generation ? (
        <div className={`rounded-[0.5rem] border px-4 py-3 text-[12px] leading-relaxed ${generation.rejected.length > 0 ? "border-amber-500/30 bg-amber-500/5 text-fg" : "border-line bg-bg-muted/40 text-fg-muted"}`}>
          <div className="flex flex-wrap items-center gap-2">
            <Badge color={generation.reused ? "default" : generation.rejected.length > 0 ? "amber" : "green"}>
              {generation.reused ? "Already saved" : generation.rejected.length > 0 ? "Partial success" : "Completed"}
            </Badge>
            <span>
              {generation.workflows} workflows · {generation.supportedWorkflows} mapped · {generation.findings} findings · {generation.improvements} improvements
            </span>
          </div>
          {generation.rejected.length > 0 ? (
            <ul className="mt-2 list-disc space-y-1 pl-5 text-fg-muted">
              {generation.rejected.map((item, index) => (
                <li key={`${item.kind}-${index}`}><span className="text-fg">{item.title}</span> ({item.kind}): {item.reason}</li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      {generateError ? (
        <div role="alert" className="rounded-[0.5rem] border border-destructive/30 bg-destructive-soft px-4 py-3 text-[12px] leading-relaxed text-destructive">
          <p className="font-medium">The workflow audit did not complete.</p>
          <p className="mt-1">{generateError}</p>
          <p className="mt-1 text-destructive/80">Nothing partial was saved. No workflow is invented when AI is unavailable.</p>
        </div>
      ) : null}

      {loadingCompany ? (
        <Card className="space-y-3 p-5"><Skeleton className="h-4 w-40" /><Skeleton className="h-4 w-72" /></Card>
      ) : companyError ? (
        <EmptyState title="Couldn't load the workspace" description={companyError} />
      ) : !activeCompany ? (
        <EmptyState title="No active company yet" description="Add a company first — workflow audits are recorded per company." action={<Link href="/companies/onboarding"><Button>Add a company</Button></Link>} />
      ) : audits.loading ? (
        <Card className="space-y-3 p-5"><Skeleton className="h-5 w-56" /><Skeleton className="h-4 w-full" /><Skeleton className="h-4 w-2/3" /></Card>
      ) : audits.error ? (
        <EmptyState title="Couldn't load workflow audits" description={audits.error} />
      ) : auditList.length === 0 ? (
        <EmptyState
          title="No workflow audit yet"
          description="Run an audit to map this company's operating workflows from its existing evidence and diagnosis, then inspect bottlenecks and prioritised improvements."
          action={<Button variant="primary" onClick={() => void runAudit(false)} disabled={generating}><Sparkles className="h-4 w-4" aria-hidden="true" /> Run workflow audit</Button>}
        />
      ) : (
        <>
          <div className="flex flex-col gap-3 border-b border-line pb-4 sm:flex-row sm:items-end sm:justify-between">
            <div className="sm:w-80">
              <Select
                label="Audit history"
                value={selectedAuditId}
                onChange={setSelectedOverride}
                options={auditList.map((audit) => ({
                  value: audit.id,
                  label: `${formatTimestamp(audit.createdAt)} · ${humanLabel(audit.status)}`,
                }))}
              />
            </div>
            <p className="meta">
              {auditList.length} audit{auditList.length === 1 ? "" : "s"} retained · newest first
            </p>
          </div>

          {detail.loading ? (
            <Card className="space-y-3 p-5"><Skeleton className="h-5 w-64" /><Skeleton className="h-4 w-full" /><Skeleton className="h-4 w-3/4" /></Card>
          ) : detail.error ? (
            <EmptyState title="Couldn't load the audit" description={detail.error} />
          ) : detail.data ? (
            <>
              <Card className="p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusBadge status={detail.data.audit.status} />
                      {detail.data.audit.model ? <span className="meta">Model: {detail.data.audit.model}</span> : null}
                      <span className="meta">{formatTimestamp(detail.data.audit.createdAt)}</span>
                    </div>
                    <p className="mt-2 max-w-3xl text-sm leading-relaxed text-fg">{detail.data.audit.summary}</p>
                    {detail.data.audit.status === "partially_completed" ? (
                      <p className="mt-2 inline-flex items-center gap-1.5 text-[11px] text-amber-500">
                        <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" /> Some AI items were rejected by validation; only grounded results are shown.
                      </p>
                    ) : null}
                  </div>
                </div>
                <dl className="mt-5 grid grid-cols-2 gap-5 border-t border-line pt-4 sm:grid-cols-3 lg:grid-cols-6">
                  <Metric label="Workflows" value={detail.data.audit.counts.workflows} />
                  <Metric label="Mapped" value={detail.data.audit.counts.supportedWorkflows} detail="supported or inferred" />
                  <Metric label="Steps" value={detail.data.audit.counts.steps} />
                  <Metric label="Findings" value={detail.data.audit.counts.findings} />
                  <Metric label="Improvements" value={detail.data.audit.counts.improvements} />
                  <Metric label="Automation candidates" value={detail.data.audit.counts.automationOpportunities} />
                </dl>
              </Card>

              <section className="space-y-3">
                <div className="flex flex-wrap items-end justify-between gap-3">
                  <div>
                    <h2 className="font-display text-xl text-fg">Workflow inventory</h2>
                    <p className="mt-1 text-xs text-fg-muted">Every area has an explicit status. Expand a workflow to inspect its ordered steps, owners, tools and handoffs.</p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <div className="w-44"><Select value={workflowStatusFilter} onChange={setWorkflowStatusFilter} options={WORKFLOW_STATUSES.map((status) => ({ value: status, label: humanLabel(status) }))} placeholder="All statuses" aria-label="Filter workflows by status" /></div>
                    <div className="w-52"><Select value={categoryFilter} onChange={setCategoryFilter} options={categoryOptions} placeholder="All categories" aria-label="Filter workflows by category" /></div>
                  </div>
                </div>
                {filteredWorkflows.length === 0 ? (
                  <EmptyState title="No workflows match those filters" description="Try a different status or category." />
                ) : (
                  <div className="space-y-3">
                    {filteredWorkflows.map((workflow) => (
                      <WorkflowCard
                        key={workflow.id}
                        workflow={workflow}
                        evidenceById={evidenceById}
                        expanded={expandedWorkflowId === workflow.id}
                        onToggle={() => setExpandedWorkflowId(expandedWorkflowId === workflow.id ? null : workflow.id)}
                      />
                    ))}
                  </div>
                )}
              </section>

              <section className="space-y-3">
                <div className="flex flex-wrap items-end justify-between gap-3">
                  <div>
                    <h2 className="font-display text-xl text-fg">Prioritised recommendations</h2>
                    <p className="mt-1 text-xs text-fg-muted">Sorted by deterministic priority. Open a finding for evidence, confidence, limits and improvement options.</p>
                  </div>
                  <div className="w-44"><Select value={findingStatusFilter} onChange={setFindingStatusFilter} options={FINDING_STATUSES.map((status) => ({ value: status, label: humanLabel(status) }))} placeholder="All finding statuses" aria-label="Filter findings by status" /></div>
                </div>
                {filteredFindings.length === 0 ? (
                  <EmptyState title="No grounded findings" description="The audit did not produce a finding that could be traced to evidence for this filter." />
                ) : (
                  <div className="space-y-3">
                    {filteredFindings.map((finding) => (
                      <FindingCard
                        key={finding.id}
                        finding={finding}
                        workflowName={workflowNames.get(finding.workflowId) ?? "Workflow"}
                        onOpen={() => openFinding(finding)}
                      />
                    ))}
                  </div>
                )}
              </section>
            </>
          ) : null}
        </>
      )}

      <Dialog open={confirmRegenerate} onClose={() => setConfirmRegenerate(false)} title="Regenerate workflow audit" description="A new audit snapshot is created; earlier audits are kept. Identical inputs reuse the saved audit instead of calling AI again.">
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirmRegenerate(false)} disabled={generating}>Cancel</Button>
          <Button variant="primary" onClick={() => void runAudit(true)} disabled={generating}>{generating ? "Auditing…" : "Regenerate"}</Button>
        </div>
      </Dialog>

      {findingDetail ? (
        <Dialog open onClose={() => setFindingDetail(null)} title={humanLabel(findingDetail.category)} description={workflowNames.get(findingDetail.workflowId) ?? "Workflow finding"} className="max-w-3xl">
          <div className="space-y-6">
            <div className="flex flex-wrap items-center gap-2">
              <Badge color="default">Priority {findingDetail.priorityScore}</Badge>
              <FindingStatusBadge status={findingDetail.status} />
              <span className="meta">Impact {findingDetail.impact}/5 · Urgency {findingDetail.urgency}/5 · Frequency {findingDetail.frequencyScale}/5 · Effort {findingDetail.effort}/5 · Validate in {findingDetail.timeToValidateDays}d</span>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {(findingDetail.executionTaskCount ?? 0) > 0 ? (
                <Link href="/execution" className="inline-flex items-center gap-1 text-[11px] font-medium text-fg-muted transition-colors hover:text-accent">
                  {findingDetail.executionTaskCount} execution task{(findingDetail.executionTaskCount ?? 0) === 1 ? "" : "s"}
                  {findingDetail.openExecutionTaskCount ? ` · ${findingDetail.openExecutionTaskCount} open` : ""}
                  <ChevronRight className="h-3 w-3" aria-hidden="true" />
                </Link>
              ) : (
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => void convertSource("workflow_finding", findingDetail.id)}
                  disabled={convertingSource !== null}
                >
                  {convertingSource === `workflow_finding:${findingDetail.id}` ? "Creating…" : "Create execution task"}
                </Button>
              )}
            </div>

            <div className="space-y-4">
              <div><p className="eyebrow">Problem</p><p className="mt-1 text-sm leading-relaxed text-fg">{findingDetail.problem}</p></div>
              <div><p className="eyebrow">Business impact</p><p className="mt-1 text-sm leading-relaxed text-fg">{findingDetail.businessImpact || "Not recorded."}</p></div>
              <div className="grid gap-4 sm:grid-cols-2">
                <div><p className="eyebrow">Affected stakeholders</p><p className="mt-1 text-sm text-fg">{findingDetail.affectedStakeholders.join(", ") || "Not recorded"}</p></div>
                <div><p className="eyebrow">Affected step</p><p className="mt-1 text-sm text-fg">{String((findingDetail.metadata?.stepName as string) ?? "") || "Not tied to one step"}</p></div>
              </div>
              <div><p className="eyebrow">Root-cause hypothesis</p><p className="mt-1 text-sm leading-relaxed text-fg">{findingDetail.rootCauseHypothesis || "Not recorded."}</p></div>
              <div className="grid gap-4 sm:grid-cols-2">
                <div><p className="eyebrow">Confidence</p><p className="mt-1 text-sm text-fg">{Math.round(findingDetail.confidence * 100)}%</p><p className="mt-1 text-[11px] leading-relaxed text-fg-muted">{findingDetail.confidenceBasis}</p></div>
                <div><p className="eyebrow">Evidence limitations</p><p className="mt-1 text-[12px] leading-relaxed text-fg-muted">{findingDetail.evidenceLimitations || "None recorded."}</p></div>
              </div>
              <div><p className="eyebrow">Validation method</p><p className="mt-1 text-sm leading-relaxed text-fg">{findingDetail.validationMethod || "Not recorded."}</p></div>
              <div><p className="eyebrow">Dependencies</p><p className="mt-1 text-sm text-fg">{findingDetail.dependencies.join(", ") || "None recorded"}</p></div>
            </div>

            <div className="border-t border-line pt-5">
              <h4 className="eyebrow">Improvement and automation options</h4>
              <div className="mt-3 space-y-3">
                {findingDetail.improvements.length === 0 ? <p className="text-sm text-fg-muted">No improvement recorded.</p> : findingDetail.improvements.map((improvement) => (
                  <article key={improvement.id} className="rounded-[0.5rem] border border-line p-3.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge color="blue">{humanLabel(improvement.improvementType)}</Badge>
                      <Badge color={improvement.benefitBasis === "measured" ? "green" : "default"}>{humanLabel(improvement.benefitBasis)} benefit</Badge>
                      {improvement.automationOpportunity ? <Badge color="amber">Automation</Badge> : null}
                      {improvement.requiresApproval ? <Badge color="red">Human approval</Badge> : null}
                      <span className="meta ml-auto">Effort {improvement.effort}/5</span>
                    </div>
                    <p className="mt-2 text-[13px] leading-relaxed text-fg">{improvement.description}</p>
                    <p className="mt-1.5 text-[12px] leading-relaxed text-fg-muted">Expected benefit: {improvement.expectedBenefit || "Not stated."}</p>
                    <dl className="mt-2 grid gap-2 text-[11px] sm:grid-cols-2">
                      <div><dt className="text-fg-subtle">Required tools</dt><dd className="text-fg-muted">{improvement.requiredTools.join(", ") || "None"}</dd></div>
                      <div><dt className="text-fg-subtle">Dependencies</dt><dd className="text-fg-muted">{improvement.dependencies.join(", ") || "None"}</dd></div>
                      <div><dt className="text-fg-subtle">Risks</dt><dd className="text-fg-muted">{improvement.risks.join(", ") || "None"}</dd></div>
                      <div><dt className="text-fg-subtle">Success measure</dt><dd className="text-fg-muted">{improvement.successMeasure || "Not recorded"}</dd></div>
                    </dl>
                    <div className="mt-2 border-t border-line pt-2">
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => void convertSource("workflow_improvement", improvement.id)}
                        disabled={convertingSource !== null}
                      >
                        {convertingSource === `workflow_improvement:${improvement.id}` ? "Creating…" : "Convert to execution task"}
                      </Button>
                    </div>
                  </article>
                ))}
              </div>
            </div>

            {findingDetail.priorityBreakdown ? (
              <div className="border-t border-line pt-5">
                <h4 className="eyebrow">Why this priority</h4>
                <div className="mt-2 overflow-x-auto">
                  <table className="w-full text-left text-[12px]">
                    <thead><tr className="border-b border-line text-fg-subtle"><th className="py-1.5 pr-3 font-medium">Factor</th><th className="py-1.5 pr-3 font-medium">Recorded</th><th className="py-1.5 pr-3 text-right font-medium">Normalised</th><th className="py-1.5 pr-3 text-right font-medium">Weight</th><th className="py-1.5 text-right font-medium">Points</th></tr></thead>
                    <tbody>
                      {findingDetail.priorityBreakdown.factors.map((factor) => (
                        <tr key={factor.label} className="border-b border-line/60">
                          <td className="py-1.5 pr-3 text-fg">{factor.label}</td>
                          <td className="py-1.5 pr-3 text-fg-muted">{factor.raw}</td>
                          <td className="py-1.5 pr-3 text-right tabular-nums text-fg-muted">{factor.normalised.toFixed(3)}</td>
                          <td className="py-1.5 pr-3 text-right tabular-nums text-fg-muted">{factor.weight}</td>
                          <td className="py-1.5 text-right tabular-nums text-fg">{factor.points.toFixed(2)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="mt-2 text-[11px] leading-relaxed text-fg-subtle">{findingDetail.priorityBreakdown.formula}. {findingDetail.priorityBreakdown.notes}</p>
              </div>
            ) : null}

            <div className="border-t border-line pt-5">
              <h4 className="eyebrow">Evidence</h4>
              <div className="mt-2"><EvidenceList ids={findingDetail.evidenceIds} evidenceById={evidenceById} /></div>
            </div>

            <div className="border-t border-line pt-5">
              <h4 className="eyebrow">Finding status</h4>
              <div className="mt-2 flex flex-col gap-2 sm:flex-row">
                <div className="sm:w-48"><Select value={findingStatusDraft} onChange={setFindingStatusDraft} options={FINDING_STATUSES.map((status) => ({ value: status, label: humanLabel(status) }))} aria-label="Finding status" /></div>
                <Button variant="secondary" onClick={() => void saveFindingStatus()} disabled={updatingFinding}>{updatingFinding ? "Saving…" : "Update status"}</Button>
              </div>
            </div>

            <div className="flex items-center justify-between gap-2 border-t border-line pt-5">
              <Link href="/experiments" className="inline-flex items-center gap-1 text-xs font-medium text-fg-muted transition-colors hover:text-accent">
                Experiments <ChevronRight className="h-3 w-3" aria-hidden="true" />
              </Link>
              <Button variant="secondary" onClick={() => setFindingDetail(null)}>Close</Button>
            </div>
          </div>
        </Dialog>
      ) : null}
    </div>
  );
}
