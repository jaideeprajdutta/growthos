"use client";

import { useState } from "react";
import Link from "next/link";
import {
  Archive,
  ArrowUpRight,
  CheckCircle2,
  Clock,
  Database,
  Lightbulb,
  Pencil,
  Plus,
  RefreshCw,
  XCircle,
} from "lucide-react";
import { useActiveCompany } from "@/hooks/use-active-company";
import { useApi } from "@/hooks/use-api";
import { growthosApi } from "@/lib/api";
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
import { MetricChart } from "@/components/analytics/metric-chart";
import { MetricDetailDialog } from "@/components/analytics/metric-detail-dialog";
import { MetricFormDialog } from "@/components/analytics/metric-form-dialog";
import { formatDate, formatNumber, formatPercent, humanLabel } from "@/lib/utils";
import type {
  AnalyticsDashboard,
  ExperimentAnalytics,
  Insight,
  Metric,
  MetricOverviewItem,
} from "@/types";

function isoDate(date: Date): string {
  return date.toISOString().slice(0, 10);
}

const TODAY = new Date();
const DEFAULT_TO = isoDate(TODAY);
const DEFAULT_FROM = isoDate(new Date(TODAY.getTime() - 90 * 86400000));

function toIsoStart(value: string): string | undefined {
  return value ? new Date(`${value}T00:00:00Z`).toISOString() : undefined;
}

function toIsoEnd(value: string): string | undefined {
  return value ? new Date(`${value}T23:59:59Z`).toISOString() : undefined;
}

function SectionHeading({ title, description, action }: { title: string; description?: string; action?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div>
        <h2 className="font-display text-xl leading-tight text-fg">{title}</h2>
        {description ? <p className="mt-1 max-w-3xl text-xs leading-relaxed text-fg-muted">{description}</p> : null}
      </div>
      {action}
    </div>
  );
}

function Stat({ label, value, hint }: { label: string; value: string | number; hint?: string }) {
  return (
    <div>
      <p className="eyebrow">{label}</p>
      <p className="mt-1 font-display text-2xl leading-none text-fg tabular-nums">{value}</p>
      {hint ? <p className="meta mt-1.5">{hint}</p> : null}
    </div>
  );
}

function ClassificationBadge({ value }: { value: string }) {
  const color =
    value === "success" || value === "improved"
      ? "green"
      : value === "failure" || value === "declined"
        ? "red"
        : value === "inconclusive" || value === "mixed" || value === "no_change"
          ? "amber"
          : "default";
  return <Badge color={color}>{humanLabel(value)}</Badge>;
}

function TargetBadge({ value }: { value: string }) {
  if (value === "met") return <Badge color="green">Target met</Badge>;
  if (value === "missed") return <Badge color="red">Target missed</Badge>;
  if (value === "no_target") return <Badge color="default">No target</Badge>;
  return <Badge color="default">No value</Badge>;
}

function MetricCard({ item, selected, onSelect }: { item: MetricOverviewItem; selected: boolean; onSelect: () => void }) {
  return (
    <button
      type="button"
      onClick={onSelect}
      className={`rounded-[var(--radius-card)] border p-4 text-left transition-colors ${selected ? "border-accent/60 bg-accent/5" : "border-line bg-bg-raised hover:border-line-strong"}`}
    >
      <div className="flex items-start justify-between gap-2">
        <span className="min-w-0">
          <span className="block truncate text-[13px] font-semibold text-fg">{item.name}</span>
          <span className="meta">{humanLabel(item.category)} · {item.unit || "no unit"}</span>
        </span>
        <TargetBadge value={item.targetStatus} />
      </div>
      <p className="mt-3 font-display text-[2rem] leading-none text-fg tabular-nums">
        {item.currentValue === null ? "—" : formatNumber(item.currentValue)}
      </p>
      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[10px] uppercase tracking-[0.08em] text-fg-subtle">
        <span>{item.observationCount} obs</span>
        {item.changeInRange !== null ? (
          <span className={item.changeInRange === 0 ? "" : (item.changeInRange > 0) === (item.direction === "increase") ? "text-success" : "text-destructive"}>
            {item.changeInRange > 0 ? "+" : ""}{formatNumber(item.changeInRange)} in range
          </span>
        ) : null}
        {item.targetValue !== null ? <span>target {formatNumber(item.targetValue)}</span> : null}
      </div>
    </button>
  );
}

function InsightCard({ insight }: { insight: Insight }) {
  const Icon =
    insight.kind.includes("failure") || insight.kind.includes("declined")
      ? XCircle
      : insight.kind.includes("success") || insight.kind.includes("improved")
        ? CheckCircle2
        : insight.kind === "execution_delayed"
          ? Clock
          : insight.kind === "measurement_gap"
            ? Database
            : Lightbulb;
  return (
    <article className="rounded-[var(--radius-card)] border border-line bg-bg-raised p-4">
      <div className="flex flex-wrap items-center gap-2">
        <Icon className="h-4 w-4 shrink-0 text-fg-subtle" aria-hidden="true" />
        <h3 className="text-[13px] font-semibold leading-snug text-fg">{insight.title}</h3>
        <Badge color={insight.evidenceType === "measured" ? "green" : insight.evidenceType === "operational" ? "blue" : "default"}>
          {humanLabel(insight.evidenceType)}
        </Badge>
        <span className="meta ml-auto">Confidence {Math.round(insight.confidence * 100)}%</span>
      </div>
      <p className="mt-1.5 text-[12px] leading-relaxed text-fg-muted">{insight.whatChanged}</p>
      {insight.values.length > 0 ? (
        <div className="mt-2 flex flex-wrap gap-2">
          {insight.values.map((value) => (
            <span key={`${value.label}-${value.value}`} className="rounded-[0.3rem] border border-line px-2 py-1 font-mono text-[10px] text-fg-muted">
              {value.label}: <span className="text-fg">{value.value}</span>
            </span>
          ))}
        </div>
      ) : null}
      <p className="mt-2 text-[11px] leading-relaxed text-fg-subtle">
        {insight.periodStart ? `${formatDate(insight.periodStart)} → ${formatDate(insight.periodEnd)} · ` : ""}
        {insight.limitations}
      </p>
      <p className="mt-1.5 text-[11px] leading-relaxed text-fg">
        <span className="text-fg-subtle">Next: </span>{insight.suggestedNextAction}
      </p>
    </article>
  );
}

export default function AnalyticsPage() {
  const toast = useToast();
  const { company, loading, error } = useActiveCompany();
  const companyId = company?.id ?? "";
  const [from, setFrom] = useState(DEFAULT_FROM);
  const [to, setTo] = useState(DEFAULT_TO);
  const [refreshKey, setRefreshKey] = useState(0);
  const dashboard = useApi<AnalyticsDashboard>(
    companyId ? () => growthosApi.getAnalyticsDashboard(companyId, { from: toIsoStart(from), to: toIsoEnd(to) }) : null,
    `analytics-dashboard-${companyId}-${from}-${to}-${refreshKey}`
  );
  const metrics = useApi<Metric[]>(
    companyId ? () => growthosApi.listMetrics(companyId) : null,
    `analytics-metrics-${companyId}-${refreshKey}`
  );

  const [selectedTrendId, setSelectedTrendId] = useState("");
  const [metricDialog, setMetricDialog] = useState<{ open: boolean; metric: Metric | null }>({ open: false, metric: null });
  const [detailMetricId, setDetailMetricId] = useState<string | null>(null);
  const [archiveTarget, setArchiveTarget] = useState<Metric | null>(null);
  const [experimentDetail, setExperimentDetail] = useState<ExperimentAnalytics | null>(null);
  const [snapshotBusy, setSnapshotBusy] = useState<string | null>(null);
  const [archiving, setArchiving] = useState(false);

  const data = dashboard.data;
  const trends = data?.metricTrends ?? [];
  const selectedTrend = trends.find((trend) => trend.metricId === selectedTrendId) ?? trends[0] ?? null;
  const overview = data?.metricOverview ?? [];
  const experiments = data?.experiments ?? [];
  const insights = data?.insights ?? [];
  const metricList = metrics.data ?? [];

  const targetsMet = overview.filter((item) => item.targetStatus === "met").length;
  const targetsMissed = overview.filter((item) => item.targetStatus === "missed").length;
  const missingCount = data?.missingData.length ?? 0;
  const successful = experiments.filter((item) => item.classification === "success").length;
  const failed = experiments.filter((item) => item.classification === "failure").length;
  const inconclusive = experiments.filter((item) => item.classification === "inconclusive").length;

  function refresh() {
    setRefreshKey((value) => value + 1);
  }

  async function archiveMetric() {
    if (!archiveTarget || archiving) return;
    setArchiving(true);
    try {
      await growthosApi.archiveMetric(companyId, archiveTarget.id, archiveTarget.version);
      toast.success("Metric archived. Its observations remain in history.");
      setArchiveTarget(null);
      refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "The metric could not be archived.");
    } finally {
      setArchiving(false);
    }
  }

  async function snapshotOutcome(item: ExperimentAnalytics) {
    if (snapshotBusy) return;
    setSnapshotBusy(item.experimentId);
    try {
      const result = await growthosApi.snapshotExperimentOutcome(companyId, item.experimentId);
      toast.success(result.created ? "Outcome snapshot saved." : "An identical outcome snapshot already exists.");
      refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "The outcome could not be saved.");
    } finally {
      setSnapshotBusy(null);
    }
  }

  if (loading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-40" />
        <Skeleton className="h-28 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }
  if (error) return <EmptyState title="Couldn't load the workspace" description={error} />;
  if (!company) {
    return <EmptyState title="No active company yet" description="Add a company to start measuring performance." action={<Link href="/companies/onboarding"><Button>Add a company</Button></Link>} />;
  }

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Stage 06 · Measure"
        title="Analytics"
        description="Measured outcomes, not activity: company metrics, experiment criteria, execution progress and workflow evidence, all from persisted records."
        actions={
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" onClick={refresh}><RefreshCw className="h-4 w-4" aria-hidden="true" /> Refresh</Button>
            <Button variant="primary" onClick={() => setMetricDialog({ open: true, metric: null })}><Plus className="h-4 w-4" aria-hidden="true" /> Add metric</Button>
          </div>
        }
      />

      <Card className="p-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-end">
          <div className="sm:w-44"><Input type="date" label="From" aria-label="From date" value={from} onChange={(event) => setFrom(event.target.value)} /></div>
          <div className="sm:w-44"><Input type="date" label="To" aria-label="To date" value={to} onChange={(event) => setTo(event.target.value)} /></div>
          <Button variant="ghost" size="sm" onClick={() => { setFrom(DEFAULT_FROM); setTo(DEFAULT_TO); }}>Last 90 days</Button>
          <p className="meta sm:ml-auto">Range applies to metric observations and trends. Current values remain all-time.</p>
        </div>
      </Card>

      {dashboard.loading ? (
        <div className="space-y-3"><Skeleton className="h-6 w-56" /><Skeleton className="h-40 w-full" /><Skeleton className="h-40 w-full" /></div>
      ) : dashboard.error || !data ? (
        <EmptyState title="Couldn't load analytics" description={dashboard.error ?? "Analytics are unavailable for this company."} />
      ) : (
        <>
          <div className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-3 lg:grid-cols-6">
            <div className="bg-bg-raised px-4 py-4"><Stat label="Metrics" value={overview.length} hint={`${overview.filter((item) => item.currentValue !== null).length} with a value`} /></div>
            <div className="bg-bg-raised px-4 py-4"><Stat label="Targets met" value={targetsMet} hint={`${targetsMissed} missed`} /></div>
            <div className="bg-bg-raised px-4 py-4"><Stat label="Experiments" value={experiments.length} hint={`${successful} success · ${failed} failure · ${inconclusive} inconclusive`} /></div>
            <div className="bg-bg-raised px-4 py-4"><Stat label="Execution open" value={data.execution.open} hint={`${data.execution.blocked} blocked · ${data.execution.overdue} overdue`} /></div>
            <div className="bg-bg-raised px-4 py-4"><Stat label="Insights" value={insights.length} hint="Evidence-backed only" /></div>
            <div className="bg-bg-raised px-4 py-4"><Stat label="Measurement gaps" value={missingCount} hint="Missing data, never filled in" /></div>
          </div>

          <section className="space-y-4">
            <SectionHeading
              title="Metric overview"
              description="Each metric is a defined KPI. Targets and baselines appear only when explicitly recorded; a dash means no observation exists."
            />
            {overview.length === 0 ? (
              <EmptyState
                title="No metrics defined"
                description="Define a company metric, then record actual observations. GrowthOS never generates historical values."
                action={<Button variant="primary" onClick={() => setMetricDialog({ open: true, metric: null })}><Plus className="h-4 w-4" aria-hidden="true" /> Add metric</Button>}
              />
            ) : (
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
                {overview.map((item) => (
                  <MetricCard key={item.id} item={item} selected={selectedTrend?.metricId === item.id} onSelect={() => setSelectedTrendId(item.id)} />
                ))}
              </div>
            )}

            {trends.length > 0 ? (
              <Card className="p-5">
                <div className="flex flex-wrap items-end justify-between gap-3">
                  <div>
                    <p className="eyebrow">Metric trend</p>
                    <h3 className="mt-1 font-display text-lg text-fg">{selectedTrend?.name}</h3>
                  </div>
                  <div className="w-60">
                    <Select
                      value={selectedTrend?.metricId ?? ""}
                      onChange={setSelectedTrendId}
                      options={trends.map((trend) => ({ value: trend.metricId, label: trend.name }))}
                      aria-label="Select metric trend"
                    />
                  </div>
                </div>
                <div className="mt-4">
                  {selectedTrend ? (
                    <MetricChart
                      points={selectedTrend.points}
                      unit={selectedTrend.unit}
                      targetValue={selectedTrend.targetValue}
                      baselineValue={selectedTrend.baselineValue}
                      direction={selectedTrend.direction}
                    />
                  ) : null}
                </div>
              </Card>
            ) : null}
          </section>

          <section className="space-y-3">
            <SectionHeading
              title="Metric management"
              description="Definitions, links and status. Archiving keeps every observation in history."
              action={<Button size="sm" variant="secondary" onClick={() => setMetricDialog({ open: true, metric: null })}><Plus className="h-4 w-4" aria-hidden="true" /> Add metric</Button>}
            />
            {metrics.loading ? (
              <Skeleton className="h-28 w-full" />
            ) : metrics.error ? (
              <p className="text-sm text-destructive">{metrics.error}</p>
            ) : metricList.length === 0 ? (
              <p className="text-sm text-fg-muted">No metrics defined yet.</p>
            ) : (
              <Card className="overflow-hidden">
                <div className="thin-scroll overflow-x-auto">
                  <Table>
                    <TableHeader><TableRow><TableHead>Metric</TableHead><TableHead>Category</TableHead><TableHead>Unit</TableHead><TableHead>Current</TableHead><TableHead>Target</TableHead><TableHead>Obs.</TableHead><TableHead>Status</TableHead><TableHead className="text-right">Actions</TableHead></TableRow></TableHeader>
                    <TableBody>
                      {metricList.map((metric) => (
                        <TableRow key={metric.id}>
                          <TableCell className="max-w-[16rem]"><p className="truncate font-medium text-fg">{metric.name}</p><p className="truncate text-[11px] text-fg-muted">{metric.definition || metric.description || "No definition"}</p></TableCell>
                          <TableCell className="whitespace-nowrap text-[11px] text-fg-muted">{humanLabel(metric.category)}</TableCell>
                          <TableCell className="text-[11px] text-fg-muted">{metric.unit || "—"}</TableCell>
                          <TableCell className="font-mono text-[12px] text-fg tabular-nums">{metric.currentValue === null ? "—" : formatNumber(metric.currentValue)}</TableCell>
                          <TableCell className="font-mono text-[12px] text-fg-muted tabular-nums">{metric.targetValue === null ? "—" : formatNumber(metric.targetValue)}</TableCell>
                          <TableCell className="font-mono text-[12px] text-fg-muted tabular-nums">{metric.observationCount}</TableCell>
                          <TableCell><Badge color={metric.status === "active" ? "green" : "default"}>{humanLabel(metric.status)}</Badge></TableCell>
                          <TableCell>
                            <div className="flex justify-end gap-1">
                              <Button size="sm" variant="ghost" aria-label={`View ${metric.name}`} onClick={() => setDetailMetricId(metric.id)}><ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" /></Button>
                              <Button size="sm" variant="ghost" aria-label={`Edit ${metric.name}`} onClick={() => setMetricDialog({ open: true, metric })}><Pencil className="h-3.5 w-3.5" aria-hidden="true" /></Button>
                              {metric.status === "active" ? <Button size="sm" variant="ghost" aria-label={`Archive ${metric.name}`} onClick={() => setArchiveTarget(metric)}><Archive className="h-3.5 w-3.5" aria-hidden="true" /></Button> : null}
                            </div>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              </Card>
            )}
          </section>

          <section className="space-y-3">
            <SectionHeading
              title="Experiment outcomes"
              description="Deterministic criteria checks from recorded numbers. A completed task is never treated as a successful experiment, and no significance is claimed."
            />
            {experiments.length === 0 ? (
              <EmptyState title="No experiments yet" description="Create an experiment in Stage 3 to see its measurement and outcome here." action={<Link href="/experiments"><Button variant="secondary">Go to experiments</Button></Link>} />
            ) : (
              <Card className="overflow-hidden">
                <div className="thin-scroll overflow-x-auto">
                  <Table>
                    <TableHeader><TableRow><TableHead>Experiment</TableHead><TableHead>Classification</TableHead><TableHead>Baseline → observed</TableHead><TableHead>Target</TableHead><TableHead>Confidence</TableHead><TableHead>Tasks</TableHead><TableHead>Execution</TableHead><TableHead>Learning</TableHead><TableHead className="text-right">Outcome</TableHead></TableRow></TableHeader>
                    <TableBody>
                      {experiments.map((item) => (
                        <TableRow key={item.experimentId}>
                          <TableCell className="max-w-[15rem]"><Link href={`/experiments/${item.experimentId}`} className="block truncate font-medium text-fg hover:text-accent">{item.experimentName}</Link><p className="truncate text-[11px] text-fg-muted">{item.primaryMetric || "No primary metric"} · {humanLabel(item.latestDataSource ?? "no source")} · {formatPercent(item.targetAttainmentPct)} attainment</p></TableCell>
                          <TableCell><ClassificationBadge value={item.classification} /></TableCell>
                          <TableCell className="whitespace-nowrap font-mono text-[11px] text-fg tabular-nums">{item.baselineValue === null ? "—" : formatNumber(item.baselineValue)} → {item.observedValue === null ? "—" : formatNumber(item.observedValue)}</TableCell>
                          <TableCell className="font-mono text-[11px] text-fg-muted tabular-nums">{item.targetValue === null ? "not defined" : formatNumber(item.targetValue)}</TableCell>
                          <TableCell className="font-mono text-[11px] text-fg-muted tabular-nums">{Math.round(item.confidence * 100)}%</TableCell>
                          <TableCell className="whitespace-nowrap text-[11px] text-fg-muted">{item.experimentTasksCompleted} / {item.experimentTasksTotal}</TableCell>
                          <TableCell className="whitespace-nowrap text-[11px] text-fg-muted">{item.executionCompletedCount}/{item.executionTaskCount} done</TableCell>
                          <TableCell>{item.learningOutcome ? <StatusBadge status={item.learningOutcome} /> : <span className="text-[11px] text-fg-muted">—</span>}</TableCell>
                          <TableCell>
                            <div className="flex justify-end gap-1">
                              <Button size="sm" variant="ghost" onClick={() => setExperimentDetail(item)}>Details</Button>
                              <Button size="sm" variant="secondary" onClick={() => void snapshotOutcome(item)} disabled={snapshotBusy === item.experimentId}>{snapshotBusy === item.experimentId ? "Saving…" : item.persistedOutcomeId ? "Saved" : "Save outcome"}</Button>
                            </div>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              </Card>
            )}
          </section>

          <div className="grid gap-6 lg:grid-cols-2">
            <section className="space-y-3">
              <SectionHeading title="Strategy performance" description="Operational delivery and measured outcomes are listed separately." />
              {data.strategies.length === 0 ? (
                <p className="text-sm text-fg-muted">No strategies recorded.</p>
              ) : (
                <Card className="overflow-hidden">
                  <div className="thin-scroll overflow-x-auto">
                    <Table>
                      <TableHeader><TableRow><TableHead>Strategy</TableHead><TableHead>Exps</TableHead><TableHead>Outcomes</TableHead><TableHead>Execution</TableHead></TableRow></TableHeader>
                      <TableBody>
                        {data.strategies.map((item) => (
                          <TableRow key={item.strategyId}>
                            <TableCell className="max-w-[14rem]"><p className="truncate font-medium text-fg">{item.title}</p><p className="text-[11px] text-fg-muted">{item.hasOutcomeEvidence ? "Outcome evidence recorded" : "No outcome evidence"}</p></TableCell>
                            <TableCell className="text-[11px] text-fg-muted">{item.experimentCount}</TableCell>
                            <TableCell className="whitespace-nowrap text-[11px]"><span className="text-success">{item.successCount}✓</span> <span className="text-destructive">{item.failureCount}✕</span> <span className="text-warning">{item.inconclusiveCount}?</span></TableCell>
                            <TableCell className="whitespace-nowrap text-[11px] text-fg-muted">{item.executionCompleted}/{item.executionTaskCount} done · {item.executionBlocked} blocked · {item.executionOverdue} overdue</TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                </Card>
              )}
            </section>

            <section className="space-y-3">
              <SectionHeading title="Execution progress" description="Delivery throughput only. It is not business impact." />
              <Card className="p-4">
                <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">
                  <Stat label="Total" value={data.execution.total} />
                  <Stat label="In progress" value={data.execution.inProgress} />
                  <Stat label="Blocked" value={data.execution.blocked} />
                  <Stat label="Overdue" value={data.execution.overdue} />
                  <Stat label="Completion rate" value={formatPercent(data.execution.completionRate * 100)} hint={`${data.execution.completed} completed · ${data.execution.cancelled} cancelled`} />
                  <Stat label="Avg days to complete" value={data.execution.averageDaysToComplete ?? "—"} hint={`${data.execution.effortPairedCount} paired effort records`} />
                </dl>
                <p className="mt-4 border-t border-line pt-3 text-[11px] leading-relaxed text-fg-subtle">
                  Estimated {formatNumber(data.execution.estimatedHours)}h vs actual {formatNumber(data.execution.actualHours)}h
                  {data.execution.effortVarianceHours === null ? " (no paired effort yet)" : ` · variance ${data.execution.effortVarianceHours > 0 ? "+" : ""}${formatNumber(data.execution.effortVarianceHours)}h on paired tasks`}.
                  More completed work does not imply growth.
                </p>
              </Card>
            </section>
          </div>

          <section className="space-y-3">
            <SectionHeading
              title="Workflow improvement evidence"
              description="Before/after comparisons when a measured baseline exists. This is an association, never proof that the improvement caused the change."
            />
            {data.workflowImprovements.length === 0 ? (
              <p className="text-sm text-fg-muted">No workflow improvements recorded.</p>
            ) : (
              <div className="space-y-3">
                {data.workflowImprovements.map((item) => (
                  <Card key={item.improvementId} className="p-4">
                    <div className="flex flex-wrap items-center gap-2">
                      <ClassificationBadge value={item.overallClassification} />
                      <Badge color="default">{humanLabel(item.improvementType)}</Badge>
                      <Badge color={item.attributionConfidence === "medium" ? "amber" : "default"}>{humanLabel(item.attributionConfidence)} attribution confidence</Badge>
                      <span className="meta ml-auto">{formatDate(item.changeDate)} change date</span>
                    </div>
                    <p className="mt-1.5 text-[13px] leading-relaxed text-fg">{item.description}</p>
                    <p className="mt-1 text-[11px] leading-relaxed text-fg-muted">Expected benefit ({humanLabel(item.benefitBasis)}): {item.expectedBenefit || "Not stated"}</p>
                    {item.metrics.length === 0 ? (
                      <p className="mt-2 text-[11px] text-fg-subtle">No linked metric - before/after evidence is unavailable.</p>
                    ) : (
                      <div className="thin-scroll mt-2 overflow-x-auto">
                        <Table>
                          <TableHeader><TableRow><TableHead>Metric</TableHead><TableHead>Before</TableHead><TableHead>After</TableHead><TableHead>Change</TableHead><TableHead>Result</TableHead></TableRow></TableHeader>
                          <TableBody>
                            {item.metrics.map((metric) => (
                              <TableRow key={metric.metricId}>
                                <TableCell className="text-[12px] text-fg">{metric.name}</TableCell>
                                <TableCell className="whitespace-nowrap font-mono text-[11px] text-fg-muted">{metric.baselineValue === null ? "—" : formatNumber(metric.baselineValue)}<br />{metric.baselinePeriodEnd ? formatDate(metric.baselinePeriodEnd) : ""}</TableCell>
                                <TableCell className="whitespace-nowrap font-mono text-[11px] text-fg-muted">{metric.latestValue === null ? "—" : formatNumber(metric.latestValue)}<br />{metric.latestPeriodEnd ? formatDate(metric.latestPeriodEnd) : ""}</TableCell>
                                <TableCell className="font-mono text-[11px] text-fg tabular-nums">{metric.change === null ? "—" : `${metric.change > 0 ? "+" : ""}${formatNumber(metric.change)}`}{metric.changePct !== null ? ` (${metric.changePct > 0 ? "+" : ""}${formatNumber(metric.changePct)}%)` : ""}</TableCell>
                                <TableCell><ClassificationBadge value={metric.classification} /></TableCell>
                              </TableRow>
                            ))}
                          </TableBody>
                        </Table>
                      </div>
                    )}
                    <p className="mt-2 text-[11px] leading-relaxed text-fg-subtle">{item.limitations}</p>
                  </Card>
                ))}
              </div>
            )}
          </section>

          <section className="space-y-3">
            <SectionHeading title="Evidence-backed insights" description="Deterministic comparisons. AI is not used to invent values or causes." />
            {insights.length === 0 ? (
              <EmptyState title="No insights yet" description="Record metric observations, run an experiment or complete execution work to generate evidence-backed insights." />
            ) : (
              <div className="grid gap-3 lg:grid-cols-2">
                {insights.map((insight) => <InsightCard key={insight.id} insight={insight} />)}
              </div>
            )}
          </section>

          <section className="space-y-3">
            <SectionHeading title="Missing measurement data" description="Explicit gaps. Nothing is filled with an estimate." />
            {data.missingData.length === 0 ? (
              <p className="text-sm text-fg-muted">No measurement gaps detected.</p>
            ) : (
              <Card className="divide-y divide-line">
                {data.missingData.map((item) => (
                  <div key={`${item.kind}-${item.id}`} className="flex flex-wrap items-start justify-between gap-2 px-4 py-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2"><Badge color="amber">{humanLabel(item.kind)}</Badge><p className="truncate text-[13px] text-fg">{item.title}</p></div>
                      <p className="mt-1 text-[11px] leading-relaxed text-fg-muted">{item.detail}</p>
                    </div>
                    {item.href ? <Link href={item.href} className="inline-flex shrink-0 items-center gap-1 text-[11px] text-accent hover:underline">Open <ArrowUpRight className="h-3 w-3" aria-hidden="true" /></Link> : null}
                  </div>
                ))}
              </Card>
            )}
          </section>
        </>
      )}

      {metricDialog.open ? (
        <MetricFormDialog
          key={metricDialog.metric?.id ?? "new"}
          companyId={companyId}
          metric={metricDialog.metric}
          onClose={() => setMetricDialog({ open: false, metric: null })}
          onSaved={refresh}
        />
      ) : null}

      {detailMetricId ? (
        <MetricDetailDialog
          companyId={companyId}
          metricId={detailMetricId}
          onClose={() => setDetailMetricId(null)}
          onChanged={refresh}
        />
      ) : null}

      <Dialog open={Boolean(archiveTarget)} onClose={() => setArchiveTarget(null)} title="Archive metric" description={`Archive “${archiveTarget?.name ?? "this metric"}”? It stops accepting observations, but all history is kept and it can be restored by editing its status.`}>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setArchiveTarget(null)} disabled={archiving}>Cancel</Button>
          <Button variant="destructive" onClick={() => void archiveMetric()} disabled={archiving}>{archiving ? "Archiving…" : "Archive metric"}</Button>
        </div>
      </Dialog>

      {experimentDetail ? (
        <Dialog open onClose={() => setExperimentDetail(null)} title={experimentDetail.experimentName} description="Deterministic outcome from the latest recorded measurement." className="max-w-2xl">
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <ClassificationBadge value={experimentDetail.classification} />
              <span className="meta">Confidence {Math.round(experimentDetail.confidence * 100)}% · {experimentDetail.evidenceIds.length} evidence link(s)</span>
            </div>
            <div><p className="eyebrow">Hypothesis</p><p className="mt-1 text-sm leading-relaxed text-fg">{experimentDetail.hypothesis}</p></div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div><p className="eyebrow">Primary metric</p><p className="mt-1 text-sm text-fg">{experimentDetail.primaryMetric || "Not defined"}</p></div>
              <div><p className="eyebrow">Measurement period</p><p className="mt-1 text-sm text-fg">{formatDate(experimentDetail.periodStart)} → {formatDate(experimentDetail.periodEnd)}</p></div>
              <div><p className="eyebrow">Secondary metrics</p><p className="mt-1 text-sm text-fg">{experimentDetail.secondaryMetrics.join(", ") || "None"}</p></div>
              <div><p className="eyebrow">Guardrails</p><p className="mt-1 text-sm text-fg">{experimentDetail.guardrailMetrics.join(", ") || "None"}</p></div>
              <div><p className="eyebrow">Baseline / target / observed</p><p className="mt-1 font-mono text-sm text-fg">{experimentDetail.baselineValue ?? "—"} / {experimentDetail.targetValue ?? "—"} / {experimentDetail.observedValue ?? "—"}</p></div>
              <div><p className="eyebrow">Execution tasks</p><p className="mt-1 text-sm text-fg">{experimentDetail.executionCompletedCount}/{experimentDetail.executionTaskCount} completed</p></div>
            </div>
            <div><p className="eyebrow">Criteria check</p><p className="mt-1 text-sm leading-relaxed text-fg">{String(experimentDetail.criteria.reason ?? "")}</p></div>
            <div><p className="eyebrow">Limitations</p><p className="mt-1 text-[12px] leading-relaxed text-fg-muted">{experimentDetail.limitations}</p></div>
            <div className="flex justify-end gap-2 border-t border-line pt-4">
              <Button variant="secondary" onClick={() => setExperimentDetail(null)}>Close</Button>
              <Button variant="primary" onClick={() => void snapshotOutcome(experimentDetail)} disabled={snapshotBusy === experimentDetail.experimentId}>{snapshotBusy === experimentDetail.experimentId ? "Saving…" : "Save outcome snapshot"}</Button>
            </div>
          </div>
        </Dialog>
      ) : null}
    </div>
  );
}
