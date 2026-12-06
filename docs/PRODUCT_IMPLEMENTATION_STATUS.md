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

✅ All navigation destinations are real pages: Overview, Companies, Business Intelligence, Growth Diagnosis, Opportunities, Experiments, Execution, Analytics, Integrations, Settings, plus an admin-only `/admin` view.

✅ Auth and tenant isolation: email/password registration and login, hashed bearer sessions, logout, per-account private workspace, server-side workspace checks on every company-scoped route, and rate limiting on auth endpoints.

✅ Company onboarding collects only the six pilot fields — company name, website, business model, industry, primary growth objective, and target customer description. Each field explains why it matters, answers are saved as a local draft, and the flow creates one company plus exactly one primary objective. If objective creation fails, the user can retry without creating a duplicate company.

✅ Guided first session: the overview computes one next action from real company data — add company → add website → research → evidence/diagnosis → objectives → opportunity → select opportunity → experiment → running experiment → outcome → analytics. A completion checklist and contextual "needs attention" list use only recorded records.

✅ Research: real bounded website crawl with sitemap discovery, robots.txt compliance, SSRF protection, per-page extraction, failed-page retry, bounded polling, URL validation, and a reviewable evidence view. Research events are recorded server-side; evidence viewing is recorded only when the user opens it.

✅ Diagnosis and opportunities: evidence-backed diagnostic findings, business-model frameworks, deterministic opportunity scoring, duplicate-title handling, manual create/update/status/handoff flows, AI-required disclosure, and a clear 409 when a second experiment is created for the same opportunity.

✅ Growth loop: experiments, results, execution tasks, approvals, learning notes, outcome review, and analytics all persist through the API. No fabricated metrics or demo data are shown as real.

✅ Reliability: safe `?next` redirects, password visibility toggle, explicit backend-unavailable screen, validated research URL, optional opportunity descriptions, preserved experiment selection when adding tasks, destructive confirmation on task deletion, valid integration JSON validation, honest integration status copy, accurate analytics labels, mobile layouts, and clear loading/empty/error states.

## Phase 5 — product analytics, feedback, and admin

✅ First-party product events are persisted with UTC timestamps, authenticated user, and workspace. Event metadata is allowlisted to identifiers and workflow states; no emails, form contents, URLs, credentials, or customer business data are accepted. Duplicate event IDs are acknowledged without a second write. See [PRODUCT_ANALYTICS.md](PRODUCT_ANALYTICS.md).

✅ In-product feedback form: general/bug/feature, plain-text message (10–4000 characters), optional "what were you trying to accomplish?" context, optional 1–5 rating, clear confirmation, and workspace-scoped listing. React renders feedback as text, never as HTML.

✅ Product-owner admin view: date-range analytics (7/30/90/365 days), event totals with denominators, activation funnel with explicit bases, daily event counts, API provenance notes, and feedback queue with New/Reviewing/Planned/Resolved/Rejected statuses. Admin access is enforced server-side by the backend `ADMIN_EMAILS` allowlist on every request; hiding the link is only a UI convenience. No historical activity is inferred before analytics was enabled.

## Verification

✅ Backend: `.venv/Scripts/python.exe -m pytest tests/ -q` — **169 passed** (includes the final functional-regression suite: opportunity delete/detach, learning-requires-measurement, deterministic scoring, validated experiment start, finite numbers, mixed datetime awareness, invalid-port safety, crawler host equivalence, execution `executed_at`, and duplicate-company handling; plus the new AI evidence-grounding regression suite `tests/test_ai_grounding.py`).

✅ Frontend: `npm run typecheck` passes; `npx eslint app components lib hooks types` reports **0 errors** (9 non-blocking React Compiler/Hook warnings from React Hook Form `watch()` and one `useApi` dependency warning); `npm run build` succeeds with 19 generated routes.

✅ Playwright E2E: `npm run e2e` — **39 passed** against an isolated `backend/e2e.db` on ports 8301/3101. Suites cover auth/redirects, shell navigation, onboarding six-field flow and drafts, research panel and failures, diagnosis, opportunities, growth loop, feedback, admin access and API 403s, reliability fixes, cross-company isolation, mobile layout, persistence, and backend-unavailable handling.

✅ Migration: `20261203_finding_report_ids` was applied to a local SQLite database seeded with legacy reports/findings; the `report_id` backfill mapped each finding to the matching report, left unmatchable rows null, and the downgrade preserved all rows. `20261204_fix_report_links` then corrected the known pre-fix flush-order shift by re-linking each legacy finding to the nearest report in time and recomputing `findings_count`; verified on the same seeded database (counts now match actual links, new report-scoped findings stay put). Production start command runs `alembic upgrade head` before Uvicorn.

## AI status

✅ **Active** — Google Gemini is configured in production: `AI_PROVIDER=gemini`, model `gemini-3.6-flash` (source: environment). AI-dependent endpoints now generate real reports instead of returning `503`.

✅ Real authenticated production AI generations were performed and verified end-to-end (2026-12-06):

- Intelligence: `POST /api/v1/companies/{id}/intelligence/generate?force_refresh=true` → **200**, new report `b6636426-2fc0-4d1a-94db-c58251a1e29c`, version 4, generated `2026-12-06T09:35:58Z`, 4 findings, invalid evidence references cleared, AI usage 6,986 input / 2,254 output tokens.
- Diagnostics: `POST /api/v1/companies/{id}/diagnostics/generate` → **200**, new run `d3672e22-9116-409b-838e-c59341c891dd`, generated `2026-12-06T09:36:35Z`, AI usage 3,032 input / 1,498 output tokens.

✅ Opportunity generation created new discovered opportunities (HTTP `201` → created) from the latest intelligence v4 + diagnostics run, with deterministic priority scores and duplicate-title handling.

AI output quality is grounded in the evidence store and deterministic validation/fixing paths were applied (invalid evidence references cleared, report/findings scoping, unique report versions, prompt-level duplicate/fabrication guards). As of the final hardening pass, a deterministic evidence-grounding gate (`backend/app/ai/grounding.py`) now rejects intelligence, diagnostics and opportunity outputs containing unsupported numeric or absolute claims before anything is persisted. Opportunities failing the gate are skipped at generation time; previously persisted misleading opportunities were marked `invalid` (e.g. `ebd61319…`, `fa6d7ff0…`) and are blocked from entering experiments until reviewed. Residual unsupported-claim risk is documented under Known limitations — no fabricated output is presented as real, and rejected AI generations are never surfaced as successes.

## Database

✅ Alembic history: `20261121_initial` → `20261130_phase2_models` → `20261201_schema_alignment` → `20261122_phase3_growth_loop` → `20261123_authentication` → `20261202_phase5_product_feedback` → `20261203_finding_report_ids` → `20261204_fix_report_links`. The heads are forward-only and guarded for databases that were previously repaired by hand. Existing production data is not rewritten; legacy findings are attributed to the report generated closest in time, and every report's `findingsCount` is recomputed from its actual links.

## Known limitations

- **AI quality** — intelligence summaries and diagnoses may still contain absolute financial/research claims not fully supported by cited evidence (e.g. `$8M` seed funding, `92%`, `$5,000/mo`, `1%`, "first native billing integration" overclaims); since the final hardening pass these are caught by the deterministic grounding gate, persisted outputs with unsupported claims are rejected, and misleading opportunities are marked `invalid` pending review. Older AI-generated opportunities with invented figures (`ebd61319…`, `fa6d7ff0…`) were marked `invalid` and are blocked from execution workflows until reviewed; their history is preserved.
- **Render cold starts** — the free backend sleeps after inactivity; the first request can take about a minute.
- **Research queue** — jobs run in-process, not through a durable queue. Interrupted runs are marked failed so the UI can offer a retry.
- **Integrations** — the provider list is an honest manual catalog for this deployment; OAuth connection flows are not implemented.
- **Charts** — analytics use accessible tables and bar lists rather than a charting dependency.
- **Supabase free project** — may pause after extended inactivity under the provider's free-tier policy.

## Commits

✅ Frequent, meaningful commits on `master`; final Phase 5 commits are pushed to `origin/master` and the working tree contains no unintended files. Local SQLite databases, backups, environment files, and test results are ignored.
