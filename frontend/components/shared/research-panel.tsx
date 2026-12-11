"use client";

import { useEffect, useState, type FormEvent } from "react";
import { FileText, Image as ImageIcon, Play, RefreshCw, RotateCcw } from "lucide-react";
import { useApi } from "@/hooks/use-api";
import { ApiError, clearApiCache, growthosApi as api } from "@/lib/api";
import { trackProductEvent } from "@/lib/analytics";
import { formatDate } from "@/lib/utils";
import type { Company, Evidence, IntelligenceReport, ResearchAgent, ResearchPage, ResearchRun } from "@/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusBadge } from "@/components/shared/status-badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

const TERMINAL_STATUSES = new Set<ResearchRun["status"]>(["completed", "partially_completed", "failed"]);
const POLL_INTERVAL_MS = 2000;
const POLL_TIMEOUT_MS = 5 * 60_000;
const URL_ERROR = "Enter a valid http(s) website URL, e.g. https://example.com";

const SECTION_ORDER = [
  "company_overview",
  "products_and_services",
  "business_model",
  "target_customers",
  "value_proposition",
  "market_context",
  "competitive_landscape",
  "recent_developments",
  "customer_voice",
  "strengths_and_weaknesses",
  "risks_and_unknowns",
  "information_gaps",
] as const;

const SECTION_LABELS: Record<string, string> = {
  company_overview: "Company overview",
  products_and_services: "Products and services",
  business_model: "Business model",
  target_customers: "Target customers",
  value_proposition: "Value proposition",
  market_context: "Market context",
  competitive_landscape: "Competitive landscape",
  recent_developments: "Recent developments",
  customer_voice: "Customer voice",
  strengths_and_weaknesses: "Strengths and weaknesses",
  risks_and_unknowns: "Risks and unknowns",
  information_gaps: "Information gaps",
};

const FINDING_GROUPS = [
  { kind: "fact", label: "Facts" },
  { kind: "hypothesis", label: "Hypotheses" },
  { kind: "opportunity", label: "Opportunities" },
  { kind: "risk", label: "Risks" },
  { kind: "unknown", label: "Unknowns" },
] as const;

interface ImageAnalysisRecord {
  page?: number | null;
  imageIndex?: number | null;
  provider?: string;
  model?: string;
  confidence?: number;
  limitations?: string;
  description?: string;
  signals?: string[];
  basis?: string;
  verified?: boolean;
}

/** Read attributed image readings from evidence reliability metadata. */
function imageAnalyses(item: Evidence): ImageAnalysisRecord[] {
  const reliability = item.reliability as { imageAnalysis?: unknown } | null;
  return Array.isArray(reliability?.imageAnalysis) ? (reliability.imageAnalysis as ImageAnalysisRecord[]) : [];
}

function isImageDerived(item: Evidence): boolean {
  return imageAnalyses(item).length > 0;
}

function reportLimitations(report: IntelligenceReport): string[] {
  const usage = report.aiUsageJson as { evidence_limitations?: unknown; partial?: unknown } | null;
  const raw = usage?.evidence_limitations;
  const limitations = Array.isArray(raw)
    ? raw.filter((item): item is string => typeof item === "string" && Boolean(item.trim()))
    : [];
  if (usage?.partial === true) {
    limitations.unshift(
      "This report is partial: some generated claims were withheld because the recorded evidence did not support them."
    );
  }
  return limitations;
}

function apiErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    if (error.status === 0 || error.status === 408) {
      return "Couldn't reach GrowthOS. Check your connection and try again.";
    }
    // Drop the transport status prefix; the detail is already user-facing.
    return error.message.replace(/^\d{3}:\s*/, "");
  }
  return error instanceof Error ? error.message : fallback;
}

function resumeErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 409) return "This run is already running or was resumed elsewhere. Refreshing its state.";
    if (error.status === 422) return "This run has no resumable progress.";
    if (error.status === 429) return error.message.replace(/^429:\s*/, "");
    if (error.status === 0) return "Couldn't reach GrowthOS. Check your connection and try again.";
  }
  return error instanceof Error ? error.message : "Failed to resume research.";
}

/** Accept a bare hostname for convenience, but only ever send an http(s) URL to the API. */
function normaliseWebsite(raw: string): { url: string } | { error: string } {
  const value = raw.trim();
  if (!value) return { error: "Enter a website URL to start research." };
  if (/\s/.test(value) || /[\u0000-\u001F\u007F]/.test(value)) return { error: URL_ERROR };
  const candidate = /^[a-z][a-z0-9+.-]*:\/\//i.test(value) ? value : `https://${value}`;
  try {
    const parsed = new URL(candidate);
    if (
      !["http:", "https:"].includes(parsed.protocol) ||
      parsed.username ||
      parsed.password ||
      !(parsed.hostname.includes(".") || parsed.hostname === "localhost")
    ) {
      return { error: URL_ERROR };
    }
    return { url: parsed.href };
  } catch {
    return { error: URL_ERROR };
  }
}

function AgentCards({ run }: { run: ResearchRun }) {
  return (
    <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5" aria-label="Research agents">
      {run.agents.map((agent: ResearchAgent) => (
        <div key={agent.key} className="rounded-md border border-line bg-bg-raised p-3">
          <div className="flex items-start justify-between gap-2">
            <p className="text-xs font-medium leading-snug text-fg">{agent.label}</p>
            <StatusBadge status={agent.status} />
          </div>
          <p className="meta mt-2">
            {agent.pages} page{agent.pages === 1 ? "" : "s"}
            {agent.external ? ` · ${agent.external} external` : ""}
          </p>
          {agent.images ? (
            <p className="meta mt-0.5">
              {agent.images} image{agent.images === 1 ? "" : "s"} analysed
            </p>
          ) : null}
          {agent.visionDetail ? (
            <p className="mt-1 text-[11px] leading-relaxed text-fg-subtle">{agent.visionDetail}</p>
          ) : null}
          {agent.detail ? (
            <p className="mt-1 text-[11px] leading-relaxed text-fg-muted">{agent.detail}</p>
          ) : null}
        </div>
      ))}
    </div>
  );
}

function DiscoveryOutcomes({ run }: { run: ResearchRun }) {
  if (!run.discovery || run.discovery.providers.length === 0) return null;
  return (
    <div className="rounded-md border border-line bg-bg-muted/30 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="eyebrow">Source discovery</h4>
        <span className="meta">{run.discovery.discoveredUrls} URL{run.discovery.discoveredUrls === 1 ? "" : "s"} discovered</span>
      </div>
      <ul className="mt-3 grid gap-2 sm:grid-cols-3">
        {run.discovery.providers.map((provider) => (
          <li key={provider.provider} className="rounded-md border border-line bg-bg-raised p-2.5">
            <div className="flex items-center justify-between gap-2">
              <span className="truncate text-xs font-medium text-fg">{provider.provider}</span>
              <StatusBadge status={provider.status} />
            </div>
            <p className="meta mt-1">
              {provider.hits} hit{provider.hits === 1 ? "" : "s"}
              {provider.role ? ` · ${provider.role}` : ""}
            </p>
            {provider.detail ? <p className="mt-1 text-[11px] leading-relaxed text-fg-subtle">{provider.detail}</p> : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

function EvidenceReferences({ ids, evidence }: { ids: string[]; evidence: Evidence[] }) {
  if (ids.length === 0) return null;
  const byId = new Map(evidence.map((item) => [item.id, item]));
  return (
    <div className="mt-2 flex flex-wrap gap-2">
      {ids.map((id) => {
        const item = byId.get(id);
        if (!item) {
          return (
            <span key={id} className="meta rounded-sm border border-line px-1.5 py-0.5">
              evidence {id.slice(0, 8)} (not in this run)
            </span>
          );
        }
        return (
          <span key={id} className="inline-flex max-w-full flex-wrap items-center gap-1.5 rounded-sm border border-line bg-bg-muted px-1.5 py-0.5">
            <a
              href={item.sourceUrl}
              target="_blank"
              rel="noreferrer"
              className="max-w-[16rem] truncate text-[11px] font-medium text-fg hover:text-accent"
            >
              {item.sourceTitle || item.sourceUrl}
            </a>
            <span className="meta">{item.observationDate || formatDate(item.collectedAt)}</span>
            {isImageDerived(item) ? (
              <span className="rounded-sm border border-line px-1 font-mono text-[10px] text-fg-muted">image-derived</span>
            ) : null}
          </span>
        );
      })}
    </div>
  );
}

function ResearchReportView({
  run,
  report,
  evidence,
  loading,
  error,
}: {
  run: ResearchRun;
  report: IntelligenceReport | null;
  evidence: Evidence[];
  loading: boolean;
  error: string | null;
}) {
  const status = run.report;
  const limitations = report ? reportLimitations(report) : [];
  return (
    <div className="rounded-md border border-line bg-bg-muted/30 p-4" aria-label="Research report">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="eyebrow">Research report</h4>
        {status ? <StatusBadge status={status.status} /> : null}
      </div>
      {loading ? (
        <div className="mt-3 space-y-2">
          <Skeleton className="h-4 w-48" />
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-2/3" />
        </div>
      ) : error ? (
        <p role="alert" className="mt-2 text-sm text-destructive">
          Could not load the report: {error}
        </p>
      ) : !report ? (
        <p className="mt-2 text-sm leading-relaxed text-fg-muted">
          {status?.status === "failed"
            ? `Report generation failed${status.reason ? ` (${status.reason})` : ""}: ${status.detail ?? "the AI provider did not return a valid report."}`
            : TERMINAL_STATUSES.has(run.status)
              ? "No report was generated for this run. Evidence and pages above are still available."
              : "The report is generated after the research run finishes."}
        </p>
      ) : (
        <div className="mt-3 space-y-5">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="meta">Version {report.version}</span>
            <span className="meta">Generated {formatDate(report.generatedAt)}</span>
            <span className="meta">
              {report.findingsCount} finding{report.findingsCount === 1 ? "" : "s"}
            </span>
          </div>

          {report.executiveSummary ? (
            <p className="text-sm leading-relaxed text-fg">{report.executiveSummary}</p>
          ) : (
            <p className="text-sm text-fg-muted">No executive summary was recorded for this report.</p>
          )}

          <div className="grid gap-x-6 gap-y-4 md:grid-cols-2">
            {SECTION_ORDER.map((key) => (
              <section key={key} className="min-w-0">
                <h5 className="eyebrow">{SECTION_LABELS[key]}</h5>
                <p className="mt-1 whitespace-pre-wrap text-sm leading-relaxed text-fg">
                  {report.sections[key] || "Not covered by the available evidence."}
                </p>
              </section>
            ))}
          </div>

          <div className="space-y-4 border-t border-line pt-4">
            <h5 className="eyebrow">Findings</h5>
            {report.findings.length === 0 ? (
              <p className="text-sm text-fg-muted">No findings were recorded with this report.</p>
            ) : (
              FINDING_GROUPS.map((group) => {
                const items = report.findings.filter((finding) => finding.category === group.kind);
                if (items.length === 0) return null;
                return (
                  <section key={group.kind} aria-label={group.label}>
                    <h6 className="text-xs font-semibold text-fg-muted">{group.label}</h6>
                    <ul className="mt-2 space-y-2">
                      {items.map((finding) => (
                        <li key={finding.id} className="rounded-md border border-line bg-bg-raised p-3">
                          <div className="flex flex-wrap items-center gap-2">
                            <p className="text-sm font-medium text-fg">{finding.title}</p>
                            <span className="rounded-sm border border-line bg-bg-muted px-1.5 py-0.5 font-mono text-[10px] text-fg-muted">
                              {finding.category}
                            </span>
                            {typeof finding.confidence === "number" ? (
                              <span className="meta">confidence {finding.confidence.toFixed(2)}</span>
                            ) : null}
                          </div>
                          {finding.description ? (
                            <p className="mt-1 text-sm leading-relaxed text-fg-muted">{finding.description}</p>
                          ) : null}
                          <EvidenceReferences ids={finding.evidenceIds} evidence={evidence} />
                        </li>
                      ))}
                    </ul>
                  </section>
                );
              })
            )}
          </div>

          {limitations.length > 0 ? (
            <div className="border-t border-line pt-4">
              <h5 className="eyebrow">Evidence limitations</h5>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-relaxed text-fg-muted">
                {limitations.map((limitation) => (
                  <li key={limitation}>{limitation}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}

/** Real website-research workspace: start runs, poll state, list pages and review extracted evidence. */
export function ResearchPanel({ company }: { company: Company }) {
  // Reset the draft and run view when the workspace or source website changes. A keyed
  // child keeps initialization in state rather than synchronising state inside an effect.
  return <ResearchPanelBody key={`${company.id}:${company.website ?? ""}`} company={company} />;
}

function ResearchPanelBody({ company }: { company: Company }) {
  const [websiteUrl, setWebsiteUrl] = useState(company.website ?? "");
  const [websiteError, setWebsiteError] = useState<string | null>(null);
  const [runId, setRunId] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [retryError, setRetryError] = useState<string | null>(null);
  const [pollTimedOut, setPollTimedOut] = useState(false);
  const [runsData, setRunsData] = useState<ResearchRun[] | null>(null);
  const [runsLoading, setRunsLoading] = useState(true);
  const [runsError, setRunsError] = useState<string | null>(null);
  const [evidenceOpen, setEvidenceOpen] = useState(false);
  const [viewingPage, setViewingPage] = useState<ResearchPage | null>(null);
  const [resuming, setResuming] = useState(false);
  const [resumeError, setResumeError] = useState<string | null>(null);

  // Runs are fetched only on mount, company change or an explicit action — polling updates
  // local state directly so page/evidence tables do not flicker on every poll tick.
  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      setRunsLoading(true);
      try {
        const list = await api.listResearchRuns(company.id);
        if (!cancelled) {
          setRunsData(list);
          setRunsError(null);
        }
      } catch (err) {
        // Transient failure: keep showing the last known runs.
        if (!cancelled) setRunsError(err instanceof Error ? err.message : "Failed to load research.");
      } finally {
        if (!cancelled) setRunsLoading(false);
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
  }, [company.id, reloadKey]);

  const latestRun = runsData?.[0] ?? null;
  const activeRun = runId ? (runsData?.find((run) => run.id === runId) ?? null) : latestRun;
  // Run status is part of every key: when a run changes state (especially to
  // terminal) the pages, report and evidence are re-fetched instead of showing
  // a stale early snapshot.
  const runState = activeRun?.status ?? "none";
  const pages = useApi<ResearchPage[]>(
    activeRun ? () => api.listResearchPages(company.id, activeRun.id) : null,
    `research-pages-${company.id}-${activeRun?.id ?? "none"}-${runState}-${reloadKey}`
  );
  const reports = useApi<IntelligenceReport[]>(
    activeRun ? () => api.listIntelligenceReports(company.id) : null,
    `research-reports-${company.id}-${activeRun?.id ?? "none"}-${runState}-${reloadKey}`
  );
  const runReport = reports.data?.find((item) => item.runId === activeRun?.id) ?? null;
  const evidence = useApi<Evidence[]>(
    activeRun && (evidenceOpen || runReport) ? () => api.listEvidence(company.id) : null,
    `research-evidence-${company.id}-${activeRun?.id ?? "none"}-${runState}-${runReport?.id ?? "none"}-${reloadKey}`
  );

  // The run we are actively polling: a non-terminal, non-paused run after refresh.
  const pollingRunId =
    activeRun && !TERMINAL_STATUSES.has(activeRun.status) && activeRun.status !== "paused" && !pollTimedOut
      ? activeRun.id
      : null;

  // Bounded polling: refresh the runs list every few seconds until the run is terminal.
  useEffect(() => {
    if (!pollingRunId) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const deadline = Date.now() + POLL_TIMEOUT_MS;
    const poll = async () => {
      if (cancelled) return;
      try {
        const list = await api.listResearchRuns(company.id, { fresh: true });
        if (cancelled) return;
        setRunsData(list);
        setRunsError(null);
        const current = list.find((item) => item.id === pollingRunId) ?? null;
        if (current && !TERMINAL_STATUSES.has(current.status) && current.status !== "paused") {
          if (Date.now() < deadline) timer = setTimeout(poll, POLL_INTERVAL_MS);
          else setPollTimedOut(true);
        }
      } catch (err) {
        // Transient network failure: keep the last known state and poll again shortly.
        if (!cancelled) {
          setRunsError(err instanceof Error ? err.message : "Failed to load research.");
          if (Date.now() < deadline) timer = setTimeout(poll, 5000);
        }
      }
    };
    void poll();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [pollingRunId, company.id]);

  async function startResearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (starting) return;
    const validated = normaliseWebsite(websiteUrl);
    if ("error" in validated) {
      setWebsiteError(validated.error);
      return;
    }
    setWebsiteError(null);
    setStarting(true);
    setStartError(null);
    setRetryError(null);
    setResumeError(null);
    setPollTimedOut(false);
    setEvidenceOpen(false);
    try {
      const run = await api.startResearch(company.id, validated.url);
      setRunId(run.id);
      setRunsData((current) => [run, ...(current ?? []).filter((item) => item.id !== run.id)]);
      setReloadKey((key) => key + 1);
    } catch (err) {
      setStartError(apiErrorMessage(err, "Failed to start research."));
    } finally {
      setStarting(false);
    }
  }

  async function retryPage(pageId: string) {
    setRetryError(null);
    try {
      await api.retryResearchPage(company.id, pageId);
      setReloadKey((key) => key + 1);
    } catch (err) {
      setRetryError(apiErrorMessage(err, "Failed to retry the page."));
    }
  }

  async function resumeResearch() {
    if (!activeRun || resuming) return;
    setResuming(true);
    setResumeError(null);
    try {
      const updated = await api.resumeResearch(company.id, activeRun.id);
      setRunsData((current) => (current ?? []).map((item) => (item.id === updated.id ? updated : item)));
      setPollTimedOut(false);
      setReloadKey((key) => key + 1);
    } catch (err) {
      setResumeError(resumeErrorMessage(err));
      // Refresh authority: a 409/422 means our view was stale, and a failed
      // mutation does not invalidate the short-lived GET cache by itself.
      clearApiCache();
      setReloadKey((key) => key + 1);
    } finally {
      setResuming(false);
    }
  }

  function handleRefresh() {
    setPollTimedOut(false);
    // Manual refresh must not be served from the 15-second GET cache.
    clearApiCache();
    setReloadKey((key) => key + 1);
  }

  function reviewEvidence() {
    if (!activeRun) return;
    const opening = !evidenceOpen;
    setEvidenceOpen(opening);
    // Evidence is a real user action, not a side effect of loading the page or polling.
    if (opening) trackProductEvent("evidence_viewed", { companyId: company.id, researchRunId: activeRun.id });
  }

  function openPage(page: ResearchPage) {
    setViewingPage(page);
    if (activeRun) trackProductEvent("evidence_viewed", { companyId: company.id, researchRunId: activeRun.id });
  }

  const runEvidence = (evidence.data ?? []).filter((item) => item.runId === activeRun?.id);
  const extractedPages = (pages.data ?? []).filter((page) => Boolean(page.extractedText));

  return (
    <Card className="mt-8 overflow-hidden">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-4 sm:px-6">
        <div>
          <p className="eyebrow">Stage 01 · Research</p>
          <h2 className="mt-1.5 font-display text-xl leading-tight text-fg">Website research</h2>
          <p className="mt-1 max-w-2xl text-xs leading-relaxed text-fg-muted">
            Crawl the company&apos;s public site: sitemap discovery, robots.txt compliance, a breadth-first crawl and per-page extracted evidence.
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={handleRefresh} disabled={runsLoading}>
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> Refresh
        </Button>
      </div>
      <CardContent className="space-y-5 p-5 sm:p-6">
        <form onSubmit={(event) => void startResearch(event)} className="flex flex-col gap-3 rounded-md border border-line bg-bg-muted/30 p-4 sm:flex-row sm:items-end">
          <Input
            id="research-website-url"
            name="researchWebsiteUrl"
            label="Website URL"
            type="text"
            inputMode="url"
            autoComplete="url"
            placeholder="https://example.com"
            value={websiteUrl}
            onChange={(event) => {
              setWebsiteUrl(event.target.value);
              if (websiteError) setWebsiteError(null);
            }}
            error={websiteError ?? undefined}
            className="sm:flex-1"
          />
          <Button type="submit" variant="primary" className="sm:mb-0" disabled={starting}>
            <RotateCcw className="h-4 w-4" aria-hidden="true" />
            {starting ? "Starting…" : "Start research"}
          </Button>
        </form>
        {startError ? <p role="alert" className="text-sm text-destructive">{startError}</p> : null}
        {runsLoading ? (
          <Skeleton className="h-10 w-64" />
        ) : runsError && !activeRun ? (
          <p role="alert" className="text-sm text-destructive">{runsError}</p>
        ) : !activeRun ? (
          <EmptyState
            title="No research yet"
            description="Enter a website URL above to crawl the company's public site: sitemap discovery, robots.txt compliance, a BFS crawl and per-page extracted evidence."
          />
        ) : (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-md border border-line bg-bg-muted/30 px-4 py-3">
              <StatusBadge status={activeRun.status} />
              <span className="max-w-md truncate font-mono text-[11px] text-fg-muted">Source: {activeRun.sourceUrl}</span>
              <span className="meta">{activeRun.pagesScanned} pages scanned</span>
              <span className="meta">
                {activeRun.progress.agentsCompleted}/{activeRun.progress.agentsTotal} agents completed
              </span>
              {pollingRunId ? <span className="meta">updating automatically…</span> : null}
              {pollTimedOut && activeRun.status !== "failed" ? <span className="meta">polling paused — press Refresh to resume</span> : null}
              {activeRun.errorMessage ? <span className="text-sm text-destructive">{activeRun.errorMessage}</span> : null}
              {activeRun.status === "paused" && activeRun.progress.resumable ? (
                <Button variant="primary" size="sm" onClick={() => void resumeResearch()} disabled={resuming}>
                  <Play className="h-3.5 w-3.5" aria-hidden="true" />
                  {resuming ? "Resuming…" : "Resume research"}
                </Button>
              ) : null}
            </div>
            {activeRun.status === "paused" && !activeRun.progress.resumable ? (
              <p className="text-xs text-fg-muted">
                This run is paused but has no saved agent progress to resume. Start a new research run instead.
              </p>
            ) : null}
            {resumeError ? <p role="alert" className="text-sm text-destructive">{resumeError}</p> : null}
            {retryError ? <p role="alert" className="text-sm text-destructive">{retryError}</p> : null}

            <AgentCards run={activeRun} />
            <DiscoveryOutcomes run={activeRun} />

            <div className="flex flex-wrap items-center gap-2">
              <Button variant="secondary" size="sm" onClick={reviewEvidence} aria-expanded={evidenceOpen}>
                {evidenceOpen ? "Hide extracted evidence" : "Review extracted evidence"}
              </Button>
              {(pages.data ?? []).length > 0 ? (
                <span className="meta">{extractedPages.length} page{extractedPages.length === 1 ? "" : "s"} with extracted text</span>
              ) : null}
            </div>
            {evidenceOpen ? (
              <div className="space-y-3 rounded-md border border-line bg-bg-muted/30 p-4">
                <h4 className="eyebrow">Extracted evidence</h4>
                {evidence.loading ? (
                  <Skeleton className="h-12 w-full" />
                ) : evidence.error ? (
                  <p role="alert" className="text-sm text-destructive">Could not load evidence: {evidence.error}</p>
                ) : runEvidence.length === 0 && extractedPages.length === 0 ? (
                  <p className="text-sm text-fg-muted">No extracted evidence is available for this run yet.</p>
                ) : (
                  <div className="space-y-2">
                    {runEvidence.map((item) => (
                      <div key={item.id} className="rounded-md border border-line bg-bg-raised p-3">
                        <div className="flex flex-wrap items-center gap-2">
                          <a href={item.sourceUrl} target="_blank" rel="noreferrer" className="max-w-full truncate text-sm font-medium text-fg hover:text-accent">
                            {item.sourceTitle || item.sourceUrl}
                          </a>
                          <span className="rounded-sm border border-line bg-bg-muted px-1.5 py-0.5 font-mono text-[10px] text-fg-muted">{item.dimension}</span>
                          <span className="meta">{item.classification.replace(/_/g, " ")}</span>
                          {isImageDerived(item) ? (
                            <span className="rounded-sm border border-line px-1.5 py-0.5 font-mono text-[10px] text-fg-muted">image-derived · unverified</span>
                          ) : null}
                        </div>
                        {item.extractedStatement ? <p className="mt-1 text-sm text-fg">{item.extractedStatement}</p> : null}
                        {item.supportingExcerpt ? <p className="mt-1 max-h-20 overflow-y-auto whitespace-pre-wrap text-xs leading-relaxed text-fg-muted thin-scroll">{item.supportingExcerpt}</p> : null}
                        {imageAnalyses(item).map((analysis, index) => (
                          <div key={`${item.id}-image-${index}`} className="mt-2 rounded-md border border-line bg-bg-muted/40 p-2.5">
                            <div className="flex flex-wrap items-center gap-2">
                              <ImageIcon className="h-3.5 w-3.5 text-fg-muted" aria-hidden="true" />
                              <span className="meta">
                                Image · page {analysis.page ?? "?"} · #{analysis.imageIndex ?? "?"}
                              </span>
                              {analysis.provider || analysis.model ? (
                                <span className="meta">{analysis.provider ?? "unknown"}/{analysis.model ?? "unknown"}</span>
                              ) : null}
                              {typeof analysis.confidence === "number" ? (
                                <span className="meta">confidence {analysis.confidence.toFixed(2)}</span>
                              ) : null}
                              <span className="rounded-sm border border-line px-1.5 py-0.5 font-mono text-[10px] text-fg-muted">unverified</span>
                            </div>
                            {analysis.description ? <p className="mt-1 text-xs leading-relaxed text-fg">{analysis.description}</p> : null}
                            {analysis.signals && analysis.signals.length > 0 ? (
                              <p className="meta mt-1">Signals: {analysis.signals.join(", ")}</p>
                            ) : null}
                            {analysis.limitations ? (
                              <p className="mt-1 text-[11px] leading-relaxed text-fg-subtle">Limitations: {analysis.limitations}</p>
                            ) : null}
                          </div>
                        ))}
                      </div>
                    ))}
                    {extractedPages.map((page) => (
                      <div key={page.id} className="rounded-md border border-line bg-bg-raised p-3">
                        <p className="text-sm font-medium text-fg">{page.title || page.url}</p>
                        <p className="mt-1 max-h-20 overflow-y-auto whitespace-pre-wrap text-xs leading-relaxed text-fg-muted thin-scroll">{page.extractedText}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ) : null}

            <ResearchReportView
              run={activeRun}
              report={runReport}
              evidence={evidence.data ?? []}
              loading={reports.loading}
              error={reports.error}
            />

            {(pages.data ?? []).length > 0 ? (
              <div className="thin-scroll overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Page</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead>Source</TableHead>
                      <TableHead>Words</TableHead>
                      <TableHead className="text-right">Actions</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {(pages.data ?? []).map((page) => (
                      <TableRow key={page.id}>
                        <TableCell className="max-w-md truncate font-medium text-fg">{page.title || page.url}</TableCell>
                        <TableCell><StatusBadge status={page.status} /></TableCell>
                        <TableCell className="max-w-[14rem] text-xs text-fg-muted">
                          <span className="inline-flex items-center gap-1">
                            <FileText className="h-3 w-3" aria-hidden="true" />
                            {page.url.toLowerCase().split("?")[0].endsWith(".pdf") ? "PDF" : "HTML"}
                          </span>
                          {page.statusDetail ? <span className="mt-1 block truncate" title={page.statusDetail}>{page.statusDetail}</span> : null}
                        </TableCell>
                        <TableCell className="font-mono text-xs tabular-nums text-fg-muted">{page.wordCount}</TableCell>
                        <TableCell className="text-right">
                          <div className="flex justify-end gap-2">
                            {page.extractedText ? (
                              <Button variant="ghost" size="sm" onClick={() => openPage(page)}>View extraction</Button>
                            ) : null}
                            {page.status === "failed" && page.id && (
                              <Button variant="secondary" size="sm" onClick={() => void retryPage(page.id)}>Retry</Button>
                            )}
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            ) : null}

            {pages.error ? (
              <p role="alert" className="text-sm text-destructive">
                Could not load research pages: {pages.error}
              </p>
            ) : null}

            {TERMINAL_STATUSES.has(activeRun.status) &&
            !pages.loading &&
            !pages.error &&
            pages.data !== null &&
            pages.data.length === 0 &&
            activeRun.pagesScanned === 0 ? (
              <EmptyState
                title="No pages found"
                description="This website-research run finished with no pages. Try starting research again with a different URL."
              />
            ) : null}
          </div>
        )}
      </CardContent>
      <Dialog
        open={Boolean(viewingPage)}
        onClose={() => setViewingPage(null)}
        title={viewingPage?.title || viewingPage?.url || "Extracted page"}
        className="max-w-2xl"
      >
        <p className="break-all font-mono text-[11px] text-fg-muted">{viewingPage?.url}</p>
        <div className="mt-3 max-h-96 overflow-y-auto whitespace-pre-wrap text-sm leading-relaxed text-fg thin-scroll">
          {viewingPage?.extractedText || "No extracted text recorded for this page."}
        </div>
      </Dialog>
    </Card>
  );
}
