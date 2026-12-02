"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowUpRight, Pencil, Plus, Trash2 } from "lucide-react";
import { useActiveCompany } from "@/hooks/use-active-company";
import { useApi } from "@/hooks/use-api";
import { growthosApi } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/layout/page-header";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusBadge } from "@/components/shared/status-badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useToast } from "@/components/ui/toast";
import { ExperimentFormDialog } from "@/components/growth/experiment-form-dialog";
import { formatDate } from "@/lib/utils";
import type { Experiment, Opportunity } from "@/types";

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
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editing, setEditing] = useState<Experiment | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const toast = useToast();

  const opportunityTitles = new Map((opportunities.data ?? []).map((item) => [item.id, item.title]));
  const experimentList = experiments ?? [];
  const running = experimentList.filter((experiment) => experiment.status === "running").length;
  const completed = experimentList.filter((experiment) => experiment.status === "completed").length;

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
        eyebrow="Stage 04 · Experiment"
        title="Experiments"
        description="Plan, approve, run and learn from measurable experiments linked to real opportunities and diagnoses."
        actions={
          <Button variant="primary" onClick={openCreate}>
            <Plus className="h-4 w-4" aria-hidden="true" /> Add experiment
          </Button>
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
        <Card className="overflow-hidden">
          <div className="thin-scroll overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Experiment</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Opportunity</TableHead>
                  <TableHead>Owner</TableHead>
                  <TableHead>Success metric</TableHead>
                  <TableHead>Period</TableHead>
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
                    <TableCell className="text-fg-muted">{experiment.owner || "—"}</TableCell>
                    <TableCell className="max-w-xs truncate text-fg-muted">{experiment.successMetric || "—"}</TableCell>
                    <TableCell className="whitespace-nowrap font-mono text-[11px] text-fg-subtle">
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
      )}

      <ExperimentFormDialog
        open={dialogOpen}
        onClose={() => setDialogOpen(false)}
        companyId={companyId}
        experiment={editing}
        onSaved={() => setListKey((key) => key + 1)}
      />

      <Dialog open={Boolean(confirmDeleteId)} onClose={() => setConfirmDeleteId(null)} title="Delete experiment" description={`Delete ${experiments?.find((item) => item.id === confirmDeleteId)?.name ?? "this experiment"} and its tasks, measurements and review? This cannot be undone.`}>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirmDeleteId(null)} disabled={deleting}>Cancel</Button>
          <Button variant="destructive" onClick={() => void deleteExperiment(confirmDeleteId!)} disabled={deleting}>{deleting ? "Deleting…" : "Delete"}</Button>
        </div>
      </Dialog>
    </div>
  );
}
