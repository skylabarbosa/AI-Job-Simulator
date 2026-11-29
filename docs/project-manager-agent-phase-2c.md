# Project Manager Agent — Phase 2C

Phase 2C connects the learner-owned Phase 2A conversation store to the existing
Phase 1A–1C project context and AI answer service. It does not create a second
project/task analysis pipeline or modify project, task, requirement, submission,
evaluation, or learner records.

## Reused project intelligence

- The Phase 1A context service reads the current published blueprint and
  release, calculates task progress from the authenticated learner's
  simulations, submissions, evaluations, and persisted task dependencies,
  and validates release consistency.
- Phase 1B provides persisted skill-match evidence, learner-only workload
  limitations, and deterministic task priorities based on status, dependencies,
  and downstream work. Team assignments and team-wide workload remain
  unavailable because the database does not persist them.
- Phase 1C provides submission/evaluation monitoring counts, project health,
  dependency and unresolved-item risks, and requirement changes with any
  persisted task/deliverable traceability.
- Phase 2B's existing provider abstraction and grounded project prompt produce
  a separate factual answer and advisory recommendations.
- Each task context now also exposes its learner submission/evaluation counts.

## Conversation behavior

`POST /api/learner/projects/{project_id}/manager/conversations/{conversation_id}/messages`
loads recent persisted turns, reads the current context once, generates a
grounded answer, and saves the learner message and assistant response in one
database transaction. The response metadata includes provider/model identity,
recommendations and deterministic supporting evidence, references to the
published project and mentioned tasks/requirements/deliverables, and suggested
follow-up questions. The client renders these separately from the factual
answer and links task references to learner task workspaces.

Before prompt generation, a question-aware context builder deterministically
classifies the supported intent and includes only relevant Phase 1A–1C evidence.
Progress questions receive monitoring facts, next-action and priority questions
receive deterministic task/priority evidence, blocker and dependency questions
receive task/dependency/risk evidence, and requirement-change questions receive
traceability and impact evidence. The builder always strips individual teammate
identity, workload, assignment, and private allocation fields from AI context.

If project data or the provider is unavailable, the request returns an explicit
error and does not save a partial exchange. The database function verifies the
authenticated learner role, conversation owner, active project, and exact
published release before either message is stored. Normal conversation reads
continue through the authenticated client and existing RLS policies.

The Project Manager Agent is advisory: no operation reassigns tasks, changes
task status, modifies approved requirements, publishes revisions, or changes
learner records. Business-side Client Agent conversations use separate routes,
tables, and services.

## Verification

From the repository root:

```powershell
Set-Location backend
python -m pytest -q -p no:cacheprovider tests\test_project_manager_agent.py tests\test_project_manager_conversations.py

Set-Location ..\frontend
npm.cmd test
npm.cmd run build

Set-Location ..
npm.cmd exec supabase -- test db --local
```

The database test verifies authorized atomic exchange persistence, learner
isolation, and that direct authenticated inserts cannot forge assistant
messages. Actual local database, live AI provider, and browser behavior must be
reported only when those checks are run successfully.
