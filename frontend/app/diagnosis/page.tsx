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
import type { DiagnosticFinding, DiagnosticRun, GrowthObjective, IntelligenceReport } from "@/types";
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
          <Card className="bg-bg-muted/30">
            <CardContent className="p-5">
              <h2 className="font-display text-lg leading-tight text-fg">How this workspace works</h2>
              <p className="mt-2 max-w-4xl text-sm leading-relaxed text-fg-muted">
                The diagnosis is built from real evidence: growth objectives recorded on the company profile (see Companies → company profile), experiments and their outcomes (see Experiments), and findings recorded as opportunities (see Opportunities). This page maps each of the seven growth phases — discovery, acquisition, activation, conversion, retention, expansion, referral — to the evidence linked to it, plus any diagnostic findings for the phase. Findings are distinguished between confirmed issues, potential bottlenecks, unknown areas, and recommendations that need more evidence — nothing here is invented or assumed.
              </p>
            </CardContent>
          </Card>

          <div>
            <div className="mb-3 flex items-end justify-between gap-3">
              <h2 className="font-display text-xl leading-tight text-fg">Phases</h2>
              <p className="meta">{PHASES.length} phases</p>
            </div>
            <Card className="overflow-hidden">
              {PHASES.map((phase, phaseIndex) => {
                const phaseFindings = findings.data?.filter((finding) => finding.dimension === phase.key) ?? [];
                const count = counts[phase.key] ?? 0;
                return (
                  <section
                    key={phase.key}
                    className={cn(
                      "grid gap-4 border-b border-line px-5 py-5 last:border-0 sm:px-6 lg:grid-cols-[2.75rem_minmax(0,1fr)]",
                      phaseIndex === 0 ? "bg-bg-raised" : "bg-bg-raised"
                    )}
                  >
                    <div className="flex items-start gap-3 lg:flex-col lg:gap-1">
                      <span className="font-mono text-[11px] tabular-nums text-fg-subtle">{String(phaseIndex + 1).padStart(2, "0")}</span>
                      <span
                        className={cn(
                          "hidden h-1.5 w-1.5 rounded-full lg:block",
                          phaseFindings.length > 0 ? "bg-accent" : "bg-line-strong"
                        )}
                        aria-hidden="true"
                      />
                    </div>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                        <h3 className="font-display text-lg leading-tight text-fg">{phase.title}</h3>
                        <p className="meta">{count} related objective{count === 1 ? "" : "s"} · {phaseFindings.length} finding{phaseFindings.length === 1 ? "" : "s"}</p>
                      </div>
                      <p className="mt-1 text-sm leading-relaxed text-fg-muted">{phase.description}</p>

                      <div className="mt-4 grid gap-x-6 gap-y-3 sm:grid-cols-2">
                        {DIAGNOSIS_LABELS.map((entry, index) => (
                          <div key={entry.label} className="border-l border-line pl-3">
                            <h4 className="font-mono text-[10px] uppercase tracking-[0.08em] text-fg-subtle">{entry.label}</h4>
                            <p className="mt-1 text-xs leading-relaxed text-fg-muted">
                              {index === 3 && count > 0
                                ? `${count} growth objective${count === 1 ? "" : "s"} recorded for this phase.`
                                : entry.message}
                            </p>
                          </div>
                        ))}
                      </div>

                      <PhaseFindings findings={phaseFindings} />
                    </div>
                  </section>
                );
              })}
            </Card>
          </div>

          <DiagnosticsSection companyId={companyId} findings={findings} refreshKey={refreshKey} />
          <IntelligenceReportSection companyId={companyId} />
        </div>
      )}
    </>
  );
}

function DiagnosticsSection({ companyId, findings, refreshKey }: { companyId: string; findings: UseApiResult<DiagnosticFinding[]>; refreshKey: number }) {
  const runs = useApi<DiagnosticRun[]>(() => growthosApi.listDiagnosticRuns(companyId), `diagnosis-diagnostic-runs-${companyId}-${refreshKey}`);
  if (runs.loading) return <Skeleton className="h-24 w-full" />;
  const list = findings.data ?? [];
  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-4 sm:px-6">
        <div>
          <h2 className="font-display text-lg leading-tight text-fg">Diagnostic findings</h2>
          <p className="mt-1 text-xs leading-relaxed text-fg-muted">Issues, bottlenecks and recommendations from the diagnostic engine — severity and confidence are recorded.</p>
        </div>
        {runs.data && runs.data.length > 0 ? (
          <p className="meta">Latest run: {runs.data[0].runAt.slice(0, 19).replace("T", " ")}</p>
        ) : null}
      </div>
      <CardContent className="p-5 sm:p-6">
        {list.length === 0 ? (
          <EmptyState title="No diagnostic findings" description="Generate diagnostics with the Run diagnosis button above, or record evidence on the Opportunities page." />
        ) : (
          <div className="space-y-2">
            {list.map((finding) => (
              <div key={finding.id} className="rounded-md border border-line px-4 py-3">
                <p className="text-sm font-medium leading-snug text-fg">{finding.problemStatement || finding.description || finding.dimension}</p>
                <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[10px] uppercase tracking-[0.06em] text-fg-subtle">
                  <span>{finding.category}</span>
                  <span>severity {finding.severity ?? "—"}</span>
                  <span>confidence {finding.confidence != null ? Math.round(finding.confidence * 100) : 0}%</span>
                  {finding.evidenceIds.length > 0 && <span>{finding.evidenceIds.length} evidence</span>}
                </div>
                {finding.rootCauseHypothesis && <p className="mt-1.5 text-xs leading-relaxed text-fg-muted">{finding.rootCauseHypothesis}</p>}
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function IntelligenceReportSection({ companyId }: { companyId: string }) {
  const reports = useApi<IntelligenceReport[]>(() => growthosApi.listIntelligenceReports(companyId), `diagnosis-intelligence-reports-${companyId}`);
  if (reports.loading) return null;
  const report = reports.data?.[0];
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
