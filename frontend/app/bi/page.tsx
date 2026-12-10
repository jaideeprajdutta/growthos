"use client";

import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { companyProfileFormSchema, BUSINESS_MODELS, COMPANY_STAGES, REVENUE_MODELS } from "@/lib/validation";
import type { Company, CompanyProfile, IntelligenceProfile } from "@/types";
import Link from "next/link";
import { ArrowUpRight, Sparkles } from "lucide-react";
import { useActiveCompany } from "@/hooks/use-active-company";
import { useApi } from "@/hooks/use-api";
import { growthosApi } from "@/lib/api";
import { Breadcrumbs, PageHeader } from "@/components/layout/page-header";
import { ResearchPanel } from "@/components/shared/research-panel";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { formatDate } from "@/lib/utils";

type CompanyProfileFormValues = z.infer<typeof companyProfileFormSchema>;

const DEFAULT_VALUES: CompanyProfileFormValues = {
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

const BUSINESS_MODEL_LABELS: Record<Company["businessModel"], string> = {
  saas: "SaaS",
  ecommerce: "E-commerce",
  agency: "Digital agency",
  services: "Online services",
  other: "Other",
};

const COMPANY_STAGE_LABELS: Record<Company["businessStage"], string> = {
  startup: "Startup",
  growth: "Growth",
  scale: "Scale",
  enterprise: "Enterprise",
};

const REVENUE_MODEL_LABELS: Record<Company["revenueModel"], string> = {
  subscription: "Subscription",
  transactional: "Transactional",
  freemium: "Freemium",
  sales_led: "Sales-led",
  other: "Other",
};

function ProfileSection({ title, description, children }: { title: string; description: string; children: React.ReactNode }) {
  return (
    <section className="grid gap-5 border-b border-line px-5 py-6 last:border-0 sm:px-6 lg:grid-cols-[13rem_minmax(0,1fr)] lg:gap-8">
      <div>
        <h2 className="font-display text-lg leading-tight text-fg">{title}</h2>
        <p className="mt-1.5 text-xs leading-relaxed text-fg-muted">{description}</p>
      </div>
      <div className="min-w-0 space-y-4">{children}</div>
    </section>
  );
}

export default function BusinessIntelligencePage() {
  const { company, loading, error } = useActiveCompany();
  const companyId = company?.id ?? "";
  const profile = useApi<CompanyProfile | null>(companyId ? () => growthosApi.getCompanyProfile(companyId) : null, `company-profile-${companyId}`);
  const form = useForm<CompanyProfileFormValues>({ resolver: zodResolver(companyProfileFormSchema), mode: "onChange", defaultValues: DEFAULT_VALUES });
  const [saving, setSaving] = useState(false);
  const toast = useToast();

  useEffect(() => {
    if (!company) return;
    const current = form.getValues();
    form.reset({
      name: company.name,
      website: company.website,
      businessModel: company.businessModel,
      industry: company.industry,
      businessStage: company.businessStage,
      revenueModel: company.revenueModel,
      primaryMarket: company.primaryMarket,
      companyDescription: company.companyDescription,
      targetAudience: company.targetAudience,
      mainProductOrService: company.mainProductOrService,
      // A failed profile read must not empty these fields: saving would then
      // overwrite the stored profile with blanks.
      positioningStatement: profile.error ? current.positioningStatement : profile.data?.positioningStatement ?? "",
      competitiveLandscape: profile.error ? current.competitiveLandscape : profile.data?.competitiveLandscape ?? "",
      marketContext: profile.error ? current.marketContext : profile.data?.marketContext ?? "",
      productDescription: profile.error ? current.productDescription : profile.data?.productDescription ?? "",
    });
  }, [company, profile.data, profile.error, form]);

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
      toast.success("Saved");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to save the company.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <Breadcrumbs items={[{ label: "Companies", href: "/companies" }, { label: "Business Intelligence" }]} />
      <PageHeader
        eyebrow="Stage 01 · Research"
        title="Business Intelligence"
        description="Structured information about the company: overview, product, audience, market, competitors and positioning. This context grounds every diagnosis."
        actions={
          <Link href="/diagnosis">
            <Button variant="secondary">
              Growth Diagnosis <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
          </Link>
        }
      />
      {loading ? (
        <Card className="space-y-3 p-5">
          <div className="grid gap-3 sm:grid-cols-2"><Skeleton className="h-9 w-40" /><Skeleton className="h-9 w-56" /></div>
          <Skeleton className="h-9 w-full" />
        </Card>
      ) : error ? (
        <EmptyState title="Couldn't load the company" description={error} />
      ) : !company ? (
        <EmptyState
          title="No active company yet"
          description="Add a company to record business intelligence for it."
          action={<Link href="/companies/onboarding"><Button>Add a company</Button></Link>}
        />
      ) : (
        <form onSubmit={form.handleSubmit(onSave)} className="space-y-6">
          <Card className="overflow-hidden">
            <ProfileSection title="Company overview" description="Name, website and industry.">
              <div className="grid gap-4 sm:grid-cols-2">
                <Input label="Company name" {...form.register("name")} error={form.formState.errors.name?.message} />
                <Input label="Website" {...form.register("website")} error={form.formState.errors.website?.message} />
              </div>
              <Input label="Industry" {...form.register("industry")} />
            </ProfileSection>

            <ProfileSection title="Product and service" description="What the company sells and describes.">
              <Input label="Main product or service" {...form.register("mainProductOrService")} />
              <Textarea label="Company description" rows={4} {...form.register("companyDescription")} error={form.formState.errors.companyDescription?.message} />
              <Textarea label="Product description" rows={4} {...form.register("productDescription")} error={form.formState.errors.productDescription?.message} />
            </ProfileSection>

            <ProfileSection title="Target audience" description="Who the company serves.">
              <Textarea label="Target audience" rows={4} {...form.register("targetAudience")} error={form.formState.errors.targetAudience?.message} />
              <Input label="Primary market" {...form.register("primaryMarket")} />
            </ProfileSection>

            <ProfileSection title="Market context" description="How the market is structured.">
              <Textarea label="Market context" rows={4} {...form.register("marketContext")} error={form.formState.errors.marketContext?.message} />
            </ProfileSection>

            <ProfileSection title="Competitor research" description="Landscape of relevant competitors.">
              <Textarea label="Competitive landscape" rows={4} {...form.register("competitiveLandscape")} error={form.formState.errors.competitiveLandscape?.message} />
            </ProfileSection>

            <ProfileSection title="Positioning" description="The business position in the market.">
              <Textarea label="Positioning statement" rows={4} {...form.register("positioningStatement")} error={form.formState.errors.positioningStatement?.message} />
            </ProfileSection>

            <ProfileSection title="Business model" description="How the company makes money.">
              <div className="grid gap-4 sm:grid-cols-3">
                <Select label="Business model" value={form.watch("businessModel")} onChange={(value) => form.setValue("businessModel", value as Company["businessModel"])} options={BUSINESS_MODELS.map((model) => ({ value: model, label: BUSINESS_MODEL_LABELS[model] }))} />
                <Select label="Business stage" value={form.watch("businessStage")} onChange={(value) => form.setValue("businessStage", value as Company["businessStage"])} options={COMPANY_STAGES.map((stage) => ({ value: stage, label: COMPANY_STAGE_LABELS[stage] }))} />
                <Select label="Revenue model" value={form.watch("revenueModel")} onChange={(value) => form.setValue("revenueModel", value as Company["revenueModel"])} options={REVENUE_MODELS.map((model) => ({ value: model, label: REVENUE_MODEL_LABELS[model] }))} />
              </div>
            </ProfileSection>
          </Card>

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
      )}
      {company && <ResearchPanel company={company} />}
      {company && <IntelligenceOverview companyId={company.id} />}
    </>
  );
}

function IntelligenceOverview({ companyId }: { companyId: string }) {
  const [refreshKey, setRefreshKey] = useState(0);
  const profile = useApi<IntelligenceProfile | null>(() => growthosApi.getIntelligenceProfile(companyId), `bi-intelligence-${companyId}-${refreshKey}`);
  const [generating, setGenerating] = useState(false);
  const toast = useToast();

  async function generateReport() {
    setGenerating(true);
    try {
      const report = await growthosApi.generateIntelligenceReport(companyId, true);
      const grounding = (report.aiUsageJson as { grounding?: { unsupportedClaimCount?: number } } | null)?.grounding;
      if (grounding?.unsupportedClaimCount) {
        toast.info(
          `Report v${report.version} saved with ${report.findingsCount} findings; ${grounding.unsupportedClaimCount} unsupported claim(s) were withheld.`
        );
      } else {
        toast.success(`Report v${report.version} generated with ${report.findingsCount} findings.`);
      }
      setRefreshKey((key) => key + 1);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to generate the report.");
    } finally {
      setGenerating(false);
    }
  }

  return (
    <Card className="mt-6 overflow-hidden">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-4 sm:px-6">
        <div>
          <h2 className="font-display text-lg leading-tight text-fg">Business intelligence profile</h2>
          <p className="mt-1 text-xs text-fg-muted">A structured reading of the company, generated from recorded evidence.</p>
        </div>
        <Button variant="secondary" size="sm" disabled={generating} onClick={() => void generateReport()}>
          <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
          {generating ? "Generating…" : profile.data ? "Regenerate report" : "Generate report"}
        </Button>
      </div>
      <CardContent className="p-5 sm:p-6">
        {profile.loading ? (
          <div className="space-y-2"><Skeleton className="h-4 w-48" /><Skeleton className="h-4 w-full" /><Skeleton className="h-4 w-2/3" /></div>
        ) : profile.error ? (
          <p className="text-sm text-destructive">{profile.error}</p>
        ) : !profile.data ? (
          <p className="text-sm leading-relaxed text-fg-muted">
            No intelligence profile yet. Generate a report to create one from research evidence.
          </p>
        ) : (
          <div className="space-y-5">
            <dl className="grid gap-5 sm:grid-cols-2">
              {[
                ["Value proposition", profile.data.valueProposition],
                ["Target audience", profile.data.targetAudience],
                ["Customer pain points", profile.data.customerPainPoints],
                ["Pricing model", profile.data.pricingModel],
                ["Key differentiators", profile.data.keyDifferentiators],
              ].map(([label, value]) => (
                <div key={label} className="min-w-0">
                  <dt className="eyebrow">{label}</dt>
                  <dd className="mt-1.5 max-h-28 overflow-y-auto whitespace-pre-wrap text-sm leading-relaxed text-fg thin-scroll">{value || "Not available."}</dd>
                </div>
              ))}
            </dl>
            <p className="meta border-t border-line pt-3">
              Version {profile.data.version} — {profile.data.refreshedAt ? formatDate(profile.data.refreshedAt) : "not yet"}
            </p>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
