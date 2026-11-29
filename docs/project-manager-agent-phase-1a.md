# Project Manager Agent — Phase 1A

The learner Project Manager Agent is a read-only view over the current published
project release. It uses the authenticated learner Supabase client and the
existing `get_current_published_project_blueprint` RPC to bind project
requirements to the exact approved blueprint and release. Runtime task,
dependency, deliverable, acceptance-criteria, simulation, submission, and
evaluation records are read from the existing Phase 8 tables; no parallel
project, task, blueprint, chat-storage, or progress tables are introduced.

## API

- `GET /api/learner/projects/{project_id}/manager` returns published project
  context and deterministic learner task progress.
- `POST /api/learner/projects/{project_id}/manager/questions` answers a
  project-management question using the same persisted context and the existing
  AI provider abstraction. The request is not persisted.

Both routes require a learner profile. The learner ID comes from the
authenticated request, and the Supabase RLS policies remain in force.

## Status calculation

- **Completed:** a learner submission has a completed evaluation whose
  deterministic or AI result is `passed`.
- **Blocked:** the task is not completed and at least one persisted
  `task_dependencies` prerequisite has no passing learner evaluation.
- **In progress:** the task has a persisted learner submission or is the
  current task in an active/paused learner simulation, and has no incomplete
  prerequisite.
- **Pending:** none of the above.

The service compares the blueprint dependency list with the release's persisted
dependency rows and reports a conflict rather than presenting inconsistent
progress. Milestones are explicitly reported as unavailable because the
published blueprint/runtime schema does not currently persist milestones.
Recommendations from the LLM are returned separately from project facts.

## Database impact

No database migration or database object changes are required.
