"use client";

import { useState } from "react";
import { growthosApi } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import type { Metric, MetricCategory, MetricDirection, MetricFrequency } from "@/types";

export const METRIC_CATEGORIES: { value: MetricCategory; label: string }[] = [
  { value: "acquisition", label: "Acquisition" },
  { value: "conversion", label: "Conversion" },
  { value: "activation", label: "Activation" },
  { value: "retention", label: "Retention" },
  { value: "revenue", label: "Revenue & monetization" },
  { value: "expansion", label: "Expansion" },
  { value: "sales_pipeline", label: "Sales & pipeline" },
  { value: "customer_success", label: "Customer success" },
  { value: "operational_efficiency", label: "Operational efficiency" },
  { value: "experiment", label: "Experiment-specific" },
  { value: "custom", label: "Custom" },
];

const FREQUENCIES: { value: MetricFrequency; label: string }[] = [
  { value: "daily", label: "Daily" },
  { value: "weekly", label: "Weekly" },
  { value: "monthly", label: "Monthly" },
  { value: "quarterly", label: "Quarterly" },
  { value: "ad_hoc", label: "Ad hoc" },
];

export function MetricFormDialog({
  companyId,
  metric,
  onClose,
  onSaved,
}: {
  companyId: string;
  metric: Metric | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState(metric?.name ?? "");
  const [description, setDescription] = useState(metric?.description ?? "");
  const [category, setCategory] = useState<string>(metric?.category ?? "custom");
  const [unit, setUnit] = useState(metric?.unit ?? "");
  const [direction, setDirection] = useState<MetricDirection>((metric?.direction as MetricDirection) ?? "increase");
  const [definition, setDefinition] = useState(metric?.definition ?? "");
  const [frequency, setFrequency] = useState<string>(metric?.frequency ?? "ad_hoc");
  const [target, setTarget] = useState(metric?.targetValue ?? "");
  const [baseline, setBaseline] = useState(metric?.baselineValue ?? "");

  async function save() {
    if (busy || !name.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const payload = {
        name: name.trim(),
        description,
        category: category as MetricCategory,
        unit,
        direction,
        definition,
        frequency: frequency as MetricFrequency,
        targetValue: target === "" ? null : Number(target),
        baselineValue: baseline === "" ? null : Number(baseline),
      };
      if (metric) {
        await growthosApi.updateMetric(companyId, metric.id, { ...payload, expectedVersion: metric.version });
        toast.success("Metric updated.");
      } else {
        await growthosApi.createMetric(companyId, payload);
        toast.success("Metric created.");
      }
      onSaved();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message.replace(/^\d+:\s*/, "") : "The metric could not be saved.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open onClose={onClose} title={metric ? "Edit metric" : "Define a metric"} description="A metric is a company KPI with an explicit unit, definition and direction. Targets and baselines are optional and only shown when you define them." className="max-w-2xl">
      <div className="space-y-4">
        <Input id="metric-name" label="Name" value={name} onChange={(event) => setName(event.target.value)} />
        <Textarea label="Description" rows={2} value={description} onChange={(event) => setDescription(event.target.value)} />
        <div className="grid gap-4 sm:grid-cols-3">
          <Select label="Category" value={category} onChange={setCategory} options={METRIC_CATEGORIES} />
          <Input label="Unit" aria-label="Unit" placeholder="%, $, teams, hours…" value={unit} onChange={(event) => setUnit(event.target.value)} />
          <Select label="Direction" value={direction} onChange={(value) => setDirection(value as MetricDirection)} options={[{ value: "increase", label: "Higher is better" }, { value: "decrease", label: "Lower is better" }]} />
        </div>
        <Textarea label="Measurement definition" rows={2} hint="Exactly how the value is calculated, from which source, and over which period." value={definition} onChange={(event) => setDefinition(event.target.value)} />
        <div className="grid gap-4 sm:grid-cols-4">
          <Select label="Frequency" value={frequency} onChange={setFrequency} options={FREQUENCIES} />
          <Input type="number" label="Target (optional)" aria-label="Target" value={target} onChange={(event) => setTarget(event.target.value)} />
          <Input type="number" label="Baseline (optional)" aria-label="Baseline" value={baseline} onChange={(event) => setBaseline(event.target.value)} />
        </div>
        {error ? <p role="alert" className="text-xs text-destructive">{error}</p> : null}
        <div className="flex justify-end gap-2 border-t border-line pt-4">
          <Button variant="secondary" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button variant="primary" onClick={() => void save()} disabled={busy || !name.trim()}>{busy ? "Saving…" : metric ? "Save metric" : "Create metric"}</Button>
        </div>
      </div>
    </Dialog>
  );
}
