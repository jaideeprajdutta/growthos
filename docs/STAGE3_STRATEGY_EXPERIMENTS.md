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

## Known limitations

- Generation requires a configured AI provider (503 with a clear message
  otherwise). There is deliberately no template fallback, because generic
  advice would violate the product's grounding rules.
- Baselines are only as good as the evidence. When Stage 1 never recorded a
  metric, the experiment says so and asks for a measurement instead of
  inventing one.
- Strategy and experiment design is a proposal: approval and execution remain
  explicit lifecycle steps.
