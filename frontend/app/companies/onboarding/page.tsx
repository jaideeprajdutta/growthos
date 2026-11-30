"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { ChevronLeft, RotateCcw } from "lucide-react";
import { BUSINESS_MODELS, GROWTH_OBJECTIVE_TYPES } from "@/lib/validation";
import type { Company, CompanyBusinessModel, GrowthObjectiveType } from "@/types";
import { growthosApi } from "@/lib/api";
import { trackProductEvent } from "@/lib/analytics";
import { Breadcrumbs, PageHeader } from "@/components/layout/page-header";
import { ContextualTip } from "@/components/shared/contextual-tip";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { cn } from "@/lib/utils";

// Only the six onboarding inputs live in this schema. Website is optional, but
// must be a valid URL when present. "Other" objectives require custom text.
const onboardingSchema = z
  .object({
    name: z.string().trim().min(1, "Company name is required.").max(120, "Company names can be at most 120 characters."),
    website: z
      .string()
      .trim()
      .refine((value) => value === "" || z.url().safeParse(value).success, {
        message: "Enter a valid website URL, e.g. https://example.com",
      }),
    businessModel: z
      .union([z.enum(BUSINESS_MODELS), z.literal("")])
      // Length check keeps the empty placeholder in the form's input type.
      .refine((value) => value.length > 0, { message: "Choose a business model." }),
    industry: z.string().trim().min(1, "Industry is required.").max(200, "Keep it under 200 characters."),
    targetAudience: z.string().trim().min(1, "Describe your target customers.").max(2000, "Keep it under 2000 characters."),
    objectiveType: z
      .union([z.enum(GROWTH_OBJECTIVE_TYPES), z.literal("")])
      .refine((value) => value.length > 0, { message: "Choose a primary growth objective." }),
    customObjective: z.string().trim().max(500, "Keep it under 500 characters."),
  })
  .refine((value) => value.objectiveType !== "other" || Boolean(value.customObjective), {
    message: "Describe your custom objective.",
    path: ["customObjective"],
  });

type OnboardingValues = z.infer<typeof onboardingSchema>;

const EMPTY_VALUES: OnboardingValues = {
  name: "",
  website: "",
  businessModel: "",
  industry: "",
  targetAudience: "",
  objectiveType: "",
  customObjective: "",
};

const STEPS = [
  { key: "company", title: "Company", description: "Tell us who you are and what you do." },
  { key: "focus", title: "Growth focus", description: "Set one primary objective and describe your customers." },
  { key: "review", title: "Review", description: "Check the answers before saving." },
] as const;

const COMPANY_FIELDS: (keyof OnboardingValues)[] = ["name", "website", "businessModel", "industry"];
const FOCUS_FIELDS: (keyof OnboardingValues)[] = ["objectiveType", "customObjective", "targetAudience"];

const DRAFT_KEY = "growthos:onboarding:draft:v1";

const BUSINESS_MODEL_LABELS: Record<CompanyBusinessModel, string> = {
  saas: "SaaS",
  ecommerce: "E-commerce",
  agency: "Digital agency",
  services: "Online services",
  other: "Other",
};

const OBJECTIVE_LABELS: Record<GrowthObjectiveType, string> = {
  revenue: "Revenue growth",
  customer_acquisition: "Customer acquisition",
  conversion: "Conversion improvement",
  retention: "Retention",
  lead_generation: "Lead generation",
  other: "Other",
};

function FieldRow({ note, children }: { note: string; children: ReactNode }) {
  return (
    <div className="grid gap-x-6 gap-y-3 rounded-lg border border-border p-4 sm:grid-cols-[minmax(0,1fr)_minmax(0,16rem)] sm:items-center">
      <div className="min-w-0 space-y-2">{children}</div>
      <p className="rounded-md bg-muted px-3 py-2 text-xs leading-relaxed text-fg-muted">
        <span className="font-medium text-fg">Why this matters.</span> {note}
      </p>
    </div>
  );
}

function SummaryRow({ label, value }: { label: string; value?: string }) {
  return (
    <div className="flex flex-col gap-0.5 border-b border-border py-2 last:border-0 sm:flex-row sm:justify-between sm:gap-6">
      <dt className="text-xs text-fg-muted">{label}</dt>
      <dd className="text-right text-sm font-medium text-fg">{value || "—"}</dd>
    </div>
  );
}

function readDraft(): Partial<OnboardingValues> {
  try {
    const raw = window.localStorage.getItem(DRAFT_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as Partial<Record<keyof OnboardingValues, unknown>>;
    const text = (key: keyof OnboardingValues) => (typeof parsed[key] === "string" ? (parsed[key] as string) : "");
    const businessModel = text("businessModel");
    const objectiveType = text("objectiveType");
    return {
      name: text("name"),
      website: text("website"),
      businessModel: BUSINESS_MODELS.includes(businessModel as CompanyBusinessModel)
        ? (businessModel as CompanyBusinessModel)
        : "",
      industry: text("industry"),
      targetAudience: text("targetAudience"),
      objectiveType: GROWTH_OBJECTIVE_TYPES.includes(objectiveType as GrowthObjectiveType)
        ? (objectiveType as GrowthObjectiveType)
        : "",
      customObjective: text("customObjective"),
    };
  } catch {
    // A corrupt or unavailable draft should never block onboarding.
    return {};
  }
}

export default function OnboardingPage() {
  const router = useRouter();
  const toast = useToast();
  const [step, setStep] = useState(0);
  const [submitting, setSubmitting] = useState(false);
  const [createdCompany, setCreatedCompany] = useState<Company | null>(null);
  const [draftReady, setDraftReady] = useState(false);
  const finishedRef = useRef(false);

  const form = useForm<OnboardingValues>({
    resolver: zodResolver(onboardingSchema),
    mode: "onChange",
    defaultValues: EMPTY_VALUES,
  });

  const name = form.watch("name");
  const website = form.watch("website");
  const businessModel = form.watch("businessModel");
  const industry = form.watch("industry");
  const targetAudience = form.watch("targetAudience");
  const objectiveType = form.watch("objectiveType");
  const customObjective = form.watch("customObjective");

  // Read the draft only after mount so server-rendered markup stays stable.
  useEffect(() => {
    form.reset({ ...EMPTY_VALUES, ...readDraft() });
    setDraftReady(true);
  }, [form]);

  // Persist as the user types; an empty form clears the draft entirely.
  useEffect(() => {
    if (!draftReady || finishedRef.current) return;
    const draft = { name, website, businessModel, industry, targetAudience, objectiveType, customObjective };
    try {
      const hasContent = Object.values(draft).some((value) => value.trim().length > 0);
      if (hasContent) window.localStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
      else window.localStorage.removeItem(DRAFT_KEY);
    } catch {
      // Storage can be unavailable in private browsing; the form still works.
    }
  }, [draftReady, name, website, businessModel, industry, targetAudience, objectiveType, customObjective]);

  function startOver() {
    finishedRef.current = false;
    form.reset(EMPTY_VALUES);
    setCreatedCompany(null);
    setStep(0);
    try {
      window.localStorage.removeItem(DRAFT_KEY);
    } catch {
      // Nothing to clear when storage is unavailable.
    }
    toast.info("Draft cleared", "You can start again whenever you're ready.");
  }

  async function next() {
    const fields = step === 0 ? COMPANY_FIELDS : FOCUS_FIELDS;
    if (await form.trigger(fields)) setStep((current) => Math.min(current + 1, STEPS.length - 1));
  }

  async function saveObjective(values: OnboardingValues, company: Company) {
    setSubmitting(true);
    try {
      await growthosApi.createGrowthObjective(company.id, {
        objectiveType: values.objectiveType as GrowthObjectiveType,
        customObjective: values.objectiveType === "other" ? values.customObjective.trim() : undefined,
        isPrimary: true,
      });
      finishedRef.current = true;
      try {
        window.localStorage.removeItem(DRAFT_KEY);
      } catch {
        // The workflow is complete even if storage is unavailable.
      }
      trackProductEvent("onboarding_completed", {
        companyId: company.id,
        step: "company and objective saved",
      });
      toast.success("Company created", `${company.name} is ready.`);
      router.push("/");
    } catch (err) {
      // The company already exists — keep its id and offer a retry, never a duplicate.
      toast.error(
        err instanceof Error ? err.message : "The objective could not be saved.",
        "Objective not saved"
      );
    } finally {
      setSubmitting(false);
    }
  }

  async function confirm() {
    const parsed = onboardingSchema.safeParse(form.getValues());
    if (!parsed.success) {
      const firstIssue = parsed.error.issues[0];
      const field = firstIssue?.path[0] as keyof OnboardingValues | undefined;
      setStep(field && COMPANY_FIELDS.includes(field) ? 0 : 1);
      void form.trigger();
      toast.error(firstIssue?.message ?? "Check the highlighted fields.");
      return;
    }

    if (createdCompany) {
      await saveObjective(parsed.data, createdCompany);
      return;
    }

    setSubmitting(true);
    try {
      const company = await growthosApi.createCompany({
        name: parsed.data.name.trim(),
        website: parsed.data.website?.trim() || undefined,
        businessModel: parsed.data.businessModel as CompanyBusinessModel,
        industry: parsed.data.industry.trim(),
        targetAudience: parsed.data.targetAudience.trim(),
        isActive: true,
      });
      setCreatedCompany(company);
      await saveObjective(parsed.data, company);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to create the company.", "Company not created");
    } finally {
      setSubmitting(false);
    }
  }

  const objectiveLabel =
    objectiveType === "other"
      ? customObjective.trim() || "Other"
      : objectiveType
        ? OBJECTIVE_LABELS[objectiveType]
        : "—";

  return (
    <div className="mx-auto max-w-3xl">
      <Breadcrumbs items={[{ label: "Companies", href: "/companies" }, { label: "Onboarding" }]} />
      <PageHeader
        title="Set up your company"
        description={`Step ${step + 1} of ${STEPS.length}: ${STEPS[step].description}`}
        actions={
          <div className="flex items-center gap-2">
            <Link href="/" className="text-xs text-fg-muted transition-colors hover:text-fg hover:underline">
              Back to overview
            </Link>
            {createdCompany ? null : (
              <Button variant="ghost" size="sm" onClick={startOver}>
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                Start over
              </Button>
            )}
          </div>
        }
      />

      <Card className="mb-5 px-5 py-4">
        <ol className="flex flex-wrap gap-2" aria-label="Onboarding progress">
          {STEPS.map((item, index) => (
            <li
              key={item.key}
              aria-current={index === step ? "step" : undefined}
              className={cn(
                "rounded-full border px-3 py-1 text-xs",
                index === step ? "border-accent bg-accent/10 font-medium text-accent" : "border-border text-fg-muted"
              )}
            >
              {index + 1}. {item.title}
            </li>
          ))}
        </ol>
      </Card>

      {createdCompany ? (
        <Card className="mb-5 border-warning/60 p-5" role="alert">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2 className="text-sm font-semibold text-fg">Company created, objective not saved</h2>
              <p className="mt-1 text-sm text-fg-muted">
                {createdCompany.name} is already saved. Retry the primary objective below — no duplicate company will be created.
              </p>
            </div>
            <Button onClick={() => void confirm()} disabled={submitting}>
              {submitting ? "Saving…" : "Retry saving objective"}
            </Button>
          </div>
        </Card>
      ) : null}

      <Card className="space-y-4 p-5 sm:p-6">
        {step === 0 ? (
          <>
            <ContextualTip id="onboarding-draft" title="Your progress is saved">
              Answers are kept in this browser as you type. You can leave and return later, or use Start over to clear them.
            </ContextualTip>
            <FieldRow note="This is how your workspace is labelled and found by teammates.">
              <Input
                label="Company name"
                placeholder="e.g. Northstar Analytics"
                {...form.register("name")}
                error={form.formState.errors.name?.message}
              />
            </FieldRow>
            <FieldRow note="GrowthOS uses this URL as the starting point for website research.">
              <Input
                label="Website"
                type="url"
                placeholder="https://example.com"
                {...form.register("website")}
                error={form.formState.errors.website?.message}
              />
            </FieldRow>
            <FieldRow note="We tailor opportunities to how your business makes money.">
              <Select
                id="businessModel"
                label="Business model"
                value={businessModel}
                onChange={(value) => form.setValue("businessModel", value as CompanyBusinessModel, { shouldValidate: true })}
                options={BUSINESS_MODELS.map((model) => ({ value: model, label: BUSINESS_MODEL_LABELS[model] }))}
                error={form.formState.errors.businessModel?.message}
              />
            </FieldRow>
            <FieldRow note="Industry context sharpens the evidence and priorities we look for.">
              <Input
                label="Industry"
                placeholder="e.g. B2B software"
                {...form.register("industry")}
                error={form.formState.errors.industry?.message}
              />
            </FieldRow>
          </>
        ) : null}

        {step === 1 ? (
          <>
            <FieldRow note="One clear goal keeps priorities and experiments aligned.">
              <Select
                id="objectiveType"
                label="Primary growth objective"
                value={objectiveType}
                onChange={(value) => form.setValue("objectiveType", value as GrowthObjectiveType, { shouldValidate: true })}
                options={GROWTH_OBJECTIVE_TYPES.map((type) => ({ value: type, label: OBJECTIVE_LABELS[type] }))}
                error={form.formState.errors.objectiveType?.message}
              />
            </FieldRow>
            {objectiveType === "other" ? (
              <FieldRow note="Describe the outcome in your own words so the goal stays measurable.">
                <Input
                  label="Custom objective"
                  placeholder="e.g. Grow enterprise trials by 25%"
                  {...form.register("customObjective")}
                  error={form.formState.errors.customObjective?.message}
                />
              </FieldRow>
            ) : null}
            <FieldRow note="A specific audience makes hypotheses and measurements testable.">
              <Textarea
                label="Target customer description"
                placeholder="e.g. Operations leads at 50–200 person agencies who manage client reporting manually"
                {...form.register("targetAudience")}
                error={form.formState.errors.targetAudience?.message}
              />
            </FieldRow>
          </>
        ) : null}

        {step === 2 ? (
          <div className="space-y-4">
            <div>
              <h2 className="text-sm font-semibold text-fg">Review your answers</h2>
              <p className="mt-1 text-xs text-fg-muted">Everything below comes from what you entered. You can edit either section.</p>
            </div>
            <dl>
              <SummaryRow label="Company name" value={name.trim()} />
              <SummaryRow label="Website" value={website.trim()} />
              <SummaryRow label="Business model" value={businessModel ? BUSINESS_MODEL_LABELS[businessModel] : ""} />
              <SummaryRow label="Industry" value={industry.trim()} />
              <SummaryRow label="Primary growth objective" value={objectiveLabel} />
              <SummaryRow label="Target customer description" value={targetAudience.trim()} />
            </dl>
            <div className="flex flex-wrap gap-2">
              <Button variant="secondary" size="sm" onClick={() => setStep(0)}>Edit company details</Button>
              <Button variant="secondary" size="sm" onClick={() => setStep(1)}>Edit growth focus</Button>
            </div>
          </div>
        ) : null}
      </Card>

      <div className="mt-5 flex items-center justify-between gap-3">
        <Button variant="secondary" onClick={() => setStep((current) => Math.max(current - 1, 0))} disabled={step === 0 || submitting}>
          <ChevronLeft className="h-4 w-4" aria-hidden="true" />
          Back
        </Button>
        {createdCompany ? (
          <span className="text-xs text-fg-muted">Finish by saving the primary objective.</span>
        ) : step === STEPS.length - 1 ? (
          <Button onClick={() => void confirm()} disabled={submitting}>
            {submitting ? "Saving…" : "Confirm and create company"}
          </Button>
        ) : (
          <Button onClick={() => void next()} disabled={submitting}>
            Next
          </Button>
        )}
      </div>
    </div>
  );
}
