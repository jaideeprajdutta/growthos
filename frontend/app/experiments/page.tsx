"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowUpRight, Pencil, Plus, Scale, Trash2 } from "lucide-react";
import { useActiveCompany } from "@/hooks/use-active-company";
import { useApi } from "@/hooks/use-api";
import { useMediaQuery } from "@/hooks/use-media-query";
import { growthosApi } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/layout/page-header";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusBadge } from "@/components/shared/status-badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useToast } from "@/components/ui/toast";
import { ExperimentFormDialog } from "@/components/growth/experiment-form-dialog";
import { formatDate } from "@/lib/utils";
import type { Experiment, GrowthStrategy, Opportunity } from "@/types";

export default function ExperimentsPage() {
  const { company: activeCompany, loading: loadingCompany, error: companyError } = useActiveCompany();
  const companyId = activeCompany?.id ?? "";
  const [listKey, setListKey] = useState(0);
  const { data: experiments, loading, error } = useApi<Experiment[]>(
    companyId ? () => growthosApi.listExperiments(companyId) : null,
    `experiments-${companyId}-${listKey}`
  );
  const opportunities = useApi<Opportunity[]>(
    companyId ? () => growthosApi.listOpportunities(companyId) : null,
    `experiment-list-opportunities-${companyId}`
  );
  const strategies = useApi<GrowthStrategy[]>(
    companyId ? () => growthosApi.listStrategies(companyId) : null,
    `experiment-list-strategies-${companyId}`
  );
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editing, setEditing] = useState<Experiment | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [compareOpen, setCompareOpen] = useState(false);
  const [compareIds, setCompareIds] = useState<string[]>([]);
  const toast = useToast();
  const isWide = useMediaQuery("(min-width: 1024px)");

  const opportunityTitles = new Map((opportunities.data ?? []).map((item) => [item.id, item.title]));
  const strategyTitles = new Map((strategies.data ?? []).map((item) => [item.id, item.title]));
  const experimentList = experiments ?? [];
  const running = experimentList.filter((experiment) => experiment.status === "running").length;
  const completed = experimentList.filter((experiment) => experiment.status === "completed").length;
  const compared = experimentList.filter((experiment) => compareIds.includes(experiment.id));

  function toggleCompare(id: string, checked: boolean) {
    setCompareIds((current) => {
      if (!checked) return current.filter((item) => item !== id);
      if (current.includes(id) || current.length >= 3) return current;
      return [...current, id];
    });
  }

  const comparisonRows: { label: string; value: (experiment: Experiment) => string }[] = [
    { label: "Status", value: (experiment) => experiment.status },
    { label: "Strategy", value: (experiment) => (experiment.strategyId ? strategyTitles.get(experiment.strategyId) ?? "Linked" : "—") },
    { label: "Priority", value: (experiment) => String(experiment.priorityScore ?? "—") },
    { label: "Hypothesis", value: (experiment) => experiment.hypothesis },
    { label: "Primary metric", value: (experiment) => experiment.design?.primaryMetric || experiment.successMetric || "—" },
    { label: "Guardrails", value: (experiment) => experiment.guardrailMetrics.join(", ") || "—" },
    { label: "Effort / cost", value: (experiment) => (experiment.design ? `${experiment.design.effortLevel}/5 · ${experiment.design.costLevel}/5` : "—") },
    { label: "Time to learn", value: (experiment) => (experiment.design?.timeToLearnDays ? `${experiment.design.timeToLearnDays} days` : "—") },
    { label: "Duration", value: (experiment) => (experiment.design?.durationDays ? `${experiment.design.durationDays} days` : "—") },
    { label: "Baseline (recorded only)", value: (experiment) => experiment.baseline || "Not recorded" },
    { label: "Success criteria", value: (experiment) => experiment.design?.successCriteria || "—" },
    { label: "Failure criteria", value: (experiment) => experiment.design?.failureCriteria || "—" },
  ];

  async function deleteExperiment(experimentId: string) {
    setDeleting(true);
    try {
      await growthosApi.deleteExperiment(companyId, experimentId);
      toast.success("Experiment deleted");
      setConfirmDeleteId(null);
      setListKey((key) => key + 1);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to delete the experiment.");
    } finally {
      setDeleting(false);
    }
  }

  const openCreate = () => {
    setEditing(null);
    setDialogOpen(true);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Stage 03 · Experiment"
        title="Experiments"
        description="Plan, approve, run and learn from measurable experiments linked to real opportunities and diagnoses."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="secondary" onClick={() => setCompareOpen(true)} disabled={experimentList.length < 2}>
              <Scale className="h-4 w-4" aria-hidden="true" /> Compare
            </Button>
            <Button variant="primary" onClick={openCreate}>
              <Plus className="h-4 w-4" aria-hidden="true" /> Add experiment
            </Button>
          </div>
        }
      />

      {!loadingCompany && !companyError && activeCompany && !loading && !error ? (
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-line pb-4">
          <p className="meta"><span className="text-fg">{experimentList.length}</span> total</p>
          <p className="meta"><span className="text-fg">{running}</span> running</p>
          <p className="meta"><span className="text-fg">{completed}</span> completed</p>
          <p className="meta ml-auto">Manual work · outcomes recorded by the team</p>
        </div>
      ) : null}

      {loadingCompany ? (
        <Card className="space-y-3 p-5"><Skeleton className="h-4 w-40" /><Skeleton className="h-4 w-64" /></Card>
      ) : companyError ? (
        <EmptyState title="Couldn't load the workspace" description={companyError} />
      ) : !activeCompany ? (
        <EmptyState title="No active company yet" description="Add a company first — experiments are recorded per company." action={<Link href="/companies/onboarding"><Button>Add a company</Button></Link>} />
      ) : loading ? (
        <Card className="space-y-3 p-5">
          {[1, 2, 3].map((index) => (
            <div key={index} className="flex items-center gap-4">
              <div className="h-4 w-1/4 rounded bg-line/70" />
              <div className="h-4 w-24 rounded bg-line/70" />
              <div className="ml-auto h-4 w-16 rounded bg-line/70" />
            </div>
          ))}
        </Card>
      ) : error ? (
        <EmptyState title="Couldn't load the experiments" description={error} />
      ) : experimentList.length === 0 ? (
        <EmptyState
          title="No experiments yet"
          description="Add an experiment to define a hypothesis, audience, intervention, success metric and guardrails."
          action={<Button variant="primary" onClick={openCreate}><Plus className="h-4 w-4" aria-hidden="true" /> Add experiment</Button>}
        />
      ) : (
        <>
        {isWide ? (
        <Card className="overflow-hidden">
          <div className="scroll-x">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Experiment</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Opportunity</TableHead>
                  <TableHead className="hidden xl:table-cell">Strategy</TableHead>
                  <TableHead className="hidden xl:table-cell">Owner</TableHead>
                  <TableHead className="hidden lg:table-cell">Success metric</TableHead>
                  <TableHead className="hidden xl:table-cell">Period</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {experimentList.map((experiment) => (
                  <TableRow key={experiment.id}>
                    <TableCell className="max-w-xs">
                      <Link
                        href={`/experiments/${experiment.id}`}
                        aria-label={`Open ${experiment.name}`}
                        className="font-medium text-fg transition-colors hover:text-accent"
                      >
                        {experiment.name}
                      </Link>
                      <p className="mt-0.5 line-clamp-1 text-xs text-fg-muted">{experiment.hypothesis}</p>
                    </TableCell>
                    <TableCell><StatusBadge status={experiment.status} /></TableCell>
                    <TableCell className="max-w-[12rem] truncate text-fg-muted">
                      {experiment.opportunityId ? opportunityTitles.get(experiment.opportunityId) ?? "Linked opportunity" : "—"}
                    </TableCell>
                    <TableCell className="hidden max-w-[12rem] truncate text-fg-muted xl:table-cell">
                      {experiment.strategyId ? strategyTitles.get(experiment.strategyId) ?? "Linked strategy" : "—"}
                    </TableCell>
                    <TableCell className="hidden text-fg-muted xl:table-cell">{experiment.owner || "—"}</TableCell>
                    <TableCell className="hidden max-w-xs truncate text-fg-muted lg:table-cell">{experiment.successMetric || "—"}</TableCell>
                    <TableCell className="hidden whitespace-nowrap text-[11px] text-fg-subtle xl:table-cell">
                      {formatDate(experiment.startDate)} → {formatDate(experiment.endDate)}
                    </TableCell>
                    <TableCell>
                      <div className="flex items-center justify-end gap-0.5">
                        <Link
                          href={`/experiments/${experiment.id}`}
                          aria-label={`View ${experiment.name}`}
                          className="rounded-md p-1.5 text-fg-subtle transition-colors hover:bg-bg-muted hover:text-fg"
                        >
                          <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
                        </Link>
                        <button
                          type="button"
                          aria-label={`Edit ${experiment.name}`}
                          onClick={() => { setEditing(experiment); setDialogOpen(true); }}
                          className="rounded-md p-1.5 text-fg-subtle transition-colors hover:bg-bg-muted hover:text-fg"
                        >
                          <Pencil className="h-4 w-4" aria-hidden="true" />
                        </button>
                        <button
                          type="button"
                          aria-label={`Delete ${experiment.name}`}
                          onClick={() => setConfirmDeleteId(experiment.id)}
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
        </Card>
        ) : (
        <div className="space-y-3">
          {experimentList.map((experiment) => (
            <article
              key={experiment.id}
              className="rounded-[var(--radius-card)] border border-line bg-bg-raised p-4"
            >
              <div className="flex items-start justify-between gap-3">
                <Link
                  href={`/experiments/${experiment.id}`}
                  className="text-[14px] font-semibold leading-snug text-fg"
                >
                  {experiment.name}
                </Link>
                <StatusBadge status={experiment.status} className="shrink-0" />
              </div>
              <p className="mt-2 line-clamp-3 text-[12px] leading-relaxed text-fg-muted">{experiment.hypothesis}</p>
              <dl className="mt-3 space-y-1.5 border-t border-line pt-3 text-[11px] text-fg-subtle">
                <div className="flex items-baseline justify-between gap-3">
                  <dt className="shrink-0">Opportunity</dt>
                  <dd className="min-w-0 truncate text-right text-fg-muted">
                    {experiment.opportunityId ? opportunityTitles.get(experiment.opportunityId) ?? "Linked" : "—"}
                  </dd>
                </div>
                <div className="flex items-baseline justify-between gap-3">
                  <dt className="shrink-0">Strategy</dt>
                  <dd className="min-w-0 truncate text-right text-fg-muted">
                    {experiment.strategyId ? strategyTitles.get(experiment.strategyId) ?? "Linked" : "—"}
                  </dd>
                </div>
                <div className="flex items-baseline justify-between gap-3">
                  <dt className="shrink-0">Success metric</dt>
                  <dd className="min-w-0 truncate text-right text-fg-muted">{experiment.successMetric || "—"}</dd>
                </div>
                <div className="flex items-baseline justify-between gap-3">
                  <dt className="shrink-0">Owner</dt>
                  <dd className="text-right text-fg-muted">{experiment.owner || "—"}</dd>
                </div>
              </dl>
              <div className="mt-3 flex items-center justify-between gap-2 border-t border-line pt-2.5">
                <span className="text-[10px] uppercase tracking-[0.1em] text-fg-subtle">
                  {formatDate(experiment.startDate)} → {formatDate(experiment.endDate)}
                </span>
                <div className="flex items-center gap-0.5">
                  <Link
                    href={`/experiments/${experiment.id}`}
                    aria-label={`Open ${experiment.name}`}
                    className="flex h-9 w-9 items-center justify-center rounded-[0.3rem] text-fg-subtle transition-colors hover:bg-bg-muted hover:text-fg"
                  >
                    <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
                  </Link>
                  <button
                    type="button"
                    aria-label={`Edit ${experiment.name}`}
                    onClick={() => { setEditing(experiment); setDialogOpen(true); }}
                    className="flex h-9 w-9 items-center justify-center rounded-[0.3rem] text-fg-subtle transition-colors hover:bg-bg-muted hover:text-fg"
                  >
                    <Pencil className="h-4 w-4" aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    aria-label={`Delete ${experiment.name}`}
                    onClick={() => setConfirmDeleteId(experiment.id)}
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

      <ExperimentFormDialog
        open={dialogOpen}
        onClose={() => setDialogOpen(false)}
        companyId={companyId}
        experiment={editing}
        onSaved={() => setListKey((key) => key + 1)}
      />

      <Dialog
        open={compareOpen}
        onClose={() => setCompareOpen(false)}
        title="Compare experiments"
        description="Pick two or three experiments. Comparison uses only recorded fields; a missing baseline stays visibly missing."
        className="max-w-3xl"
      >
        <div className="space-y-4">
          <div className="grid gap-2 sm:grid-cols-2">
            {experimentList.map((experiment) => (
              <Checkbox
                key={experiment.id}
                label={`${experiment.name} (${experiment.status})`}
                checked={compareIds.includes(experiment.id)}
                onChange={(checked) => toggleCompare(experiment.id, checked)}
                disabled={!compareIds.includes(experiment.id) && compareIds.length >= 3}
              />
            ))}
          </div>
          {compared.length < 2 ? (
            <p className="text-sm text-fg-muted">Select at least two experiments to compare.</p>
          ) : (
            <div className="thin-scroll overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Field</TableHead>
                    {compared.map((experiment) => (
                      <TableHead key={experiment.id}>{experiment.name}</TableHead>
                    ))}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {comparisonRows.map((row) => (
                    <TableRow key={row.label}>
                      <TableCell className="whitespace-nowrap align-top font-mono text-[10px] uppercase tracking-[0.08em] text-fg-subtle">
                        {row.label}
                      </TableCell>
                      {compared.map((experiment) => (
                        <TableCell key={experiment.id} className="max-w-[16rem] align-top text-[12px] leading-relaxed text-fg">
                          {row.value(experiment)}
                        </TableCell>
                      ))}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
          <div className="flex justify-end border-t border-line pt-4">
            <Button variant="secondary" onClick={() => setCompareOpen(false)}>Close</Button>
          </div>
        </div>
      </Dialog>

      <Dialog open={Boolean(confirmDeleteId)} onClose={() => setConfirmDeleteId(null)} title="Delete experiment" description={`Delete ${experiments?.find((item) => item.id === confirmDeleteId)?.name ?? "this experiment"} and its tasks, measurements and review? This cannot be undone.`}>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirmDeleteId(null)} disabled={deleting}>Cancel</Button>
          <Button variant="destructive" onClick={() => void deleteExperiment(confirmDeleteId!)} disabled={deleting}>{deleting ? "Deleting…" : "Delete"}</Button>
        </div>
      </Dialog>
    </div>
  );
}
