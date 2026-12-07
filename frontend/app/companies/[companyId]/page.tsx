"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import Link from "next/link";
import { ArrowUpRight, Plus, Trash2 } from "lucide-react";
import { companyProfileFormSchema, growthObjectiveSchema } from "@/lib/validation";
import { BUSINESS_MODELS, COMPANY_STAGES, GROWTH_OBJECTIVE_TYPES, REVENUE_MODELS } from "@/lib/validation";
import type { Company, CompanyBusinessModel, CompanyProfile, CompanyStage, GrowthObjective, RevenueModel } from "@/types";
import { useApi } from "@/hooks/use-api";
import { growthosApi } from "@/lib/api";
import { Breadcrumbs, PageHeader } from "@/components/layout/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import type { ReactNode } from "react";

type CompanyProfileFormValues = z.infer<typeof companyProfileFormSchema>;

type ObjectiveDraft = { objectiveType: string; customObjective: string; isPrimary: boolean };

const BUSINESS_MODEL_LABELS: Record<CompanyBusinessModel, string> = {
  saas: "SaaS",
  ecommerce: "E-commerce",
  agency: "Digital agency",
  services: "Online services",
  other: "Other",
};

const COMPANY_STAGE_LABELS: Record<CompanyStage, string> = {
  startup: "Startup",
  growth: "Growth",
  scale: "Scale",
  enterprise: "Enterprise",
};

const REVENUE_MODEL_LABELS: Record<RevenueModel, string> = {
  subscription: "Subscription",
  transactional: "Transactional",
  freemium: "Freemium",
  sales_led: "Sales-led",
  other: "Other",
};

const OBJECTIVE_LABELS: Record<string, string> = {
  revenue: "Revenue growth",
  customer_acquisition: "Customer acquisition",
  conversion: "Conversion improvement",
  retention: "Retention",
  lead_generation: "Lead generation",
  other: "Other",
};

const DEFAULT_FORM_VALUES: CompanyProfileFormValues = {
  name: "",
  website: "",
  businessModel: "other",
  industry: "",
  businessStage: "startup",
  revenueModel: "other",
  primaryMarket: "",
  companyDescription: "",
  targetAudience: "",
  mainProductOrService: "",
  positioningStatement: "",
  competitiveLandscape: "",
  marketContext: "",
  productDescription: "",
};

function FormSection({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return (
    <Card>
      <CardHeader className="border-b border-line px-5 py-4">
        <h2 className="font-display text-lg leading-tight text-fg">{title}</h2>
        <p className="mt-1 text-xs leading-relaxed text-fg-muted">{description}</p>
      </CardHeader>
      <CardContent className="space-y-4 p-5">{children}</CardContent>
    </Card>
  );
}

export default function CompanyProfilePage() {
  const params = useParams<{ companyId: string }>();
  const companyId = params.companyId;
  const company = useApi<Company>(() => growthosApi.getCompany(companyId), `company:${companyId}`);
  const profile = useApi<CompanyProfile | null>(() => growthosApi.getCompanyProfile(companyId), `company-profile:${companyId}`);
  const [refreshKey, setRefreshKey] = useState(0);
  const objectives = useApi<GrowthObjective[]>(
    () => growthosApi.listGrowthObjectives(companyId),
    `company-objectives:${companyId}:${refreshKey}`
  );
  const toast = useToast();

  const form = useForm<CompanyProfileFormValues>({
    resolver: zodResolver(companyProfileFormSchema),
    mode: "onChange",
    defaultValues: DEFAULT_FORM_VALUES,
  });

  useEffect(() => {
    if (!company.data) return;
    const current = form.getValues();
    form.reset({
      name: company.data.name,
      website: company.data.website,
      businessModel: company.data.businessModel,
      industry: company.data.industry,
      businessStage: company.data.businessStage,
      revenueModel: company.data.revenueModel,
      primaryMarket: company.data.primaryMarket,
      companyDescription: company.data.companyDescription,
      targetAudience: company.data.targetAudience,
      mainProductOrService: company.data.mainProductOrService,
      // A failed profile read must not empty these fields: saving would then
      // overwrite the stored profile with blanks.
      positioningStatement: profile.error ? current.positioningStatement : profile.data?.positioningStatement ?? "",
      competitiveLandscape: profile.error ? current.competitiveLandscape : profile.data?.competitiveLandscape ?? "",
      marketContext: profile.error ? current.marketContext : profile.data?.marketContext ?? "",
      productDescription: profile.error ? current.productDescription : profile.data?.productDescription ?? "",
    });
  }, [company.data, profile.data, profile.error, form]);

  const [saving, setSaving] = useState(false);
  const [objectiveDialogOpen, setObjectiveDialogOpen] = useState(false);
  const [objectiveDraft, setObjectiveDraft] = useState<ObjectiveDraft>({ objectiveType: "revenue", customObjective: "", isPrimary: true });
  const [savingObjective, setSavingObjective] = useState(false);
  const [deletingObjectiveId, setDeletingObjectiveId] = useState<string | null>(null);

  async function onSave(values: CompanyProfileFormValues) {
    setSaving(true);
    try {
      await growthosApi.updateCompany(companyId, {
        name: values.name,
        // Send "" so clearing the field actually removes the stored website.
        website: values.website ?? "",
        businessModel: values.businessModel,
        industry: values.industry,
        businessStage: values.businessStage,
        revenueModel: values.revenueModel,
        companyDescription: values.companyDescription,
        targetAudience: values.targetAudience,
        mainProductOrService: values.mainProductOrService,
        primaryMarket: values.primaryMarket,
      });
      await growthosApi.upsertCompanyProfile(companyId, {
        positioningStatement: values.positioningStatement ?? "",
        competitiveLandscape: values.competitiveLandscape ?? "",
        marketContext: values.marketContext ?? "",
        productDescription: values.productDescription ?? "",
      });
      toast.success("Company saved");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to save the company.");
    } finally {
      setSaving(false);
    }
  }

  async function saveObjective() {
    setSavingObjective(true);
    try {
      const parsed = growthObjectiveSchema.safeParse({
        objectiveType: objectiveDraft.objectiveType,
        customObjective: objectiveDraft.customObjective.trim() || undefined,
        isPrimary: objectiveDraft.isPrimary,
      });
      if (!parsed.success) {
        toast.error(parsed.error.issues[0]?.message ?? "Invalid objective.");
        return;
      }
      await growthosApi.createGrowthObjective(companyId, parsed.data);
      toast.success("Growth objective added");
      setObjectiveDialogOpen(false);
      setRefreshKey((key) => key + 1);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to add the objective.");
    } finally {
      setSavingObjective(false);
    }
  }

  async function deleteObjective(objectiveId: string) {
    setDeletingObjectiveId(objectiveId);
    try {
      await growthosApi.deleteGrowthObjective(companyId, objectiveId);
      toast.success("Growth objective deleted");
      setRefreshKey((key) => key + 1);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to delete the objective.");
    } finally {
      setDeletingObjectiveId(null);
    }
  }

  const companyName = company.data?.name ?? "Company";
  const objectiveList = objectives.data ?? [];

  return (
    <>
      <Breadcrumbs items={[{ label: "Companies", href: "/companies" }, { label: companyName }]} />
      <PageHeader
        eyebrow="Company profile"
        title={companyName}
        description="Identity, business context and growth objectives. These details ground research and diagnosis."
        actions={
          <Link href="/bi">
            <Button variant="secondary">
              Open research <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
          </Link>
        }
      />

      {company.loading ? (
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_20rem]">
          <Card className="space-y-3 p-5">
            <Skeleton className="h-6 w-40" />
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-24 w-full" />
          </Card>
          <Card className="space-y-3 p-5">
            <Skeleton className="h-6 w-32" />
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-3/4" />
          </Card>
        </div>
      ) : company.error ? (
        <EmptyState title="Couldn't load the company" description={company.error} />
      ) : company.data ? (
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_20rem] xl:grid-cols-[minmax(0,1fr)_22rem]">
          <form className="space-y-5" onSubmit={form.handleSubmit(onSave)}>
            <FormSection title="Identity" description="The name, website and category this company is known by.">
              <div className="grid gap-4 sm:grid-cols-2">
                <Input label="Company name" {...form.register("name")} error={form.formState.errors.name?.message} />
                <Input label="Website" {...form.register("website")} error={form.formState.errors.website?.message} placeholder="https://example.com" />
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <Select
                  label="Business model"
                  value={form.watch("businessModel")}
                  onChange={(value) => form.setValue("businessModel", value as CompanyBusinessModel)}
                  options={BUSINESS_MODELS.map((model) => ({ value: model, label: BUSINESS_MODEL_LABELS[model] }))}
                  error={form.formState.errors.businessModel?.message}
                />
                <Input label="Industry" {...form.register("industry")} />
              </div>
            </FormSection>

            <FormSection title="Business overview" description="What the company does and who it serves — used as research context.">
              <Textarea label="Company description" rows={3} {...form.register("companyDescription")} />
              <Textarea label="Target audience" rows={2} {...form.register("targetAudience")} />
              <Textarea label="Main product or service" rows={2} {...form.register("mainProductOrService")} />
            </FormSection>

            <FormSection title="Business context" description="Stage, revenue model and primary market.">
              <div className="grid gap-4 sm:grid-cols-2">
                <Select
                  label="Business stage"
                  value={form.watch("businessStage")}
                  onChange={(value) => form.setValue("businessStage", value as CompanyStage)}
                  options={COMPANY_STAGES.map((stage) => ({ value: stage, label: COMPANY_STAGE_LABELS[stage] }))}
                />
                <Select
                  label="Revenue model"
                  value={form.watch("revenueModel")}
                  onChange={(value) => form.setValue("revenueModel", value as RevenueModel)}
                  options={REVENUE_MODELS.map((model) => ({ value: model, label: REVENUE_MODEL_LABELS[model] }))}
                />
              </div>
              <Input label="Primary market" {...form.register("primaryMarket")} />
            </FormSection>

            <FormSection title="Business intelligence" description="Positioning, market context and competitor landscape.">
              <Textarea label="Positioning statement" rows={2} {...form.register("positioningStatement")} />
              <Textarea label="Market context" rows={2} {...form.register("marketContext")} />
              <Textarea label="Competitive landscape" rows={2} {...form.register("competitiveLandscape")} />
              <Textarea label="Product description" rows={2} {...form.register("productDescription")} />
            </FormSection>

            <div className="flex flex-col gap-3 border-t border-line pt-5 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0">
                <p className="text-[11px] leading-relaxed text-fg-subtle">
                  Changes apply to research, diagnosis and opportunities for this company.
                </p>
                {profile.error ? (
                  <p role="alert" className="mt-1 text-xs text-destructive">
                    Could not load the saved intelligence profile ({profile.error}). Saving is disabled so the existing text is not overwritten.
                  </p>
                ) : null}
              </div>
              <Button type="submit" variant="primary" disabled={saving || Boolean(profile.error)} className="shrink-0">
                {saving ? "Saving…" : "Save changes"}
              </Button>
            </div>
          </form>

          <aside className="space-y-5">
            <Card>
              <CardHeader className="border-b border-line px-5 py-4">
                <h2 className="font-display text-lg leading-tight text-fg">At a glance</h2>
              </CardHeader>
              <CardContent className="space-y-4 p-5">
                <div className="flex items-start gap-3">
                  <span className="flex h-10 w-10 shrink-0 items-center justify-center bg-logo-red font-display text-xl leading-none text-cream">
                    {company.data.name.trim().charAt(0).toUpperCase() || "C"}
                  </span>
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold text-fg">{company.data.name}</p>
                    {company.data.website ? (
                      <a
                        href={company.data.website}
                        target="_blank"
                        rel="noreferrer"
                        className="mt-0.5 block truncate font-mono text-[11px] text-fg-subtle hover:text-accent"
                      >
                        {company.data.website}
                      </a>
                    ) : null}
                  </div>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  <Badge color="blue">{BUSINESS_MODEL_LABELS[company.data.businessModel]}</Badge>
                  <Badge>{COMPANY_STAGE_LABELS[company.data.businessStage]}</Badge>
                  <Badge>{REVENUE_MODEL_LABELS[company.data.revenueModel]}</Badge>
                </div>
                <dl className="space-y-2.5 border-t border-line pt-4 text-sm">
                  <div className="flex items-baseline justify-between gap-3">
                    <dt className="text-xs text-fg-subtle">Industry</dt>
                    <dd className="text-right text-fg">{company.data.industry || "—"}</dd>
                  </div>
                  <div className="flex items-baseline justify-between gap-3">
                    <dt className="text-xs text-fg-subtle">Primary market</dt>
                    <dd className="text-right text-fg">{company.data.primaryMarket || "—"}</dd>
                  </div>
                  <div className="flex items-baseline justify-between gap-3">
                    <dt className="text-xs text-fg-subtle">Objectives</dt>
                    <dd className="text-right text-fg tabular-nums">{objectiveList.length}</dd>
                  </div>
                </dl>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex-row items-start justify-between gap-2 border-b border-line px-5 py-4">
                <div>
                  <h2 className="font-display text-lg leading-tight text-fg">Growth objectives</h2>
                  <p className="mt-1 text-xs text-fg-muted">Primary and secondary goals.</p>
                </div>
                <Button size="sm" variant="secondary" onClick={() => setObjectiveDialogOpen(true)}>
                  <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                  Add
                </Button>
              </CardHeader>
              <div className="thin-scroll overflow-x-auto">
                {objectives.loading ? (
                  <div className="space-y-2 p-4">
                    <Skeleton className="h-8 w-full" />
                    <Skeleton className="h-8 w-full" />
                  </div>
                ) : objectiveList.length === 0 ? (
                  <p className="p-5 text-sm text-fg-muted">No growth objectives recorded yet.</p>
                ) : (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Objective</TableHead>
                        <TableHead>Primary</TableHead>
                        <TableHead />
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {objectiveList.map((objective) => (
                        <TableRow key={objective.id}>
                          <TableCell className="max-w-[12rem]">
                            <span className="block truncate font-medium text-fg">
                              {OBJECTIVE_LABELS[objective.objectiveType] ?? objective.objectiveType}
                            </span>
                            {objective.customObjective ? (
                              <span className="mt-0.5 block truncate text-xs text-fg-muted">{objective.customObjective}</span>
                            ) : null}
                          </TableCell>
                          <TableCell>
                            <Badge color={objective.isPrimary ? "green" : "default"}>{objective.isPrimary ? "Primary" : "Secondary"}</Badge>
                          </TableCell>
                          <TableCell className="text-right">
                            <button
                              type="button"
                              aria-label={`Delete objective ${OBJECTIVE_LABELS[objective.objectiveType]}`}
                              onClick={() => void deleteObjective(objective.id)}
                              disabled={deletingObjectiveId === objective.id}
                              className="rounded-md p-1.5 text-fg-subtle transition-colors hover:bg-destructive-soft hover:text-destructive disabled:opacity-50"
                            >
                              <Trash2 className="h-4 w-4" />
                            </button>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </div>
            </Card>
          </aside>
        </div>
      ) : null}

      <Dialog open={objectiveDialogOpen} onClose={() => setObjectiveDialogOpen(false)} title="Add growth objective">
        <div className="space-y-4">
          <Select
            label="Objective"
            value={objectiveDraft.objectiveType}
            onChange={(value) => setObjectiveDraft((draft) => ({ ...draft, objectiveType: value }))}
            options={GROWTH_OBJECTIVE_TYPES.map((type) => ({ value: type, label: OBJECTIVE_LABELS[type] }))}
          />
          {objectiveDraft.objectiveType === "other" ? (
            <Input
              label="Custom objective"
              value={objectiveDraft.customObjective}
              onChange={(event) => setObjectiveDraft((draft) => ({ ...draft, customObjective: event.target.value }))}
              placeholder="e.g. Improve retention among free users"
            />
          ) : null}
          <label className="flex cursor-pointer items-center gap-2 text-sm text-fg">
            <input
              type="checkbox"
              checked={objectiveDraft.isPrimary}
              onChange={(event) => setObjectiveDraft((draft) => ({ ...draft, isPrimary: event.target.checked }))}
              className="h-4 w-4 accent-accent"
            />
            Make this the primary objective
          </label>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setObjectiveDialogOpen(false)}>
              Cancel
            </Button>
            <Button variant="primary" onClick={() => void saveObjective()} disabled={savingObjective}>
              {savingObjective ? "Adding…" : "Add objective"}
            </Button>
          </div>
        </div>
      </Dialog>
    </>
  );
}
