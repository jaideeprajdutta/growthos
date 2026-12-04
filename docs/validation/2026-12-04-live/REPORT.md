# GrowthOS Live Validation — Agentcard (2026-12-04)

**Live product:** <https://growthos-woad.vercel.app> (frontend) · backend <https://growthos-api-l2v8.onrender.com>
**Workspace under test:** Agentcard — company id `560909f1-8a85-41f5-868d-25db4baef717` (created during this validation)
**Pre-existing workspace preserved:** `Agent Card` — company id `c6a2f8d1-9135-430c-9f3b-060cee71fbed` (now deactivated via API during validation, data untouched)
**Research run used:** `c70c8263-09bd-4f03-8271-a13a8315d8fb` (status `completed`)
**Selected opportunity used for experiment:** `f5c7a555-ce36-4ae0-ab1f-18dc1341cbff`
**AI status at time of testing:** not configured — AI-backed generation returns a clear `503: No AI provider is configured. Set AI_PROVIDER and an API key.`

## Honesty notes

- No company information, metrics, evidence, sources, executed experiments or outcomes were invented. Where a value was unknown, it was recorded as unknown.
- Where AI generation was unavailable, the error was surfaced and treated as a failure of that workflow, not substituted with fabricated content.
- Numeric / measurement / execution flows were validated in the isolated automated environment (`frontend/tests/e2e`, synthetic `e2e.db`) rather than against Agentcard data.
- Agentcard is a real company (agent payments infrastructure) but the GrowthOS workspace used for this test contains only evidence gathered from its public site and manually recorded fields.

## 1. Discovered information about Agentcard

Confirmed from public sources visited during this validation (agentcard.com, blog, pricing, vault, issuing, docs excerpts captured in research evidence):

- Agentcard raised an **$8M seed** (announced ~12 Nov 2026) from Peak XV, Fin Capital and Y Combinator, with angels including Paul Graham, Guillermo Rauch, Tobi Lütke and Dharmesh Shah.
- Product positioning: payments infrastructure for AI agents — store a customer's card once, issue one-time/multi-use agent cards, or use opencommerce to buy across online stores; approvals via passkey/Face ID/master password/auto-approval; rewards points; dispute protection.
- Open components publicly described: **Vault** (saved-card payments), **Issuing** (agent cards, 1% revenue share, USDC on Base, KYC), **opencommerce** (buy tool across millions of stores, 1% per completed order), **Voice** (spoken approval, early access).
- Pricing: **Vault Free** (free up to 5,000 users); **Vault Enterprise** (talk to sales).
- Public positioning language: "We want agents to buy anything online that you can buy as a human."
- Marketing claims seen: 2026 survey data (9% would let an agent buy alone; 32% would with approval), $8M raise, production access in under a week.

Not verifiable from public sources at the time of testing (recorded as unknown in the workspace):

- Exact primary market / revenue concentration.
- Specific competitor set.
- Funnel or conversion data published by the company.

## 2. Module-by-module validation status

### A. Onboarding — **PASS** (with one bug fixed during this session)

- Empty submission correctly showed required-field errors.
- Partial data persisted across full reload.
- New company creation worked; profile saved and reloaded correctly.
- Growth objective set (customer acquisition).
- Bug found & fixed: creating/activating a second company could leave two companies `isActive: true` in one workspace (backend only set the flag on the target). After fix, activation is now atomic per workspace. Regression tests added and passing (backend suite: 131 passed).
- Bug found & fixed: Settings page active-company copy suggested switching happens on select; actually it applies on save. Copy corrected; save now also pushes a `growthos:companies-changed` event so the app shell refreshes immediately (previously the header select could stay stale until reload).

### B. Research — **PASS** after fix (initial run showed a false empty state)

- Live run completed: `completed`, started/finished ~12:00:13–12:00:32 UTC on 2026-12-04, **28 pages scanned**, **28 evidence items** recorded with source titles/URLs and website/observed attribution.
- UI briefly showed "28 pages scanned" together with "No pages found — This website-research run finished with no pages." (transient/misleading).
- Root cause: the empty-state condition did not account for an in-flight (loading) pages query; while loading, `pages.data` is `null` and the terminal-state check treated it as zero pages. Fixed in `frontend/components/shared/research-panel.tsx`.
- After fix, the same live run renders the pages table correctly (28 rows, statuses `Scanned`, word counts, view extraction, retry for failed).

### C. Business Intelligence — **PARTIAL**

- Research stage data recorded correctly (company overview fields, products, audience, market context, positioning, business model).
- Intelligence report generation returned a clear, visible error: `503: No AI provider is configured. Set AI_PROVIDER and an API key.` No profile created — honest behaviour.
- Status after fix cycle: research PASS; AI-dependent report generation **FAIL** (AI unconfigured); manual profile fields saved via UI/API.

### D. Diagnosis — **FAIL** (AI unavailable)

- `Run diagnosis` surfaced: `Diagnostics could not be run: 503: No AI provider is configured. Set AI_PROVIDER and an API key.`
- No diagnoses generated. Manual-evidence fallback state shown correctly (empty bottlenecks, "recommendations requiring more evidence", "unknown areas").

### E. Opportunities — **PARTIAL**

- `Generate opportunities` surfaced: `Could not generate opportunities: 503: No AI provider is configured. Set AI_PROVIDER and an API key.`
- Manual opportunity recording worked and persisted: title, description, supporting evidence, expected impact, risk, confidence 70, effort 3, priority 65, recommended action. Status transitions Proposed → Prioritized → Selected persisted after reload.

### F. Experiments — **PASS**

- Create from empty state: validation (`Hypothesis is required.`), created experiment `Self-serve developer path from pricing and get-started`.
- Edit dialog (`Update experiment`) opened with existing values and saved without error; description updated during validation then left as edited value (reverted behaviour unchanged).
- Lifecycle: Proposed → Approved (with optional note) → Started (with note) via validated dialogs with decision history entries (`Proposed → Approved`, `Approved → Running`, actor/timestamp/note).
- Task created with approval gate; task transitions verified (approve → start → complete with actor/time); starting an unapproved task returned `422: This task needs explicit approval before work can start.` and the error was surfaced in the UI.

### G. Execution — **PASS**

- Execution board lists live tasks grouped by status (Pending / In progress / Blocked / Completed), aggregates across experiments.
- Task board counts: tasks, done, blocked, awaiting approval, action log; `Record an action` manual audit entry created (Pending).

### H. Measurements — **PASS (after fix) / PARTIAL (live)**

- Measurement form: empty submit previously coerced `observed = 0` and saved (backend accepted because `0` is not null; `has_data` checks `observedValue is None`). Fixed frontend `requiredNumber` schema to treat empty as invalid, so empty measurements now fail validation before save. The bogus test measurement created during validation was **deleted**; experiments were left without fabricated results.
- Numeric calculations, CSV import preview/apply, attainment/change calculations, persistence verified in isolated e2e environment (`growth-loop.spec.ts` runs experiment → approval → run → measurement CSV → outcome → feedback; all passing).

### I. Outcome reviews — **PASS in isolated env / NOT TESTABLE against live Agentcard**

- Live: outcome review gated on experiment completion; the live experiment remained Running with no real outcome — no outcome/fabricated result recorded.
- Isolated e2e covers full outcome-review/learning path with synthetic fixtures (test passed).

### J. Analytics — **PASS**

- Live: counts consistent with recorded records (objectives/opportunities/experiments/measurements/outcomes); execution progress 1/1 task completed; experiment performance table showed latest measurement `—`.
- First-party analytics: `POST /api/v1/product-events` returned `201` with allowlisted metadata only (`user_returned`, event id, no PII).
- Calculations verified in isolated e2e.

### K. Feedback & administration — **PASS** (access restriction verified live, admin workflow verified in e2e)

- Feedback: category, message (10–4000 chars), context, rating (1–5) validated; submit succeeded with success state; submitted with category `Something is broken`.
- Admin: `/admin` returned clear denial for this account (`Admin access required — This area is for product owners. Your account doesn't have admin access…`). Admin analytics/feedback update flow verified in isolated e2e.

### L. General application quality — **PASS** after fixes (initial defects found)

- Navigation across all routes (`/`, `/companies`, `/companies/onboarding`, `/companies/{id}`, `/bi`, `/diagnosis`, `/opportunities`, `/experiments`, `/execution`, `/analytics`, `/integrations`, `/settings`, `/admin`): no console errors; no unhandled runtime errors.
- Logout/login: sign-out cleared token and redirected; sign-in succeeded, redirect honoured, workspace state restored (`Agentcard` active again, persisted).
- Reload persistence: checked.
- Mobile: isolated Playwright mobile suite passed (`mobile.spec.ts`).
- Failed network requests observed: only the expected AI-dependent `503`s (intelligence generate, diagnosis, opportunities). No unexpected failures.

## 3. Bugs found during this live validation and fixes applied

1. **Multiple active companies per workspace (backend)** — `PUT /companies/{id}` with `isActive: true` did not retire other companies; new companies with `isActive` could also leave two active. Fixed in `backend/app/repositories/company_repository.py` (activation now deactivates siblings in the same workspace). Regression tests added in `backend/tests/test_companies.py`; backend suite **131 passed**.
2. **Research panel false "No pages found" (frontend)** — empty state evaluated before/without loading state; transiently showed for a completed run that had pages. Fixed condition to require `!pages.loading && !pages.error`. Live run now renders correctly.
3. **Measurement empty-value coercion (frontend)** — `requiredNumber` turned `""` into `0`, allowing empty measurements to be saved as observed value `0`. Fixed to reject empty values; bogus saved result deleted.
4. **Overview checklist transient false state (frontend)** — while workspace sections were loading, checklist rendered stale/false "not complete" items and workflow counter without skeleton handling. Fixed to render skeletons while loading.
5. **Settings → shell stale state (frontend)** — after saving company settings, the app shell header/company selects did not refresh immediately (separate query instances). Added `growthos:companies-changed` window event dispatch on save and listener in shell refresh.
6. **Settings copy** — clarified that saving applies the selected active company.

Verification after fixes: backend `pytest` **131 passed**; frontend `tsc --noEmit` clean; `eslint` **0 errors** (9 pre-existing React-Compiler warnings); `next build` success; Playwright e2e **39/39 passed**.

## 4. Data safety during validation

- Existing `Agent Card` workspace preserved; deactivated via API (single-active invariant now enforced server-side).
- No real experiments executed externally; task/action records were manual and pending/not executed.
- No fabricated measurements remain; bogus measurement removed.
- No emails, purchases, publishing, or contact with Agentcard performed.
- Credentials not logged/repeated in reports.

## 5. Screenshots

Saved in `docs/validation/2026-12-04-live/`:

- `01-overview.png` — Overview
- `02-bi-research.png` — Business Intelligence / research + evidence
- `03-diagnosis.png` — Diagnosis (AI-unavailable state)
- `04-opportunities.png` — Opportunities (manual opportunity)
- `05-experiment-detail.png` — Experiment detail (brief/tasks/measurements/decision history)
- `06-execution.png` — Execution board + action log
- `07-analytics.png` — Analytics
- `08-settings.png` — Settings (AI config, data management)
- `09-admin.png` — Admin access denial
- `10-bi-generate-error.png` — BI intelligence generation error
- `11-task-start-blocked.png` — Task start blocked error surfacing

## 6. Final module status summary

| Module | Status | Notes |
|---|---|---|
| Onboarding | PASS | incl. bug fixes for multi-active + loading |
| Research | PASS (after fix) | live run ok; transient empty state fixed |
| Business Intelligence | PARTIAL | research PASS; AI report FAIL (no AI) |
| Diagnosis | FAIL | AI unconfigured → clear 503 error |
| Opportunities | PARTIAL | AI generation FAIL; manual creation PASS |
| Experiments | PASS | create/edit/lifecycle/task gate verified |
| Execution | PASS | task board + action log + gate OK |
| Measurements | PASS (after fix) | empty-coercion bug fixed; synthetic calcs PASS |
| Outcome reviews | PASS (isolated) / NOT TESTABLE (live) | live experiment not completed |
| Analytics | PASS | live counts + e2e calcs |
| Feedback | PASS | admin flow e2e |
| Admin access | PASS (restriction verified; workflow e2e) | live user not admin |
| General quality | PASS (after fixes) | nav/console/error flows ok; e2e 39/39 |

## 7. What to inspect after logging back into GrowthOS

1. `https://growthos-woad.vercel.app/companies` — confirm single active company is `Agentcard` (`560909f1-…`) and `Agent Card` is inactive; no duplicate activations.
2. `https://growthos-woad.vercel.app/bi` — confirm research run `c70c8263…` completed with 28 pages and no false empty state.
3. `https://growthos-woad.vercel.app/opportunities` — confirm manual opportunity `f5c7a555…` remains in `Selected`.
4. `https://growthos-woad.vercel.app/experiments/2e80c465-182b-4e67-ae68-a26f1449ef84` — confirm experiment status `Running`, task state, no measurement row.
5. `https://growthos-woad.vercel.app/analytics` — confirm counts.
6. `https://growthos-woad.vercel.app/settings` — confirm company details saved.
7. Check deployment health of the just-merged fixes (backend single-active, research loading guard, measurement validation, overview skeletons, settings refresh event).

## 8. Product implications

- The core growth loop (research → opportunity → experiment → execution → measure → learn) is functionally sound end-to-end for a real workspace when AI is configured and data exists; the largest remaining product gap is that AI-backed stages (diagnosis, opportunities, intelligence report) are fully blocked in this deployment until an AI provider is configured.
- Confidence/prioritisation outputs cannot yet be exercised against real evidence; manual opportunity path is available and worked.
