# Phase 6 project blueprint contract

Phase 6 accepts only an exact Phase 5B `project_plans` record whose
`lifecycle_status` is `validated`, whose `validation_summary.valid` is true, and
whose `project_plan_v1` response, Phase 4 analysis, evidence manifest, and
immutable submission version still pass the existing freshness checks.
Generation addresses the selected plan ID directly; it never substitutes a
newer plan or analysis run.

The versioned blueprint output is described by
[`project_blueprint_v1.schema.json`](./schemas/project_blueprint_v1.schema.json).
It includes the original submission/version, analysis and manifest identities,
the exact plan/version, requirement provenance and source references, and
traceability from each requirement through plan modules, tasks, deliverables,
and acceptance criteria.

The model may only propose a topological ordering of the source task IDs. All
blueprint sections and their content are assembled from the immutable
submission, valid Phase 4 extraction and analysis, and selected Phase 5B plan.
The deterministic validator checks exact requirement/module/task/deliverable/
acceptance-criterion correspondence, uniqueness, references, section shape,
and dependency ordering. Validation findings are persisted in the same atomic
database operation as the blueprint content. An invalid blueprint is not
eligible for a later approval workflow.

`project_blueprint_versions` is append-versioned per project and uses a unique
idempotency key. A generated version's content and findings cannot be changed;
only its lifecycle may transition to `stale` when its source plan becomes
stale. Failed, not-yet-generated requests retain a retryable pending record.
The service-only database RPCs claim a version and atomically persist its
content, content hash, generation provenance, validation status, and findings.

Authenticated business-client routes are:

- `GET /projects/{project_id}/blueprint-plans`
- `POST /projects/{project_id}/plans/{plan_id}/blueprints`
- `GET /projects/{project_id}/blueprints`
- `GET /projects/{project_id}/blueprints/{blueprint_id}`
- `GET /projects/{project_id}/blueprints/{blueprint_id}/findings`

Phase 6 does not implement approval, publication, revision requests, or learner
access.
