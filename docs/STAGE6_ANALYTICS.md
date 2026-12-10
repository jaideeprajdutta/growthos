# Stage 6 — Analytics

Stage 6 connects the six-stage workflow to measured outcomes: company metrics,
time-series observations, experiment criteria, strategy and execution
performance, workflow-improvement comparisons and deterministic insights.

Nothing is filled in. A metric without observations shows a dash; an experiment
without a numeric result is inconclusive; execution progress is always labelled
separately from business impact.

## Metric system

`metrics` is company-scoped and records name, description, category, unit,
direction (`increase`/`decrease`), measurement definition, frequency, optional
target and measured baseline, owner (a real workspace user), and optional links
to a growth objective, Stage 3 experiment or Stage 4 workflow improvement.
Categories cover acquisition, conversion, activation, retention, revenue,
expansion, sales pipeline, customer success, operational efficiency,
experiment-specific and custom metrics.

## Time-series observations

`metric_observations` is append-only:

- a reporting period (start/end), numeric value, source, evidence reference and
  notes;
- `actual` versus `estimate` is explicit;
- one current observation per metric + period; duplicates return **409**;
- a correction creates a new revision, links `supersedes_id`, marks the old row
  `superseded_by_id` and keeps it in history forever;
- concurrent duplicate writes are stopped by a unique `observation_key`;
- future periods, reversed periods and non-finite values are rejected;
- missing periods are simply absent - never interpolated.

## Experiment outcomes

`backend/app/analytics/experiments.py` classifies each experiment from its
latest recorded numeric result:

- no measurement → **inconclusive**;
- no numeric target → **inconclusive**;
- target met → **success**;
- target missed and worse than baseline → **failure**;
- target missed but improved over baseline → **inconclusive** (partial signal).

Execution task completion is not an input. No statistical significance is
claimed; guardrails are textual and are reported as an evaluation limitation.
A human learning outcome is shown for context but never overrides the criteria
check. Outcomes can be persisted as idempotent snapshots (`outcome_key`).

## Strategy and execution analytics

The dashboard lists strategies with their experiments, success/failure/
inconclusive counts, linked execution tasks (completed, open, blocked,
overdue), and whether any outcome evidence exists. Execution analytics report
throughput, overdue and blocked work, completion rate, average days to complete
and estimated-versus-actual effort on paired records. These are operational
measures, never business impact or ROI.

## Workflow improvement analytics

Metrics linked to a Stage 4 improvement are split around a change date
(default: improvement creation, overridable). The latest observation before
and after the date are compared when both exist. Results are
`improved`/`declined`/`no_change`/`mixed`/`insufficient_data` with an explicit
**association-only** limitation and a low/medium attribution confidence based
on data volume. No improvement is presented as the cause of a change.

## Prioritisation and determinism

All analytics arithmetic is deterministic Python/SQL:

- experiment attainment reuses the Stage 3 measurement calculation;
- before/after changes are simple recorded-value differences;
- insights are produced in a fixed order from fixed rules;
- repeated dashboard requests return identical content apart from
  `generatedAt`.

## Backend surface

| Method | Route | Purpose |
| --- | --- | --- |
| POST/GET | `/companies/{id}/metrics` | Create / list metrics |
| GET/PUT | `/companies/{id}/metrics/{metricId}` | Detail / edit |
| POST | `/companies/{id}/metrics/{metricId}/archive` | Archive (history kept) |
| GET/POST | `/companies/{id}/metrics/{metricId}/observations` | History / record |
| POST | `/companies/{id}/metrics/{metricId}/observations/{obsId}/corrections` | Correct |
| GET | `/companies/{id}/analytics/dashboard` | Full dashboard |
| GET | `/companies/{id}/analytics/experiments` | Live deterministic outcomes |
| POST | `/companies/{id}/analytics/experiments/{expId}/outcome` | Persist snapshot |
| GET | `/companies/{id}/analytics/experiments/{expId}/outcomes` | Outcome history |
| GET | `/companies/{id}/analytics/workflow-improvements` | Before/after evidence |
| GET | `/companies/{id}/analytics/insights` | Deterministic insights |

Every route is company-scoped through `require_company`, which enforces
workspace membership.

## Frontend

`/analytics` is a complete dashboard:

- date-range controls (default 90 days) and metric selection;
- metric overview cards with honest target status and in-range change;
- dependency-free SVG trend chart from persisted observations, with baseline
  and target reference lines;
- metric management (create/edit/archive) and metric detail with observation
  history, correction, and actual/estimate labels;
- experiment outcome table with classification, attainment, source, learning
  and execution counts, plus a detail dialog and outcome snapshot action;
- strategy performance and execution progress sections;
- workflow improvement before/after comparisons;
- evidence-backed insights with confidence, limitations and next action;
- missing measurement data list;
- loading, empty, partial and error states, responsive at mobile width.

## Verification

- Backend: 576 passed including PostgreSQL 18 integration.
- Frontend: typecheck passed, ESLint 0 errors, production build passed.
- Playwright: **70 passed**, including the analytics dashboard, metric
  creation/observation, experiment criteria, execution/impact separation,
  empty and error states, plus the existing mobile and growth-loop flows.

## Known limitations

- Observations are entered manually or imported by the user; no external
  analytics integration is configured in this deployment.
- Experiment classification is a target check, not a statistical test, and
  does not parse free-text criteria.
- Workflow before/after comparisons are associations, not causal estimates.
- The dashboard loads a company's relevant records per request; very large
  observation histories are visually truncated per trend (flagged in the UI)
  while the API remains range-filtered.
