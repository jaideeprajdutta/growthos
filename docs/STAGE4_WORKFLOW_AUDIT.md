# Stage 4 — Workflow Audit

Stage 4 maps how a company actually operates, identifies where work gets
stuck, and turns those findings into prioritised, evidence-backed
improvements. It reuses Stage 1 evidence, the Stage 2 diagnosis and Stage 3
strategies; it never repeats research or invents process detail.

## Audit dimensions

Exactly one entry is stored per category, so every area has an explicit state:

| Key | Area |
| --- | --- |
| `lead_capture_qualification` | Lead capture and qualification |
| `sales_pipeline` | Sales and pipeline management |
| `customer_onboarding` | Customer onboarding |
| `support_resolution` | Customer support and issue resolution |
| `marketing_operations` | Marketing and campaign operations |
| `approvals_handoffs` | Internal approvals and handoffs |
| `data_reporting` | Data management and reporting |
| `retention_success` | Retention and customer success |
| `administrative_operations` | Repetitive administrative operations |

Status is `supported`, `inferred`, `not_applicable` or `insufficient_evidence`.
A workflow is never forced into a category: missing areas are filled with an
honest insufficient-evidence row rather than invented activity.

## Workflow mapping

Each mapped workflow records its objective, trigger, expected outcome, ordered
steps, owner roles, tools, inputs, outputs, handoffs, manual/automated level,
approval points, dependencies, bottleneck notes and evidence ids.

- A step without evidence is always stored as **inferred**, whatever the model
  claims.
- A workflow marked `supported` without evidence is downgraded to `inferred`.
- A workflow with no grounded steps is downgraded to `insufficient_evidence`.

## Findings and improvements

Finding categories: repetitive manual work, unnecessary approval, slow
handoff, duplicate data entry, poor tool integration, unclear ownership,
process gap, reporting blind spot, customer friction and scalability risk.

Every persisted finding has a problem statement, affected workflow/step,
evidence, business impact, stakeholders, root-cause hypothesis, confidence
basis, evidence limitations, validation method, dependencies and calibrated
priority inputs. A finding with no evidence, no impact/root cause/validation
method, or no valid improvement is rejected individually.

Improvement types: process simplification, ownership/handoff, existing-tool
configuration, integration, automation and human approval. Each records the
expected benefit and whether it is a **hypothesis** or **measured**; a
"measured" benefit without numeric evidence is downgraded to a hypothesis.
Stage 4 never executes an automation.

## Deterministic prioritisation

`backend/app/workflows/scoring.py` owns the arithmetic:

```
score = impact*30 + confidence*20 + urgency*15 + frequency*15
        + effort*10 + timeToValidate*5 + lowDependencies*5
```

All factors are normalised to 0–1; effort, validation time and dependencies
are inverted. The per-factor breakdown is persisted with each finding.

`backend/app/workflows/calibration.py` derives the final inputs:

- impact/urgency/effort from the linked Stage 2 finding metadata, or documented
  category defaults;
- frequency above the low band only when the cited evidence contains a number,
  bounded to 4 (never 5 without an explicit recorded volume);
- confidence evidence-weighted and capped at 0.90;
- time to validate as a bounded plan (1–90 days).

Model proposals are preserved under
`priorityBreakdown.calibration.modelInputs` and never determine the score.

## Reliability

- Evidence ids are filtered against the company's evidence store.
- Diagnostic references are validated against the latest Stage 2 run.
- Narrative text passes the deterministic grounding gate; a bounded repair
  (maximum three per audit) may fix a workflow summary.
- Unsupported findings/steps are rejected individually; valid items persist.
- Summary text is grounded or replaced with a factual fallback.
- A repeated request with identical inputs reuses the saved audit; forced
  regeneration creates a new audit snapshot and keeps the old one.
- All queries and mutations are company-scoped through the existing workspace
  authorization.

## Persistence

New tables in migration `20261211_stage4_workflow_audits`:

- `workflow_audits` — one immutable audit snapshot (status, summary, model,
  usage, generation fingerprint);
- `workflows` — one row per audit category with status/confidence/rationale;
- `workflow_steps` — ordered process steps;
- `workflow_findings` — bottlenecks with calibrated priority;
- `workflow_improvements` — proposed improvements per finding.

Finding status (`proposed`, `accepted`, `rejected`, `deferred`) is the only
mutable field; earlier audits remain intact.

## API

All routes require a session and are company-scoped.

| Method | Route | Purpose |
| --- | --- | --- |
| POST | `/companies/{id}/workflow-audits/generate?force=` | Run or regenerate |
| GET | `/companies/{id}/workflow-audits` | Audit history |
| GET | `/companies/{id}/workflow-audits/{auditId}` | Detail: workflows + findings |
| GET | `/companies/{id}/workflow-audits/{auditId}/workflows` | Workflow maps |
| GET | `/companies/{id}/workflow-audits/{auditId}/findings` | Prioritised findings |
| GET | `/companies/{id}/workflow-audits/{auditId}/findings/{findingId}` | One finding |
| PUT | `/companies/{id}/workflow-audits/{auditId}/findings/{findingId}` | Update status |

## Frontend

`/workflow-audit` (added to the growth navigation) provides:

- audit overview, completion status and counts;
- retained audit history selector;
- workflow inventory with status/category filters and an expandable
  step-by-step process map (owners, tools, inputs/outputs, handoffs, approval
  points, manual/automated, inferred/verified, bottlenecks);
- evidence and confidence detail per workflow and finding;
- prioritised recommendations with a filter;
- finding detail: impact, root cause, limitations, validation method,
  improvement/automation options, priority breakdown and evidence;
- finding status changes;
- loading, empty, partial-success and error states, including a clear AI
  requirement message.

## Verification

- Backend: 519 passed (SQLite + PostgreSQL integration).
- Frontend: typecheck passed, ESLint 0 errors, production build includes
  `/workflow-audit`.
- Playwright: 56 passed, including the workflow audit map, finding status
  persistence, AI-unavailable state and company isolation.

## Known limitations

- AI generation is required; there is no template fallback because generic
  process advice would violate the grounding rules.
- Workflow step detail is only as good as the recorded evidence; inferred
  steps are labelled rather than presented as fact.
- Frequency/scale can only rise above "low" when evidence contains a number.
- The audit proposes improvements; execution belongs to Stage 5.
