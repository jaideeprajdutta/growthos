"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowUpRight, Eye, Pencil, Plus, Search, Sparkles, Trash2 } from "lucide-react";
import { useActiveCompany } from "@/hooks/use-active-company";
import { useApi } from "@/hooks/use-api";
import { useMediaQuery } from "@/hooks/use-media-query";
import { ApiError, growthosApi } from "@/lib/api";
import { opportunitySchema } from "@/lib/validation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/layout/page-header";
import { Select } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { StatusBadge } from "@/components/shared/status-badge";
import { EvidenceViewer } from "@/components/shared/evidence-viewer";
import { StrategyWorkbench } from "@/components/growth/strategy-workbench";
import { useToast } from "@/components/ui/toast";
import { OPPORTUNITY_STATUSES } from "@/lib/validation";
import { humanLabel } from "@/lib/utils";
import type { Evidence, Opportunity, OpportunityCreate, OpportunityDetail, OpportunityStatus, OpportunityUpdate } from "@/types";

const OPPORTUNITY_STATUS_LABELS: Record<string, string> = {
  proposed: "Proposed",
  prioritized: "Prioritized",
  selected: "Selected",
  in_progress: "In progress",
  completed: "Completed",
  rejected: "Rejected",
  discovered: "Discovered",
  reviewing: "Reviewing",
  approved: "Approved",
  experimenting: "Experimenting",
  implemented: "Implemented",
  archived: "Archived",
  deferred: "Deferred",
  invalid: "Invalid — needs review",
};

const OPPORTUNITY_STATUS_FILTERS = [
  { value: "", label: "All statuses" },
  ...OPPORTUNITY_STATUSES.map((status) => ({ value: status, label: OPPORTUNITY_STATUS_LABELS[status] ?? status })),
];

const DEFAULT_DIALOG_VALUES = {
  title: "",
  description: "",
  supportingEvidence: "",
  expectedImpact: "",
  confidence: 50,
  effort: 5,
  risk: "",
  priorityScore: null as number | null,
  status: "proposed" as const,
  recommendedNextAction: "",
};

function useOpportunityForm() {
  const form = useForm({
    resolver: zodResolver(opportunitySchema),
    mode: "onChange",
    defaultValues: DEFAULT_DIALOG_VALUES,
  });
  return form;
}

export default function OpportunitiesPage() {
  const { company: activeCompany, loading: loadingCompany, error: companyError } = useActiveCompany();
  const companyId = activeCompany?.id ?? "";
  const [listKey, setListKey] = useState(0);
  const { data: opportunities, loading, error } = useApi<Opportunity[]>(companyId ? () => growthosApi.listOpportunities(companyId) : null, `opportunities-${companyId}-${listKey}`);
  const [generating, setGenerating] = useState(false);
  const [generateError, setGenerateError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editing, setEditing] = useState<Opportunity | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const toast = useToast();
  const isWide = useMediaQuery("(min-width: 1024px)");

  const [detail, setDetail] = useState<OpportunityDetail | null>(null);
  const [statusDraft, setStatusDraft] = useState<OpportunityStatus>("proposed");
  const [updating, setUpdating] = useState(false);
  const [creatingExperimentId, setCreatingExperimentId] = useState<string | null>(null);
  const [experimentError, setExperimentError] = useState<string | null>(null);
  const evidence = useApi<Evidence[]>(detail ? () => growthosApi.listEvidence(companyId) : null, detail ? `opp-evidence-${companyId}-${detail.opportunity.id}` : `opp-evidence-${companyId}`);

  async function openDetail(opportunityId: string) {
    try {
      const loaded = await growthosApi.getOpportunityDetail(companyId, opportunityId);
      setDetail(loaded);
      setStatusDraft(loaded.opportunity.status);
      setExperimentError(null);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load the opportunity.");
    }
  }

  async function updateStatus() {
    if (!detail || updating) return;
    setUpdating(true);
    try {
      await growthosApi.updateOpportunityStatus(companyId, detail.opportunity.id, statusDraft);
      toast.success(`Status updated to ${statusDraft}.`);
      const reloaded = await growthosApi.getOpportunityDetail(companyId, detail.opportunity.id);
      setDetail(reloaded);
      setListKey((key) => key + 1);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to update the status.");
    } finally {
      setUpdating(false);
    }
  }

  async function createExperimentFor(opportunityId: string) {
    if (creatingExperimentId) return;
    setCreatingExperimentId(opportunityId);
    setExperimentError(null);
    try {
      await growthosApi.createExperimentForOpportunity(companyId, opportunityId);
      toast.success("Experiment created — linked to the opportunity.");
      const reloaded = await growthosApi.getOpportunityDetail(companyId, opportunityId);
      setDetail(reloaded);
    } catch (err) {
      const message = err instanceof ApiError && err.status === 409
        ? "An experiment already exists for this opportunity."
        : err instanceof Error
          ? err.message.replace(/^\d+:\s*/, "")
          : "Failed to create the experiment.";
      setExperimentError(message);
      toast.error(message);
    } finally {
      setCreatingExperimentId(null);
    }
  }

  async function generateOpportunitiesNow() {
    if (!companyId || generating) return;
    setGenerating(true);
    setGenerateError(null);
    try {
      const generated = await growthosApi.generateOpportunities(companyId);
      toast.success(`Generated ${generated.length} opportunity${generated.length === 1 ? "" : "ies"}.`);
      setListKey((key) => key + 1);
    } catch (err) {
      setGenerateError(err instanceof Error ? err.message : "Failed to generate opportunities.");
    } finally {
      setGenerating(false);
    }
  }

  const form = useOpportunityForm();
  const submittingNow = submitting;

  async function saveOpportunity(values: Record<string, unknown>) {
    setSubmitting(true);
    try {
      if (editing) {
        const payload = { ...values } as Record<string, unknown>;
        // An unchanged priority is derived by the server from confidence, effort and status.
        if (payload.priorityScore === editing.priorityScore) delete payload.priorityScore;
        await growthosApi.updateOpportunity(companyId, editing.id, payload as unknown as OpportunityUpdate);
        toast.success("Opportunity updated");
      } else {
        await growthosApi.createOpportunity(companyId, values as unknown as OpportunityCreate);
        toast.success("Opportunity created");
      }
      setListKey((key) => key + 1);
      setDialogOpen(false);
      setEditing(null);
      form.reset(DEFAULT_DIALOG_VALUES);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to save the opportunity.");
    } finally {
      setSubmitting(false);
    }
  }

  async function deleteOpportunity(opportunityId: string) {
    setDeleting(true);
    try {
      await growthosApi.deleteOpportunity(companyId, opportunityId);
      toast.success("Opportunity deleted");
      setListKey((key) => key + 1);
      setConfirmDeleteId(null);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to delete the opportunity.");
    } finally {
      setDeleting(false);
    }
  }

  const filtered = (opportunities ?? []).filter((opportunity) => {
    if (statusFilter && opportunity.status !== statusFilter) return false;
    if (!search) return true;
    return opportunity.title.toLowerCase().includes(search.toLowerCase()) || (opportunity.description ?? "").toLowerCase().includes(search.toLowerCase());
  });

  const priorityValue = (opportunity: Opportunity) => opportunity.priorityScore ?? -1;
  const sorted = [...filtered].sort((a, b) => priorityValue(b) - priorityValue(a));

  const openCreate = () => {
    setEditing(null);
    setDialogOpen(true);
    form.reset(DEFAULT_DIALOG_VALUES);
  };

  const openEdit = (opportunity: Opportunity) => {
    setEditing(opportunity);
    setDialogOpen(true);
    form.reset({
      title: opportunity.title,
      description: opportunity.description,
      supportingEvidence: opportunity.supportingEvidence,
      expectedImpact: opportunity.expectedImpact,
      confidence: opportunity.confidence,
      effort: opportunity.effort,
      risk: opportunity.risk,
      priorityScore: opportunity.priorityScore,
      status: opportunity.status,
      recommendedNextAction: opportunity.recommendedNextAction,
    });
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Stage 03 · Prioritise"
        title="Opportunities"
        description="Growth opportunities identified for the active company — their supporting evidence, expected impact and priority."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="secondary" onClick={() => void generateOpportunitiesNow()} disabled={generating || !companyId}>
              <Sparkles className="h-4 w-4" aria-hidden="true" />
              {generating ? "Generating…" : "Generate opportunities"}
            </Button>
            <Button variant="primary" onClick={openCreate}>
              <Plus className="h-4 w-4" aria-hidden="true" />
              Record opportunity
            </Button>
          </div>
        }
      />

      {companyId ? <StrategyWorkbench companyId={companyId} /> : null}

      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line pb-4">
        <p className="max-w-2xl text-xs leading-relaxed text-fg-muted">
          Generated opportunities use AI analysis; until an AI provider is configured this returns a clear error.
        </p>
        {generateError ? <p role="alert" className="text-sm text-destructive">Could not generate opportunities: {generateError}</p> : <span className="meta">Manual evidence · no inferred results</span>}
      </div>

      {loadingCompany ? (
        <Card className="space-y-3 p-5">
          <div className="grid gap-3 sm:grid-cols-2"><div className="h-4 w-36 rounded bg-line/70" /><div className="h-4 w-48 rounded bg-line/70" /></div>
          <div className="h-8 w-full rounded bg-line/70" />
        </Card>
      ) : companyError ? (
        <EmptyState title="Couldn't load the workspace" description={companyError} />
      ) : !activeCompany ? (
        <EmptyState title="No active company yet" description="Add a company first — opportunities are recorded per company." action={<Link href="/companies/onboarding"><Button>Add a company</Button></Link>} />
      ) : loading ? (
        <Card className="space-y-3 p-5">
          {[1, 2, 3].map((index) => (
            <div key={index} className="flex items-center gap-4">
              <div className="h-4 w-1/3 rounded bg-line/70" />
              <div className="h-4 w-20 rounded bg-line/70" />
              <div className="ml-auto h-4 w-16 rounded bg-line/70" />
            </div>
          ))}
        </Card>
      ) : error ? (
        <EmptyState title="Couldn't load opportunities" description={error} />
      ) : opportunities?.length === 0 ? (
        <EmptyState
          title="No opportunities yet"
          description="Record your first growth opportunity: title, description, supporting evidence, expected impact, confidence and effort."
          action={<Button variant="primary" onClick={openCreate}><Plus className="h-4 w-4" aria-hidden="true" /> Record opportunity</Button>}
        />
      ) : (
        <>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
            <Input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search opportunities…"
              aria-label="Search opportunities"
              className="sm:max-w-xs"
              startIcon={<Search className="h-4 w-4" />}
            />
            <div className="sm:w-52">
              <Select value={statusFilter} onChange={setStatusFilter} options={OPPORTUNITY_STATUS_FILTERS} aria-label="Filter by status" placeholder="All statuses" />
            </div>
            <p className="meta sm:ml-auto">
              {sorted.length} of {opportunities?.length ?? 0} shown
            </p>
          </div>

          {sorted.length === 0 ? (
            <EmptyState title="No opportunities match your filters" description="Try a different search or clear the status filter." />
          ) : (
            <>
            {isWide ? (
            <Card className="overflow-hidden">
              <div className="scroll-x">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Title</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead className="text-right">Confidence</TableHead>
                      <TableHead className="hidden text-right 2xl:table-cell">Effort</TableHead>
                      <TableHead className="text-right">Priority</TableHead>
                      <TableHead className="hidden xl:table-cell">Learning</TableHead>
                      <TableHead className="hidden 2xl:table-cell">Recommended action</TableHead>
                      <TableHead className="text-right">Actions</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {sorted.map((opportunity) => (
                      <TableRow key={opportunity.id}>
                        <TableCell className="max-w-[13rem] xl:max-w-[16rem]">
                          <button
                            type="button"
                            onClick={() => void openDetail(opportunity.id)}
                            className="block max-w-full truncate text-left font-medium text-fg transition-colors hover:text-accent"
                          >
                            {opportunity.title}
                          </button>
                        </TableCell>
                        <TableCell><StatusBadge status={opportunity.status} /></TableCell>
                        <TableCell className="text-right font-mono text-xs tabular-nums text-fg">{opportunity.confidence}%</TableCell>
                        <TableCell className="hidden text-right font-mono text-xs tabular-nums text-fg 2xl:table-cell">{opportunity.effort}</TableCell>
                        <TableCell className="text-right font-mono text-xs tabular-nums text-fg">{opportunity.priorityScore ?? "—"}</TableCell>
                        <TableCell className="hidden xl:table-cell">{opportunity.lastLearningOutcome ? <StatusBadge status={opportunity.lastLearningOutcome} /> : <span className="text-fg-subtle">—</span>}</TableCell>
                        <TableCell className="hidden max-w-[14rem] truncate text-fg-muted 2xl:table-cell">{opportunity.recommendedNextAction || "—"}</TableCell>
                        <TableCell>
                          <div className="flex items-center justify-end gap-0.5">
                            <button type="button" aria-label={`View ${opportunity.title}`} onClick={() => void openDetail(opportunity.id)} className="rounded-md p-1.5 text-fg-subtle transition-colors hover:bg-bg-muted hover:text-fg">
                              <Eye className="h-4 w-4" aria-hidden="true" />
                            </button>
                            <button type="button" aria-label={`Edit ${opportunity.title}`} onClick={() => openEdit(opportunity)} className="flex h-8 w-8 items-center justify-center rounded-[0.3rem] text-fg-subtle transition-colors hover:bg-bg-muted hover:text-fg">
                              <Pencil className="h-4 w-4" aria-hidden="true" />
                            </button>
                            <button type="button" aria-label={`Delete ${opportunity.title}`} onClick={() => setConfirmDeleteId(opportunity.id)} className="rounded-md p-1.5 text-fg-subtle transition-colors hover:bg-destructive-soft hover:text-destructive">
                              <Trash2 className="h-4 w-4" aria-hidden="true" />
                            </button>
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </Card>
            ) : (
            <div className="space-y-3">
              {sorted.map((opportunity) => (
                <article
                  key={opportunity.id}
                  className="rounded-[var(--radius-card)] border border-line bg-bg-raised p-4"
                >
                  <div className="flex items-start justify-between gap-3">
                    <button
                      type="button"
                      onClick={() => void openDetail(opportunity.id)}
                      className="text-left text-[14px] font-semibold leading-snug text-fg"
                    >
                      {opportunity.title}
                    </button>
                    <StatusBadge status={opportunity.status} className="shrink-0" />
                  </div>
                  {opportunity.description ? (
                    <p className="mt-2 line-clamp-2 text-[12px] leading-relaxed text-fg-muted">
                      {opportunity.description}
                    </p>
                  ) : null}
                  <dl className="mt-3 grid grid-cols-3 gap-2 border-t border-line pt-3">
                    <div>
                      <dt className="eyebrow">Confidence</dt>
                      <dd className="mt-1 font-display text-[1.5rem] leading-none text-fg data">
                        {opportunity.confidence}%
                      </dd>
                    </div>
                    <div>
                      <dt className="eyebrow">Effort</dt>
                      <dd className="mt-1 font-display text-[1.5rem] leading-none text-fg data">{opportunity.effort}</dd>
                    </div>
                    <div>
                      <dt className="eyebrow">Priority</dt>
                      <dd className="mt-1 font-display text-[1.5rem] leading-none text-fg data">
                        {opportunity.priorityScore ?? "—"}
                      </dd>
                    </div>
                  </dl>
                  {opportunity.recommendedNextAction ? (
                    <p className="mt-3 text-[11px] leading-relaxed text-fg-subtle">
                      Next: {opportunity.recommendedNextAction}
                    </p>
                  ) : null}
                  <div className="mt-3 flex items-center justify-between gap-2 border-t border-line pt-2.5">
                    {opportunity.lastLearningOutcome ? (
                      <StatusBadge status={opportunity.lastLearningOutcome} />
                    ) : (
                      <span className="meta">No learning yet</span>
                    )}
                    <div className="flex items-center gap-0.5">
                      <button
                        type="button"
                        aria-label={`View ${opportunity.title}`}
                        onClick={() => void openDetail(opportunity.id)}
                        className="flex h-9 w-9 items-center justify-center rounded-[0.3rem] text-fg-subtle transition-colors hover:bg-bg-muted hover:text-fg"
                      >
                        <Eye className="h-4 w-4" aria-hidden="true" />
                      </button>
                      <button
                        type="button"
                        aria-label={`Edit ${opportunity.title}`}
                        onClick={() => openEdit(opportunity)}
                        className="flex h-9 w-9 items-center justify-center rounded-[0.3rem] text-fg-subtle transition-colors hover:bg-bg-muted hover:text-fg"
                      >
                        <Pencil className="h-4 w-4" aria-hidden="true" />
                      </button>
                      <button
                        type="button"
                        aria-label={`Delete ${opportunity.title}`}
                        onClick={() => setConfirmDeleteId(opportunity.id)}
                        className="flex h-9 w-9 items-center justify-center rounded-[0.3rem] text-fg-subtle transition-colors hover:bg-destructive-soft hover:text-destructive"
                      >
                        <Trash2 className="h-4 w-4" aria-hidden="true" />
                      </button>
                    </div>
                  </div>
                </article>
              ))}
            </div>
            )}
            </>
          )}
        </>
      )}

      <Dialog open={dialogOpen} onClose={() => setDialogOpen(false)} title={editing ? `Edit opportunity` : "Record a new opportunity"} className="max-w-2xl">
        <div className="space-y-5">
          <div className="space-y-4">
            <p className="eyebrow">The opportunity</p>
            <Input label="Title" {...form.register("title")} error={form.formState.errors.title?.message} />
            <Input label="Description" {...form.register("description")} />
            <Input label="Supporting evidence" placeholder="E.g. traffic data, survey results, docs" {...form.register("supportingEvidence")} />
            <Input label="Expected impact" {...form.register("expectedImpact")} />
            <Input label="Risk" {...form.register("risk")} />
          </div>

          <div className="space-y-4 border-t border-line pt-5">
            <p className="eyebrow">Scoring</p>
            <div className="grid gap-4 sm:grid-cols-3">
              <Input type="number" label="Confidence (0–100)" {...form.register("confidence", { valueAsNumber: true })} error={form.formState.errors.confidence?.message} />
              <Input type="number" label="Effort (1–10)" {...form.register("effort", { valueAsNumber: true })} error={form.formState.errors.effort?.message} />
              <Input type="number" label="Priority (0–100, optional)" {...form.register("priorityScore", { valueAsNumber: true, setValueAs: (value: unknown) => (value === "" ? null : value as number) })} />
            </div>
          </div>

          <div className="space-y-4 border-t border-line pt-5">
            <p className="eyebrow">Workflow</p>
            <Select label="Status" value={form.watch("status") ?? "proposed"} onChange={(value) => form.setValue("status", value as (typeof OPPORTUNITY_STATUSES)[number])} options={OPPORTUNITY_STATUSES.map((status) => ({ value: status, label: OPPORTUNITY_STATUS_LABELS[status] ?? status }))} error={form.formState.errors.status?.message} />
            <Input label="Recommended next action" {...form.register("recommendedNextAction")} />
          </div>

          <div className="flex justify-end gap-2 border-t border-line pt-5">
            <Button variant="secondary" onClick={() => setDialogOpen(false)} disabled={submittingNow}>Cancel</Button>
            <Button variant="primary" onClick={() => void form.handleSubmit((values) => void saveOpportunity(values as unknown as Record<string, unknown>))()} disabled={submittingNow}>
              {submittingNow ? "Saving…" : editing ? "Update opportunity" : "Record opportunity"}
            </Button>
          </div>
        </div>
      </Dialog>

      {detail && (
        <Dialog open onClose={() => setDetail(null)} title={detail.opportunity.title} className="max-w-2xl">
          <div className="space-y-6">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge status={detail.opportunity.status} />
                <span className="meta">Confidence {detail.opportunity.confidence}% · Effort {detail.opportunity.effort} · Priority {detail.opportunity.priorityScore ?? "—"}</span>
              </div>
              <p className="mt-3 text-sm leading-relaxed text-fg">{detail.opportunity.description}</p>
              <p className="mt-2 text-xs leading-relaxed text-fg-muted">Recommended: {detail.opportunity.recommendedNextAction || "—"}</p>
              {detail.opportunity.lastLearningOutcome ? (
                <div className="mt-4 border-l-2 border-accent/40 pl-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="eyebrow">Learning feedback</p>
                    <StatusBadge status={detail.opportunity.lastLearningOutcome} />
                    {detail.opportunity.outcomeAdjustment !== null ? (
                      <span className="meta">Priority adjustment {detail.opportunity.outcomeAdjustment > 0 ? "+" : ""}{detail.opportunity.outcomeAdjustment}</span>
                    ) : null}
                  </div>
                  <p className="mt-1.5 text-sm leading-relaxed text-fg">{detail.opportunity.lastLearningSummary || humanLabel(detail.opportunity.lastLearningOutcome)}</p>
                </div>
              ) : null}
            </div>

            <div className="space-y-2 border-t border-line pt-5">
              <h4 className="eyebrow">Linked experiments</h4>
              {detail.experiments.length === 0 ? (
                <p className="text-sm text-fg-muted">No experiments yet.</p>
              ) : (
                <div className="thin-scroll overflow-x-auto">
                  <Table>
                    <TableHeader><TableRow><TableHead>Experiment</TableHead><TableHead>Status</TableHead></TableRow></TableHeader>
                    <TableBody>
                      {detail.experiments.map((experiment) => (
                        <TableRow key={experiment.id}>
                          <TableCell className="max-w-sm truncate font-medium text-fg">{experiment.hypothesis}</TableCell>
                          <TableCell><StatusBadge status={experiment.status} /></TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}
              <Button variant="primary" size="sm" disabled={creatingExperimentId === detail.opportunity.id} onClick={() => void createExperimentFor(detail.opportunity.id)}>
                {creatingExperimentId === detail.opportunity.id ? "Creating…" : "Create experiment"}
              </Button>
              {experimentError ? <p role="alert" className="text-sm text-destructive">{experimentError}</p> : null}
            </div>

            <div className="space-y-2 border-t border-line pt-5">
              <h4 className="eyebrow">Status transition</h4>
              <div className="flex flex-col gap-2 sm:flex-row">
                <div className="flex-1">
                  <Select value={statusDraft} onChange={(value) => setStatusDraft(value as OpportunityStatus)} options={OPPORTUNITY_STATUSES.map((status) => ({ value: status, label: OPPORTUNITY_STATUS_LABELS[status] ?? status }))} aria-label="New opportunity status" />
                </div>
                <Button variant="secondary" disabled={updating} onClick={() => void updateStatus()}>Update status</Button>
              </div>
            </div>

            <div className="border-t border-line pt-5">
              <EvidenceViewer evidence={(evidence.data ?? []).filter((item) => detail.evidenceIds.includes(item.id))} />
            </div>

            <div className="flex items-center justify-between gap-2 border-t border-line pt-5">
              {detail.experiments.length > 0 ? (
                <Link href="/experiments" className="inline-flex items-center gap-1 text-xs font-medium text-fg-muted transition-colors hover:text-accent">
                  All experiments <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
                </Link>
              ) : <span />}
              <Button variant="secondary" onClick={() => setDetail(null)}>Close</Button>
            </div>
          </div>
        </Dialog>
      )}

      <Dialog open={Boolean(confirmDeleteId)} onClose={() => setConfirmDeleteId(null)} title="Delete opportunity" description={`Delete ${opportunities?.find((o) => o.id === confirmDeleteId)?.title ?? "this opportunity"}? This cannot be undone.`}>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirmDeleteId(null)} disabled={deleting}>Cancel</Button>
          <Button variant="destructive" onClick={() => void deleteOpportunity(confirmDeleteId!)} disabled={deleting}>{deleting ? "Deleting…" : "Delete"}</Button>
        </div>
      </Dialog>
    </div>
  );
}
