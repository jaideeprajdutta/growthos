# GrowthOS implementation status — Phase 5

GrowthOS is publicly deployed at **₹0/month** and is ready for pilot onboarding. This document records what is implemented, what was verified, and what remains intentionally inactive.

## Public deployment

| Layer | Live URL / service | Free tier |
| --- | --- | --- |
| Frontend | `https://growthos-woad.vercel.app` | Vercel Hobby |
| Backend | `https://growthos-api-l2v8.onrender.com` | Render Free web service |
| Database | Supabase project `growthos` (`uwpdxeirbccffervydhp`) | Supabase Free PostgreSQL |

The API health endpoints are public: `/api/v1/health` → `{"status":"ok","commit":"<git commit>"}` and `/api/v1/health/ready` → `{"status":"ready","migration":"<applied alembic revision>","commit":"<git commit>"}`. Product routes require a bearer session. API docs are disabled in production. No paid plan, card verification, custom domain, AI credit, or paid add-on is used. See [DEPLOYMENT.md](DEPLOYMENT.md) for setup details.

## Product shell and workflow

✅ Interface: a warm editorial workspace with ink navigation, paper surfaces, hairline rules, serif page titles, mono metadata and a single terracotta signal accent. Shared tokens and components are documented in [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md); the shell groups navigation by workspace, growth loop and configuration, with a mobile drawer and a persistent company switcher.

✅ All navigation destinations are real pages: Overview, Companies, Business Intelligence, Growth Diagnosis, Opportunities, Experiments, Workflow Audit, Execution, Analytics, Integrations, Settings, plus an admin-only `/admin` view.

✅ Auth and tenant isolation: email/password registration and login, hashed bearer sessions, logout, per-account private workspace, server-side workspace checks on every company-scoped route, and rate limiting on auth endpoints.

✅ Company onboarding collects only the six pilot fields — company name, website, business model, industry, primary growth objective, and target customer description. Each field explains why it matters, answers are saved as a local draft, and the flow creates one company plus exactly one primary objective. If objective creation fails, the user can retry without creating a duplicate company.

✅ Guided first session: the overview computes one next action from real company data — add company → add website → research → evidence/diagnosis → objectives → opportunity → select opportunity → experiment → running experiment → outcome → analytics. A completion checklist and contextual "needs attention" list use only recorded records.

✅ Research: real bounded website crawl with sitemap discovery, robots.txt compliance, SSRF protection, per-page extraction, failed-page retry, bounded polling, URL validation, and a reviewable evidence view. Research events are recorded server-side; evidence viewing is recorded only when the user opens it.

✅ Diagnosis and opportunities: evidence-backed diagnostic findings, business-model frameworks, deterministic opportunity scoring, duplicate-title handling, manual create/update/status/handoff flows, AI-required disclosure, and a clear 409 when a second experiment is created for the same opportunity.

✅ Growth loop: experiments, results, execution tasks, approvals, learning notes, outcome review, and analytics all persist through the API. No fabricated metrics or demo data are shown as real.

✅ Reliability: safe `?next` redirects, password visibility toggle, explicit backend-unavailable screen, validated research URL, optional opportunity descriptions, preserved experiment selection when adding tasks, destructive confirmation on task deletion, valid integration JSON validation, honest integration status copy, accurate analytics labels, mobile layouts, and clear loading/empty/error states.

## Stage 3 — strategy and experiments

✅ Strategy generation from real Stage 1 intelligence and the latest Stage 2 diagnosis: each strategy names its objective, target segment, growth mechanism, growth lever, supporting diagnosis, assumptions, dependencies, risks, expected impact and priority inputs, and links to the exact diagnostic finding it answers.

✅ Experiment design linked to strategies: testable hypothesis, segment, intervention, execution method, primary/secondary/guardrail metrics, measured baselines only, labelled targets, measurement methodology, duration/effort/cost/time to learn, dependencies, risks, assumptions, success/failure/inconclusive criteria, evidence traceability and reasoning.

✅ Calibrated strategy inputs (`backend/app/strategies/calibration.py`): impact/urgency/effort are anchored to Stage 2 finding metadata (or documented category defaults), cost is an ordinal derived from effort and dependencies, and confidence is evidence-weighted and capped at 0.90. The model's proposed values are preserved for comparison but never override the evidence anchor.

✅ Baseline semantics: a measured baseline is accepted only when it is numeric, matches the experiment's primary metric, cites a real evidence id and that evidence states the same number. Evidence context and instructions to establish a baseline are stored separately and never rendered as a company KPI.

✅ Deterministic, explainable prioritisation (`backend/app/strategies/scoring.py`): impact, confidence, urgency, effort, time to learn, cost and dependencies with a persisted per-factor breakdown. The AI never supplies the final score, and no revenue projection is produced.

✅ Persistence and safety: `growth_strategies` + `strategy_versions` tables, Stage 3 experiment columns, company-scoped APIs, version snapshots, generation fingerprints, a 120-second idempotency window, force regeneration that updates in place, and preservation of running/completed experiments. See [STAGE3_STRATEGY_EXPERIMENTS.md](STAGE3_STRATEGY_EXPERIMENTS.md).

✅ Frontend workflow on the Opportunities and Experiments pages: strategy generation/regeneration with partial-success reporting, manual strategy entry, priority explanation, status changes, version history, experiment handoff, full experiment design view and side-by-side comparison.

✅ Production validation (2026-12-09): the Agentcard company (`560909f1-…`) generated 3 strategies and 3 experiments with 0 rejected items; all diagnosis links and evidence ids were valid, stored priorities matched the recomputed formula, versioning was verified with reversible edits, and no duplicates or cross-company leakage were found. The existing production strategies were not regenerated afterwards.

⚠️ Remaining validation gaps: the active “Agent Card” company (`c6a2f8d1-…`) has evidence but no Stage 1 intelligence report and no Stage 2 diagnostic run, so Stage 3 cannot run without earlier stages; Allbirds is not present in the authenticated workspace. Both need the missing Stage 1/2 records (or an authenticated workspace containing them) before they can be validated; no data was invented.

## Stage 4 — workflow audit

✅ Workflow Audit generation across nine operating areas (lead capture, sales, onboarding, support, marketing, approvals/handoffs, data/reporting, retention, administration). Every area is stored with an explicit `supported`, `inferred`, `not_applicable` or `insufficient_evidence` status; no company is forced into an irrelevant workflow.

✅ Workflow mapping: objective, trigger, expected outcome, ordered steps, owners, tools, inputs/outputs, handoffs, manual/automated level, approval points, dependencies, bottlenecks and evidence ids. Steps without evidence are always marked inferred, and a `supported` workflow without evidence or steps is downgraded deterministically.

✅ Evidence-backed findings with problem, workflow/step, evidence, business impact, stakeholders, root-cause hypothesis, confidence basis, limitations, validation method and dependencies. Findings without evidence or a valid improvement are rejected individually.

✅ Improvement and automation opportunities: process simplification, ownership/handoff, tool configuration, integration, automation and human-approval options, each with expected benefit, hypothesis/measured basis, tools, dependencies, risks, effort and success measure. Nothing is executed in Stage 4.

✅ Deterministic prioritisation (`backend/app/workflows/scoring.py`): impact, confidence, urgency, frequency, effort, time to validate and dependencies with a persisted factor breakdown. AI inputs are calibrated in `backend/app/workflows/calibration.py` and preserved for audit, never used as the final score.

✅ Reliability: evidence/diagnosis validation, grounding gate, bounded repair, partial results, honest category coverage, reuse of identical audits, forced regeneration that preserves history, and company-scoped authorization.

✅ Frontend `/workflow-audit`: audit overview and history, workflow inventory with filters, expandable process maps, evidence/confidence details, prioritised recommendations, finding detail with improvement options, finding status updates and loading/empty/partial/error states.

✅ Documentation: [STAGE4_WORKFLOW_AUDIT.md](STAGE4_WORKFLOW_AUDIT.md).

## Stage 5 — execution

✅ Execution tasks from strategies, experiments, workflow findings, improvements or manual entry. Source type/id/label/context are preserved, conversion is idempotent (`source_key` unique), and deleted sources are reported unavailable instead of breaking the task.

✅ Full task model: owner (real active workspace user or unassigned), status, priority/rationale, dates, estimated/actual effort, acceptance criteria, progress, blocker, completion notes, evidence, version and immutable activity history.

✅ Dependency integrity: self and circular dependencies rejected, incomplete dependencies block Ready/In progress/Completed with an explanation, upstream completion notifies dependents without silently changing their status, and dependency changes are recorded.

✅ Execution planning UI on `/execution`: overview counts, queue and board views, filters, search, overdue indicators, manual creation, task detail, assignment, scheduling, dependency management, progress/blocker/evidence recording, completion, activity history and responsive layouts. Existing experiment-task and recorded-action surfaces are preserved.

✅ Source integration: strategy, experiment, workflow finding and improvement pages create linked execution work and show its status/count.

✅ Concurrency and safety: optimistic version checks return 409 instead of overwriting, terminal tasks are read-only, deletion is refused once history exists (cancel instead), and all reads/writes are company-scoped with assignee membership validated.

✅ Documentation: [STAGE5_EXECUTION.md](STAGE5_EXECUTION.md).

## Stage 6 — analytics

✅ Company metric system: nine-plus metric categories plus custom metrics, unit, direction, measurement definition, frequency, optional target and measured baseline, owner, growth-objective/experiment/workflow-improvement links, and archive without data loss.

✅ Time-series observations: append-only records with reporting periods, source/evidence, explicit actual versus estimate, duplicate prevention, auditable corrections, date-range retrieval and missing-period honesty. No value is ever generated or interpolated.

✅ Deterministic experiment outcomes: target met → success; target missed and worse than baseline → failure; target missed but improved, no measurement or no target → inconclusive. Execution task completion is explicitly excluded, free-text criteria and guardrail limits are disclosed, and no statistical significance is claimed. Outcomes can be retained as idempotent snapshots.

✅ Strategy and execution analytics: experiments and outcome counts per strategy, execution completed/open/blocked/overdue, completion and overdue rates, average time to complete and paired effort variance. Operational progress is always separated from business impact.

✅ Workflow improvement analytics: before/after metric comparisons around a change date, classification, evidence counts and low/medium attribution confidence that never claims causation.

✅ Evidence-backed insights: deterministic metric movement, experiment criteria, execution delay, workflow evidence and measurement-gap insights with period, values, confidence, limitations and next action. No AI-invented values or causes.

✅ Frontend `/analytics`: date range and metric selection, metric overview, dependency-free SVG trend chart from persisted observations, metric management and detail with observation entry/correction, experiment outcome table and detail, strategy performance, execution progress, workflow improvement comparisons, missing-data list, insights, and loading/empty/partial/error states responsive at mobile width.

✅ Documentation: [STAGE6_ANALYTICS.md](STAGE6_ANALYTICS.md).

## Phase 5 — product analytics, feedback, and admin

✅ First-party product events are persisted with UTC timestamps, authenticated user, and workspace. Event metadata is allowlisted to identifiers and workflow states; no emails, form contents, URLs, credentials, or customer business data are accepted. Duplicate event IDs are acknowledged without a second write. See [PRODUCT_ANALYTICS.md](PRODUCT_ANALYTICS.md).

✅ In-product feedback form: general/bug/feature, plain-text message (10–4000 characters), optional "what were you trying to accomplish?" context, optional 1–5 rating, clear confirmation, and workspace-scoped listing. React renders feedback as text, never as HTML.

✅ Product-owner admin view: date-range analytics (7/30/90/365 days), event totals with denominators, activation funnel with explicit bases, daily event counts, API provenance notes, and feedback queue with New/Reviewing/Planned/Resolved/Rejected statuses. Admin access is enforced server-side by active UUID-based `platform_admins` database grants on every request; hiding the link is only a UI convenience. Grants are managed by the operator CLI (`backend/scripts/platform_admin.py`), revoked grants remain as audit history, and the last active administrator cannot be revoked. No historical activity is inferred before analytics was enabled.

## Verification

✅ Backend: `.venv/Scripts/python.exe -m pytest tests/ -q` — **647 passed** (SQLite plus the PostgreSQL integration suite against a disposable local PostgreSQL 18 cluster). Includes Stage 3-6 suites: strategy generation and calibration, workflow audit mapping and scoring, execution integrity and concurrency, metric/observation validation and corrections, deterministic experiment outcomes, dashboard aggregation and insights, plus all earlier regressions.

✅ Frontend: `npm run typecheck` passes; `npx eslint app components lib hooks types` reports **0 errors** (9 non-blocking React Compiler/Hook warnings from React Hook Form `watch()` and one `useApi` dependency warning); `npm run build` succeeds with the `/workflow-audit` route.

✅ Playwright E2E: `npm run e2e` — **71 passed** against an isolated `backend/e2e.db` on ports 8301/3101. Suites cover auth/redirects, shell navigation, onboarding, research, diagnosis, opportunities, strategy generation, experiment comparison, workflow audit, execution delivery/dependencies/sources, analytics metrics/outcomes/execution-vs-impact/errors, growth loop, feedback, admin, reliability, cross-company isolation, mobile layout, persistence and backend-unavailable handling.

✅ Migration: `20261203_finding_report_ids` was applied to a local SQLite database seeded with legacy reports/findings; the `report_id` backfill mapped each finding to the matching report, left unmatchable rows null, and the downgrade preserved all rows. `20261204_fix_report_links` then corrected the known pre-fix flush-order shift by re-linking each legacy finding to the nearest report in time and recomputing `findings_count`; verified on the same seeded database (counts now match actual links, new report-scoped findings stay put). Production start command runs `alembic upgrade head` before Uvicorn.

## AI status

✅ **Active** — Google Gemini is configured in production: `AI_PROVIDER=gemini`, model `gemini-3.6-flash` (source: environment). AI-dependent endpoints now generate real reports instead of returning `503`.

✅ Real authenticated production AI generations were performed and verified end-to-end (2026-12-06):

- Intelligence: `POST /api/v1/companies/{id}/intelligence/generate?force_refresh=true` → **200**, new report `b6636426-2fc0-4d1a-94db-c58251a1e29c`, version 4, generated `2026-12-06T09:35:58Z`, 4 findings, invalid evidence references cleared, AI usage 6,986 input / 2,254 output tokens.
- Diagnostics: `POST /api/v1/companies/{id}/diagnostics/generate` → **200**, new run `d3672e22-9116-409b-838e-c59341c891dd`, generated `2026-12-06T09:36:35Z`, AI usage 3,032 input / 1,498 output tokens.

✅ Opportunity generation created new discovered opportunities (HTTP `201` → created) from the latest intelligence v4 + diagnostics run, with deterministic priority scores and duplicate-title handling.

AI output quality is grounded in the evidence store and deterministic validation/fixing paths were applied (invalid evidence references cleared, report/findings scoping, unique report versions, prompt-level duplicate/fabrication guards). As of the final hardening pass, a deterministic evidence-grounding gate (`backend/app/ai/grounding.py`) validates AI output before anything is persisted: unsupported intelligence sections are withheld, unsupported profile fields are cleared and unsupported findings are dropped while an honest partial report is still saved with an audit in `aiUsageJson`; diagnostics and opportunities with unsupported claims are still rejected/skipped. Opportunities failing the gate are skipped at generation time; previously persisted misleading opportunities were marked `invalid` (e.g. `ebd61319…`, `fa6d7ff0…`) and are blocked from entering experiments until reviewed. Residual unsupported-claim risk is documented under Known limitations — no fabricated output is presented as real, and rejected AI generations are never surfaced as successes.

## Database

✅ Alembic history: `20261121_initial` → `20261130_phase2_models` → `20261201_schema_alignment` → `20261122_phase3_growth_loop` → `20261123_authentication` → `20261202_phase5_product_feedback` → `20261203_finding_report_ids` → `20261204_fix_report_links` → `20261205_usage_limits` → `20261206_report_run_uniqueness` → `20261207_research_run_ownership` → `20261208_evidence_uniqueness` → `20261209_growth_diagnostics` → `20261210_stage3_strategies` → `20261211_stage4_workflow_audits` → `20261212_stage5_execution_tasks` → `20261213_stage6_analytics` → `20261214_intelligence_quality` → `20261215_research_durability` → `20261216_platform_admins`. The heads are forward-only and guarded for databases that were previously repaired by hand. Existing production data is not rewritten; legacy findings are attributed to the report generated closest in time, and every report's `findingsCount` is recomputed from its actual links.

## Known limitations

- **AI quality** — intelligence summaries and diagnoses may still contain absolute financial/research claims not fully supported by cited evidence (e.g. `$8M` seed funding, `92%`, `$5,000/mo`, `1%`, "first native billing integration" overclaims); these are caught by the deterministic grounding gate. Intelligence reports are sanitised (withheld sections, cleared profile fields, dropped findings, all recorded in `aiUsageJson`) instead of failing the whole report, while misleading opportunities are marked `invalid` pending review. Older AI-generated opportunities with invented figures (`ebd61319…`, `fa6d7ff0…`) were marked `invalid` and are blocked from execution workflows until reviewed; their history is preserved.
- **Free-tier AI throughput** — Stage 3 generations are token-heavy. Groq's free tier enforces an 8,000 tokens-per-minute window, and Cloudflare's reasoning model can exceed the 60-second request timeout on the largest prompts. Fallback, bounded repair and partial-success handling keep the result honest (a clear 503 or a partial result, never fabricated output), but a retry may be needed at peak usage. The prompt was tightened and the OpenAI-compatible adapters now request a bounded 8,192 completion tokens and tolerate fenced/prose-wrapped JSON.
- **Stage 3 validation gaps** — Agentcard is validated in production. The active “Agent Card” record still needs a Stage 1 intelligence report and a Stage 2 diagnostic run (it has evidence only), and Allbirds is absent from the authenticated workspace. Both remain unvalidated until those records exist; no data was recreated or invented.
- **Render cold starts** — the free backend sleeps after inactivity; the first request can take about a minute.
- **Research queue** — jobs run in-process, not through a durable queue. Interrupted runs are marked failed so the UI can offer a retry.
- **Integrations** — the provider list is an honest manual catalog for this deployment; OAuth connection flows are not implemented.
- **Charts** — the Stage 6 metric trend is a small dependency-free SVG; other analytics remain accessible tables rather than a charting dependency.
- **Analytics inputs** — metric observations are entered or imported by the user; no external analytics provider is connected in this deployment. Missing periods stay missing.
- **Experiment classification** — it is a deterministic target check, not a statistical test; free-text success/failure criteria and textual guardrails are disclosed as unevaluated limitations.
- **Workflow improvement evidence** — before/after comparisons are associations with low/medium attribution confidence, never causal claims.
- **Supabase free project** — may pause after extended inactivity under the provider's free-tier policy.

## Commits

✅ Frequent, meaningful commits on `master`; final Phase 5 commits are pushed to `origin/master` and the working tree contains no unintended files. Local SQLite databases, backups, environment files, and test results are ignored.
