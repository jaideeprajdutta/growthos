"use client";

import { useState } from "react";
import { AlertCircle, BarChart3, MessageSquare, ShieldCheck } from "lucide-react";
import { useAuth } from "@/components/auth/auth-provider";
import { PageHeader } from "@/components/layout/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusBadge } from "@/components/shared/status-badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useToast } from "@/components/ui/toast";
import { ApiError, growthosApi } from "@/lib/api";
import { useApi } from "@/hooks/use-api";
import { FEEDBACK_CATEGORIES, FEEDBACK_STATUSES } from "@/lib/validation";
import { formatDate, formatNumber, formatPercent, formatTimestamp, humanLabel } from "@/lib/utils";
import type {
  AdminAnalytics,
  AdminAnalyticsTotals,
  AdminFeedback,
  FeedbackCategory,
  FeedbackStatus,
} from "@/types";

const RANGE_OPTIONS = [
  { value: "7", label: "Last 7 days" },
  { value: "30", label: "Last 30 days" },
  { value: "90", label: "Last 90 days" },
  { value: "365", label: "Last 365 days" },
];

const STATUS_OPTIONS = FEEDBACK_STATUSES.map((status) => ({ value: status, label: humanLabel(status) }));
const CATEGORY_OPTIONS = FEEDBACK_CATEGORIES.map((category) => ({ value: category, label: humanLabel(category) }));

const TOTAL_FIELDS: { key: keyof AdminAnalyticsTotals; label: string; basis: string }[] = [
  { key: "registeredUsers", label: "Registered users", basis: "Distinct users" },
  { key: "companiesCreated", label: "Companies created", basis: "Distinct company IDs" },
  { key: "onboardingCompletedUsers", label: "Onboarding completed", basis: "Distinct users" },
  { key: "researchStartedUsers", label: "Research started", basis: "Distinct users" },
  { key: "researchCompletedUsers", label: "Research completed", basis: "Distinct users" },
  { key: "evidenceViewedUsers", label: "Evidence viewed", basis: "Distinct users" },
  { key: "diagnosisStartedUsers", label: "Diagnosis started", basis: "Distinct users" },
  { key: "diagnosisCompletedUsers", label: "Diagnosis completed", basis: "Distinct users" },
  { key: "opportunitiesCreated", label: "Opportunities created", basis: "Distinct opportunity IDs" },
  { key: "opportunitiesSelectedUsers", label: "Opportunities selected", basis: "Distinct users" },
  { key: "experimentsCreated", label: "Experiments created", basis: "Distinct experiment IDs" },
  { key: "tasksCompleted", label: "Tasks completed", basis: "Distinct task IDs" },
  { key: "measurementsRecorded", label: "Measurements recorded", basis: "Distinct result IDs" },
  { key: "outcomesReviewedUsers", label: "Outcomes reviewed", basis: "Distinct users" },
  { key: "returningUsers", label: "Returning users", basis: "Distinct users" },
];

function SectionHeader({ id, title, description, aside }: { id: string; title: string; description: string; aside?: string }) {
  return (
    <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
      <div>
        <h2 id={id} className="font-display text-xl leading-tight text-fg">{title}</h2>
        <p className="mt-1 max-w-2xl text-xs leading-relaxed text-fg-muted">{description}</p>
      </div>
      {aside ? <p className="meta">{aside}</p> : null}
    </div>
  );
}

export default function AdminPage() {
  const { user, status: authStatus } = useAuth();
  const toast = useToast();
  const isAdmin = user?.isAdmin === true;
  const [days, setDays] = useState(30);
  const [statusFilter, setStatusFilter] = useState<FeedbackStatus | "">("");
  const [categoryFilter, setCategoryFilter] = useState<FeedbackCategory | "">("");
  const [refreshKey, setRefreshKey] = useState(0);
  const [updatingId, setUpdatingId] = useState<string | null>(null);
  const [updateError, setUpdateError] = useState<string | null>(null);

  // The fetchers stay null until the client user is confirmed as an admin.
  // Server-side authorization on the API is the actual access control; this
  // only prevents the UI from making requests it has no business making.
  const analytics = useApi<AdminAnalytics>(
    isAdmin ? () => growthosApi.getAdminAnalytics(days) : null,
    `admin-analytics-${days}`
  );
  const feedback = useApi<AdminFeedback[]>(
    isAdmin
      ? () =>
          growthosApi.listAdminFeedback({
            status: statusFilter || undefined,
            category: categoryFilter || undefined,
          })
      : null,
    `admin-feedback-${statusFilter}-${categoryFilter}-${refreshKey}`
  );

  async function updateStatus(id: string, nextStatus: FeedbackStatus) {
    setUpdateError(null);
    setUpdatingId(id);
    try {
      await growthosApi.updateAdminFeedbackStatus(id, nextStatus);
      toast.success(`Feedback marked ${humanLabel(nextStatus).toLowerCase()}.`);
      setRefreshKey((value) => value + 1);
    } catch (error) {
      const detail = error instanceof ApiError ? error.message.replace(/^\d+:\s*/, "") : null;
      const message = detail ?? "Couldn't update the feedback status. Please try again.";
      setUpdateError(message);
      toast.error(message, "Status update failed");
    } finally {
      setUpdatingId(null);
    }
  }

  if (authStatus === "loading") {
    return (
      <div className="space-y-5" aria-busy="true">
        <Skeleton className="h-9 w-40" />
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  if (!isAdmin) {
    return (
      <div className="space-y-6">
        <PageHeader eyebrow="Product owner" title="Admin" description="Internal product-owner workspace." />
        <EmptyState
          title="Admin access required"
          description="This area is for product owners. Your account doesn't have admin access, so no admin data was requested."
          icon={<ShieldCheck className="h-7 w-7" aria-hidden="true" />}
        />
      </div>
    );
  }

  if (analytics.loading || feedback.loading) {
    return (
      <div className="space-y-5" aria-busy="true">
        <Skeleton className="h-9 w-40" />
        <Skeleton className="h-20 w-full" />
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {Array.from({ length: 4 }, (_, index) => (
            <Skeleton key={index} className="h-24 w-full" />
          ))}
        </div>
        <Skeleton className="h-72 w-full" />
      </div>
    );
  }

  if (analytics.error || !analytics.data) {
    return (
      <div className="space-y-6">
        <PageHeader eyebrow="Product owner" title="Admin" description="Product-owner view of real product events and customer feedback." />
        <EmptyState
          title="Couldn't load admin analytics"
          description={analytics.error ?? "Analytics are unavailable right now."}
          icon={<BarChart3 className="h-7 w-7" aria-hidden="true" />}
          action={<Button onClick={() => window.location.reload()}>Try again</Button>}
        />
      </div>
    );
  }

  if (feedback.error || !feedback.data) {
    return (
      <div className="space-y-6">
        <PageHeader eyebrow="Product owner" title="Admin" description="Product-owner view of real product events and customer feedback." />
        <EmptyState
          title="Couldn't load feedback"
          description={feedback.error ?? "Feedback is unavailable right now."}
          icon={<MessageSquare className="h-7 w-7" aria-hidden="true" />}
          action={<Button onClick={() => window.location.reload()}>Try again</Button>}
        />
      </div>
    );
  }

  const data = analytics.data;
  const submissions = feedback.data;
  const maxDaily = Math.max(1, ...data.daily.map((point) => point.events));

  return (
    <div className="space-y-9">
      <PageHeader
        eyebrow="Product owner"
        title="Admin"
        description="Product-owner view of recorded product events and customer feedback. Access is enforced by the API, not by hiding links."
      />

      <div className="flex flex-wrap items-end gap-x-5 gap-y-3 border-b border-line pb-4">
        <div className="w-44">
          <Select
            id="admin-date-range"
            label="Date range"
            options={RANGE_OPTIONS}
            value={String(days)}
            onChange={(value) => setDays(Number(value))}
          />
        </div>
        <p className="pb-2 font-mono text-[11px] text-fg-subtle">
          {formatDate(data.fromDate)} — {formatDate(data.toDate)} · UTC
        </p>
      </div>

      <section aria-labelledby="admin-event-totals">
        <SectionHeader
          id="admin-event-totals"
          title="Event totals"
          description="Counts are derived only from product events inside the selected window."
          aside={`${TOTAL_FIELDS.length} measures`}
        />
        <div className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-3 lg:grid-cols-5">
          {TOTAL_FIELDS.map((field) => (
            <div key={field.key} className="bg-bg-raised px-4 py-3.5">
              <p className="text-[11px] font-medium leading-snug text-fg-muted">{field.label}</p>
              <p className="mt-2 font-display text-2xl leading-none tabular-nums text-fg">
                {formatNumber(data.totals[field.key], 0)}
              </p>
              <p className="mt-1.5 font-mono text-[10px] leading-tight text-fg-subtle">{field.basis} in range</p>
            </div>
          ))}
        </div>
        <div className="mt-3 rounded-md border border-line bg-bg-muted/30 px-4 py-3">
          <h3 className="text-[13px] font-medium text-fg">How these numbers are counted</h3>
          <ul className="mt-1.5 grid gap-1 text-xs leading-relaxed text-fg-muted sm:grid-cols-2">
            {data.notes.map((note) => (
              <li key={note} className="flex gap-2">
                <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-line-strong" aria-hidden="true" />
                {note}
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section aria-labelledby="admin-funnel">
        <SectionHeader
          id="admin-funnel"
          title="Activation funnel"
          description="From/to columns show distinct users for each event; conversion uses the first event's users as the denominator."
        />
        <Card className="overflow-hidden">
          <CardContent>
            <div className="thin-scroll overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Step</TableHead>
                    <TableHead className="text-right">From users</TableHead>
                    <TableHead className="text-right">To users</TableHead>
                    <TableHead className="text-right">Converted</TableHead>
                    <TableHead className="text-right">Conversion</TableHead>
                    <TableHead>Denominator</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.funnel.map((step) => (
                    <TableRow key={step.key}>
                      <TableCell className="min-w-[16rem]">
                        <p className="font-medium text-fg">{step.label}</p>
                        <p className="mt-0.5 text-xs text-fg-muted">
                          {humanLabel(step.fromEvent)} → {humanLabel(step.toEvent)}
                        </p>
                      </TableCell>
                      <TableCell className="text-right font-mono text-xs tabular-nums">{formatNumber(step.fromCount, 0)}</TableCell>
                      <TableCell className="text-right font-mono text-xs tabular-nums">{formatNumber(step.toCount, 0)}</TableCell>
                      <TableCell className="text-right font-mono text-xs tabular-nums">{formatNumber(step.convertedUsers, 0)}</TableCell>
                      <TableCell className="text-right font-mono text-xs tabular-nums">{formatPercent(step.conversionPct)}</TableCell>
                      <TableCell className="max-w-[16rem] text-xs text-fg-muted">{step.denominator}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </CardContent>
        </Card>
      </section>

      <section aria-labelledby="admin-daily">
        <SectionHeader id="admin-daily" title="Daily product events" description="Recorded events per UTC day in the selected range." />
        <Card className="overflow-hidden">
          <CardContent className="p-5">
            {data.daily.length === 0 ? (
              <EmptyState
                title="No events in this range"
                description="Product events appear here only after they are recorded in the product."
              />
            ) : (
              <ul className="space-y-2">
                {data.daily.map((point) => (
                  <li key={point.date} className="grid grid-cols-[6.5rem_1fr_3rem] items-center gap-3 text-xs">
                    <span className="font-mono text-[11px] text-fg-muted">{point.date}</span>
                    <span className="h-[5px] overflow-hidden rounded-full bg-bg-muted" aria-hidden="true">
                      <span
                        className="block h-full rounded-full bg-accent"
                        style={{ width: `${Math.round((point.events / maxDaily) * 100)}%` }}
                      />
                    </span>
                    <span className="text-right font-mono text-[11px] tabular-nums text-fg">{point.events}</span>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </section>

      <section aria-labelledby="admin-feedback">
        <SectionHeader
          id="admin-feedback"
          title="Customer feedback"
          description="Submissions from all workspaces, shown with their owner and status for product-owner review."
          aside={`${submissions.length} shown`}
        />
        <Card className="overflow-hidden">
          <CardContent className="space-y-4 p-5">
            <div className="grid gap-3 sm:grid-cols-2 lg:max-w-2xl">
              <Select
                id="admin-feedback-status"
                label="Status filter"
                options={STATUS_OPTIONS}
                value={statusFilter}
                onChange={(value) => setStatusFilter(value as FeedbackStatus | "")}
                placeholder="All statuses"
              />
              <Select
                id="admin-feedback-category"
                label="Category filter"
                options={CATEGORY_OPTIONS}
                value={categoryFilter}
                onChange={(value) => setCategoryFilter(value as FeedbackCategory | "")}
                placeholder="All categories"
              />
            </div>

            {updateError ? (
              <p role="alert" className="flex items-start gap-2 rounded-md border border-destructive/40 bg-destructive-soft/40 px-3 py-2 text-sm text-destructive">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                {updateError}
              </p>
            ) : null}

            {submissions.length === 0 ? (
              <EmptyState
                title="No feedback matches these filters"
                description="Customer feedback appears here after someone submits it from inside the product."
              />
            ) : (
              <div className="thin-scroll overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Submitted</TableHead>
                      <TableHead>From</TableHead>
                      <TableHead>Category</TableHead>
                      <TableHead>Feedback</TableHead>
                      <TableHead>Rating</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead>Update status</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {submissions.map((item) => (
                      <TableRow key={item.id}>
                        <TableCell className="whitespace-nowrap font-mono text-[11px] text-fg-subtle">{formatTimestamp(item.createdAt)}</TableCell>
                        <TableCell className="max-w-[12rem]">
                          <span className="block truncate text-sm text-fg" title={item.userEmail}>
                            {item.userEmail || item.userName}
                          </span>
                          <span className="block truncate text-xs text-fg-muted" title={item.workspaceId}>
                            {item.workspaceId}
                          </span>
                        </TableCell>
                        <TableCell><StatusBadge status={item.category} /></TableCell>
                        <TableCell className="max-w-[22rem]">
                          <p className="text-sm leading-relaxed text-fg">{item.message}</p>
                          {item.context ? <p className="mt-1 text-xs text-fg-muted">{item.context}</p> : null}
                        </TableCell>
                        <TableCell className="whitespace-nowrap font-mono text-xs tabular-nums">
                          {item.rating === null ? "—" : `${item.rating} / 5`}
                        </TableCell>
                        <TableCell><StatusBadge status={item.status} /></TableCell>
                        <TableCell>
                          <select
                            aria-label={`Change status for feedback from ${item.userEmail || item.userName}`}
                            aria-busy={updatingId === item.id}
                            className="w-full min-w-[8rem] rounded-md border border-line-strong bg-bg-raised px-2 py-1.5 text-sm text-fg transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:opacity-60"
                            value={item.status}
                            disabled={updatingId !== null}
                            onChange={(event) => void updateStatus(item.id, event.target.value as FeedbackStatus)}
                          >
                            {STATUS_OPTIONS.map((option) => (
                              <option key={option.value} value={option.value}>
                                {option.label}
                              </option>
                            ))}
                          </select>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
            <p className="flex flex-wrap items-center gap-2 text-xs text-fg-muted">
              Showing {submissions.length} {submissions.length === 1 ? "submission" : "submissions"} for the current filters.
              <Badge color="blue">Live API data</Badge>
            </p>
          </CardContent>
        </Card>
      </section>
    </div>
  );
}
