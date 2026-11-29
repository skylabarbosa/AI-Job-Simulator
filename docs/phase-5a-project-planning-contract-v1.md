# Phase 5A Project Planning Contract V1

## Status

Phase 5A provides deterministic plan storage and validation only. It does not generate plans with an LLM and does not implement Phase 6 consumption.

## Database identity

`project_plans` is canonical and references:

- the owning SkillUp `project_id`;
- the exact Phase 4 `source_analysis_run_id`;
- the exact `requirement_analysis_evidence_manifests.id`;
- the immutable `submission_id` and `submission_version_id`;
- `plan_version`; and
- `planner_schema_version`.

Permanent database IDs are assigned by backend code. A future planner may submit temporary keys, but the server rejects unknown references and assigns UUIDs.

## Lifecycle

Allowed plan statuses are `draft`, `validated`, `invalid`, `consumed`, and `archived`. Invalid plans are persisted with normalized validation findings rather than discarded.

The idempotency key is unique per project. Repeating the same key with the same canonical request hash returns the existing plan. Reusing a key with different content is rejected.

## Requirement eligibility

The versioned request schema is [`schemas/project_plan_v1.schema.json`](./schemas/project_plan_v1.schema.json).
It is the machine-readable contract for the request shape above.

An extracted requirement is eligible only when all of the following hold:

- its Phase 3 provenance is exactly `client_stated` or `document_extracted`;
- its Phase 3 `extraction_status` is exactly `extracted`; and
- it is not linked to a Phase 4 critical finding whose `analysis_status` is other than `resolved`.

All other provenance or extraction-status values fail closed. In particular,
`ai_inferred` requirements and `needs_analysis` requirements are excluded.
Phase 4 findings use the actual `severity` and `analysis_status` fields; their
statuses are `open`, `clarification_pending`, `answered`, and `resolved`.

The repository currently has no normalized requirement `withdrawn` or `out_of_scope` lifecycle fields. Therefore the existing Phase 4 contract cannot encode those values in `requirement_extraction_v1`; future lifecycle fields must be added by a later migration rather than inferred here. The normalized planning snapshot reserves `withdrawn` and `out_of_scope` lifecycle values for that future trusted contract.

AI-inferred requirements are never promoted to client-approved requirements.

## Phase 6 admission

Phase 6 consumption is not implemented in this phase. Any future consumer must
reject a plan unless `lifecycle_status` is `validated`, its stored validation
summary is valid with zero blocking findings, and the exact source analysis
run and evidence manifest still represent the current completed Phase 4
analysis for the source submission version. The current Phase 5A API does not
perform that freshness check at consumption time; this remains a Phase 6
integration requirement, not an enforced Phase 5A guarantee.

## Supporting tasks

`task_type = supporting` is allowed for setup, integration, testing, documentation, and other non-functional work. It requires `supporting_justification`. Supporting tasks may carry relevant requirement IDs but must not invent requirement links.

The configurable default supporting-task proportion is 25 percent of tasks. Exceeding it creates a medium validation finding.

## JSON request shape

```json
{
  "idempotency_key": "string",
  "plan_version": 1,
  "planner_schema_version": "project_plan_v1",
  "modules": [{
    "temporary_key": "module-1",
    "name": "string",
    "description": "string",
    "objective": "string",
    "requirement_ids": ["REQ-..."],
    "expected_outputs": ["string"],
    "position": 0
  }],
  "tasks": [{
    "temporary_key": "task-1",
    "module_temporary_key": "module-1",
    "title": "string",
    "description": "string",
    "objective": "string",
    "task_type": "functional",
    "requirement_ids": ["REQ-..."],
    "required_skills": ["string"],
    "technologies": ["string"],
    "tools": ["string"],
    "expected_output": "string",
    "complexity": "medium",
    "initial_status": "planned",
    "supporting_justification": null,
    "position": 0
  }],
  "dependencies": [{
    "source_temporary_key": "task-2",
    "prerequisite_temporary_key": "task-1",
    "dependency_type": "finish_to_start"
  }],
  "deliverables": [{
    "temporary_key": "deliverable-1",
    "description": "string",
    "format_type": "application",
    "task_temporary_keys": ["task-1"],
    "requirement_ids": ["REQ-..."]
  }],
  "acceptance_criteria": [{
    "temporary_key": "criterion-1",
    "description": "string",
    "task_temporary_key": "task-1",
    "deliverable_temporary_key": null,
    "validation_metadata": {}
  }]
}
```

## Deterministic validation

Validation checks duplicate temporary IDs, unknown module/task/deliverable and requirement references, missing outputs/objectives/acceptance criteria, uncovered eligible requirements, supporting-task justification and proportion, dependencies, cycles, unreachable tasks, and invalid deliverable links.

The dependency graph is validated with Kahn's algorithm. Topological levels are stored in `validation_summary.topological_levels` and represent parallel task groups.

Database foreign keys and composite constraints ensure task dependencies, module links, deliverable links, and acceptance-criteria links cannot cross plan boundaries.
