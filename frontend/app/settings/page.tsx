"use client";

import { useEffect, useMemo, useState, type ReactNode } from "react";
import Link from "next/link";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useApi } from "@/hooks/use-api";
import { growthosApi } from "@/lib/api";
import { COMPANY_STAGES, REVENUE_MODELS } from "@/lib/validation";
import type { AIStatus, Company } from "@/types";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/layout/page-header";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { cn } from "@/lib/utils";

const STAGE_LABELS: Record<Company["businessStage"], string> = {
  startup: "Startup",
  growth: "Growth",
  scale: "Scale",
  enterprise: "Enterprise",
};

const REVENUE_LABELS: Record<Company["revenueModel"], string> = {
  subscription: "Subscription",
  transactional: "Transactional",
  freemium: "Freemium",
  sales_led: "Sales-led",
  other: "Other",
};

const STAGE_OPTIONS = COMPANY_STAGES.map((stage) => ({ value: stage, label: STAGE_LABELS[stage] }));
const REVENUE_OPTIONS = REVENUE_MODELS.map((model) => ({ value: model, label: REVENUE_LABELS[model] }));

// Settings edits a deliberately small subset of the company record. The full
// business-context schema lives on the Business Intelligence page.
const settingsSchema = z.object({
  name: z.string().trim().min(1, "Company name is required.").max(120, "Company names can be at most 120 characters."),
  businessStage: z.enum(COMPANY_STAGES),
  revenueModel: z.enum(REVENUE_MODELS),
  primaryMarket: z.string().trim().max(2000, "Keep it under 2000 characters."),
});

type SettingsValues = z.infer<typeof settingsSchema>;

const DEFAULT_VALUES: SettingsValues = { name: "", businessStage: "startup", revenueModel: "other", primaryMarket: "" };

function SettingSection({
  title,
  description,
  children,
  action,
}: {
  title: string;
  description: string;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <section className="grid gap-5 px-5 py-6 sm:px-6 lg:grid-cols-[13rem_minmax(0,1fr)] lg:gap-8">
      <div>
        <h2 className="font-display text-lg leading-tight text-fg">{title}</h2>
        <p className="mt-1.5 text-xs leading-relaxed text-fg-muted">{description}</p>
      </div>
      <div className="min-w-0 space-y-4">
        {children}
        {action ? <div className="flex justify-end pt-1">{action}</div> : null}
      </div>
    </section>
  );
}

function InfoRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b border-line py-2.5 last:border-0">
      <dt className="text-[13px] text-fg-muted">{label}</dt>
      <dd className="font-mono text-xs text-fg">{value}</dd>
    </div>
  );
}

export default function SettingsPage() {
  const [refreshKey, setRefreshKey] = useState(0);
  const companies = useApi<Company[]>(() => growthosApi.listCompanies(), `settings-companies-${refreshKey}`);
  const aiStatus = useApi<AIStatus>(() => growthosApi.getAIStatus(), `settings-ai-status-${refreshKey}`);
  const activeCompany = companies.data?.find((company) => company.isActive) ?? companies.data?.[0] ?? null;
  const [activeCompanyId, setActiveCompanyId] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [saving, setSaving] = useState(false);
  const [health, setHealth] = useState<string | null>(null);
  const toast = useToast();

  const selectedCompany = useMemo(
    () => companies.data?.find((company) => company.id === activeCompanyId) ?? activeCompany,
    [companies.data, activeCompanyId, activeCompany]
  );

  const form = useForm<SettingsValues>({
    resolver: zodResolver(settingsSchema),
    mode: "onChange",
    defaultValues: DEFAULT_VALUES,
  });

  useEffect(() => {
    if (!activeCompanyId && activeCompany) setActiveCompanyId(activeCompany.id);
  }, [activeCompany, activeCompanyId]);

  useEffect(() => {
    if (!selectedCompany) return;
    form.reset({
      name: selectedCompany.name,
      businessStage: selectedCompany.businessStage,
      revenueModel: selectedCompany.revenueModel,
      primaryMarket: selectedCompany.primaryMarket,
    });
  }, [selectedCompany, form]);

  useEffect(() => {
    growthosApi.health().then((result) => setHealth(result.status)).catch(() => setHealth("unavailable"));
  }, []);

  async function saveSettings(values: SettingsValues) {
    if (!selectedCompany || saving) return;
    setSaving(true);
    try {
      if (!selectedCompany.isActive) {
        await growthosApi.updateCompany(selectedCompany.id, { isActive: true });
        for (const company of companies.data ?? []) {
          if (company.id !== selectedCompany.id && company.isActive) {
            await growthosApi.updateCompany(company.id, { isActive: false });
          }
        }
      }
      await growthosApi.updateCompany(selectedCompany.id, {
        name: values.name,
        businessStage: values.businessStage,
        revenueModel: values.revenueModel,
        primaryMarket: values.primaryMarket,
      });
      if (typeof window !== "undefined") {
        window.dispatchEvent(new Event("growthos:companies-changed"));
      }
      toast.success("Settings saved");
      setRefreshKey((key) => key + 1);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to save settings.");
    } finally {
      setSaving(false);
    }
  }

  async function deleteCompany(companyId: string) {
    setDeleting(true);
    try {
      await growthosApi.deleteCompany(companyId);
      toast.success("Company deleted");
      setConfirmDeleteId(null);
      setActiveCompanyId((current) => (current === companyId ? null : current));
      setRefreshKey((key) => key + 1);
      window.dispatchEvent(new Event("growthos:companies-changed"));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to delete the company.");
    } finally {
      setDeleting(false);
    }
  }

  if (companies.loading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-32" />
        <Skeleton className="h-48 w-full" />
      </div>
    );
  }

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Workspace · Preferences"
        title="Settings"
        description="Workspace, company and application settings for this GrowthOS workspace."
      />

      {companies.error ? (
        <EmptyState title="Couldn't load settings" description={companies.error} />
      ) : !activeCompany ? (
        <EmptyState
          title="No company yet"
          description="Add a company to configure workspace settings."
          action={<Link href="/companies/onboarding"><Button>Add a company</Button></Link>}
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem] lg:items-start">
          <Card className="divide-y divide-line overflow-hidden">
            <SettingSection
              title="Company"
              description="The active company and the details used across the workspace."
              action={
                <Button
                  variant="primary"
                  onClick={() => void form.handleSubmit((values) => void saveSettings(values))()}
                  disabled={!selectedCompany || saving}
                >
                  {saving ? "Saving…" : "Save company settings"}
                </Button>
              }
            >
              <div className="flex flex-col gap-1.5">
                <label htmlFor="active-company" className="text-[13px] font-medium text-fg">Active company</label>
                <select
                  id="active-company"
                  aria-label="Active company"
                  value={selectedCompany?.id ?? ""}
                  onChange={(event) => setActiveCompanyId(event.target.value || null)}
                  className="w-full rounded-md border border-line-strong bg-bg-raised px-3 py-2 text-sm text-fg transition-colors focus:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/20"
                >
                  {companies.data?.map((company) => (
                    <option key={company.id} value={company.id}>{company.name}</option>
                  ))}
                </select>
                <p className="text-xs text-fg-muted">Saving applies the selected company as the active workspace for this account.</p>
              </div>

              {selectedCompany ? (
                <>
                  <Input label="Company name" {...form.register("name")} error={form.formState.errors.name?.message} />
                  <div className="grid gap-4 sm:grid-cols-2">
                    <Select
                      label="Business stage"
                      value={form.watch("businessStage")}
                      onChange={(value) => form.setValue("businessStage", value as Company["businessStage"])}
                      options={STAGE_OPTIONS}
                    />
                    <Select
                      label="Revenue model"
                      value={form.watch("revenueModel")}
                      onChange={(value) => form.setValue("revenueModel", value as Company["revenueModel"])}
                      options={REVENUE_OPTIONS}
                    />
                  </div>
                  <Input label="Primary market" {...form.register("primaryMarket")} error={form.formState.errors.primaryMarket?.message} />
                </>
              ) : null}
            </SettingSection>

            <SettingSection title="AI configuration" description="How AI-assisted analysis is provided.">
              {aiStatus.loading ? (
                <div className="rounded-md border border-line bg-bg-muted/40 px-4 py-3">
                  <Skeleton className="h-4 w-48" />
                  <Skeleton className="mt-2 h-3 w-64" />
                </div>
              ) : aiStatus.error ? (
                <div className="rounded-md border border-destructive/30 bg-destructive-soft/40 px-4 py-3">
                  <p className="text-[13px] font-medium text-fg">Couldn&apos;t load AI status</p>
                  <p className="mt-1 text-xs leading-relaxed text-fg-muted">{aiStatus.error}</p>
                  <Button size="sm" variant="secondary" className="mt-2" onClick={() => setRefreshKey((key) => key + 1)}>Retry</Button>
                </div>
              ) : aiStatus.data?.configured ? (
                <div className="rounded-md border border-line bg-bg-muted/40 px-4 py-3">
                  <div className="flex items-start gap-3">
                    <span
                      className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${(aiStatus.data.providers ?? []).some((provider) => provider.circuitOpen) ? "bg-warning" : "bg-success"}`}
                      aria-hidden="true"
                    />
                    <div className="min-w-0 flex-1">
                      <p className="text-[13px] font-medium text-fg">
                        AI configured{aiStatus.data.provider ? ` · ${aiStatus.data.provider}` : ""}
                      </p>
                      <p className="mt-1 text-xs leading-relaxed text-fg-muted">
                        Model: <span className="font-mono text-fg">{aiStatus.data.model ?? "unknown"}</span>
                        {aiStatus.data.modelSource ? ` (${aiStatus.data.modelSource === "env" ? "from AI_MODEL" : aiStatus.data.modelSource === "provider-env" ? "from the provider-specific model variable" : "built-in default"})` : ""}.
                        {aiStatus.data.fallbackOrder && aiStatus.data.fallbackOrder.length > 0
                          ? ` Provider order: ${aiStatus.data.fallbackOrder.join(" → ")}.${aiStatus.data.fallbackOrder.length === 1 ? " No fallback provider is configured." : ""}`
                          : ""}
                      </p>
                      {aiStatus.data.modelNote ? (
                        <p className="mt-1.5 rounded-[0.3rem] border border-warning/30 bg-warning-soft px-2 py-1.5 text-[11px] leading-relaxed text-warning">
                          {aiStatus.data.modelNote}
                        </p>
                      ) : null}
                      {(aiStatus.data.providers ?? []).length > 0 ? (
                        <div className="mt-2 space-y-1.5">
                          {(aiStatus.data.providers ?? []).map((provider) => (
                            <div key={provider.name} className="rounded-[0.35rem] border border-line px-2.5 py-2">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="text-[12px] font-medium text-fg">{provider.name}</span>
                                <span className="font-mono text-[10px] uppercase tracking-[0.08em] text-fg-subtle">{provider.tier ?? "unknown tier"}</span>
                                <span className={`text-[10px] font-semibold uppercase tracking-[0.08em] ${provider.circuitOpen ? "text-warning" : "text-success"}`}>
                                  {provider.circuitOpen ? "Temporary cooldown" : "Available"}
                                </span>
                                <span className="meta ml-auto">
                                  {provider.calls} calls · {provider.failures} failures
                                  {provider.lastLatencyMs ? ` · ${Math.round(provider.lastLatencyMs)}ms` : ""}
                                </span>
                              </div>
                              {provider.lastFailure ? (
                                <p className="mt-1 text-[11px] text-fg-muted">Last failure: {provider.lastFailure}</p>
                              ) : null}
                              {provider.lastError ? (
                                <p className="mt-0.5 break-words text-[11px] text-fg-subtle">{provider.lastError}</p>
                              ) : null}
                            </div>
                          ))}
                        </div>
                      ) : null}
                      <p className="mt-2 text-[11px] leading-relaxed text-fg-subtle">
                        Credentials stay server-side. Health is per backend process and resets when it restarts.
                      </p>
                    </div>
                  </div>
                </div>
              ) : (
                <div className="flex items-start gap-3 rounded-md border border-line bg-bg-muted/40 px-4 py-3">
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-warning" aria-hidden="true" />
                  <div>
                    <p className="text-[13px] font-medium text-fg">No AI provider configured</p>
                    <p className="mt-1 text-xs leading-relaxed text-fg-muted">
                      AI-powered research, diagnosis, strategy, audits and opportunity scoring stay inactive until a
                      provider is added. Credentials stay server-side and are never exposed to the browser.
                    </p>
                  </div>
                </div>
              )}
            </SettingSection>

            <SettingSection title="Data management" description="Permanently remove this company and everything recorded for it.">
              <div className="rounded-md border border-destructive/30 bg-destructive-soft/40 px-4 py-3">
                <p className="text-[13px] font-medium text-fg">Delete {selectedCompany?.name ?? "this company"}</p>
                <p className="mt-1 text-xs leading-relaxed text-fg-muted">
                  This removes the profile, growth objectives, opportunities, experiments, execution actions, integrations and activity history. This cannot be undone.
                </p>
                <div className="mt-3">
                  <Button variant="destructive" size="sm" onClick={() => setConfirmDeleteId(selectedCompany?.id ?? null)} disabled={!selectedCompany}>
                    Delete this company
                  </Button>
                </div>
              </div>
            </SettingSection>
          </Card>

          <aside className="space-y-6">
            <section>
              <h2 className="mb-2 border-b border-line pb-2 font-display text-lg leading-tight text-fg">Application</h2>
              <dl>
                <InfoRow label="Version" value="1.0.0" />
                <InfoRow label="Environment" value="GrowthOS web workspace" />
                <div className="flex items-baseline justify-between gap-4 border-b border-line py-2.5 last:border-0">
                  <dt className="text-[13px] text-fg-muted">Backend health</dt>
                  <dd className="inline-flex items-center gap-1.5 font-mono text-xs text-fg">
                    <span
                      className={cn(
                        "h-1.5 w-1.5 rounded-full",
                        health === "ok" ? "bg-success" : health === null ? "bg-line-strong" : "bg-destructive"
                      )}
                      aria-hidden="true"
                    />
                    {health === null ? "checking…" : health === "ok" ? "OK" : health}
                  </dd>
                </div>
              </dl>
            </section>

            <section>
              <h2 className="mb-2 border-b border-line pb-2 font-display text-lg leading-tight text-fg">Workspace</h2>
              <dl>
                <InfoRow label="Companies" value={String(companies.data?.length ?? 0)} />
                <InfoRow label="Active" value={activeCompany.name} />
              </dl>
              <p className="mt-3 text-xs leading-relaxed text-fg-muted">
                Business context lives on the Business Intelligence page. This page keeps the small set of workspace-level preferences.
              </p>
              <Link href="/bi" className="mt-2 inline-block text-xs font-medium text-accent hover:underline">
                Edit business intelligence
              </Link>
            </section>
          </aside>
        </div>
      )}

      <Dialog
        open={Boolean(confirmDeleteId)}
        onClose={() => setConfirmDeleteId(null)}
        title="Delete company"
        description={`Delete ${companies.data?.find((company) => company.id === confirmDeleteId)?.name ?? "this company"} and its data permanently? This cannot be undone.`}
      >
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirmDeleteId(null)} disabled={deleting}>Cancel</Button>
          <Button variant="destructive" onClick={() => void deleteCompany(confirmDeleteId!)} disabled={deleting}>{deleting ? "Deleting…" : "Delete"}</Button>
        </div>
      </Dialog>
    </div>
  );
}
