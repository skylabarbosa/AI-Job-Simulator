# Project Manager Agent - Phase 1B

Phase 1B extends the read-only Phase 1A manager panel without changing the
published blueprint, runtime task, submission, evaluation, or skill systems.

## Deterministic coordination data

- Task status remains calculated from persisted submissions, completed
  evaluations, active or paused simulations, and runtime dependencies.
- Workload uses task status and published complexity for the authenticated
  learner. Low complexity is weighted 1, medium 2, and high 3. Blocked tasks
  contribute half of their complexity weight.
- Priority is derived from persisted status, incomplete dependencies,
  downstream prerequisite counts, and runtime position.
- Allocation recommendations match task `required_skills` to the
  authenticated learner's persisted competency and concept skill records.
- Missing or incomplete evidence is stated explicitly. No skill is inferred.

## Persisted-team limitation

The existing database does not contain a team roster or task-assignment model.
Therefore Phase 1B does not invent team members, assignments, responsibility,
or overlapping ownership. It reports the responsibility and overlap data as
unavailable and limits allocation/workload views to the authenticated learner.

## UI

The existing Project Manager Agent panel now shows:

- Learner workload and explicit evidence limitations
- Provisional task allocation recommendations
- Required-skill evidence matches
- Deterministic priority and immediate-start recommendations
- Dependency and coordination alerts

AI explanations continue to use the existing provider abstraction. Persisted
facts and AI-generated language remain separate, and provider failures return
the existing service-unavailable response.
