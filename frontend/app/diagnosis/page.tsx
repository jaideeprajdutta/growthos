"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { Building2, Sparkles } from "lucide-react";
import { useActiveCompany } from "@/hooks/use-active-company";
import { useApi } from "@/hooks/use-api";
import { growthosApi } from "@/lib/api";
import { trackProductEvent } from "@/lib/analytics";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/layout/page-header";
import { Skeleton } from "@/components/ui/skeleton";
import { Breadcrumbs } from "@/components/layout/page-header";
import type { DiagnosticFinding, DiagnosticRun, Evidence, GrowthObjective, IntelligenceReport } from "@/types";
import type { UseApiResult } from "@/hooks/use-api";
import { cn } from "@/lib/utils";

type DiagnosticPhase = "discovery" | "acquisition" | "activation" | "conversion" | "retention" | "expansion" | "referral";

const PHASES: { key: DiagnosticPhase; title: string; description: string; objectives: string[] }[] = [
  { key: "discovery", title: "Discovery", description: "Finding problems and opportunities worth diagnosing.", objectives: ["lead_generation"] },
  { key: "acquisition", title: "Acquisition", description: "Attracting and qualifying new prospects.", objectives: ["customer_acquisition"] },
  { key: "activation", title: "Activation", description: "Moving signups to their first moments of value.", objectives: [] },
  { key: "conversion", title: "Conversion", description: "Turning qualified leads into paying customers.", objectives: ["conversion"] },
  { key: "retention", title: "Retention", description: "Reducing churn and expanding usage.", objectives: ["retention"] },
  { key: "expansion", title: "Expansion", description: "Growing revenue from existing customers.", objectives: [] },
  { key: "referral", title: "Referral", description: "Generating word-of-mouth and partner growth.", objectives: [] },
];

const DIMENSIONS: { key: string; label: string }[] = [
  { key: "icp_segments", label: "ICP & segments" },
  { key: "positioning", label: "Positioning" },
  { key: "acquisition", label: "Acquisition" },
  { key: "conversion", label: "Conversion" },
  { key: "activation", label: "Activation" },
  { key: "retention", label: "Retention" },
  { key: "monetization", label: "Monetization" },
  { key: "expansion", label: "Expansion" },
  { key: "sales_gtm", label: "Sales & GTM" },
  { key: "growth_operations", label: "Growth operations" },
];

const DIMENSION_STATUS_LABELS: Record<string, string> = {
  problem_identified: "problem found",
  opportunity_identified: "opportunity",
  no_substantiated_problem: "no issue found",
  insufficient_evidence: "insufficient evidence",
  not_applicable: "not applicable",
};

const DIAGNOSIS_LABELS = [
  { label: "Confirmed issues", message: "No confirmed issues recorded yet." },
  { label: "Potential bottlenecks", message: "No bottlenecks identified yet." },
  {
    label: "Recommendations requiring more evidence",
    message: "No recommendations yet — record opportunities with evidence on the Opportunities page.",
  },
  {
    label: "Unknown areas",
    message:
      "Unknown areas require research — connect data sources (Integrations) or run experiments (Experiments) to record evidence.",
  },
];

function PhaseFindings({ findings }: { findings: DiagnosticFinding[] }) {
  if (findings.length === 0) return null;
  return (
    <div className="mt-4 space-y-2 border-t border-line pt-4">
      {findings.map((finding) => (
        <div key={finding.id} className="rounded-md border border-line bg-bg-muted/40 px-3 py-2.5">
          <p className="text-sm leading-snug text-fg">{finding.problemStatement || finding.description || finding.dimension}</p>
          <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[10px] uppercase tracking-[0.06em] text-fg-subtle">
            <span>{finding.category}</span>
            <span>severity {finding.severity ?? "—"}</span>
            <span>confidence {finding.confidence != null ? Math.round(finding.confidence * 100) : 0}%</span>
            {finding.evidenceIds?.length ? <span>{finding.evidenceIds.length} evidence</span> : null}
          </div>
          {finding.rootCauseHypothesis ? <p className="mt-1.5 text-xs leading-relaxed text-fg-muted">{finding.rootCauseHypothesis}</p> : null}
        </div>
      ))}
    </div>
  );
}

export default function DiagnosisPage() {
  const { company, loading, error } = useActiveCompany();
  const companyId = company?.id ?? "";
  const [refreshKey, setRefreshKey] = useState(0);
  const [generating, setGenerating] = useState(false);
  const [generateError, setGenerateError] = useState<string | null>(null);

  const objectives = useApi<GrowthObjective[]>(companyId ? () => growthosApi.listGrowthObjectives(companyId) : null, `company-objectives-${companyId}`);
  const findings = useApi<DiagnosticFinding[]>(companyId ? () => growthosApi.listDiagnosticFindings(companyId) : null, `diagnosis-diagnostic-findings-${companyId}-${refreshKey}`);
  const evidence = useApi<Evidence[]>(companyId ? () => growthosApi.listEvidence(companyId) : null, `diagnosis-evidence-${companyId}-${refreshKey}`);

  const counts = useMemo(() => {
    const result: Record<string, number> = {};
    for (const objective of objectives.data ?? []) {
      for (const phase of PHASES) {
        if (phase.objectives.includes(objective.objectiveType)) {
          result[phase.key] = (result[phase.key] ?? 0) + 1;
        }
      }
    }
    return result;
  }, [objectives.data]);

  async function runDiagnostics() {
    if (!companyId || generating) return;
    setGenerating(true);
    setGenerateError(null);
    try {
      await growthosApi.generateDiagnostics(companyId);
      trackProductEvent("diagnosis_started", { companyId });
      setRefreshKey((key) => key + 1);
    } catch (err) {
      setGenerateError(err instanceof Error ? err.message : "Failed to run diagnostics.");
    } finally {
      setGenerating(false);
    }
  }

  return (
    <>
      <Breadcrumbs items={[{ label: "Companies", href: "/companies" }, { label: "Growth Diagnosis" }]} />
      <PageHeader
        eyebrow="Stage 02 · Diagnose"
        title="Growth Diagnosis"
        description="Structure the diagnosis around the seven growth phases: discovery, acquisition, activation, conversion, retention, expansion and referral — built from real evidence recorded on the company."
        actions={
          <Button variant="primary" size="sm" onClick={() => void runDiagnostics()} disabled={generating || !companyId}>
            <Sparkles className="h-4 w-4" aria-hidden="true" />
            {generating ? "Running…" : "Run diagnosis"}
          </Button>
        }
      />

      <div className="mb-5 flex flex-wrap items-start justify-between gap-3 border-b border-line pb-4">
        <p className="max-w-2xl text-xs leading-relaxed text-fg-muted">
          Diagnostics run uses AI analysis — nothing is shown as a diagnosis until an AI provider is configured.
        </p>
        {generating ? null : generateError ? (
          <p role="alert" className="text-sm text-destructive">Diagnostics could not be run: {generateError}</p>
        ) : (
          <span className="meta">Manual evidence · no inferred results</span>
        )}
      </div>

      {loading ? (
        <Card className="p-5"><Skeleton className="h-8 w-40" /><Skeleton className="mt-3 h-8 w-64" /></Card>
      ) : error ? (
        <EmptyState title="Couldn't load the company" description={error} />
      ) : !company ? (
        <EmptyState
          title="No active company yet"
          description="Add a company to build a growth diagnosis for it."
          action={<Link href="/companies/onboarding"><Button><Building2 className="h-4 w-4" aria-hidden="true" /> Add a company</Button></Link>}
        />
      ) : (
        <div className="space-y-6">
          <section className="rounded-[var(--radius-card)] border border-line bg-bg-muted/40 p-5 sm:p-6">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="font-display text-[1.4rem] leading-none text-fg">How this is built</h2>
              <p className="meta">Evidence only · nothing assumed</p>
            </div>
            <div className="mt-5 grid gap-5 sm:grid-cols-3">
              <div className="border-t border-line pt-3">
                <p className="eyebrow">Evidence</p>
                <p className="mt-2 text-[12px] leading-relaxed text-fg-muted">
                  Research pages, extracted statements and growth objectives recorded on the company.
                </p>
              </div>
              <div className="border-t border-line pt-3">
                <p className="eyebrow">Findings</p>
                <p className="mt-2 text-[12px] leading-relaxed text-fg-muted">
                  Confirmed issues, potential bottlenecks and recommendations, each with severity and confidence.
                </p>
              </div>
              <div className="border-t border-line pt-3">
                <p className="eyebrow">Unknowns</p>
                <p className="mt-2 text-[12px] leading-relaxed text-fg-muted">
                  Phases without evidence stay explicitly unknown until research or experiments add proof.
                </p>
              </div>
            </div>
          </section>

          <div>
            <div className="mb-4 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
              <div>
                <h2 className="font-display text-[1.6rem] leading-none text-fg">Phase index</h2>
                <p className="mt-2 max-w-xl text-[12px] leading-relaxed text-fg-muted">
                  Seven growth phases. A phase turns from unknown into diagnosed only when recorded findings support it.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                {DIAGNOSIS_LABELS.map((entry) => (
                  <span
                    key={entry.label}
                    className="rounded-[3px] border border-line bg-bg-raised px-2 py-1 text-[9px] font-semibold uppercase tracking-[0.1em] text-fg-subtle"
                  >
                    {entry.label}
                  </span>
                ))}
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              {PHASES.map((phase, phaseIndex) => {
                const phaseFindings = findings.data?.filter((finding) => finding.dimension === phase.key) ?? [];
                const count = counts[phase.key] ?? 0;
                return (
                  <article
                    key={phase.key}
                    className={cn(
                      "flex flex-col rounded-[var(--radius-card)] border p-4",
                      phaseFindings.length > 0 ? "border-accent/45 bg-accent-soft/30" : "border-line bg-bg-raised"
                    )}
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-[10px] font-semibold tabular-nums tracking-[0.12em] text-fg-subtle">
                        {String(phaseIndex + 1).padStart(2, "0")}
                      </span>
                      <span
                        className={cn(
                          "h-1.5 w-1.5 rounded-full",
                          phaseFindings.length > 0 ? "bg-accent" : "bg-line-strong"
                        )}
                        aria-hidden="true"
                      />
                    </div>
                    <h3 className="mt-3 font-display text-[1.4rem] leading-none text-fg">{phase.title}</h3>
                    <p className="mt-2 flex-1 text-[11.5px] leading-relaxed text-fg-muted">{phase.description}</p>
                    <div className="mt-4 flex items-center justify-between border-t border-line pt-3">
                      <span className="text-[9.5px] font-semibold uppercase tracking-[0.1em] text-fg-subtle">
                        {count} objective{count === 1 ? "" : "s"}
                      </span>
                      <span
                        className={cn(
                          "text-[9.5px] font-semibold uppercase tracking-[0.1em]",
                          phaseFindings.length > 0 ? "text-accent-text" : "text-fg-subtle"
                        )}
                      >
                        {phaseFindings.length} finding{phaseFindings.length === 1 ? "" : "s"}
                      </span>
                    </div>
                    <PhaseFindings findings={phaseFindings} />
                  </article>
                );
              })}
            </div>

            <p className="mt-4 max-w-3xl text-[11px] leading-relaxed text-fg-subtle">
              Unknown areas require research — connect data sources in Integrations or run experiments to record
              evidence. Nothing is inferred without a recorded finding.
            </p>
          </div>

          <DiagnosticsSection companyId={companyId} findings={findings} evidence={evidence} refreshKey={refreshKey} />
          <IntelligenceReportSection companyId={companyId} />
        </div>
      )}
    </>
  );
}

function DiagnosticsSection({
  companyId,
  findings,
  evidence,
  refreshKey,
}: {
  companyId: string;
  findings: UseApiResult<DiagnosticFinding[]>;
  evidence: UseApiResult<Evidence[]>;
  refreshKey: number;
}) {
  const runs = useApi<DiagnosticRun[]>(() => growthosApi.listDiagnosticRuns(companyId), `diagnosis-diagnostic-runs-${companyId}-${refreshKey}`);
  const evidenceById = new Map((evidence.data ?? []).map((item) => [item.id, item]));
  if (runs.loading) return <Skeleton className="h-24 w-full" />;
  const latest = runs.data?.[0];
  const list = [...(findings.data ?? [])].sort((a, b) => (b.priorityScore ?? 0) - (a.priorityScore ?? 0));
  const top = list.slice(0, 3);
  const findingCount =
    ((latest?.aiUsage as { finding_count?: number } | null)?.finding_count ?? list.length);
  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-4 sm:px-6">
        <div>
          <h2 className="font-display text-lg leading-tight text-fg">Growth diagnosis</h2>
          <p className="mt-1 max-w-2xl text-xs leading-relaxed text-fg-muted">
            A prioritised read of the growth engine across ten dimensions. Every diagnosis states its evidence basis, what is missing and what to do next.
          </p>
        </div>
        {latest ? <p className="meta">Latest run: {latest.runAt.slice(0, 19).replace("T", " ")}</p> : null}
      </div>
      <CardContent className="space-y-5 p-5 sm:p-6">
        {runs.error ? <p role="alert" className="text-sm text-destructive">Could not load diagnostic runs: {runs.error}</p> : null}
        {findings.error ? <p role="alert" className="text-sm text-destructive">Could not load diagnostic findings: {findings.error}</p> : null}

        {latest ? (
          <section className="rounded-md border border-accent/35 bg-accent-soft/25 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="eyebrow">Overall assessment</h3>
              <span className="meta">
                confidence {latest.overallConfidence != null ? Math.round(latest.overallConfidence * 100) : "—"}% · {findingCount} diagnoses
              </span>
            </div>
            <p className="mt-2 text-sm leading-relaxed text-fg">{latest.summary || "No overall assessment was recorded for this run."}</p>
            {top.length > 0 ? (
              <ol className="mt-3 space-y-1.5">
                {top.map((item, index) => (
                  <li key={item.id} className="flex gap-2 text-sm text-fg">
                    <span className="font-mono text-xs text-accent-text">{index + 1}.</span>
                    <span>{item.problemStatement || item.description || item.dimension}</span>
                  </li>
                ))}
              </ol>
            ) : null}
          </section>
        ) : null}

        <div className="flex flex-wrap gap-1.5" aria-label="Growth dimensions">
          {DIMENSIONS.map((dimension) => {
            const count = list.filter((item) => item.dimension === dimension.key).length;
            const assessment = latest?.dimensionAssessments?.find((item) => item.dimension === dimension.key);
            const status = assessment?.status ?? (count > 0 ? "problem_identified" : "insufficient_evidence");
            const label = DIMENSION_STATUS_LABELS[status] ?? status.replace(/_/g, " ");
            const positive = status === "problem_identified" || status === "opportunity_identified";
            return (
              <span
                key={dimension.key}
                title={assessment?.rationale ?? undefined}
                className={cn(
                  "rounded-[3px] border px-2 py-1 text-[9px] font-semibold uppercase tracking-[0.1em]",
                  positive
                    ? "border-accent/40 bg-accent-soft/30 text-accent-text"
                    : status === "insufficient_evidence"
                      ? "border-line bg-bg-muted text-fg-subtle"
                      : "border-line bg-bg-raised text-fg-muted"
                )}
              >
                {dimension.label} · {label}
                {count > 0 ? ` (${count})` : ""}
              </span>
            );
          })}
        </div>

        {list.length === 0 ? (
          <EmptyState title="No diagnostic findings" description="Generate diagnostics with the Run diagnosis button above. A diagnosis needs Stage 1 research or recorded company evidence." />
        ) : (
          <div className="space-y-2">
            {list.map((finding) => {
              const sources = finding.evidenceIds
                .map((id) => evidenceById.get(id))
                .filter((item): item is Evidence => Boolean(item));
              return (
                <article key={finding.id} className="rounded-md border border-line px-4 py-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="text-sm font-medium leading-snug text-fg">{finding.problemStatement || finding.description || finding.dimension}</p>
                    <span className="rounded-sm border border-line bg-bg-muted px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-[0.06em] text-fg-muted">
                      {finding.category.replace(/_/g, " ")}
                    </span>
                    {finding.evidenceBasis ? (
                      <span className="rounded-sm border border-line px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-[0.06em] text-fg-muted">
                        {finding.evidenceBasis.replace(/_/g, " ")}
                      </span>
                    ) : null}
                    {finding.priorityScore != null ? <span className="meta">priority {finding.priorityScore}</span> : null}
                  </div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[10px] uppercase tracking-[0.06em] text-fg-subtle">
                    <span>impact {finding.impact ?? finding.severity ?? "—"}</span>
                    <span>urgency {finding.urgency ?? "—"}</span>
                    <span>effort {finding.effort ?? "—"}</span>
                    <span>confidence {finding.confidence != null ? Math.round(finding.confidence * 100) : 0}%</span>
                    {sources.length > 0 ? <span>{sources.length} evidence</span> : null}
                  </div>
                  {finding.whyItMatters ? <p className="mt-2 text-xs leading-relaxed text-fg-muted"><span className="text-fg">Why it matters:</span> {finding.whyItMatters}</p> : null}
                  {finding.description && finding.description !== finding.problemStatement ? <p className="mt-1 text-xs leading-relaxed text-fg-muted">{finding.description}</p> : null}
                  {finding.confidenceBasis ? <p className="mt-1 text-xs leading-relaxed text-fg-subtle">Confidence: {finding.confidenceBasis}</p> : null}
                  {finding.rootCauseHypothesis ? <p className="mt-1 text-xs leading-relaxed text-fg-muted">Root cause: {finding.rootCauseHypothesis}</p> : null}
                  {finding.missingInformation ? <p className="mt-1 text-xs leading-relaxed text-fg-subtle">Missing information: {finding.missingInformation}</p> : null}
                  {finding.suggestedNextStep ? <p className="mt-1 text-xs leading-relaxed text-fg-muted">Next step: {finding.suggestedNextStep}</p> : null}
                  {sources.length > 0 ? (
                    <div className="mt-2 flex flex-wrap gap-2">
                      {sources.map((source) => (
                        <a key={source.id} href={source.sourceUrl} target="_blank" rel="noreferrer" className="max-w-[18rem] truncate rounded-sm border border-line bg-bg-muted px-1.5 py-0.5 text-[11px] text-fg hover:text-accent">
                          {source.sourceTitle || source.sourceUrl}
                        </a>
                      ))}
                    </div>
                  ) : null}
                </article>
              );
            })}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function IntelligenceReportSection({ companyId }: { companyId: string }) {
  const reports = useApi<IntelligenceReport[]>(() => growthosApi.listIntelligenceReports(companyId), `diagnosis-intelligence-reports-${companyId}`);
  if (reports.loading) return null;
  if (reports.error) {
    return (
      <Card className="p-5">
        <p role="alert" className="text-sm text-destructive">Could not load intelligence reports: {reports.error}</p>
      </Card>
    );
  }
  const report = reports.data?.[0];
  const grounding = (report?.aiUsageJson as {
    grounding?: {
      unsupportedClaimCount?: number;
      withheldSections?: string[];
      rejectedFindingCount?: number;
      clearedProfileFields?: string[];
      summaryFallbackFromSections?: boolean;
    };
  } | null)?.grounding;
  return (
    <Card className="overflow-hidden">
      <div className="border-b border-line px-5 py-4 sm:px-6">
        <h2 className="font-display text-lg leading-tight text-fg">Business intelligence report</h2>
      </div>
      <CardContent className="space-y-4 p-5 sm:p-6">
        {!report ? (
          <EmptyState title="No intelligence report yet" description="Generate a report on the Business Intelligence page." />
        ) : (
          <>
            {grounding && (grounding.unsupportedClaimCount ?? 0) > 0 ? (
              <div className="rounded-md border border-warning/30 bg-warning-soft px-4 py-3 text-[12px] leading-relaxed text-warning">
                <p className="font-medium">Some generated claims were withheld.</p>
                <p className="mt-1">
                  {grounding.unsupportedClaimCount} claim(s) were not supported by the recorded evidence.
                  {grounding.withheldSections?.length ? ` Withheld sections: ${grounding.withheldSections.join(", ")}.` : ""}
                  {grounding.rejectedFindingCount ? ` Rejected findings: ${grounding.rejectedFindingCount}.` : ""}
                  {grounding.clearedProfileFields?.length ? ` Cleared profile fields: ${grounding.clearedProfileFields.join(", ")}.` : ""}
                  {grounding.summaryFallbackFromSections ? " The executive summary was rebuilt only from grounded sections." : ""}
                  {" "}Nothing unverified was saved as fact.
                </p>
              </div>
            ) : null}
            {report.executiveSummary && <p className="max-w-3xl text-sm leading-relaxed text-fg">{report.executiveSummary}</p>}
            <div className="space-y-2">
              {report.findings.slice(0, 5).map((finding) => (
                <div key={finding.id} className="rounded-md border border-line px-4 py-3">
                  <p className="text-sm font-medium text-fg">[{finding.category}] {finding.title}</p>
                  {finding.description && <p className="mt-1 text-sm leading-relaxed text-fg-muted">{finding.description}</p>}
                </div>
              ))}
            </div>
            <p className="meta border-t border-line pt-3">Version {report.version} · {report.findingsCount} findings</p>
          </>
        )}
      </CardContent>
    </Card>
  );
}
