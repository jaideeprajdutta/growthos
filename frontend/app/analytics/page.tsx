"use client";

import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import { useActiveCompany } from "@/hooks/use-active-company";
import { useApi } from "@/hooks/use-api";
import { useMediaQuery } from "@/hooks/use-media-query";
import { growthosApi } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/layout/page-header";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusBadge } from "@/components/shared/status-badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatNumber, formatPercent, humanLabel } from "@/lib/utils";
import type { CompanyStats } from "@/types";

function HeadlineStat({ label, value, hint }: { label: string; value: number | string; hint?: string }) {
  return (
    <div className="bg-bg-raised px-4 py-4 sm:px-5">
      <p className="eyebrow">{label}</p>
      <p className="mt-2 font-display text-[2rem] leading-none text-fg tabular-nums">{value}</p>
      {hint ? <p className="meta mt-2">{hint}</p> : null}
    </div>
  );
}

function CountRow({ label, count, max }: { label: string; count: number; max: number }) {
  const width = max > 0 ? Math.round((count / max) * 100) : 0;
  return (
    <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-3 border-b border-line py-2.5 last:border-0">
      <div className="min-w-0">
        <StatusBadge status={label} />
        <div className="mt-1.5 h-[3px] w-full overflow-hidden rounded-full bg-bg-muted" aria-hidden="true">
          <span className="block h-full rounded-full bg-line-strong" style={{ width: `${width}%` }} />
        </div>
      </div>
      <span className="font-mono text-sm tabular-nums text-fg">{count}</span>
    </div>
  );
}

function CountRows({ counts, emptyLabel }: { counts: Record<string, number>; emptyLabel: string }) {
  const rows = Object.entries(counts).sort(([a], [b]) => a.localeCompare(b));
  if (rows.length === 0 || rows.every(([, count]) => count === 0)) {
    return <p className="py-2 text-sm text-fg-muted">{emptyLabel}</p>;
  }
  const max = Math.max(...rows.map(([, count]) => count), 1);
  return (
    <div>
      {rows.map(([key, count]) => (
        <CountRow key={key} label={key} count={count} max={max} />
      ))}
    </div>
  );
}

function MetricLine({ label, value, suffix }: { label: string; value: number | string; suffix?: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-line py-2.5 last:border-0">
      <span className="text-[13px] text-fg-muted">{label}</span>
      <span className="font-mono text-sm tabular-nums text-fg">
        {value}
        {suffix ? <span className="ml-1 text-[11px] text-fg-subtle">{suffix}</span> : null}
      </span>
    </div>
  );
}

export default function AnalyticsPage() {
  const isWide = useMediaQuery("(min-width: 1024px)");
  const { company, loading, error } = useActiveCompany();
  const companyId = company?.id ?? "";
  const stats = useApi<CompanyStats>(companyId ? () => growthosApi.getCompanyStats(companyId) : null, `analytics-stats-${companyId}`);

  if (loading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-40" />
        <Skeleton className="h-28 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }
  if (error) {
    return <EmptyState title="Couldn't load the workspace" description={error} />;
  }
  if (!company) {
    return <EmptyState title="No active company yet" description="Add a company to start recording growth data." action={<Link href="/companies/onboarding"><Button>Add a company</Button></Link>} />;
  }
  if (stats.loading) {
    return <Skeleton className="h-64 w-full" />;
  }
  if (stats.error || !stats.data) {
    return <EmptyState title="Couldn't load analytics" description={stats.error ?? "Statistics are unavailable for this company."} />;
  }

  const data = stats.data;
  const taskTotal = data.tasksTotal || 0;
  const taskCompletion = taskTotal > 0 ? Math.round((data.tasksCompleted / taskTotal) * 100) : 0;
  const reviewedExperiments = data.successfulExperiments + data.unsuccessfulExperiments + data.inconclusiveExperiments;

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Measure · Learn"
        title="Analytics"
        description="Counts and summaries calculated from records stored in GrowthOS — no demo metrics or placeholder charts."
        actions={
          <Link href="/experiments">
            <Button variant="secondary">
              Experiments <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
          </Link>
        }
      />

      <div className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-4">
        <HeadlineStat label="Growth objectives" value={data.objectives} />
        <HeadlineStat label="Opportunities" value={data.opportunities} hint={`${data.opportunitiesByStatus.completed ?? 0} completed`} />
        <HeadlineStat label="Experiments" value={data.totalExperiments} hint={`${data.runningExperiments} running · ${data.completedExperiments} completed`} />
        <HeadlineStat label="Measurements" value={data.measurementsRecorded} hint="User-entered, imported or estimated" />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <section>
          <div className="mb-2 flex items-baseline justify-between gap-2 border-b border-line pb-2">
            <h2 className="font-display text-lg leading-tight text-fg">Experiment outcomes</h2>
            <p className="meta">{reviewedExperiments} reviewed</p>
          </div>
          <MetricLine label="Successful" value={data.successfulExperiments} />
          <MetricLine label="Unsuccessful" value={data.unsuccessfulExperiments} />
          <MetricLine label="Inconclusive" value={data.inconclusiveExperiments} />
          <p className="mt-3 text-xs leading-relaxed text-fg-muted">Outcome reviews recorded for completed experiments.</p>
        </section>

        <section>
          <div className="mb-2 flex items-baseline justify-between gap-2 border-b border-line pb-2">
            <h2 className="font-display text-lg leading-tight text-fg">Execution</h2>
            <p className="meta">{taskCompletion}% complete</p>
          </div>
          <MetricLine label="Tasks completed" value={`${data.tasksCompleted} / ${data.tasksTotal}`} />
          <MetricLine label="In progress" value={data.tasksInProgress} />
          <MetricLine label="Blocked" value={data.tasksBlocked} />
          <MetricLine label="Awaiting approval" value={data.tasksAwaitingApproval} />
          <div className="mt-3 h-[3px] w-full overflow-hidden rounded-full bg-bg-muted" aria-hidden="true">
            <span className="block h-full rounded-full bg-accent" style={{ width: `${taskCompletion}%` }} />
          </div>
          <p className="mt-2 text-xs leading-relaxed text-fg-muted">Task progress across all experiments.</p>
        </section>

        <section>
          <div className="mb-2 flex items-baseline justify-between gap-2 border-b border-line pb-2">
            <h2 className="font-display text-lg leading-tight text-fg">Measurement sources</h2>
            <p className="meta">{data.measurementsRecorded} total</p>
          </div>
          <CountRows counts={data.outcomesBySource} emptyLabel="No measurements recorded yet." />
        </section>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="overflow-hidden">
          <div className="border-b border-line px-5 py-4">
            <h2 className="font-display text-lg leading-tight text-fg">Opportunities by status</h2>
            <p className="mt-1 text-xs text-fg-muted">From the opportunity records for this company.</p>
          </div>
          <CardContent className="px-5 py-3">
            <CountRows counts={data.opportunitiesByStatus} emptyLabel="No opportunities recorded yet." />
          </CardContent>
        </Card>
        <Card className="overflow-hidden">
          <div className="border-b border-line px-5 py-4">
            <h2 className="font-display text-lg leading-tight text-fg">Experiments by status</h2>
            <p className="mt-1 text-xs text-fg-muted">From the current lifecycle state of each experiment.</p>
          </div>
          <CardContent className="px-5 py-3">
            <CountRows counts={data.experimentsByStatus} emptyLabel="No experiments recorded yet." />
          </CardContent>
        </Card>
      </div>

      <section>
        <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
          <div>
            <h2 className="font-display text-xl leading-tight text-fg">Experiment performance</h2>
            <p className="mt-1 text-xs text-fg-muted">Latest recorded measurement, execution progress and outcome for each experiment.</p>
          </div>
          <p className="meta">{data.experimentSummaries.length} experiments</p>
        </div>
        <Card className="overflow-hidden">
          <CardContent>
            {data.experimentSummaries.length === 0 ? (
              <div className="p-5">
                <EmptyState
                  title="No experiments to summarise"
                  description="Create an experiment to see real progress and measurement data here."
                  action={<Link href="/experiments"><Button>Go to experiments</Button></Link>}
                />
              </div>
            ) : (
              <>
              {isWide ? (
              <div className="scroll-x">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Experiment</TableHead>
                      <TableHead className="hidden lg:table-cell">Opportunity</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead>Tasks</TableHead>
                      <TableHead>Latest measurement</TableHead>
                      <TableHead className="hidden lg:table-cell">Learning</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {data.experimentSummaries.map((summary) => (
                      <TableRow key={summary.id}>
                        <TableCell className="max-w-[14rem]">
                          <Link href={`/experiments/${summary.id}`} className="font-medium text-fg transition-colors hover:text-accent">{summary.name}</Link>
                        </TableCell>
                        <TableCell className="hidden max-w-[12rem] truncate text-fg-muted lg:table-cell">{summary.opportunityTitle ?? "—"}</TableCell>
                        <TableCell><StatusBadge status={summary.status} /></TableCell>
                        <TableCell className="whitespace-nowrap text-sm text-fg">
                          {summary.tasksCompleted} / {summary.tasksTotal}
                          {summary.tasksAwaitingApproval > 0 ? <Badge color="amber" className="ml-2">{summary.tasksAwaitingApproval} awaiting approval</Badge> : null}
                        </TableCell>
                        <TableCell>
                          {summary.latestMeasurement ? (
                            <div className="text-xs text-fg-muted">
                              <p className="text-sm text-fg">
                                {formatNumber(summary.latestMeasurement.baselineValue)} → {formatNumber(summary.latestMeasurement.observedValue)}
                              </p>
                              <p>{humanLabel(summary.latestMeasurement.dataSource)} · {formatPercent(summary.latestMeasurement.targetAttainmentPct)} attainment</p>
                            </div>
                          ) : <span className="text-fg-muted">—</span>}
                        </TableCell>
                        <TableCell className="hidden lg:table-cell">{summary.learningOutcome ? <StatusBadge status={summary.learningOutcome} /> : <span className="text-fg-muted">—</span>}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
              ) : (
              <div className="space-y-3 p-4">
                {data.experimentSummaries.map((summary) => (
                  <article key={summary.id} className="rounded-[var(--radius-card)] border border-line bg-bg-muted/30 p-4">
                    <div className="flex items-start justify-between gap-3">
                      <Link href={`/experiments/${summary.id}`} className="text-[14px] font-semibold leading-snug text-fg">
                        {summary.name}
                      </Link>
                      <StatusBadge status={summary.status} className="shrink-0" />
                    </div>
                    {summary.opportunityTitle ? (
                      <p className="mt-1.5 text-[11px] leading-relaxed text-fg-subtle">{summary.opportunityTitle}</p>
                    ) : null}
                    <dl className="mt-3 grid grid-cols-2 gap-3 border-t border-line pt-3">
                      <div>
                        <dt className="eyebrow">Tasks</dt>
                        <dd className="mt-1 text-[13px] text-fg">
                          {summary.tasksCompleted} / {summary.tasksTotal}
                          {summary.tasksAwaitingApproval > 0 ? (
                            <Badge color="amber" className="ml-2">{summary.tasksAwaitingApproval} awaiting</Badge>
                          ) : null}
                        </dd>
                      </div>
                      <div className="min-w-0">
                        <dt className="eyebrow">Learning</dt>
                        <dd className="mt-1">
                          {summary.learningOutcome ? <StatusBadge status={summary.learningOutcome} /> : <span className="text-[12px] text-fg-muted">—</span>}
                        </dd>
                      </div>
                    </dl>
                    <div className="mt-3 border-t border-line pt-3">
                      <p className="eyebrow">Latest measurement</p>
                      {summary.latestMeasurement ? (
                        <p className="mt-1 text-[12px] text-fg-muted">
                          <span className="text-[13px] text-fg">
                            {formatNumber(summary.latestMeasurement.baselineValue)} → {formatNumber(summary.latestMeasurement.observedValue)}
                          </span>
                          <br />
                          {humanLabel(summary.latestMeasurement.dataSource)} · {formatPercent(summary.latestMeasurement.targetAttainmentPct)} attainment
                        </p>
                      ) : (
                        <p className="mt-1 text-[12px] text-fg-muted">No measurement recorded.</p>
                      )}
                    </div>
                  </article>
                ))}
              </div>
              )}
              </>
            )}
          </CardContent>
        </Card>
      </section>
    </div>
  );
}
