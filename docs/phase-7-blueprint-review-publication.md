# Phase 7 blueprint review and publication

Phase 7 builds on the immutable `project_blueprint_versions` records from
Phase 6. Revision requests, approvals, publication history, revision-generation
links, and lifecycle events are append-only and reference exact blueprint IDs
and content hashes.

## Revision handling

Revision requests are owned by the business-project owner and identify
sections, optional task IDs, requested changes, and comments. A request never
changes its source blueprint. A normal revision generation must use a newer,
validated Phase 5B plan with the same submission, analysis, evidence-manifest,
and evidence hashes. It is generated through the existing Phase 6 service and
recorded as a new blueprint version.

Requests that alter requirements, scope, or objectives are marked as proposed
requirement changes. They cannot directly generate a blueprint; they must
return through client confirmation and Phase 4 analysis before a new validated
plan is used.

## Approval and publication

`approve_project_blueprint` records the authenticated project owner, exact
blueprint version, exact stored content hash, and timestamp in one transaction
with its lifecycle event. It rejects invalid, stale, revision-requested, or
superseded versions.

`publish_approved_project_blueprint` requires that exact approval and rechecks
the content hash and source freshness. Its publication record and lifecycle
event are atomic and idempotent. Earlier publication records remain available
when a later version is published.

Business-client endpoints are mounted under `/api/projects/{project_id}`:

- `GET /blueprint-review/versions`
- `POST /blueprints/{blueprint_id}/revision-requests`
- `GET /blueprint-revision-requests`
- `GET /blueprint-revision-requests/{request_id}`
- `POST /blueprint-revision-requests/{request_id}/generate`
- `GET /blueprint-approvals`
- `POST /blueprints/{blueprint_id}/approval`
- `GET /blueprint-publications`
- `GET /blueprint-publications/current`
- `POST /blueprints/{blueprint_id}/publication`

The learner boundary is
`GET /api/learner/projects/{project_id}/blueprint`. Its authenticated RPC
returns only the current, fresh, approved-and-published Phase 6 version for a
non-archived project. An explicit Phase 7 publication makes that exact version
available; draft, invalid, stale, revision-requested, and unapproved versions
remain inaccessible. Learners have no direct table access to blueprint
versions or review records.

The disposable local database integration tests also apply
`20261204000000_phase7_blueprint_review_publication.sql`; they create and drop
an isolated temporary database and do not reset the source local database.
