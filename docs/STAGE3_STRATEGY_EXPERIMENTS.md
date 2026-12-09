# Stage 3 — Strategy & Experiments

Stage 3 turns the Stage 2 growth diagnosis into founder-facing growth
strategies and measurable experiments. It never invents company research: it
reads the latest Stage 1 intelligence report and Stage 2 diagnostic run that
are already stored for the company.

## What is generated

Each strategy records:

- title, objective and target segment;
- growth mechanism and growth lever (one of the ten diagnostic dimensions);
- the supporting diagnosis and the exact `diagnostic_finding_id` it answers;
- assumptions, dependencies and risks;
- expected impact stated qualitatively (no revenue projection);
- six prioritisation inputs: impact, confidence, urgency, effort, cost and time
  to learn, plus the deterministic priority score and its full breakdown;
- evidence ids that exist for the company.

Each linked experiment records:

- a specific, testable hypothesis;
- target segment, intervention and execution method;
- primary, secondary and guardrail metrics;
- baseline notes **only** from evidence (empty means “not measured yet”);
- target notes labelled as targets/assumptions, never guarantees;
- measurement methodology;
- duration, effort, cost and time to learn;
- dependencies, risks and assumptions;
- explicit success, failure and inconclusive criteria;
- supporting evidence ids and the reasoning behind the design;
- a deterministic priority score inherited from the strategy and adjusted for
  the experiment's effort, cost and time to learn.

## Calibrated inputs

The model proposes impact, urgency, effort, cost and confidence, but those
proposals are not trusted blindly (`backend/app/strategies/calibration.py`):

- **Impact / urgency / effort** come from the linked Stage 2 finding's
  structured metadata. When an older diagnosis has no metadata, a documented
  category default applies (`confirmed_issue` 4/4/3, `potential_bottleneck`
  3/3/3, `recommendation` 3/2/2, `unknown_area` 2/2/2).
- **Cost** is an ordinal derived from execution effort plus the number of
  declared dependencies. It is never a currency amount.
- **Confidence** is the diagnosis confidence adjusted for independent evidence
  domains, multiple cited records and confirmed-issue status, then capped at
  **0.90** because a strategy is never a certainty.

The model's original values are preserved under
`priorityBreakdown.calibration.modelInputs` for comparison. They never
override the evidence anchor.

## Baseline semantics

An experiment baseline is a measured value, not a sentence. The design keeps
four things separate:

- `baselineMetric` + `baselineValue` + `baselineEvidenceId` — the only path to
  `Experiment.baseline`;
- `baselineContext` — evidence and market context;
- `baselineGuidance` (`baselineInstruction`) — how the founder will establish
  the baseline.

A baseline value is accepted only when it is numeric, names the experiment's
primary metric, cites a real evidence record, and that evidence states the same
number. Market facts, qualitative evidence and plans are moved to context with
a labelled rejection reason; they are never rendered as a company KPI.

## Deterministic prioritisation

`backend/app/strategies/scoring.py` owns all arithmetic:

```
score = impact×30 + confidence×20 + urgency×20 + effort×15
        + timeToLearn×10 + cost×5 − min(dependencies, 5)
```

Inputs are normalised to 0–1; effort, cost, time to learn and dependencies are
inverted (lower is better). The result is clamped to 0–100. Every factor's raw
value, normalised value, weight and points are persisted in
`priority_breakdown` so the UI can explain the ranking. The AI never supplies
the final score.

## Grounding, validation and partial failure

`backend/app/strategies/engine.py` validates every AI item independently:

1. The referenced diagnostic finding must belong to the company's latest
   diagnostic run.
2. Evidence ids are filtered against the company's real evidence; the
   diagnosis's own evidence is added so traceability is complete.
3. Narrative text passes the deterministic grounding gate
   (`app/ai/grounding.py`): unsupported numeric or absolute claims are rejected.
4. A rejected strategy may be repaired once (bounded to three repairs per
   generation). If the repair is still unsupported, only that strategy is
   dropped.
5. Experiments are validated individually (specific hypothesis, primary metric,
   methodology, success/failure/inconclusive criteria, grounding). A bad
   experiment never discards its valid strategy.
6. Everything valid is persisted in one transaction. AI failure persists
   nothing.

## Persistence and regeneration

- `growth_strategies` stores the current strategy.
- `strategy_versions` stores an immutable snapshot before every regeneration or
  manual edit, with the version number and reason.
- `experiments` gains `strategy_id`, `design_json`, `source`, `generation_key`
  and `priority_score`.

Regeneration is keyed by `sha256(company + diagnosis + normalised title)` for
strategies and `sha256(strategy key + normalised hypothesis)` for experiments:

- a repeated request within 120 seconds reuses the saved result without an AI
  call;
- without `force`, matching items are skipped (no duplicates);
- with `force`, the current strategy is snapshotted and updated in place, its
  version increments, and proposed/approved experiments are updated;
- running, completed or cancelled experiments are never overwritten;
- retired (`archived`/`superseded`) strategies are left intact and a new row is
  created.

## API

All routes are company-scoped and require a session.

| Method | Route | Purpose |
| --- | --- | --- |
| POST | `/companies/{id}/strategies` | Record a strategy manually |
| GET | `/companies/{id}/strategies` | List strategies by priority |
| POST | `/companies/{id}/strategies/generate?force=` | Generate/regenerate |
| GET | `/companies/{id}/strategies/{strategyId}` | Detail + experiments + versions |
| PUT | `/companies/{id}/strategies/{strategyId}` | Edit or change status |
| DELETE | `/companies/{id}/strategies/{strategyId}` | Delete strategy, detach experiments |
| GET | `/companies/{id}/strategies/{strategyId}/versions` | Version history |
| POST | `/companies/{id}/strategies/{strategyId}/experiments` | Create a linked experiment |

Experiments keep their existing lifecycle routes; their payload now includes
the Stage 3 design.

## Frontend

- The Opportunities page carries the strategy workbench: generate/regenerate,
  manual entry, priority explanation, status changes, version history, linked
  experiments and safe regeneration confirmation.
- The Experiments page adds the originating strategy column and a side-by-side
  comparison of up to three experiments.
- The experiment detail page renders the full Stage 3 design, including the
  measurement methodology and the three decision criteria.

## Real-data validation

`backend/scripts/validate_stage3.py` runs Stage 3 against companies that
already have Stage 1/2 data in the database it is pointed at:

```bash
cd backend
.venv/Scripts/python.exe scripts/validate_stage3.py --company "Agent Card" --company "Allbirds"
```

It refuses to create research or diagnosis and prints the exact missing input
instead. Validation requires the real Stage 1/2 records and a configured AI
provider; it cannot be faked with an empty database.

Production validation (2026-12-09, authenticated application session):

- **Agentcard** (`560909f1-…`, agentcard.com): completed. 3 strategies and 3
  experiments persisted, 0 rejected. All three strategies referenced findings
  from the latest diagnostic run and cited only real evidence ids. Stored
  priorities matched the recomputed formula for all strategies and experiments.
  Version history was verified with two reversible status edits (v1→v2→v3,
  final status restored). No duplicate strategy per finding, no duplicate
  experiment hypothesis, and 0 strategies leaked to the other company.
- **Agent Card** (`c6a2f8d1-…`, active): blocked. It has evidence but no Stage 1
  intelligence report and no Stage 2 diagnostic run, so Stage 3 cannot start
  without running earlier stages (out of scope).
- **Allbirds**: blocked. No Allbirds company exists in the authenticated
  workspace, so there are no Stage 1/2 records to use.

The existing production strategies were not regenerated after validation.

## Known limitations

- Generation requires a configured AI provider (503 with a clear message
  otherwise). There is deliberately no template fallback, because generic
  advice would violate the product's grounding rules.
- Baselines are only as good as the evidence. When Stage 1 never recorded a
  metric, the experiment says so and asks for a measurement instead of
  inventing one.
- Strategy and experiment design is a proposal: approval and execution remain
  explicit lifecycle steps.
