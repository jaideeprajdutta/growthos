# Stage 5 — Execution

Stage 5 turns approved strategies, experiments, workflow findings and
improvements into tracked, human-controlled work. It never executes an external
action and never treats a completed task as proof of business impact.

## Work items and sources

Tasks can be created:

- manually from the Execution workbench;
- from a Stage 3 strategy or experiment;
- from a Stage 4 workflow finding or improvement.

A source-linked task keeps a snapshot of the source type, id, label and context.
The label survives source deletion and the API reports `source.available=false`
rather than pretending the link still resolves.

Conversion is idempotent: `source_key = sha256(company|source_type|source_id)`
is unique, so converting the same source again returns the existing task
(`created=false`) instead of making a duplicate.

## Task model

`execution_tasks` records title, description, objective, expected deliverable,
company, assignee (a real active workspace user, or unassigned), status,
priority and rationale, start/due dates, estimated and actual effort,
acceptance criteria, progress, blocker reason, completion notes and evidence.

Supporting tables:

- `execution_task_dependencies` — real directed dependencies;
- `execution_task_activities` — immutable history for creation, edits, status,
  assignment, progress, blockers, evidence, dependencies and completion.

A task has a `version` that increments on every mutation. Mutating endpoints
accept `expectedVersion`; a stale version returns **409** instead of silently
overwriting a newer change.

## Status integrity

Statuses: `backlog → ready → in_progress → completed`, with `blocked` and
`cancelled` branches.

- Only documented transitions are allowed.
- `ready`, `in_progress` and `completed` are rejected while any dependency is
  incomplete; the response names the blocking tasks.
- Completing records delivery only. The completion activity stores
  `impactVerified: false`, and the UI explicitly says business impact is not
  implied.
- Completed/cancelled tasks are read-only.
- A blocker update moves an open task to `blocked` and records the reason.

## Dependencies

- Self-dependencies are rejected.
- Cycles are rejected with a graph walk.
- At most 20 dependencies are allowed.
- An incomplete dependency cannot be added to a task that is already ready or
  in progress (move it to backlog/blocked first).
- When an upstream task completes, every dependent gets a
  `dependency_completed` activity; its status is not changed automatically.
- Removing a dependency is recorded in history.

## API

All routes require a session and are company-scoped.

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/workspace/members` | Real active assignees in this workspace |
| GET | `/companies/{id}/execution-tasks` | List/filter (status, owner, source, overdue, search) |
| GET | `/companies/{id}/execution-tasks/summary` | Counts by status, open, overdue |
| POST | `/companies/{id}/execution-tasks` | Manual task |
| POST | `/companies/{id}/execution-tasks/from-source` | Idempotent source conversion |
| GET | `/companies/{id}/execution-tasks/{taskId}` | Task + activity history |
| PUT | `/companies/{id}/execution-tasks/{taskId}` | Edit (version-checked) |
| POST | `/companies/{id}/execution-tasks/{taskId}/status` | Validated transition |
| POST | `/companies/{id}/execution-tasks/{taskId}/progress` | Progress, blocker or note |
| POST | `/companies/{id}/execution-tasks/{taskId}/complete` | Completion notes + evidence |
| POST | `/companies/{id}/execution-tasks/{taskId}/dependencies` | Add dependency |
| DELETE | `/companies/{id}/execution-tasks/{taskId}/dependencies/{dependsOnId}` | Remove dependency |
| DELETE | `/companies/{id}/execution-tasks/{taskId}` | Delete only history-free tasks |

Cancellation is preferred over deletion once history exists; the API returns a
clear 422 instead of destroying activity.

## Frontend

The Execution page now includes a Stage 5 workbench above the preserved
experiment-task and recorded-action surfaces:

- overview counts (open, in progress, blocked, overdue, completed);
- queue and board views;
- filters for status, assignee, source, overdue and search;
- manual task creation;
- task detail with source link, dependencies, status transition, progress and
  blocker recording, evidence, completion, activity history and version-aware
  actions;
- assignment only from real workspace members.

Source pages provide conversion controls:

- strategy detail → “Create execution task”;
- experiment detail → “Create execution task”;
- workflow finding and each improvement → “Create execution task”.

They show the linked execution count when it exists.

## Verification

- Backend: 529 passed (SQLite + PostgreSQL 18 integration), including task
  lifecycle, source conversion, duplicate prevention, assignment
  authorization, transitions, dependency blocking, cycles, activity history,
  completion evidence, company isolation, optimistic concurrency and the
  migration.
- Frontend: typecheck passed, ESLint 0 errors, production build passed.
- Playwright: 61 passed, including create → ready → in progress → progress →
  complete, dependency blocking, board/filter/isolation, source conversion and
  the execution error state.

## Known limitations

- The workspace model is single-workspace ownership; assignment supports the
  real users in that workspace (currently an honest single-user model unless
  more users exist).
- Completed tasks are read-only; reopening would require an explicit new
  workflow and is not implemented.
- No external automation is executed in Stage 5 by design.
