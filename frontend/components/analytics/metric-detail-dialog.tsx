"use client";

import { useState } from "react";
import { useApi } from "@/hooks/use-api";
import { growthosApi } from "@/lib/api";
import { MetricChart } from "@/components/analytics/metric-chart";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { formatDate, formatNumber, humanLabel } from "@/lib/utils";
import type { MetricDetail, MetricObservation } from "@/types";

const BLANK = {
  periodStart: "",
  periodEnd: "",
  value: "",
  valueType: "actual",
  source: "",
  evidenceRef: "",
  notes: "",
};

export function MetricDetailDialog({
  companyId,
  metricId,
  onClose,
  onChanged,
}: {
  companyId: string;
  metricId: string;
  onClose: () => void;
  onChanged: () => void;
}) {
  const toast = useToast();
  const [refreshKey, setRefreshKey] = useState(0);
  const [includeHistory, setIncludeHistory] = useState(false);
  const detail = useApi<MetricDetail>(
    () => growthosApi.getMetric(companyId, metricId, includeHistory),
    `metric-detail-${companyId}-${metricId}-${refreshKey}-${includeHistory}`
  );
  const [form, setForm] = useState(BLANK);
  const [correcting, setCorrecting] = useState<MetricObservation | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const metric = detail.data?.metric;

  function startCorrection(observation: MetricObservation) {
    setCorrecting(observation);
    setForm({
      ...BLANK,
      periodStart: observation.periodStart.slice(0, 10),
      periodEnd: observation.periodEnd.slice(0, 10),
      value: String(observation.value),
      valueType: observation.valueType,
      source: observation.source,
      evidenceRef: observation.evidenceRef,
      notes: observation.notes,
    });
  }

  async function saveObservation() {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      if (correcting) {
        await growthosApi.correctMetricObservation(companyId, metricId, correcting.id, {
          value: Number(form.value),
          valueType: form.valueType as "actual" | "estimate",
          source: form.source,
          evidenceRef: form.evidenceRef,
          notes: form.notes,
        });
        toast.success("Correction recorded; the previous revision remains in history.");
      } else {
        await growthosApi.createMetricObservation(companyId, metricId, {
          periodStart: new Date(`${form.periodStart}T00:00:00Z`).toISOString(),
          periodEnd: new Date(`${form.periodEnd}T23:59:59Z`).toISOString(),
          value: Number(form.value),
          valueType: form.valueType as "actual" | "estimate",
          source: form.source,
          evidenceRef: form.evidenceRef,
          notes: form.notes,
        });
        toast.success("Observation recorded.");
      }
      setForm(BLANK);
      setCorrecting(null);
      setRefreshKey((key) => key + 1);
      onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message.replace(/^\d+:\s*/, "") : "The observation could not be saved.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open onClose={onClose} title={metric?.name ?? "Metric"} description="Observed values only. Corrections create a new revision and never overwrite history." className="max-w-3xl">
      {detail.loading ? (
        <div className="space-y-3"><Skeleton className="h-5 w-40" /><Skeleton className="h-40 w-full" /></div>
      ) : detail.error || !detail.data || !metric ? (
        <EmptyState title="Couldn't load the metric" description={detail.error ?? "The metric is unavailable."} />
      ) : (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center gap-2">
            <Badge color="default">{humanLabel(metric.category)}</Badge>
            <Badge color={metric.status === "active" ? "green" : "default"}>{humanLabel(metric.status)}</Badge>
            <span className="meta">Unit: {metric.unit || "not defined"} · {humanLabel(metric.direction)} · {humanLabel(metric.frequency)}</span>
          </div>
          <div className="grid grid-cols-2 gap-4 border-b border-line pb-4 sm:grid-cols-4">
            <div><p className="eyebrow">Current</p><p className="mt-1 font-display text-2xl text-fg tabular-nums">{metric.currentValue === null ? "—" : formatNumber(metric.currentValue)}</p><p className="meta mt-1">{metric.currentPeriodEnd ? formatDate(metric.currentPeriodEnd) : "No observation"}</p></div>
            <div><p className="eyebrow">Target</p><p className="mt-1 font-display text-2xl text-fg tabular-nums">{metric.targetValue === null ? "—" : formatNumber(metric.targetValue)}</p><p className="meta mt-1">{metric.targetValue === null ? "Not defined" : "Explicitly defined"}</p></div>
            <div><p className="eyebrow">Baseline</p><p className="mt-1 font-display text-2xl text-fg tabular-nums">{metric.baselineValue === null ? "—" : formatNumber(metric.baselineValue)}</p><p className="meta mt-1">{metric.baselineValue === null ? "Not measured" : "Measured"}</p></div>
            <div><p className="eyebrow">Observations</p><p className="mt-1 font-display text-2xl text-fg tabular-nums">{metric.observationCount}</p><p className="meta mt-1">v{metric.version}</p></div>
          </div>

          {metric.definition ? <p className="text-[12px] leading-relaxed text-fg-muted"><span className="text-fg-subtle">Definition: </span>{metric.definition}</p> : null}

          <div>
            <p className="eyebrow mb-2">Trend (recorded observations only)</p>
            <MetricChart
              points={detail.data.observations
                .filter((item) => item.isCurrent)
                .map((item) => ({
                  observationId: item.id,
                  periodStart: item.periodStart,
                  periodEnd: item.periodEnd,
                  value: item.value,
                  valueType: item.valueType,
                  source: item.source,
                  recordedAt: item.recordedAt,
                  revision: item.revision,
                }))}
              unit={metric.unit}
              targetValue={metric.targetValue}
              baselineValue={metric.baselineValue}
              direction={metric.direction}
            />
          </div>

          <div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="eyebrow">Observation history</p>
              <Checkbox label="Include superseded revisions" checked={includeHistory} onChange={setIncludeHistory} />
            </div>
            {detail.data.observations.length === 0 ? (
              <p className="mt-2 text-sm text-fg-muted">No observations recorded yet.</p>
            ) : (
              <div className="thin-scroll mt-2 overflow-x-auto">
                <Table>
                  <TableHeader><TableRow><TableHead>Period</TableHead><TableHead className="text-right">Value</TableHead><TableHead>Type</TableHead><TableHead>Source</TableHead><TableHead>Revision</TableHead><TableHead className="text-right">Action</TableHead></TableRow></TableHeader>
                  <TableBody>
                    {detail.data.observations.map((observation) => (
                      <TableRow key={observation.id}>
                        <TableCell className="whitespace-nowrap text-[11px] text-fg-muted">{formatDate(observation.periodStart)} → {formatDate(observation.periodEnd)}</TableCell>
                        <TableCell className="text-right font-mono text-[12px] text-fg tabular-nums">{formatNumber(observation.value)}</TableCell>
                        <TableCell><Badge color={observation.valueType === "actual" ? "green" : "amber"}>{humanLabel(observation.valueType)}</Badge></TableCell>
                        <TableCell className="max-w-[12rem] truncate text-[11px] text-fg-muted">{observation.source || "Not recorded"}</TableCell>
                        <TableCell className="text-[11px] text-fg-muted">r{observation.revision}{observation.isCurrent ? " · current" : " · superseded"}</TableCell>
                        <TableCell className="text-right">
                          {observation.isCurrent ? <Button size="sm" variant="ghost" onClick={() => startCorrection(observation)}>Correct</Button> : null}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
          </div>

          <div className="space-y-3 border-t border-line pt-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="eyebrow">{correcting ? `Correct revision r${correcting.revision}` : "Record an observation"}</p>
              {correcting ? <Button size="sm" variant="ghost" onClick={() => { setCorrecting(null); setForm(BLANK); }}>Stop correcting</Button> : null}
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <Input type="date" label="Period start" aria-label="Period start" value={form.periodStart} onChange={(event) => setForm({ ...form, periodStart: event.target.value })} disabled={Boolean(correcting)} />
              <Input type="date" label="Period end" aria-label="Period end" value={form.periodEnd} onChange={(event) => setForm({ ...form, periodEnd: event.target.value })} disabled={Boolean(correcting)} />
              <Input type="number" label="Value" aria-label="Observation value" value={form.value} onChange={(event) => setForm({ ...form, value: event.target.value })} />
              <Select label="Value type" value={form.valueType} onChange={(value) => setForm({ ...form, valueType: value })} options={[{ value: "actual", label: "Actual measurement" }, { value: "estimate", label: "Estimate" }]} />
              <Input label="Source" aria-label="Observation source" placeholder="Product database, CRM export…" value={form.source} onChange={(event) => setForm({ ...form, source: event.target.value })} />
              <Input label="Evidence reference" aria-label="Observation evidence" value={form.evidenceRef} onChange={(event) => setForm({ ...form, evidenceRef: event.target.value })} />
            </div>
            <Textarea label="Notes" rows={2} value={form.notes} onChange={(event) => setForm({ ...form, notes: event.target.value })} />
            {error ? <p role="alert" className="text-xs text-destructive">{error}</p> : null}
            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={onClose} disabled={busy}>Close</Button>
              <Button variant="primary" onClick={() => void saveObservation()} disabled={busy || !form.value || (!correcting && (!form.periodStart || !form.periodEnd))}>{busy ? "Saving…" : correcting ? "Record correction" : "Record observation"}</Button>
            </div>
          </div>
        </div>
      )}
    </Dialog>
  );
}
