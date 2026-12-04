"use client";

import { useEffect, useState, type FormEvent } from "react";
import { RefreshCw, RotateCcw } from "lucide-react";
import { useApi } from "@/hooks/use-api";
import { growthosApi as api } from "@/lib/api";
import { trackProductEvent } from "@/lib/analytics";
import type { Company, Evidence, ResearchPage, ResearchRun } from "@/types";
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
  const pages = useApi<ResearchPage[]>(
    activeRun ? () => api.listResearchPages(company.id, activeRun.id) : null,
    `research-pages-${company.id}-${activeRun?.id ?? "none"}-${reloadKey}`
  );
  const evidence = useApi<Evidence[]>(
    evidenceOpen && activeRun ? () => api.listEvidence(company.id) : null,
    `research-evidence-${company.id}-${activeRun?.id ?? "none"}-${reloadKey}`
  );

  // The run we are actively polling: a non-terminal run after refresh.
  const pollingRunId = activeRun && !TERMINAL_STATUSES.has(activeRun.status) && !pollTimedOut ? activeRun.id : null;

  // Bounded polling: refresh the runs list every few seconds until the run is terminal.
  useEffect(() => {
    if (!pollingRunId) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const deadline = Date.now() + POLL_TIMEOUT_MS;
    const poll = async () => {
      if (cancelled) return;
      try {
        const list = await api.listResearchRuns(company.id);
        if (cancelled) return;
        setRunsData(list);
        setRunsError(null);
        const current = list.find((item) => item.id === pollingRunId) ?? null;
        if (current && !TERMINAL_STATUSES.has(current.status)) {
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
    setPollTimedOut(false);
    setEvidenceOpen(false);
    try {
      const run = await api.startResearch(company.id, validated.url);
      setRunId(run.id);
      setRunsData((current) => [run, ...(current ?? []).filter((item) => item.id !== run.id)]);
      setReloadKey((key) => key + 1);
    } catch (err) {
      setStartError(err instanceof Error ? err.message : "Failed to start research.");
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
      setRetryError(err instanceof Error ? err.message : "Failed to retry the page.");
    }
  }

  function handleRefresh() {
    setPollTimedOut(false);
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
          <Button type="submit" variant="primary" className="sm:mb-0">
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
              {pollingRunId ? <span className="meta">updating automatically…</span> : null}
              {pollTimedOut && activeRun.status !== "failed" ? <span className="meta">polling paused — press Refresh to resume</span> : null}
              {activeRun.errorMessage ? <span className="text-sm text-destructive">{activeRun.errorMessage}</span> : null}
            </div>
            {retryError ? <p role="alert" className="text-sm text-destructive">{retryError}</p> : null}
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
                        </div>
                        {item.extractedStatement ? <p className="mt-1 text-sm text-fg">{item.extractedStatement}</p> : null}
                        {item.supportingExcerpt ? <p className="mt-1 max-h-20 overflow-y-auto whitespace-pre-wrap text-xs leading-relaxed text-fg-muted thin-scroll">{item.supportingExcerpt}</p> : null}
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

            {(pages.data ?? []).length > 0 ? (
              <div className="thin-scroll overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Page</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead>Words</TableHead>
                      <TableHead className="text-right">Actions</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {(pages.data ?? []).map((page) => (
                      <TableRow key={page.id}>
                        <TableCell className="max-w-md truncate font-medium text-fg">{page.title || page.url}</TableCell>
                        <TableCell><StatusBadge status={page.status} /></TableCell>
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

            {TERMINAL_STATUSES.has(activeRun.status) && !pages.loading && !pages.error && (pages.data ?? []).length === 0 ? (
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
