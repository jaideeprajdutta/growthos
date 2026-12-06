"use client";

import { useState } from "react";
import Link from "next/link";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/layout/page-header";
import { Select } from "@/components/ui/select";
import { StatusBadge } from "@/components/shared/status-badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useToast } from "@/components/ui/toast";
import { integrationSchema, INTEGRATION_PROVIDERS, INTEGRATION_STATUSES } from "@/lib/validation";
import { formatTimestamp } from "@/lib/utils";
import { useActiveCompany } from "@/hooks/use-active-company";
import { useApi } from "@/hooks/use-api";
import { useMediaQuery } from "@/hooks/use-media-query";
import { growthosApi } from "@/lib/api";
import type { Integration } from "@/types";
import type { z } from "zod";

const KNOWN_INTEGRATIONS = [
  { provider: "google_analytics", label: "Google Analytics" },
  { provider: "google_search_console", label: "Google Search Console" },
  { provider: "hubspot", label: "HubSpot" },
  { provider: "shopify", label: "Shopify" },
  { provider: "stripe", label: "Stripe" },
  { provider: "meta_ads", label: "Meta Ads" },
  { provider: "google_ads", label: "Google Ads" },
  { provider: "crm", label: "CRM (Salesforce, HubSpot)" },
  { provider: "other", label: "Other" },
];

const PROVIDER_LABELS: Record<string, string> = Object.fromEntries(KNOWN_INTEGRATIONS.map((item) => [item.provider, item.label]));

const STATUS_LABELS: Record<string, string> = {
  configured: "Configured",
  connected: "Connected",
  disconnected: "Disconnected",
  error: "Error",
};

const STATUS_OPTIONS = INTEGRATION_STATUSES.map((status) => ({ value: status, label: STATUS_LABELS[status] ?? status }));

type IntegrationFormValues = z.infer<typeof integrationSchema>;

const EMPTY_FORM_VALUES: IntegrationFormValues = { provider: "other", status: "configured", settings: "" };

export default function IntegrationsPage() {
  const { company: activeCompany, loading, error } = useActiveCompany();
  const companyId = activeCompany?.id ?? "";
  const [refreshKey, setRefreshKey] = useState(0);
  const { data: integrations, loading: loadingIntegrations } = useApi<Integration[]>(
    companyId ? () => growthosApi.listIntegrations(companyId) : null,
    `integrations-${companyId}-${refreshKey}`
  );
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editing, setEditing] = useState<Integration | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [settingsError, setSettingsError] = useState<string | null>(null);
  const toast = useToast();
  const isWide = useMediaQuery("(min-width: 1024px)");
  const refresh = () => setRefreshKey((key) => key + 1);

  const form = useForm<IntegrationFormValues>({
    resolver: zodResolver(integrationSchema),
    mode: "onChange",
    defaultValues: EMPTY_FORM_VALUES,
  });

  async function saveIntegration(values: IntegrationFormValues) {
    setSubmitting(true);
    try {
      const settingsText = values.settings?.trim() ?? "";
      let settings: Record<string, unknown> | undefined;
      if (settingsText) {
        try {
          const parsed: unknown = JSON.parse(settingsText);
          if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error("not a JSON object");
          settings = parsed as Record<string, unknown>;
        } catch {
          const message = "Settings must be a valid JSON object, e.g. {}.";
          setSettingsError(message);
          toast.error(message);
          return;
        }
      }
      if (editing) {
        await growthosApi.updateIntegration(companyId, editing.id, { provider: values.provider, status: values.status, settings });
        toast.success("Integration updated");
      } else {
        await growthosApi.createIntegration(companyId, { provider: values.provider, status: values.status, settings });
        toast.success("Integration recorded");
      }
      setDialogOpen(false);
      setEditing(null);
      form.reset(EMPTY_FORM_VALUES);
      refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to save the integration.");
    } finally {
      setSubmitting(false);
    }
  }

  async function deleteIntegration(integrationId: string) {
    setDeleting(true);
    try {
      await growthosApi.deleteIntegration(companyId, integrationId);
      toast.success("Integration removed");
      setConfirmDeleteId(null);
      refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to delete the integration.");
    } finally {
      setDeleting(false);
    }
  }

  const catalog = integrations ?? [];
  const openAdd = () => {
    setEditing(null);
    setSettingsError(null);
    setDialogOpen(true);
    form.reset(EMPTY_FORM_VALUES);
  };
  const openEdit = (integration: Integration) => {
    setEditing(integration);
    setSettingsError(null);
    setDialogOpen(true);
    form.reset({
      provider: integration.provider,
      status: integration.status,
      settings: integration.settings ? JSON.stringify(integration.settings, null, 2) : "",
    });
  };

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Data · Connections"
        title="Integrations"
        description="A manual catalog of integrations for the active company. This deployment does not connect to third-party accounts or sync their data."
        actions={<Button variant="primary" onClick={openAdd}><Plus className="h-4 w-4" aria-hidden="true" /> Record integration</Button>}
      />

      {loading ? (
        <Card className="space-y-3 p-5">
          <div className="h-4 w-36 rounded bg-line/70" />
          <div className="h-3 w-64 rounded bg-line/70" />
        </Card>
      ) : error ? (
        <EmptyState title="Couldn't load the workspace" description={error} />
      ) : !activeCompany ? (
        <EmptyState
          title="No active company yet"
          description="Add a company first — integrations are recorded per company."
          action={<Link href="/companies/onboarding"><Button>Add a company</Button></Link>}
        />
      ) : loadingIntegrations ? (
        <Card className="space-y-3 p-5">
          <div className="h-4 w-36 rounded bg-line/70" />
          <div className="h-3 w-48 rounded bg-line/70" />
        </Card>
      ) : (
        <>
          <section aria-labelledby="provider-catalog-heading">
            <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
              <div>
                <h2 id="provider-catalog-heading" className="font-display text-xl leading-tight text-fg">Provider catalog</h2>
                <p className="mt-1 text-xs text-fg-muted">Manual records only — none of these providers is connected in this deployment.</p>
              </div>
              <p className="meta">{KNOWN_INTEGRATIONS.length} providers</p>
            </div>
            <Card className="overflow-hidden">
              <ul className="grid sm:grid-cols-2 lg:grid-cols-3">
                {KNOWN_INTEGRATIONS.map((integration) => (
                  <li
                    key={integration.provider}
                    className="flex items-center justify-between gap-3 border-b border-line px-4 py-3 last:border-0 sm:[&:nth-last-child(-n+2)]:border-b-0 lg:[&:nth-last-child(-n+3)]:border-b-0"
                  >
                    <span className="min-w-0 text-[13px] leading-snug text-fg">{integration.label}</span>
                    <Badge className="shrink-0 whitespace-nowrap">Not connected</Badge>
                  </li>
                ))}
              </ul>
            </Card>
          </section>

          <section aria-labelledby="configured-integrations-heading">
            <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
              <div>
                <h2 id="configured-integrations-heading" className="font-display text-xl leading-tight text-fg">Configured integrations</h2>
                <p className="mt-1 text-xs text-fg-muted">Manual integration records for this company.</p>
              </div>
              <p className="meta">{catalog.length} recorded</p>
            </div>
            <Card className="overflow-hidden">
              {catalog.length === 0 ? (
                <div className="p-5">
                  <EmptyState
                    title="No integrations configured"
                    description="Record an integration to keep a manual record of the tools this company uses."
                    action={<Button variant="primary" size="sm" onClick={openAdd}><Plus className="h-3.5 w-3.5" aria-hidden="true" /> Record integration</Button>}
                  />
                </div>
              ) : (
                <>
                {isWide ? (
                <div className="scroll-x">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Provider</TableHead>
                        <TableHead>Status</TableHead>
                        <TableHead className="hidden lg:table-cell">Recorded at</TableHead>
                        <TableHead className="text-right">Manage</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {catalog.map((integration) => {
                        const label = PROVIDER_LABELS[integration.provider] ?? integration.provider;
                        return (
                          <TableRow key={integration.id}>
                            <TableCell className="font-medium text-fg">{label}</TableCell>
                            <TableCell><StatusBadge status={integration.status} /></TableCell>
                            <TableCell className="hidden whitespace-nowrap text-[11px] text-fg-subtle lg:table-cell">
                              {integration.connectedAt ? formatTimestamp(integration.connectedAt) : "—"}
                            </TableCell>
                            <TableCell>
                              <div className="flex items-center justify-end gap-0.5">
                                <button
                                  type="button"
                                  aria-label={`Edit ${label}`}
                                  onClick={() => openEdit(integration)}
                                  className="rounded-md p-1.5 text-fg-subtle transition-colors hover:bg-bg-muted hover:text-fg"
                                >
                                  <Pencil className="h-4 w-4" aria-hidden="true" />
                                </button>
                                <button
                                  type="button"
                                  aria-label={`Delete ${label}`}
                                  onClick={() => setConfirmDeleteId(integration.id)}
                                  className="rounded-md p-1.5 text-fg-subtle transition-colors hover:bg-destructive-soft hover:text-destructive"
                                >
                                  <Trash2 className="h-4 w-4" aria-hidden="true" />
                                </button>
                              </div>
                            </TableCell>
                          </TableRow>
                        );
                      })}
                    </TableBody>
                  </Table>
                </div>
                ) : (
                <div className="space-y-3 p-4">
                  {catalog.map((integration) => {
                    const label = PROVIDER_LABELS[integration.provider] ?? integration.provider;
                    return (
                      <article key={integration.id} className="rounded-[var(--radius-card)] border border-line bg-bg-muted/30 p-4">
                        <div className="flex items-start justify-between gap-3">
                          <p className="text-[13px] font-semibold text-fg">{label}</p>
                          <StatusBadge status={integration.status} className="shrink-0" />
                        </div>
                        <p className="mt-2 text-[10px] uppercase tracking-[0.1em] text-fg-subtle">
                          {integration.connectedAt ? `Recorded ${formatTimestamp(integration.connectedAt)}` : "No timestamp recorded"}
                        </p>
                        <div className="mt-2 flex justify-end gap-0.5 border-t border-line pt-2">
                          <button
                            type="button"
                            aria-label={`Edit ${label}`}
                            onClick={() => openEdit(integration)}
                            className="flex h-9 w-9 items-center justify-center rounded-[0.3rem] text-fg-subtle transition-colors hover:bg-bg-muted hover:text-fg"
                          >
                            <Pencil className="h-4 w-4" aria-hidden="true" />
                          </button>
                          <button
                            type="button"
                            aria-label={`Delete ${label}`}
                            onClick={() => setConfirmDeleteId(integration.id)}
                            className="flex h-9 w-9 items-center justify-center rounded-[0.3rem] text-fg-subtle transition-colors hover:bg-destructive-soft hover:text-destructive"
                          >
                            <Trash2 className="h-4 w-4" aria-hidden="true" />
                          </button>
                        </div>
                      </article>
                    );
                  })}
                </div>
                )}
                </>
              )}
            </Card>
          </section>
        </>
      )}

      <Dialog open={dialogOpen} onClose={() => setDialogOpen(false)} title={editing ? "Edit integration" : "Record an integration"} className="max-w-2xl">
        <div className="space-y-5">
          <div className="space-y-4">
            <p className="eyebrow">Connection</p>
            <Select label="Provider" value={form.watch("provider") ?? "other"} onChange={(value) => form.setValue("provider", value as IntegrationFormValues["provider"])} options={INTEGRATION_PROVIDERS.map((provider) => ({ value: provider, label: PROVIDER_LABELS[provider] ?? provider }))} error={form.formState.errors.provider?.message} />
            <Select label="Status" value={form.watch("status") ?? "configured"} onChange={(value) => form.setValue("status", value as IntegrationFormValues["status"])} options={STATUS_OPTIONS} error={form.formState.errors.status?.message} />
          </div>
          <div className="space-y-4 border-t border-line pt-5">
            <p className="eyebrow">Settings</p>
            <Input
              label="Settings (JSON object)"
              placeholder="{}"
              hint={'Optional. Enter a JSON object, e.g. {"projectId":"my-project"}.'}
              {...form.register("settings")}
              onInput={() => setSettingsError(null)}
              error={settingsError ?? undefined}
            />
          </div>
          <div className="flex justify-end gap-2 border-t border-line pt-5">
            <Button variant="secondary" onClick={() => setDialogOpen(false)} disabled={submitting}>Cancel</Button>
            <Button variant="primary" onClick={() => void form.handleSubmit((values) => void saveIntegration(values))()} disabled={submitting}>
              {submitting ? "Saving…" : editing ? "Update integration" : "Record integration"}
            </Button>
          </div>
        </div>
      </Dialog>

      <Dialog
        open={Boolean(confirmDeleteId)}
        onClose={() => setConfirmDeleteId(null)}
        title="Delete integration"
        description={`Delete ${catalog.find((item) => item.id === confirmDeleteId)?.provider ?? "this integration"}? This cannot be undone.`}
      >
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirmDeleteId(null)} disabled={deleting}>Cancel</Button>
          <Button variant="destructive" onClick={() => void deleteIntegration(confirmDeleteId!)} disabled={deleting}>{deleting ? "Deleting…" : "Delete"}</Button>
        </div>
      </Dialog>
    </div>
  );
}
