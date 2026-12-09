"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowUpRight, Plus, RefreshCw, Sparkles, Trash2 } from "lucide-react";
import { useApi } from "@/hooks/use-api";
import { ApiError, growthosApi } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusBadge } from "@/components/shared/status-badge";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { formatTimestamp } from "@/lib/utils";
import type {
  DiagnosticFinding,
  GrowthLever,
  GrowthStrategy,
  StrategyDetail,
  StrategyGenerationResult,
  StrategyStatus,
} from "@/types";

const GROWTH_LEVERS: { value: GrowthLever; label: string }[] = [
  { value: "icp_segments", label: "ICP & segments" },
  { value: "positioning", label: "Positioning" },
  { value: "acquisition", label: "Acquisition" },
  { value: "conversion", label: "Conversion" },
  { value: "activation", label: "Activation" },
  { value: "retention", label: "Retention" },
  { value: "monetization", label: "Monetization" },
  { value: "expansion", label: "Expansion" },
  { value: "sales_gtm", label: "Sales & GTM" },
  { value: "growth_operations", label: "Growth operations" },
];

const STRATEGY_STATUSES: StrategyStatus[] = ["proposed", "active", "validated", "archived"];

const EMPTY_FORM = {
  title: "",
  objective: "",
  targetSegment: "",
  growthMechanism: "",
  growthLever: "growth_operations" as GrowthLever,
  supportingDiagnosis: "",
  expectedImpact: "",
  diagnosticFindingId: "",
  impact: 3,
  confidence: 0.5,
  urgency: 3,
  effort: 3,
  cost: 3,
  timeToLearnDays: 30,
  assumptions: "",
  dependencies: "",
  risks: "",
};

function lines(value: string): string[] {
  return value
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message.replace(/^\d+:\s*/, "") || fallback;
  return error instanceof Error ? error.message : fallback;
}

function leverLabel(value: string): string {
  return GROWTH_LEVERS.find((lever) => lever.value === value)?.label ?? value.replace(/_/g, " ");
}

function DesignRow({ label, value }: { label: string; value: string | number | null | undefined }) {
  if (value === null || value === undefined || value === "") return null;
  return (
    <div className="min-w-0 space-y-0.5">
      <dt className="font-mono text-[10px] uppercase tracking-[0.08em] text-fg-subtle">{label}</dt>
      <dd className="text-[12px] leading-relaxed text-fg">{value}</dd>
    </div>
  );
}

export function StrategyWorkbench({ companyId }: { companyId: string }) {
  const toast = useToast();
  const [refreshKey, setRefreshKey] = useState(0);
  const strategies = useApi<GrowthStrategy[]>(
    companyId ? () => growthosApi.listStrategies(companyId) : null,
    `strategies-${companyId}-${refreshKey}`
  );
  const findings = useApi<DiagnosticFinding[]>(
    companyId ? () => growthosApi.listDiagnosticFindings(companyId) : null,
    `strategy-findings-${companyId}`
  );
  const [generating, setGenerating] = useState(false);
  const [generation, setGeneration] = useState<StrategyGenerationResult | null>(null);
  const [generateError, setGenerateError] = useState<string | null>(null);
  const [confirmRegenerate, setConfirmRegenerate] = useState(false);

  const [detail, setDetail] = useState<StrategyDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [statusDraft, setStatusDraft] = useState<StrategyStatus>("proposed");
  const [statusNote, setStatusNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [experimentError, setExperimentError] = useState<string | null>(null);
  const [converting, setConverting] = useState(false);

  const [createOpen, setCreateOpen] = useState(false);
  const [form, setForm] = useState(EMPTY_FORM);
  const [creating, setCreating] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState<GrowthStrategy | null>(null);

  const refresh = () => setRefreshKey((key) => key + 1);

  async function generate(force: boolean) {
    if (!companyId || generating) return;
    setGenerating(true);
    setGenerateError(null);
    setGeneration(null);
    try {
      const result = await growthosApi.generateStrategies(companyId, force);
      setGeneration(result);
      refresh();
      if (result.status === "partial") {
        toast.success("Strategies generated with some items rejected.");
      } else if (result.status === "reused") {
        toast.info("No new strategies: the recent set is already saved.");
      } else {
        toast.success(
          `Generated ${result.created + result.updated} strateg${result.created + result.updated === 1 ? "y" : "ies"} and ${result.experimentsCreated + result.experimentsUpdated} experiment${result.experimentsCreated + result.experimentsUpdated === 1 ? "" : "s"}.`
        );
      }
    } catch (error) {
      setGenerateError(errorMessage(error, "Strategy generation failed."));
    } finally {
      setGenerating(false);
      setConfirmRegenerate(false);
    }
  }

  async function openDetail(strategyId: string) {
    setDetailLoading(true);
    setExperimentError(null);
    try {
      const loaded = await growthosApi.getStrategyDetail(companyId, strategyId);
      setDetail(loaded);
      setStatusDraft(loaded.strategy.status);
      setStatusNote("");
    } catch (error) {
      toast.error(errorMessage(error, "Could not load the strategy."));
    } finally {
      setDetailLoading(false);
    }
  }

  async function reloadDetail(strategyId: string) {
    const loaded = await growthosApi.getStrategyDetail(companyId, strategyId);
    setDetail(loaded);
    setStatusDraft(loaded.strategy.status);
  }

  async function saveStatus() {
    if (!detail || busy) return;
    setBusy(true);
    try {
      await growthosApi.updateStrategy(companyId, detail.strategy.id, {
        status: statusDraft,
        note: statusNote || undefined,
      });
      await reloadDetail(detail.strategy.id);
      refresh();
      setStatusNote("");
      toast.success("Strategy status updated.");
    } catch (error) {
      toast.error(errorMessage(error, "Could not update the strategy."));
    } finally {
      setBusy(false);
    }
  }

  async function createExperiment() {
    if (!detail || busy) return;
    setBusy(true);
    setExperimentError(null);
    try {
      await growthosApi.createExperimentForStrategy(companyId, detail.strategy.id);
      await reloadDetail(detail.strategy.id);
      refresh();
      toast.success("Experiment created and linked to the strategy.");
    } catch (error) {
      setExperimentError(errorMessage(error, "Could not create the experiment."));
    } finally {
      setBusy(false);
    }
  }

  async function createExecutionTask() {
    if (!detail || converting) return;
    setConverting(true);
    try {
      const result = await growthosApi.createExecutionTaskFromSource(companyId, {
        sourceType: "strategy",
        sourceId: detail.strategy.id,
      });
      toast.success(
        result.created
          ? "Execution work item created from the strategy."
          : "An execution work item already exists for this strategy."
      );
      await reloadDetail(detail.strategy.id);
      refresh();
    } catch (error) {
      toast.error(errorMessage(error, "Could not create the execution work item."));
    } finally {
      setConverting(false);
    }
  }

  async function deleteStrategy(strategy: GrowthStrategy) {
    if (busy) return;
    setBusy(true);
    try {
      await growthosApi.deleteStrategy(companyId, strategy.id);
      setConfirmDelete(null);
      setDetail(null);
      refresh();
      toast.success("Strategy deleted. Its experiments were kept and detached.");
    } catch (error) {
      toast.error(errorMessage(error, "Could not delete the strategy."));
    } finally {
      setBusy(false);
    }
  }

  async function createStrategy() {
    if (!companyId || creating) return;
    if (!form.title.trim()) return;
    setCreating(true);
    try {
      await growthosApi.createStrategy(companyId, {
        title: form.title.trim(),
        objective: form.objective.trim(),
        targetSegment: form.targetSegment.trim(),
        growthMechanism: form.growthMechanism.trim(),
        growthLever: form.growthLever,
        supportingDiagnosis: form.supportingDiagnosis.trim(),
        expectedImpact: form.expectedImpact.trim(),
        diagnosticFindingId: form.diagnosticFindingId || null,
        impact: Number(form.impact),
        confidence: Number(form.confidence),
        urgency: Number(form.urgency),
        effort: Number(form.effort),
        cost: Number(form.cost),
        timeToLearnDays: Number(form.timeToLearnDays),
        assumptions: lines(form.assumptions),
        dependencies: lines(form.dependencies),
        risks: lines(form.risks),
      });
      setCreateOpen(false);
      setForm(EMPTY_FORM);
      refresh();
      toast.success("Strategy recorded.");
    } catch (error) {
      toast.error(errorMessage(error, "Could not record the strategy."));
    } finally {
      setCreating(false);
    }
  }

  const list = strategies.data ?? [];
  const findingOptions = (findings.data ?? []).map((finding) => ({
    value: finding.id,
    label: `${finding.dimension.replace(/_/g, " ")} · ${(finding.problemStatement ?? finding.description ?? finding.id).slice(0, 90)}`,
  }));

  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-4 sm:px-6">
        <div>
          <p className="eyebrow">Stage 03 · Strategy</p>
          <h2 className="mt-1 font-display text-xl leading-tight text-fg">Growth strategies</h2>
          <p className="mt-1 max-w-2xl text-xs leading-relaxed text-fg-muted">
            Strategies answer the latest diagnosis, cite its evidence and carry concrete experiments. Priority is
            computed deterministically from impact, confidence, urgency, effort, time to learn, cost and dependencies.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {list.length > 0 ? (
            <Button variant="secondary" size="sm" onClick={() => setConfirmRegenerate(true)} disabled={generating}>
              <RefreshCw className="h-4 w-4" aria-hidden="true" /> Regenerate
            </Button>
          ) : null}
          <Button variant="secondary" size="sm" onClick={() => void generate(false)} disabled={generating || !companyId}>
            <Sparkles className="h-4 w-4" aria-hidden="true" /> {generating ? "Generating…" : "Generate strategies"}
          </Button>
          <Button variant="primary" size="sm" onClick={() => setCreateOpen(true)}>
            <Plus className="h-4 w-4" aria-hidden="true" /> Record strategy
          </Button>
        </div>
      </div>

      <div className="space-y-4 px-5 py-5 sm:px-6">
        {generation ? (
          <div
            className={`rounded-[0.5rem] border px-4 py-3 text-[12px] leading-relaxed ${
              generation.status === "partial"
                ? "border-amber-500/30 bg-amber-500/5 text-fg"
                : "border-line bg-bg-muted/40 text-fg-muted"
            }`}
          >
            <div className="flex flex-wrap items-center gap-2">
              <Badge color={generation.status === "partial" ? "amber" : generation.status === "reused" ? "default" : "green"}>
                {generation.status === "partial" ? "Partial success" : generation.status === "reused" ? "Already saved" : "Completed"}
              </Badge>
              <span>
                {generation.created} new · {generation.updated} updated · {generation.experimentsCreated} experiments
                created · {generation.experimentsUpdated} updated · {generation.skipped} skipped
              </span>
              {generation.model ? <span className="meta ml-auto">Model: {generation.model}</span> : null}
            </div>
            {generation.rejected.length > 0 ? (
              <ul className="mt-2 list-disc space-y-1 pl-5 text-fg-muted">
                {generation.rejected.map((item, index) => (
                  <li key={`${item.kind}-${index}`}>
                    <span className="text-fg">{item.title}</span> ({item.kind}): {item.reason}
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : null}

        {generateError ? (
          <div role="alert" className="rounded-[0.5rem] border border-destructive/30 bg-destructive-soft px-4 py-3 text-[12px] leading-relaxed text-destructive">
            <p className="font-medium">Strategy generation did not complete.</p>
            <p className="mt-1">{generateError}</p>
            <p className="mt-1 text-destructive/80">
              Nothing partial was saved. If the AI provider is not configured, the API returns a clear 503 instead of
              inventing strategies.
            </p>
          </div>
        ) : null}

        {strategies.loading ? (
          <div className="space-y-3">
            {[1, 2, 3].map((index) => (
              <div key={index} className="rounded-[var(--radius-card)] border border-line p-4">
                <Skeleton className="h-4 w-2/5" />
                <Skeleton className="mt-2 h-3 w-4/5" />
                <Skeleton className="mt-2 h-3 w-1/3" />
              </div>
            ))}
          </div>
        ) : strategies.error ? (
          <EmptyState title="Couldn't load strategies" description={strategies.error} />
        ) : list.length === 0 ? (
          <EmptyState
            title="No strategies yet"
            description="Generate strategies from the latest diagnosis, or record one yourself. Generation needs Stage 1 research and a Stage 2 diagnosis for this company."
            action={
              <Button variant="primary" onClick={() => void generate(false)} disabled={generating}>
                <Sparkles className="h-4 w-4" aria-hidden="true" /> Generate strategies
              </Button>
            }
          />
        ) : (
          <ol className="space-y-3">
            {list.map((strategy, index) => (
              <li key={strategy.id}>
                <article className="group rounded-[var(--radius-card)] border border-line bg-bg-raised p-4 transition-colors hover:border-line-strong">
                  <div className="flex items-start gap-4">
                    <div className="flex w-12 shrink-0 flex-col items-center border-r border-line pr-3">
                      <span className="font-display text-2xl leading-none text-fg tabular-nums">{strategy.priorityScore}</span>
                      <span className="mt-1 font-mono text-[9px] uppercase tracking-[0.1em] text-fg-subtle">#{index + 1}</span>
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          onClick={() => void openDetail(strategy.id)}
                          className="min-w-0 truncate text-left text-[14px] font-semibold leading-snug text-fg transition-colors hover:text-accent"
                        >
                          {strategy.title}
                        </button>
                        <StatusBadge status={strategy.status} className="shrink-0" />
                        <Badge>{leverLabel(strategy.growthLever)}</Badge>
                        {strategy.version > 1 ? <span className="meta">v{strategy.version}</span> : null}
                      </div>
                      <p className="mt-1.5 line-clamp-2 text-[12px] leading-relaxed text-fg-muted">{strategy.objective}</p>
                      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-[10px] uppercase tracking-[0.08em] text-fg-subtle">
                        <span>Impact {strategy.impact}/5</span>
                        <span>Confidence {Math.round(strategy.confidence * 100)}%</span>
                        <span>Effort {strategy.effort}/5</span>
                        <span>Learn in {strategy.timeToLearnDays}d</span>
                        <span>{strategy.experimentCount} experiment{strategy.experimentCount === 1 ? "" : "s"}</span>
                        <span>{strategy.executionTaskCount ?? 0} execution task{(strategy.executionTaskCount ?? 0) === 1 ? "" : "s"}</span>
                        <span>{strategy.evidenceIds.length} evidence link{strategy.evidenceIds.length === 1 ? "" : "s"}</span>
                      </div>
                    </div>
                    <div className="flex shrink-0 items-center gap-1">
                      <Button variant="ghost" size="sm" aria-label={`Open ${strategy.title}`} onClick={() => void openDetail(strategy.id)}>
                        <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
                      </Button>
                      <Button variant="ghost" size="sm" aria-label={`Delete ${strategy.title}`} onClick={() => setConfirmDelete(strategy)}>
                        <Trash2 className="h-4 w-4" aria-hidden="true" />
                      </Button>
                    </div>
                  </div>
                </article>
              </li>
            ))}
          </ol>
        )}
        {detailLoading ? <p className="meta">Loading strategy…</p> : null}
      </div>

      <Dialog open={createOpen} onClose={() => setCreateOpen(false)} title="Record a strategy" description="Manual entry, scored deterministically. Leave baseline fields empty unless you have a recorded value." className="max-w-2xl">
        <div className="space-y-4">
          <Input id="strategy-title" label="Title" value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} />
          <Textarea id="strategy-objective" label="Objective" value={form.objective} onChange={(event) => setForm({ ...form, objective: event.target.value })} rows={2} />
          <div className="grid gap-4 sm:grid-cols-2">
            <Input label="Target segment" value={form.targetSegment} onChange={(event) => setForm({ ...form, targetSegment: event.target.value })} />
            <Select
              label="Growth lever"
              value={form.growthLever}
              onChange={(value) => setForm({ ...form, growthLever: value as GrowthLever })}
              options={GROWTH_LEVERS}
            />
          </div>
          <Textarea label="Growth mechanism" value={form.growthMechanism} onChange={(event) => setForm({ ...form, growthMechanism: event.target.value })} rows={2} />
          <Textarea label="Supporting diagnosis" value={form.supportingDiagnosis} onChange={(event) => setForm({ ...form, supportingDiagnosis: event.target.value })} rows={2} />
          <Select
            label="Linked diagnostic finding (optional)"
            value={form.diagnosticFindingId}
            onChange={(value) => setForm({ ...form, diagnosticFindingId: value })}
            options={findingOptions}
            placeholder="No linked finding"
          />
          <Textarea label="Expected impact" value={form.expectedImpact} onChange={(event) => setForm({ ...form, expectedImpact: event.target.value })} rows={2} />
          <div className="grid gap-4 sm:grid-cols-3">
            <Input type="number" min={1} max={5} label="Impact (1–5)" value={form.impact} onChange={(event) => setForm({ ...form, impact: Number(event.target.value) })} />
            <Input type="number" min={0} max={1} step={0.05} label="Confidence (0–1)" value={form.confidence} onChange={(event) => setForm({ ...form, confidence: Number(event.target.value) })} />
            <Input type="number" min={1} max={5} label="Urgency (1–5)" value={form.urgency} onChange={(event) => setForm({ ...form, urgency: Number(event.target.value) })} />
            <Input type="number" min={1} max={5} label="Effort (1–5)" value={form.effort} onChange={(event) => setForm({ ...form, effort: Number(event.target.value) })} />
            <Input type="number" min={1} max={5} label="Cost (1–5)" value={form.cost} onChange={(event) => setForm({ ...form, cost: Number(event.target.value) })} />
            <Input type="number" min={1} max={365} label="Time to learn (days)" value={form.timeToLearnDays} onChange={(event) => setForm({ ...form, timeToLearnDays: Number(event.target.value) })} />
          </div>
          <Textarea label="Assumptions (one per line)" value={form.assumptions} onChange={(event) => setForm({ ...form, assumptions: event.target.value })} rows={2} />
          <Textarea label="Dependencies (one per line)" value={form.dependencies} onChange={(event) => setForm({ ...form, dependencies: event.target.value })} rows={2} />
          <Textarea label="Risks (one per line)" value={form.risks} onChange={(event) => setForm({ ...form, risks: event.target.value })} rows={2} />
          <div className="flex justify-end gap-2 border-t border-line pt-4">
            <Button variant="secondary" onClick={() => setCreateOpen(false)} disabled={creating}>Cancel</Button>
            <Button variant="primary" onClick={() => void createStrategy()} disabled={creating || !form.title.trim()}>
              {creating ? "Saving…" : "Record strategy"}
            </Button>
          </div>
        </div>
      </Dialog>

      <Dialog open={confirmRegenerate} onClose={() => setConfirmRegenerate(false)} title="Regenerate strategies" description="The current version of each strategy is snapshotted first. Matching strategies are updated in place, experiments that are already running or completed are never overwritten, and duplicates are skipped.">
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirmRegenerate(false)} disabled={generating}>Cancel</Button>
          <Button variant="primary" onClick={() => void generate(true)} disabled={generating}>
            {generating ? "Regenerating…" : "Regenerate safely"}
          </Button>
        </div>
      </Dialog>

      <Dialog
        open={Boolean(confirmDelete)}
        onClose={() => setConfirmDelete(null)}
        title="Delete strategy"
        description={`Delete “${confirmDelete?.title ?? "this strategy"}” and its version history? Linked experiments are kept and detached, never deleted.`}
      >
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirmDelete(null)} disabled={busy}>Cancel</Button>
          <Button variant="destructive" onClick={() => confirmDelete && void deleteStrategy(confirmDelete)} disabled={busy}>
            {busy ? "Deleting…" : "Delete strategy"}
          </Button>
        </div>
      </Dialog>

      {detail ? (
        <Dialog open onClose={() => setDetail(null)} title={detail.strategy.title} description={`${leverLabel(detail.strategy.growthLever)} · version ${detail.strategy.version} · ${detail.strategy.source}`} className="max-w-3xl">
          <div className="space-y-6">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge status={detail.strategy.status} />
              <Badge color="default">Priority {detail.strategy.priorityScore}</Badge>
              <span className="meta">
                Impact {detail.strategy.impact}/5 · Confidence {Math.round(detail.strategy.confidence * 100)}% · Urgency{" "}
                {detail.strategy.urgency}/5 · Effort {detail.strategy.effort}/5 · Cost {detail.strategy.cost}/5 · Learn in{" "}
                {detail.strategy.timeToLearnDays}d
              </span>
            </div>

            <div className="space-y-4">
              <div>
                <p className="eyebrow">Objective</p>
                <p className="mt-1 text-sm leading-relaxed text-fg">{detail.strategy.objective || "—"}</p>
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <p className="eyebrow">Target segment</p>
                  <p className="mt-1 text-sm leading-relaxed text-fg">{detail.strategy.targetSegment || "—"}</p>
                </div>
                <div>
                  <p className="eyebrow">Supported by diagnosis</p>
                  <p className="mt-1 text-sm leading-relaxed text-fg">{detail.strategy.supportingDiagnosis || "—"}</p>
                </div>
              </div>
              <div>
                <p className="eyebrow">Growth mechanism</p>
                <p className="mt-1 text-sm leading-relaxed text-fg">{detail.strategy.growthMechanism || "—"}</p>
              </div>
              <div>
                <p className="eyebrow">Expected impact</p>
                <p className="mt-1 text-sm leading-relaxed text-fg">{detail.strategy.expectedImpact || "—"}</p>
              </div>
              <div className="grid gap-4 sm:grid-cols-3">
                {(["assumptions", "dependencies", "risks"] as const).map((key) => (
                  <div key={key}>
                    <p className="eyebrow capitalize">{key}</p>
                    {detail.strategy[key].length === 0 ? (
                      <p className="mt-1 text-sm text-fg-muted">None recorded.</p>
                    ) : (
                      <ul className="mt-1 list-disc space-y-1 pl-4 text-[12px] leading-relaxed text-fg-muted">
                        {detail.strategy[key].map((item) => <li key={item}>{item}</li>)}
                      </ul>
                    )}
                  </div>
                ))}
              </div>
            </div>

            {detail.strategy.priorityBreakdown ? (
              <div className="border-t border-line pt-5">
                <p className="eyebrow">Why this priority</p>
                <div className="mt-2 overflow-x-auto">
                  <table className="w-full text-left text-[12px]">
                    <thead>
                      <tr className="border-b border-line text-fg-subtle">
                        <th className="py-1.5 pr-3 font-medium">Factor</th>
                        <th className="py-1.5 pr-3 font-medium">Recorded</th>
                        <th className="py-1.5 pr-3 text-right font-medium">Normalised</th>
                        <th className="py-1.5 pr-3 text-right font-medium">Weight</th>
                        <th className="py-1.5 text-right font-medium">Points</th>
                      </tr>
                    </thead>
                    <tbody>
                      {detail.strategy.priorityBreakdown.factors.map((factor) => (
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
                <p className="mt-2 text-[11px] leading-relaxed text-fg-subtle">
                  {detail.strategy.priorityBreakdown.formula}. Dependency penalty: −{detail.strategy.priorityBreakdown.dependencyPenalty}{" "}
                  ({detail.strategy.priorityBreakdown.dependencyCount} declared). {detail.strategy.priorityBreakdown.notes}
                </p>
              </div>
            ) : null}

            <div className="border-t border-line pt-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h4 className="eyebrow">Experiments ({detail.experiments.length})</h4>
                <div className="flex flex-wrap items-center gap-2">
                  {(detail.strategy.executionTaskCount ?? 0) > 0 ? (
                    <Link href="/execution" className="inline-flex items-center gap-1 text-[11px] font-medium text-fg-muted transition-colors hover:text-accent">
                      {detail.strategy.executionTaskCount} execution task{(detail.strategy.executionTaskCount ?? 0) === 1 ? "" : "s"}
                      {detail.strategy.openExecutionTaskCount ? ` · ${detail.strategy.openExecutionTaskCount} open` : ""}
                      <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
                    </Link>
                  ) : (
                    <Button variant="secondary" size="sm" onClick={() => void createExecutionTask()} disabled={converting}>
                      {converting ? "Creating…" : "Create execution task"}
                    </Button>
                  )}
                  <Button variant="primary" size="sm" onClick={() => void createExperiment()} disabled={busy}>
                    <Plus className="h-4 w-4" aria-hidden="true" /> Create experiment
                  </Button>
                </div>
              </div>
              {experimentError ? <p role="alert" className="mt-2 text-sm text-destructive">{experimentError}</p> : null}
              {detail.experiments.length === 0 ? (
                <p className="mt-2 text-sm text-fg-muted">No experiments yet. Create one to turn the strategy into a measurable test.</p>
              ) : (
                <div className="mt-3 space-y-3">
                  {detail.experiments.map((experiment) => (
                    <article key={experiment.id} className="rounded-[0.5rem] border border-line p-4">
                      <div className="flex flex-wrap items-center gap-2">
                        <h5 className="text-[13px] font-semibold text-fg">{experiment.name}</h5>
                        <StatusBadge status={experiment.status} />
                        <Badge color="default">Priority {experiment.priorityScore ?? "—"}</Badge>
                        {experiment.design?.durationDays ? <span className="meta">{experiment.design.durationDays}d</span> : null}
                      </div>
                      <p className="mt-1.5 text-[12px] leading-relaxed text-fg-muted">{experiment.hypothesis}</p>
                      <dl className="mt-2 grid gap-2 border-t border-line pt-2 sm:grid-cols-2">
                        <DesignRow label="Primary metric" value={experiment.design?.primaryMetric || experiment.successMetric} />
                        <DesignRow label="Measurement" value={experiment.design?.measurementMethodology} />
                        <DesignRow label="Baseline" value={experiment.baseline || "Not recorded yet"} />
                        <DesignRow label="Baseline guidance" value={experiment.design?.baselineGuidance} />
                        <DesignRow label="Baseline context" value={experiment.design?.baselineContext} />
                        <DesignRow label="Target (not a guarantee)" value={experiment.target} />
                        <DesignRow label="Guardrails" value={(experiment.guardrailMetrics ?? []).join(", ")} />
                        <DesignRow label="Secondary metrics" value={(experiment.design?.secondaryMetrics ?? []).join(", ")} />
                        <DesignRow label="Effort / cost" value={experiment.design ? `${experiment.design.effortLevel}/5 effort · ${experiment.design.costLevel}/5 cost · learn in ${experiment.design.timeToLearnDays}d` : undefined} />
                        <DesignRow label="Dependencies" value={(experiment.design?.dependencies ?? []).join("; ")} />
                        <DesignRow label="Risks" value={(experiment.design?.risks ?? []).join("; ")} />
                        <DesignRow label="Assumptions" value={(experiment.design?.assumptions ?? []).join("; ")} />
                      </dl>
                      {experiment.design ? (
                        <div className="mt-2 grid gap-2 border-t border-line pt-2 text-[11px] leading-relaxed sm:grid-cols-3">
                          <p><span className="text-fg-subtle">Success: </span>{experiment.design.successCriteria || "—"}</p>
                          <p><span className="text-fg-subtle">Failure: </span>{experiment.design.failureCriteria || "—"}</p>
                          <p><span className="text-fg-subtle">Inconclusive: </span>{experiment.design.inconclusiveCriteria || "—"}</p>
                        </div>
                      ) : null}
                      {experiment.design?.reasoning ? (
                        <p className="mt-2 border-l-2 border-accent/40 pl-2 text-[11px] leading-relaxed text-fg-muted">{experiment.design.reasoning}</p>
                      ) : null}
                      <p className="mt-2 font-mono text-[10px] uppercase tracking-[0.08em] text-fg-subtle">
                        {experiment.design?.evidenceIds.length ?? 0} evidence link{(experiment.design?.evidenceIds.length ?? 0) === 1 ? "" : "s"} · {experiment.source}
                      </p>
                    </article>
                  ))}
                </div>
              )}
            </div>

            <div className="border-t border-line pt-5">
              <h4 className="eyebrow">Change status</h4>
              <div className="mt-2 flex flex-col gap-2 sm:flex-row">
                <div className="sm:w-48">
                  <Select
                    value={statusDraft}
                    onChange={(value) => setStatusDraft(value as StrategyStatus)}
                    options={STRATEGY_STATUSES.map((status) => ({ value: status, label: status }))}
                    aria-label="New strategy status"
                  />
                </div>
                <Input value={statusNote} onChange={(event) => setStatusNote(event.target.value)} placeholder="Optional note saved with the version snapshot" aria-label="Status note" />
                <Button variant="secondary" onClick={() => void saveStatus()} disabled={busy}>Update status</Button>
              </div>
            </div>

            <div className="border-t border-line pt-5">
              <h4 className="eyebrow">Version history ({detail.versions.length})</h4>
              {detail.versions.length === 0 ? (
                <p className="mt-2 text-sm text-fg-muted">No earlier versions. Regenerating or editing creates a snapshot first.</p>
              ) : (
                <ol className="mt-2 space-y-2">
                  {detail.versions.map((version) => (
                    <li key={version.id} className="rounded-[0.5rem] border border-line px-3 py-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge color="default">v{version.version}</Badge>
                        <span className="text-[12px] text-fg">{version.changeReason}</span>
                        <span className="meta ml-auto">{formatTimestamp(version.createdAt)}</span>
                      </div>
                      {version.snapshot ? (
                        <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-fg-muted">
                          {String(version.snapshot.objective ?? "")}
                        </p>
                      ) : null}
                    </li>
                  ))}
                </ol>
              )}
            </div>

            <div className="flex items-center justify-between gap-2 border-t border-line pt-5">
              <Link href="/experiments" className="inline-flex items-center gap-1 text-xs font-medium text-fg-muted transition-colors hover:text-accent">
                All experiments <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
              </Link>
              <Button variant="secondary" onClick={() => setDetail(null)}>Close</Button>
            </div>
          </div>
        </Dialog>
      ) : null}
    </Card>
  );
}
