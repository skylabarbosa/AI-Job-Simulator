# SkillUp Business-Side Client Agent — Phase 1 Foundation Design

**Status:** Revised proposal; awaiting product approval before Phase 2A  
**Audit date:** 2026-11-26  
**Scope:** Existing workflow audit and additive design only. No application code, database migration, or existing test changes are part of this phase.

## 1. Executive summary

SkillUp already has a project-to-publication pipeline: a business user creates a project, a JSON blueprint is generated and versioned, a business user reviews it, the approved blueprint is materialized into a release, and publication exposes that release to learners. The foundation is reusable, especially `projects`, `project_blueprints`, `project_releases`, and the release-scoped runtime rows.

The current model does not persist immutable client submissions, structured requirement revisions and evidence, requirement-level issue/clarification links, normalized blueprint components, deliverables, acceptance criteria, or an append-only review event tied to an exact content hash. Existing task identity is not requirement provenance.

This revision makes the following architecture decisions:

1. A client-stated requirement retains `client_stated` origin and exact source evidence. It is not an AI suggestion and does not need an acceptance event merely to become agreed scope. It may still be invalid, ambiguous, incomplete, or otherwise require clarification.
2. Origin, extraction status, confirmation requirement, client decision, validation status, and lifecycle are independent dimensions with explicit transition rules.
3. Questions and issues have a many-to-many relationship. Append-only answers and issue-resolution events preserve the full clarification history, including partial resolution.
4. A stable requirement identity points to immutable numbered revisions. New statements, evidence, decisions, withdrawal, and supersession are recorded without rewriting source submissions or prior requirement snapshots.
5. Normalized blueprint records are authoritative for all new agent-generated blueprints. `blueprint_json` is a generated compatibility projection, not a second editable source.
6. For Phase 2, the authenticated business project owner is the approving client. External client accounts and delegated approvers are not included.
7. Composite integrity, deferred database checks, service validation, RLS, and explicit service-role authorization all contribute to enforcement. RLS alone is not a security boundary for service-role requests.
8. Implementation is split into independently testable milestones 2A–2F. Phase 2A must not start until this design is approved.
9. Client-attributed database routines receive the original validated user's signed JWT context; a service-role connection is never treated as that user's identity.
10. Extraction and validation status events share one per-revision sequence, with locked allocation, atomic projection updates, idempotency, and replay-based reconciliation.

## 2. Existing architecture audit

### 2.1 Project intake and ownership

- The business-facing routes include `/business/projects`, `/business/projects/new`, and `/business/projects/:projectId`, protected for business and admin roles.
- `NewProjectPage` collects `name`, `business_problem`, `work_requirements`, and `desired_outcome`. The browser retains an unfinished local draft; project submission uses `POST /projects`. Dataset selection is shown as optional.
- `projects` stores those context fields, owner, slug, timestamps, and `draft | active | archived` status. Draft-only edits use `PATCH /projects/{project_id}`.
- Business project access is owner-scoped; admins have administrative access. There is no separate external client identity or delegated project membership.
- There is no immutable client submission/version record. Current project text is mutable and cannot prove what was submitted at an earlier time.

### 2.2 Blueprint review and materialization

- Blueprint routes are mounted under `/projects/{project_id}/blueprint` and support generation, retrieval, revision/edit, approval, and materialization.
- `project_blueprints` stores a project ID, integer version, status, source dataset IDs, JSON blueprint, generator/provider metadata, and approval metadata. `(project_id, version)` is unique.
- JSON is validated by Pydantic and references among task/module/competency/concept are checked. Blueprint tasks have stable `task_key` identities.
- New generated content does not currently have normalized requirement IDs, evidence, deliverables, acceptance-criterion relations, or explicit task-to-requirement links.
- A draft can be edited. Approval is presently represented on the blueprint row. Materialization creates release-scoped runtime rows; publication points the project at a release derived from an exact blueprint ID.
- Existing release integrity and learner scoping must be retained. New hash-bound approval must strengthen—not replace—the exact blueprint-to-release relationship.
- Dataset generation currently rejects a project with no ready dataset although the UI says datasets are optional. Dataset use must become requirement-driven; no universal project must require a CSV.

### 2.3 Existing and proposed table roles

| Existing table | Existing role | Proposed role |
|---|---|---|
| `users` | Authenticated identities and `learner | business | admin` roles | Reuse for owner, submitter, answerer, reviewer, and service audit identity. No external approver in Phase 2. |
| `projects` | Project owner, mutable legacy context fields, lifecycle, published-release pointer | Reuse as aggregate and tenant boundary. Keep legacy fields for compatibility. |
| `datasets` | Project-linked file metadata and processing status | Optional resource/evidence; never a prerequisite unless an actual requirement needs data. |
| `project_blueprints` | Versioned JSON plus generator and mutable approval metadata | Keep as blueprint-version root. Add normalized content metadata and hash. New versions use normalized children as the source of truth. |
| `modules`, `competencies`, `concepts`, `tasks`, `rubrics` | Runtime materialization | Keep as release-scoped learner runtime data, not editable blueprint source. |
| `task_competencies`, `task_concepts` | Runtime learning mappings | Not business requirement provenance; add version-scoped blueprint trace mappings. |
| `project_releases` | Materialized/published/superseded release tied to a blueprint | Preserve and require exact approved blueprint ID and matching hash for new strict-path releases. |
| Learner `submissions`, evaluations, skills tables | Learner execution and assessment | Out of scope. Do not confuse learner submissions with client intake. |

Migrations relevant to this audit include the Phase 2 project/runtime foundation, Phase 4A project context/datasets/blueprints, Phase 4B visibility, Phase 4C materialization, Phase 5.5 release integrity, and Phase 7.4 task identity. The worktree also contains a pending release composite-integrity migration and tests. Phase 2 migrations must be ordered after and integrated with that work; do not rewrite historical migrations or assume pending work has been merged.

## 3. Revised conceptual model and status semantics

### 3.1 Immutable revision attributes and current-state projections

Each `requirement_revision` is an immutable content snapshot. Its immutable attributes are `category`, `statement`, `origin_kind`, `confirmation_required`, extraction provenance/confidence captured at creation, and revision number. Evidence rows are append-only and bind each source to that exact revision; adding evidence does not edit the revision. `origin_kind` and `confirmation_required` cannot be changed by later decisions or status transitions. A change to the requirement's meaning creates another revision; a correction to a decision or lifecycle creates an event, not an edit to a revision.

The following values are not mutable columns on `requirement_revisions`. They are transactionally maintained current-state projections for that exact revision, backed by append-only event history:

| Dimension | Values | Meaning |
|---|---|---|
| `extraction_status` | `pending`, `extracted`, `needs_review`, `failed` | Current extraction state; does not indicate agreement. Changes are recorded in append-only revision status events. |
| `client_decision` | `not_required`, `pending`, `accepted`, `rejected` | Current client disposition for this revision. It is derived from immutable `confirmation_required` and the latest authorized decision event. |
| `validation_status` | `unvalidated`, `valid`, `needs_clarification`, `invalid` | Whether the requirement is sufficiently clear, complete, consistent, and usable. Validation is independent of origin and client acceptance. |
| `lifecycle_status` | `active`, `superseded`, `withdrawn` | Whether this revision represents current scope. History is never deleted. |

`origin_kind` has values `client_stated`, `ai_suggested`, and `inferred`; preserve `client_stated` when extraction normalizes a client statement. `confirmation_required` is `true` for AI-suggested and inferred requirements and normally `false` for client-stated requirements. `confidence` is optional immutable extraction metadata only; it never sets a decision, validates a requirement, or changes lifecycle.

`requirement_revision_current_state` holds the current extraction, decision, validation, and lifecycle projections. Every transition appends its corresponding event and updates this projection in the same transaction. The event rows are authoritative; the projection is a query optimization and must be reconcilable to event history. Extraction and validation use the same `requirement_revision_status_events` stream and one strictly increasing `status_event_no` sequence per revision; each event identifies which one of those two dimensions it changes. Decision and lifecycle events have their own per-revision sequences and do not share or consume status sequence numbers.

The database serializes each status transition by locking that revision's current-state row, checking the caller's expected `last_status_event_no` and expected prior value for the selected dimension, allocating exactly `last_status_event_no + 1`, inserting the event, and updating the projection in one transaction. Timestamps never determine order. Concurrent transitions serialize on the row lock; a caller whose expected sequence became stale receives a conflict, rereads the projection, re-evaluates the transition, and retries with the new expected sequence rather than having its intent silently rebased. A unique `(requirement_revision_id, status_event_no)` constraint and an idempotency key unique within the revision prevent duplicate sequence numbers and duplicate retries. A retry with the same key and identical transition returns the already-recorded result; reuse with different content conflicts. A same-state no-op creates no event. A stale expected sequence, mismatched prior value, illegal transition, or attempted out-of-order write is rejected without changing either event history or projection. Only the transition routine may append status events or mutate the corresponding projection fields.

Revision creation initializes both status dimensions by appending their initial status events in the same transaction as the revision and current-state row, in a fixed order (extraction, then validation); those initial events use the same sequence and lock discipline, with `from_status` null. Rebuilding the projection means replaying the complete status stream in `status_event_no` order from those initial events, verifying each `from_status` matches the replayed state and each transition is allowed, then replacing the projection atomically under a lock. A replay inconsistency fails closed for eligibility and requires investigation; history is never edited to repair a projection. For each revision, the initial decision is `pending` when `confirmation_required=true` and `not_required` otherwise. Thereafter, the decision is the value in the authorized decision event with the greatest `decision_event_no` in that revision's decision stream; that sequence is assigned under a lock on the revision, not inferred from timestamps. Lifecycle starts as `active` with an activation event and is the resulting state in the lifecycle event with the greatest `lifecycle_event_no` in that revision's lifecycle stream.

### 3.2 Initial values and eligibility for agreed scope

| Case | Origin | Confirmation required | Initial client decision | Initial validation |
|---|---|---:|---|---|
| Explicit, traceable client statement | `client_stated` | No | `not_required` | `unvalidated` or `needs_clarification`, depending on analysis |
| AI proposal not directly stated by client | `ai_suggested` | Yes | `pending` | `unvalidated` |
| AI conclusion inferred from context | `inferred` | Yes | `pending` | `unvalidated` |

A requirement revision is **eligible agreed scope** only when all are true:

1. It is the revision named by `structured_requirements.current_revision_id`, and its lifecycle projection is `active`.
2. Its extraction is `extracted` or, where the product permits manual validation, explicitly reviewed from a persisted source; `pending` and `failed` are not eligible.
3. Its validation is `valid`.
4. It has at least one valid evidence link to an immutable client submission version or answer.
5. If `confirmation_required = true`, the latest decision event is `accepted`.
6. Its derived client decision is not `rejected`.

Eligibility is checked against the exact mapped revision, its current-state projection, and the append-only event history in one consistent database transaction. A check must confirm the projection matches the latest events, the revision remains the stable requirement's `current_revision_id`, and no later decision or lifecycle event makes it ineligible. If history and projection disagree, fail closed and reject the operation rather than trusting the projection. Historical revisions remain readable for audit but are not eligible for new mappings. A later revision or lifecycle/decision event does not rewrite a frozen blueprint; it can make that blueprint ineligible for a new review, materialization, or publication.

Thus a client-stated requirement can be agreed scope without an explicit confirmation event, but cannot bypass evidence, extraction, validation, or active-lifecycle checks. An AI-suggested or inferred requirement can be analyzed and shown to the client, but cannot enter agreed scope or support an approved blueprint until explicitly accepted.

An answer to a clarification is evidence, not automatically a decision to accept an AI suggestion. When the answer expressly accepts/rejects that suggestion, the API records a distinct `requirement_decisions` event tied to the answer evidence. Otherwise the decision remains `pending`.

### 3.3 Transitions

- Extraction creates a candidate revision with origin, source evidence, extraction state, and independent initial decision/validation values. Failed extraction is recorded as a failure event or failed candidate; it is not presented as a successfully persisted requirement. Initial extraction and validation state events are appended to their shared status sequence as part of revision creation.
- Extraction may move `pending → extracted`, or to `needs_review` where human review is required. A transition appends to the shared status sequence; a failed extraction is retried as a new extraction attempt and must not overwrite previously extracted content.
- Validation can move among `unvalidated`, `needs_clarification`, `valid`, and `invalid` only through a recorded status event in that same sequence. Resolving an issue does not itself imply acceptance or validity; validation is recalculated against all open issues and available evidence.
- Client decision is append-only. A later authorized client action creates another decision event for the relevant revision; the current decision projection is updated in the same transaction. AI/service generation cannot create an acceptance or rejection.
- Lifecycle transitions append `requirement_lifecycle_events`; they never update revision content. A changed obligation creates a new immutable revision, with the old revision superseded by event in the same transaction. Withdrawal appends a withdrawal event for the current revision; a new withdrawal revision may preserve an explicit client-stated withdrawal statement, but must not overwrite the prior revision. Historical revisions and source evidence remain available.
- A changed statement creates a new revision under the same stable requirement identity when it remains the same business obligation. A materially distinct obligation gets a new requirement identity.
- Any revision after blueprint review invalidates that blueprint's eligibility if its frozen trace references are no longer current/eligible. It does not silently alter an approved historical blueprint or its hash.

## 4. Proposed schema

All tables use PostgreSQL UUID primary keys and UTC `timestamptz` timestamps unless otherwise noted. The descriptions specify logical columns and required constraints; exact SQL types/names can be adjusted during Phase 2A without changing these invariants.

### 4.1 Client submissions and immutable versions

#### `client_submissions` — one intake case per project

| Field | Type | Constraints |
|---|---|---|
| `id` | uuid | PK |
| `project_id` | uuid | Required FK to `projects`; unique, one intake case per project initially |
| `status` | text | `draft`, `submitted`, `clarification_pending`, `ready_for_blueprint`, `withdrawn`, `closed` |
| `created_by` | uuid | FK to `users`; must be project owner for client-originated actions |
| `draft_raw_submission`, `draft_structured_payload`, `draft_domain_key` | text/jsonb/text | Mutable working copy; may be absent on a newly created draft |
| timestamps | timestamptz | Server-managed; `submitted_at`, `closed_at` nullable |

The envelope may exist in `draft` with zero submitted versions. It holds mutable draft content separately from the immutable version table; draft saves update only these draft fields. After at least one submission, a later draft can be based on the latest submitted version while all prior snapshots remain unchanged. A transition to `submitted`, `clarification_pending`, or `ready_for_blueprint` requires at least one submitted version. A versionless draft may still be closed or withdrawn. Enforce the version requirement in the same transaction/deferred database validation that changes the envelope status.

#### `client_submission_versions` — immutable input snapshots

`id PK`; `submission_id`; positive `version`; exact `raw_submission`; versioned `structured_payload jsonb`; optional `domain_key`; `content_hash`; `content_hash_format` (`source_submission_v1`); `created_by`; server `created_at` and non-null `submitted_at`. Rows represent submitted snapshots only, never drafts. Unique `(submission_id, version)`, plus composite unique `(id, submission_id)` and `(id, project_id)` through an explicit project column or a project-bearing parent key so cross-project references can be rejected by FKs.

Content, hash, creator, and submission timestamp cannot be updated or deleted. An edit creates or updates the separate envelope draft, then submits a new immutable version. Existing project context is not silently rewritten into a verified submission.

The database is the sole source-hash authority. Phase 2A defines a versioned database canonicalization function and a submission routine; Phase 2B's `client_submission_service` calls that routine and returns the persisted hash, but never accepts or generates a client-supplied hash. The canonical input for `source_submission_v1` is a JSON object with exactly `format` (`"skillup.client-submission.v1"`), positive `version`, `domain_key` (explicit JSON null when absent), exact `raw_submission` string, and `structured_payload` (a JSON value). The database builds this object with `jsonb_build_object`, serializes it using PostgreSQL `jsonb::text`, encodes the resulting UTF-8 bytes, and computes lowercase hexadecimal SHA-256 with `pgcrypto.digest`; the Phase 2A migration ensures `pgcrypto` is available under repository migration conventions. Mutable envelope status, IDs, actors, timestamps, and the hash itself are excluded. The row's `content_hash_format` identifies the canonicalization function/version so a future algorithm change is explicit and old hashes remain verifiable.

On submission, the database routine validates the parent project/owner context and payload shape, derives `created_by` from the authenticated database context (not a caller-supplied actor ID), locks the `client_submissions` row, allocates `max(version)+1` while holding that lock, computes the hash, inserts the immutable version, and updates the envelope status/timestamp atomically. For this client-attributed operation, the backend must call the routine with the original user's validated signed JWT context through the authenticated Supabase/PostgREST role; it must not call with a service-role token and assume that `auth.uid()` still identifies the user. The routine verifies the JWT-derived subject against the project owner. If the deployed connection path cannot preserve that JWT context, submission remains blocked until a separately reviewed trusted database-context design exists. A unique `(submission_id, version)` constraint is the concurrency backstop. Application roles cannot directly insert submitted-version rows; inserts must use the routine, which performs the same validation and hashing for every caller. Hash format and submitted-version immutability are additionally enforced by database constraints/triggers. The service validates the returned row belongs to the requested submission and that its hash has the expected format; database generation is authoritative. Phase 2A implements this database contract without adding an HTTP API.

### 4.2 Stable requirements, immutable revisions, and source evidence

#### `structured_requirements` — stable per-project identity

`id PK`; `project_id FK`; stable `requirement_key`; `current_revision_id`; creation timestamp. Unique `(project_id, requirement_key)`, `(id, project_id)`, and `(id, project_id, current_revision_id)` as needed for a deferred current-revision FK. This row identifies the continuing business obligation; its statement is never edited in place. `current_revision_id` is advanced transactionally when a new revision is appended and must reference a revision for this requirement and project.

#### `requirement_revisions` — immutable snapshots

`id PK`; `project_id`; `requirement_id`; positive `revision_no`; immutable `category`, `statement`, `origin_kind`, `confirmation_required`, extraction provenance, optional 0–1 `confidence`, optional `supersedes_requirement_id` and `supersedes_revision_id`, `change_kind` (`addition`, `modification`, `withdrawal`, `supersession`, `reclassification`), optional `change_note`, `created_by`, and `created_at`. It does not store mutable decision or lifecycle fields. Unique `(requirement_id, revision_no)`, `(id, requirement_id, project_id)`, and `(id, project_id)`. Composite FK `(requirement_id, project_id)` → `structured_requirements(id, project_id)`. A supersession must point to a different requirement in the same project and cannot form a cycle. Database triggers reject UPDATE and DELETE; corrections append a new revision or event as appropriate.

#### `requirement_revision_status_events`, `requirement_decisions`, `requirement_lifecycle_events`, and `requirement_revision_current_state`

`requirement_revision_status_events` is one append-only stream for both extraction and validation, with fields `requirement_revision_id`, `project_id`, `status_event_no`, `dimension` (`extraction` or `validation`), `from_status` (null only for the initial event for that dimension), `to_status`, `actor_kind`/source, optional authenticated `actor_id`, unique per-revision idempotency key, and server timestamp. Both dimensions share the same per-revision `status_event_no` sequence; there are no separate extraction and validation sequences. The transition routine locks `requirement_revision_current_state`, checks the expected sequence and prior dimension value, assigns `last_status_event_no + 1`, inserts the event, and updates only the selected projection field and `last_status_event_no` atomically. Same-state no-ops do not append events. Unique sequence and idempotency constraints backstop routine-level checks. `requirement_decisions` is append-only and records `accepted`/`rejected`, actor, optional evidence/comment, per-revision `decision_event_no`, and server timestamp; only the authenticated business project owner may create a decision. `requirement_lifecycle_events` is append-only and records `activated`, `superseded`, or `withdrawn`, the resulting lifecycle value, optional successor revision, actor/source, per-revision `lifecycle_event_no`, and timestamp. Composite FKs bind each event to the exact revision and project; event tables reject UPDATE and DELETE.

`requirement_revision_current_state` has one row per revision and stores the latest extraction, client decision, validation, and lifecycle projections plus `last_status_event_no`, `last_decision_event_no`, and `last_lifecycle_event_no`. Its initial extraction and validation values are established by one initial event per dimension in the shared status sequence. Subsequent status events use the locked sequence and expected-state checks described in §3.1; direct writes to the projection or event table are prohibited. Rebuild status projections by replaying the unified stream in sequence order and validating each transition; atomically replace the projection only after the full replay succeeds. Duplicate idempotency keys, sequence gaps, stale/out-of-order updates, or a mismatch between event history and projection block eligibility until reconciled. A new revision, its initial status events/projection, and the stable requirement's `current_revision_id` update are one transaction. When advancing to a successor revision, append a `superseded` event for the prior revision and an `activated` event for the new revision in that transaction. Never repair history by editing a revision or event; reconcile a bad projection by replaying the append-only events.

#### `requirement_evidence`

`id PK`; `project_id`; `requirement_id`; `requirement_revision_id`; exactly one of `submission_version_id` or `clarification_answer_id`; `source_quote`; optional `source_locator jsonb`; `created_at`. Evidence attaches to an exact requirement revision, not merely the mutable current requirement. Composite FKs ensure requirement/revision/project agree. Check exactly one source FK is set. Both source variants carry `project_id` and use composite FKs to prevent cross-project evidence. Evidence rows are append-only; corrections add a new evidence row rather than rewriting the source link or quote.

The source row is authoritative; `source_quote` is a bounded excerpt plus locator, not a substitute for the original version/answer. Every active requirement revision must have at least one valid evidence record, including revisions not yet mapped to a blueprint. A deferred constraint/validation trigger and service validation on activation enforce the requirement; plain FK existence is insufficient to guarantee at least one child.

#### `requirement_decisions`

`id PK`; `project_id`; `requirement_id`; `requirement_revision_id`; `decision` (`accepted`, `rejected`); `decided_by`; optional `evidence_id`; optional comment; server `decided_at`. Append-only. Composite FKs ensure same project, requirement and revision. If `evidence_id` is present, it must be evidence for that exact revision. `decided_by` must be the business project owner derived from the verified database JWT context; the backend never trusts a caller-supplied actor. Maintain the current decision as a transactional summary; the event log is authoritative.

#### Example revision history

| Event | Stable requirement | Revision representation |
|---|---|---|
| Addition | Create `R-17` | Revision 1, `change_kind=addition`, active statement and source evidence |
| Modification | Keep `R-17` | Revision 2, `change_kind=modification`, new statement/evidence; append `superseded` event for revision 1 and `activated` for revision 2 |
| Withdrawal | Keep `R-17` | Append `withdrawn` lifecycle event for the current revision; an explicit withdrawal statement may also be captured as a new immutable revision |
| Replacement obligation | New `R-22` | New active requirement; optionally link old `R-17` revision using supersession relation |
| Superseded identity | Old `R-17` | Append `superseded` lifecycle event with successor pointer; no rewriting prior records |

Use the same identity only while the business obligation is materially continuous. Do not merge unrelated requirements merely to preserve a key.

### 4.3 Objectives and issue analysis

#### `business_objectives` and `objective_requirements`

Objectives have `id`, `project_id`, source `submission_version_id`, `objective_text`, position, and creation time. Unique `(submission_version_id, position)` and composite FKs enforce same-project source. `objective_requirements` is a join with project-bearing FKs to both objective and requirement. Objectives organize the brief but do not replace requirement evidence.

#### `requirement_issues`

`id PK`; `project_id`; `requirement_id`; optional `requirement_revision_id` for the precise analyzed revision; `issue_type` (`ambiguous`, `missing`, `conflicting`, `unsupported`, `out_of_scope`, `other`); description; current summary `status` (`open`, `partially_resolved`, `resolved`, `dismissed`); creation time. Composite FKs keep issue and requirement revision in one project. Issue status is a summary; append-only issue events below preserve each transition.

#### `requirement_issue_events`

`id PK`; `project_id`; `issue_id`; `event_kind` (`opened`, `partially_resolved`, `resolved`, `reopened`, `dismissed`); optional `answer_id`; note; actor; server timestamp. Append-only. A resolution event requires an answer or an explicit owner-authored disposition (e.g. issue no longer applies); service validates transition and same-project references. Current issue status is derived/maintained transactionally from this history.

### 4.4 Clarification questions, answers, and issue relationship

#### `clarification_questions`

`id PK`; `project_id`; `submission_id`; `based_on_version_id`; immutable question text and type; optional `supersedes_question_id`; creator and server timestamp. Questions are not overwritten. If a question must change, append a new question superseding the old one.

#### `clarification_question_issues`

Join table with `(question_id, issue_id)` primary key and `project_id`; composite FKs ensure both records belong to the same project. This is intentionally many-to-many: a question may address several issues and an issue may need several questions.

#### `clarification_answers`

`id PK`; `project_id`; `question_id`; immutable `answer_text`; typed `answer_payload jsonb`; `answered_by`; `created_at`. Every subsequent answer is a new row; do not overwrite a prior response. Composite FK ties answer to question/project.

Each issue-resolution event may reference an answer to a question linked to that issue. An answer can resolve one issue while partially resolving another. Service logic records one resolution event per affected issue and updates the issue summary in the same transaction. An answer that does not resolve an issue leaves it open. Historical questions, all answers, and every resolution/reopening remain queryable.

### 4.5 Blueprint version root and normalized canonical records

#### `project_blueprints` (existing, additive)

Retain existing identifiers, project/version uniqueness, status and legacy JSON fields. Add:

- `source_submission_version_id`, nullable for legacy versions and required for new agent versions.
- `schema_version`, required for new agent versions.
- `content_hash`, required for new agent versions.
- `representation_kind`, e.g. `legacy_json` or `normalized_v1`.

Use unique `(id, project_id)`, `(id, project_id, version)`, and existing unique `(project_id, version)` as needed for composite references. New normalized versions are frozen at review entry. Existing legacy records keep their JSON and legacy approval metadata; do not fabricate missing hashes or review evidence.

#### `blueprint_modules`

`id PK`; `project_id`; `blueprint_id`; position; name, description, rationale and optional template key. Unique `(blueprint_id, position)` and `(id, blueprint_id, project_id)`. Composite FK `(blueprint_id, project_id)` to blueprint root.

#### `blueprint_tasks`

`id PK`; `project_id`; `blueprint_id`; `module_id`; stable `task_key`; position; title, workplace context, instruction, expected outcome, task type, difficulty and optional domain metadata. Unique `(blueprint_id, task_key)`, `(blueprint_id, position)`, `(id, blueprint_id, project_id)`. Composite FKs ensure task, module and blueprint share project/version.

#### `blueprint_task_requirements`

`project_id`; `blueprint_id`; `task_id`; `requirement_id`; exact `requirement_revision_id`; relation (`satisfies`, `informs`, `constrains`); created timestamp. Unique `(task_id, requirement_id)` and a referenced unique tuple `(task_id, blueprint_id, project_id, requirement_id, requirement_revision_id)` for deliverable integrity. Composite FKs ensure task and requirement are in the same project and blueprint, and that the mapped revision belongs to that requirement and project. A mapping is eligible only when that exact revision satisfies §3.2.

#### `blueprint_module_requirements`

`project_id`; `blueprint_id`; `module_id`; `requirement_id`; relation and timestamp. Composite FKs constrain module and requirement to the same project/version. This is optional module-level coverage; it never replaces the mandatory task mapping.

#### `blueprint_task_dependencies`

`project_id`; `blueprint_id`; `task_id`; `depends_on_task_id`; timestamp. Composite FKs reference tasks in the same blueprint; check task differs from dependency. A deferred database validation trigger and service-level graph validation reject cycles before review. Detect cycles over all tasks in the blueprint, not only newly inserted edges.

#### `blueprint_deliverables`

`id PK`; `project_id`; `blueprint_id`; `task_id`; `requirement_id`; `requirement_revision_id`; name, description, optional format and position. A composite FK `(task_id, blueprint_id, project_id, requirement_id, requirement_revision_id)` references the corresponding unique tuple in `blueprint_task_requirements`. This makes it impossible to attach a deliverable to a requirement or revision that is not linked to its producing task; the database rejects a deliverable that names a different revision than the task mapping.

#### `blueprint_acceptance_criteria`

`id PK`; `project_id`; `blueprint_id`; `deliverable_id`; criterion text; verification method; required flag; position. Composite FK ties criterion to a deliverable and same blueprint/project. Every deliverable must have at least one criterion before the blueprint can enter review or be approved.

#### `blueprint_reviews`

Append-only event: `id PK`; `project_id`; `blueprint_id`; `content_hash`; `decision` (`approved`, `rejected`, `changes_requested`); reviewer; server timestamp; optional comments. Composite FK binds blueprint and project. A reviewer must be the authenticated business project owner. Approval is valid only for the immutable blueprint ID and recomputed hash. Revisions require a new blueprint version and new review event; never edit/replace an event.

### 4.6 Content hash and canonical representation

For a new `normalized_v1` blueprint, relational rows are canonical. The backend builds a deterministic canonical document from the root metadata and all normalized rows, ordered by explicit positions and stable identifiers. It includes schema version, source submission-version ID, module/task content, requirement and exact revision links, dependencies, deliverables, and acceptance criteria. Exclude mutable state, timestamps, generated projection fields, and the hash itself. Serialize as UTF-8 canonical JSON with stable key ordering, normalized string handling, and deterministic arrays; compute lowercase SHA-256.

`blueprint_json` is generated from that same normalized representation by one serializer. It may be stored for compatibility/performance, but must be read-only to application mutation paths. In one transaction:

1. Validate normalized rows and project/version links.
2. Serialize the normalized source into the compatibility projection.
3. Compute/store the canonical hash.
4. Freeze content on entry to `in_review`.

Before review, approval, materialization, and publication, recompute the canonical representation and hash. Reject if the stored hash differs, if stored projection differs from serialization, or if relational data changed after freeze.

Tests must provide both:

- **Consistency:** normalize a blueprint, serialize the projection, and assert all represented fields match the relational canonical records; independently mutate JSON and verify mutation is rejected or consistency validation fails.
- **Round-trip:** normalized records → canonical projection → legacy-compatible parser/normalizer → equivalent normalized value, accounting only for intentionally lossy legacy-only fields. Compare canonical values, links, positions, and hash inputs, not merely parsed JSON shape.

Existing `legacy_json` blueprints remain readable and materializable through the existing compatibility path under their current approval/release rules. Do not backfill normalized records or hashes unless a separately approved, verifiable conversion is designed. New agent-generated versions must never use JSON as an independently writable source.

## 5. ER diagram

```mermaid
erDiagram
  USERS ||--o{ PROJECTS : owns
  PROJECTS ||--o| CLIENT_SUBMISSIONS : has_intake
  CLIENT_SUBMISSIONS ||--o{ CLIENT_SUBMISSION_VERSIONS : snapshots
  CLIENT_SUBMISSION_VERSIONS ||--o{ BUSINESS_OBJECTIVES : states
  BUSINESS_OBJECTIVES ||--o{ OBJECTIVE_REQUIREMENTS : organizes
  STRUCTURED_REQUIREMENTS ||--o{ OBJECTIVE_REQUIREMENTS : grouped_by
  STRUCTURED_REQUIREMENTS ||--|{ REQUIREMENT_REVISIONS : identity
  REQUIREMENT_REVISIONS ||--o{ REQUIREMENT_REVISION_STATUS_EVENTS : shared_extraction_validation_sequence
  REQUIREMENT_REVISIONS ||--|| REQUIREMENT_REVISION_CURRENT_STATE : current_state
  REQUIREMENT_REVISIONS ||--|{ REQUIREMENT_EVIDENCE : supported_by
  REQUIREMENT_REVISIONS ||--o{ REQUIREMENT_DECISIONS : disposition
  REQUIREMENT_REVISIONS ||--o{ REQUIREMENT_LIFECYCLE_EVENTS : lifecycle_history
  CLIENT_SUBMISSION_VERSIONS ||--o{ REQUIREMENT_EVIDENCE : source
  CLARIFICATION_ANSWERS ||--o{ REQUIREMENT_EVIDENCE : source
  REQUIREMENT_REVISIONS ||--o{ REQUIREMENT_ISSUES : analyzed_as
  REQUIREMENT_ISSUES ||--o{ REQUIREMENT_ISSUE_EVENTS : history
  CLIENT_SUBMISSIONS ||--o{ CLARIFICATION_QUESTIONS : asks
  CLIENT_SUBMISSION_VERSIONS ||--o{ CLARIFICATION_QUESTIONS : based_on
  CLARIFICATION_QUESTIONS ||--o{ CLARIFICATION_QUESTION_ISSUES : addresses
  REQUIREMENT_ISSUES ||--o{ CLARIFICATION_QUESTION_ISSUES : addressed_by
  CLARIFICATION_QUESTIONS ||--o{ CLARIFICATION_ANSWERS : receives
  CLARIFICATION_ANSWERS ||--o{ REQUIREMENT_ISSUE_EVENTS : resolves
  PROJECTS ||--o{ PROJECT_BLUEPRINTS : versions
  CLIENT_SUBMISSION_VERSIONS ||--o{ PROJECT_BLUEPRINTS : informs
  PROJECT_BLUEPRINTS ||--|{ BLUEPRINT_MODULES : contains
  PROJECT_BLUEPRINTS ||--|{ BLUEPRINT_TASKS : contains
  BLUEPRINT_MODULES ||--o{ BLUEPRINT_TASKS : groups
  BLUEPRINT_TASKS ||--|{ BLUEPRINT_TASK_REQUIREMENTS : traces
  REQUIREMENT_REVISIONS ||--o{ BLUEPRINT_TASK_REQUIREMENTS : supports
  BLUEPRINT_MODULES ||--o{ BLUEPRINT_MODULE_REQUIREMENTS : covers
  BLUEPRINT_TASKS ||--o{ BLUEPRINT_TASK_DEPENDENCIES : depends
  BLUEPRINT_TASKS ||--o{ BLUEPRINT_DELIVERABLES : produces
  BLUEPRINT_TASK_REQUIREMENTS ||--o{ BLUEPRINT_DELIVERABLES : justifies_exact_revision
  BLUEPRINT_DELIVERABLES ||--|{ BLUEPRINT_ACCEPTANCE_CRITERIA : verified_by
  PROJECT_BLUEPRINTS ||--o{ BLUEPRINT_REVIEWS : reviewed_as
  PROJECT_BLUEPRINTS ||--o| PROJECT_RELEASES : materialized_as
  PROJECTS ||--o{ PROJECT_RELEASES : releases
  PROJECTS ||--o{ DATASETS : optionally_uses
```

Existing entities include `USERS`, `PROJECTS`, `DATASETS`, `PROJECT_BLUEPRINTS`, `PROJECT_RELEASES`, and runtime `MODULES`/`TASKS`. Other entities are proposed. Runtime modules/tasks remain separate from versioned blueprint records.

## 6. Traceability and integrity rules

### 6.1 Required invariants

1. **Active requirement evidence:** every active requirement revision has one or more valid evidence links to an immutable submission version or answer. Evidence and source belong to the same project and exact revision. The database/service must reject activating a revision without valid evidence.
2. **Eligible task mapping:** every blueprint task maps to at least one eligible requirement revision. A task may not trace only to rejected, withdrawn, superseded, unvalidated, or unaccepted AI requirements.
3. **Deliverable/task relationship:** every deliverable references a requirement/revision that is present in the producing task's requirement mapping. Enforce with composite FK, not just a service lookup.
4. **Acceptance coverage:** every deliverable has at least one acceptance criterion before review/approval.
5. **Single project/version:** every linked blueprint row carries `project_id` and `blueprint_id`; composite foreign keys target corresponding unique keys. No task, module, dependency, mapping, deliverable, criterion, review, or release link may cross project/version boundaries.
6. **Same project evidence:** question, answer, issue, requirement, revision, source submission, blueprint, and review references must agree on project. Use composite FKs where possible and triggers for conditional relationships.
7. **No cycles:** dependencies form a DAG. Validate on all edges at blueprint finalization and again before materialization; use a deferred trigger where supported to reject invalid persisted final states.
8. **Immutable history:** submitted versions, requirement revisions, source evidence, answers, decisions, issue events, reviews, and published release provenance are append-only. Corrections append new records.
9. **Hash integrity:** content hash is recomputed from normalized canonical state at every trust boundary. Hash mismatch blocks review, approval, materialization, and publication.

### 6.2 Database enforcement vs service enforcement

**Database constraints/triggers** should enforce:

- Required columns, controlled status values, unique version numbers/keys and referenced composite unique keys.
- Composite foreign keys for project, submission, blueprint and version consistency.
- Exactly one evidence source; decision evidence points to the same requirement revision.
- Status-event sequence uniqueness, per-revision idempotency, allowed dimension/status transitions, and protection against direct writes that bypass the locked transition routine.
- Atomic status-event insertion and current-state projection update; replay validation must reject gaps, invalid prior-state links, or inconsistent projections.
- Deliverable FK to its exact task-requirement mapping.
- Self-dependency rejection; append-only update/delete protection for historical tables.
- Allowed lifecycle transitions and prevention of edits to frozen blueprint content.
- Deferred end-of-transaction checks for task mapping, deliverable criteria, requirement evidence where feasible; integrity triggers must handle deletes/updates that would violate the final state.
- Review/release identity and project pointers where supported by existing schema.

**Service validation** must additionally enforce:

- Authenticated actor/project-owner authorization for all user-facing operations.
- Candidate eligibility semantics, current revision consistency, and issue/question/answer resolution rules.
- Full DAG/cycle validation, canonical serialization and hash recomputation.
- Whole-blueprint completeness before review/approval/materialization.
- Cross-table invariants that are awkward or expensive as database triggers.
- Proper transaction boundaries and useful conflict errors.
- Forward the original validated user JWT for user-attributed database routines, verify the JWT-derived subject against the project owner, and fail closed if the actual database transport cannot preserve that context.
- Require the expected status sequence and prior dimension value for status changes; handle retries idempotently and return a conflict for stale or out-of-order transitions.

Database checks are defense in depth, not a replacement for service validation. Service checks are also not a replacement for database integrity.

## 7. Client identity, authorization, RLS, and service-role access

### 7.1 Client identity for Phase 2

The “client” is the authenticated business account that owns `projects.owner_id`. For any submission, clarification, requirement decision, review, or approval request:

1. The incoming request carries the user's bearer access token. Existing backend authentication middleware validates its signature, issuer, audience, expiry, and required application role, and obtains the token subject. This middleware result authorizes the route but does not, by itself, establish identity inside a separate service-role database connection.
2. For every user-attributed database routine, the backend forwards that same signed user JWT to Supabase/PostgREST using the authenticated-user role, rather than forwarding a user ID or substituting a service-role token. PostgREST validates the JWT signature and claims and exposes its verified subject as the database auth context; the routine requires a non-null `auth.uid()`, `auth.role() = 'authenticated'`, and a matching subject/role in `users` and `projects.owner_id`. `auth.uid()` is valid for this purpose only on a call path where this signed JWT context is actually preserved and verified. A direct database connection or service-role request must not be assumed to have the original user's `auth.uid()`.
3. The routine verifies that the JWT-derived subject equals the project owner and that the account is authorized for the operation. The backend and routine both reject/ignore client-supplied `actor_id`, `reviewer_id`, `owner_id`, or `decided_by`; identity is not a routine argument. Ordinary clients cannot forge another actor because the database gateway verifies the signed token and the routines' execution grants prevent untrusted roles from bypassing the trusted gateway; the routine uses its verified subject rather than payload identity.
4. The actual configured connection path must be tested before Phase 2A: a user-JWT routine call must see the expected subject and owner, while a service-role call must not be mistaken for that user. If the architecture cannot forward user JWT context, do not emulate it with a caller-provided identity or an unverified session variable. Phase 2A is blocked until a separately reviewed and approved trusted database-context mechanism is specified and independently verifiable.
5. Admin access, where already supported by product, is a distinct administrative action and must not be recorded as the client's acceptance/approval. Background jobs may carry a verified initiating owner context only for non-client actions; they cannot create a client decision or approval on that person's behalf.

No invite, external-client account, or delegated approver is introduced in Phase 2. A future requirement for third-party approval requires a separate scoped membership/invitation design.

### 7.2 Authorization by operation

| Operation | Required authorization |
|---|---|
| Create/edit draft submission and submit a version | Authenticated business owner of the project; submission version is immutable after submit |
| View submission, requirements, evidence, questions, answers, issue history | Same project owner, or explicitly authorized admin under existing administrative policy |
| Create/send clarification question | Owner-authorized project agent/service; question is scoped to the project's submitted version and issues |
| Answer clarification | Authenticated business project owner; answer identity is server-derived |
| Record requirement acceptance/rejection | Authenticated business project owner; decision event is separate from answer evidence |
| Generate/extract/analyze requirements or blueprint | Backend service authorized for the project; AI/service may not impersonate client or write client decisions |
| Submit blueprint for review | Project owner or authorized backend process; all strict-path completeness/hash checks pass |
| Approve/reject/request changes | Authenticated business project owner; exact `blueprint_id` and hash displayed/confirmed by UI and revalidated server-side |
| Materialize/publish | Existing business authorization plus exact approved review, matching recomputed hash and release/project consistency |
| Learner reads | Published release/runtime data only; never private intake, evidence, clarification or review comments |

### 7.3 RLS and service-role requirements

Enable RLS on every new client/private table. Policies should scope reads and direct client writes to project owner identity and prevent learner access. Prefer writes through authenticated backend APIs rather than broad direct table writes. Service-role credentials bypass RLS; therefore:

- Use the user's JWT context—not the service role—for user-attributed writes: submission/version creation, clarification answers, requirement decisions, blueprint reviews, approvals, and client-authored requirement changes. The service-role role must not create records with a client actor or represent a service action as client acceptance/approval.
- Service-role access is limited to server-only operations with service/system provenance: extraction and analysis, system-origin status updates, issue analysis, blueprint generation, and narrowly scoped background processing/maintenance. It may read private project data only after the backend has independently authorized the requesting owner/admin, or for an explicitly authorized system job. System-generated events record a system/service actor, never the initiating client's identity.
- Every service-role operation must perform explicit project and operation authorization in application code; user-initiated service processing must also verify the authenticated owner before enqueueing or performing it.
- Service modules must not accept project/actor authorization as trusted booleans or caller-supplied IDs. Database routines exposed to the service role must be narrowly granted and must enforce their permitted system operation and project scope; no general-purpose identity-setting routine is allowed.
- Database triggers and constraints must enforce immutability, cross-project integrity, and state invariants even when RLS is bypassed.
- Keep service credentials server-side, least-privileged where platform support permits, and never expose them in frontend code/logs.
- Add negative tests that invoke service functions with wrong-owner and cross-project identifiers; RLS policy tests alone are insufficient.

## 8. Blueprint review, hash, and publication rules

1. A new normalized blueprint starts as `draft`. All normalized edits occur only in draft.
2. Entering `in_review` validates the complete trace graph, requirement eligibility, evidence, deliverables, criteria, acyclic dependencies, project/version keys, projection consistency, and hash. Freeze content atomically.
3. Review creates an append-only event bound to `(project_id, blueprint_id, content_hash)`. Approve/reject applies only to that precise immutable version.
4. A change after review requires a new blueprint ID/version and new review. Prior approval cannot be inherited, even if some or all visible text is unchanged.
5. Approval transaction locks the project and blueprint version, recomputes hash, verifies owner actor, inserts review event, updates any mutable status summary, and commits atomically. Unique constraints prevent duplicate authoritative approval for the same version.
6. Materialization revalidates the hash and approval event and stores exact source blueprint identity/hash in release provenance.
7. Publication locks project/release, revalidates exact approved blueprint/hash, verifies release content has not drifted, then updates old/new release statuses and `projects.published_release_id` in one transaction. Prevent stale-version publication unless an explicit rollback feature is separately approved.
8. Learner reads remain scoped to published release. Keep existing compatibility behavior for legacy records without new hash proof.

## 9. Lifecycle diagrams

### 9.1 Submission intake

```mermaid
stateDiagram-v2
  [*] --> draft
  draft --> submitted: client submits immutable version
  submitted --> draft: client begins changed version; prior snapshots stay immutable
  submitted --> clarification_pending: blocking issue needs answer
  submitted --> ready_for_blueprint: required inputs clear
  clarification_pending --> submitted: answer received; re-evaluate
  clarification_pending --> ready_for_blueprint: all blocking issues resolved
  submitted --> withdrawn: client withdraws
  ready_for_blueprint --> draft: client begins changed version
  ready_for_blueprint --> closed: client closes intake
  withdrawn --> [*]
  closed --> [*]
```

The version remains immutable regardless of parent state. Amendments create another version.
The envelope can remain `draft` without any version. Draft saves affect only envelope draft fields; submission atomically snapshots those fields into a new immutable version and updates workflow status. Later edits remain separate draft content until another submission creates the next version.

### 9.2 Requirement revision

```mermaid
stateDiagram-v2
  [*] --> active: append immutable revision and activation event
  active --> superseded: append lifecycle event; successor is a separate revision
  active --> withdrawn: append lifecycle event
  superseded --> [*]
  withdrawn --> [*]
```

This diagram covers lifecycle only. Extraction and validation values (including `needs_clarification` and `invalid`) are separate current-state projections backed by one shared, ordered per-revision status-event sequence; the event's dimension identifies which projection changes. Client decision is derived from immutable confirmation requirement plus the latest decision event. Lifecycle states are projections backed by lifecycle events. Confirmation requirement and client decision remain independent; an active, valid revision does not implicitly accept an AI-suggested requirement. A changed obligation creates a separate immutable revision; no prior revision is edited.

### 9.3 Blueprint version

```mermaid
stateDiagram-v2
  [*] --> draft
  draft --> in_review: validate, project canonical JSON, freeze and hash
  in_review --> approved: append approved review outcome for exact ID and hash
  in_review --> rejected: append rejected review outcome for exact ID and hash
  in_review --> changes_requested: append changes_requested review outcome
  draft --> superseded: newer version replaces draft
  changes_requested --> superseded: retain outcome; a separate new version is created
  rejected --> superseded: retain rejection; create a separate new version
  approved --> superseded: later approved version becomes current
  superseded --> [*]
```

`changes_requested` is an append-only `blueprint_reviews` outcome; it does not return the reviewed version to `draft` or unfreeze its content. A subsequent draft starts as a distinct `project_blueprints` row with the next version number. The original version, hash, and review event remain unchanged. `superseded` is a currentness marker and does not erase historical review outcomes.

## 10. Migration and compatibility strategy

1. **Additive schema only:** introduce new submission, requirement, issue, clarification, normalized blueprint and review records in new migrations. Preserve existing project text and blueprint JSON/status behavior for legacy records.
2. **No fabricated history:** do not represent mutable historical project fields as verified submissions, do not claim client confirmation, and do not synthesize source evidence, review events, or hashes for legacy data.
3. **Explicit compatibility discriminator:** mark new normalized records `normalized_v1`; treat pre-existing rows as `legacy_json`. Existing legacy JSON read/materialization paths continue unchanged until a separately tested rollout switches strict paths.
4. **Backfill only identity-neutral metadata:** where safe, add nullable columns/defaults without asserting historic truth. No conversion of legacy JSON to normalized records is required for Phase 2.
5. **RLS and service behavior:** add policies and database triggers with each table, but implement explicit backend checks because service-role access bypasses RLS.
6. **Status migration:** if new blueprint statuses are needed, replace CHECK constraints and policies in a new migration with a compatibility test for existing values. Prefer keeping legacy status interpretation separate from new workflow state where possible.
7. **Safe deployment order:** schema and backward-compatible backend first; then gated new endpoints/UI; then normalized-generation path; then strict review/publication path. Keep learner reads and legacy materialization stable throughout.
8. **Pending worktree migration:** inspect and coordinate with the pending release composite-integrity migration before choosing migration ordering or overlapping constraints. Do not edit that migration as part of this design task.
9. **Rollback:** feature-flag new intake/normalized paths. Rolling back application code must leave additive tables and legacy pathways valid; do not destructively drop data or constraints needed by already-created normalized records.

## 11. Phase 2 milestone plan

Expected files below are planning targets based on the current repository layout, not files changed in Phase 1. New files are identified explicitly. Existing test files should be extended only when relevant; avoid broad unrelated test edits.

### 2A — Database migration and immutable submission versioning

**Scope**

- Add submission envelope/version schema, immutable source hashes, ownership/project composite keys, RLS, triggers, and migration-safe compatibility.
- Do not add frontend, requirement extraction, blueprint normalization, or approval UI.

**Dependencies**

- Requires this design approved.
- Must coordinate migration order and assumptions with `supabase/migrations/20261125000000_project_release_composite_integrity.sql` and its pending tests.
- Before implementation, inspect and verify the actual backend-to-database transport for the user-attributed submission routine. The supported path must preserve the incoming user's signed JWT; if it cannot, stop for a separate trusted-context design and approval rather than substituting a service-role token or caller-supplied actor.
- No dependency on later milestones.

**Expected files**

- New `supabase/migrations/<timestamp>_business_client_submission_versions.sql`.
- New database migration tests under `supabase/tests/` for submission version immutability, ownership/project keys, RLS policy behavior, and hash persistence.
- If existing DB test harness requires shared fixtures, the narrowly relevant fixture file under `supabase/tests/`.

**Database changes**

- `client_submissions`, `client_submission_versions`; indexes, unique/composite keys, status checks, immutable submitted-version trigger, source-hash canonicalization and creation routine, owner/project linkage, and RLS. Revoke application-role direct inserts into submitted versions; the database routine is the only application write path and computes the hash.
- No mutation or backfill of existing `projects` context values; preserve existing fields.

**API changes**

- None in this milestone.

**Tests**

- Apply migration against a clean schema and the existing migration chain.
- Positive and negative same-project FK/unique checks.
- Submitted versions reject UPDATE/DELETE, while a new version can be inserted.
- Database routine produces the expected `source_submission_v1` hash for canonical fixtures; direct application-role inserts are rejected and no caller-supplied hash is trusted.
- With the deployed-equivalent request path, a valid owner JWT yields the matching database auth subject and permits only that owner's operation; a wrong-owner JWT is rejected. A service-role request does not resolve as the original user and cannot create a client-attributed submission.
- Concurrent submissions to one envelope serialize to unique, monotonically increasing versions; rollback leaves neither a partial version nor a changed envelope status.
- Service-independent DB policy tests verify private rows aren't learner-readable.
- Legacy project and blueprint reads remain unaffected.

**Acceptance criteria**

- Migration is additive, repeatable within repository migration conventions, and passes database tests.
- A draft envelope may exist with no submitted version; submitted snapshots are immutable, ordered, and hashed by the database routine.
- The identity-preserving call path and grants are demonstrated by tests before any client-attributed routine is used; inability to preserve/verify the user JWT blocks this milestone.
- No existing data is relabeled as confirmed or immutable evidence.

**Risks to existing functionality**

- Constraint/policy naming collisions or migration-order conflicts with pending release-integrity work.
- New RLS can accidentally block existing service operations if policies are assumed to apply to service-role clients; avoid relying on RLS for backend behavior.
- Changes to canonicalization require a new explicit hash format and verifier; never reinterpret old persisted hashes.

### 2B — Client intake APIs and frontend

**Scope**

- Add owner-authorized APIs for draft intake, version submission, retrieval, and creation of a new version for edits.
- Add business UI for intake creation/submission and version history.
- Do not extract requirements or generate blueprints yet.

**Dependencies**

- 2A complete.

**Expected files**

- New `backend/app/api/routes/client_submissions.py`; register in `backend/app/api/router.py`.
- New `backend/app/schemas/client_submissions.py`.
- New `backend/app/services/client_submission_service.py`.
- Extend `backend/app/api/routes/projects.py` only for narrowly scoped project linkage if required.
- Extend `frontend/src/services/api/projects.ts` or add `frontend/src/services/api/clientSubmissions.ts`.
- Extend `frontend/src/pages/NewProjectPage.tsx` and `frontend/src/pages/ProjectDetailPage.tsx`; add a dedicated page only if existing layout cannot support version history.
- Extend/add tests: `backend/tests/test_client_submissions.py`; `frontend/src/services/api/clientSubmissions.test.mjs` if a separate client is added; focused UI tests in the existing frontend test convention.

**Database changes**

- No new tables beyond 2A. Add only necessary fields/policies through a follow-up additive migration if 2A proved insufficient; do not combine future requirement schema.

**API changes**

- Create/edit draft, submit immutable version, list/read versions, and start a new draft based on a prior version.
- The service calls the Phase 2A database creation routine with the original user's validated JWT context and returns its persisted hash; it does not hash source content itself or accept a caller-supplied hash.
- Every call performs explicit authenticated business owner check; actor/owner IDs come from session, not payload.
- Preserve existing project CRUD routes and payload compatibility.

**Tests**

- Owner access and wrong-owner/admin behavior.
- Draft edit versus submitted immutability; monotonically increasing version; duplicate submission/concurrency behavior.
- Existing project create/edit/archive and dataset-optional UX regressions.

**Acceptance criteria**

- Business owner can submit and view version history; submitted payload cannot be modified.
- Existing project create/edit and learner/runtime paths continue unchanged.

**Risks to existing functionality**

- Duplicating current project fields can create confusing sources of truth; UI/API must clearly distinguish legacy project metadata from submitted immutable version.
- New-project flow currently uses project creation; maintain a coherent atomic or recoverable project-plus-submission UX.

### 2C — Requirement extraction and evidence persistence

**Scope**

- Extract client-stated, AI-suggested, and inferred candidates from a specific immutable submission version.
- Persist stable requirement identities, immutable revisions, exact evidence, extraction state, and provenance.
- Do not yet add clarification workflows or normalized blueprint generation.

**Dependencies**

- 2A and 2B.

**Expected files**

- New migration `supabase/migrations/<timestamp>_business_requirement_revisions.sql`.
- New backend schemas `backend/app/schemas/requirements.py`.
- New service `backend/app/services/requirement_extraction_service.py`.
- Extend `backend/app/services/blueprint_service.py` only to call extraction if the approved product flow requires it; otherwise keep extraction standalone.
- New routes `backend/app/api/routes/requirements.py`, registered in `backend/app/api/router.py`.
- Tests `backend/tests/test_requirement_extraction.py` and focused DB tests under `supabase/tests/`.

**Database changes**

- `structured_requirements`, `requirement_revisions`, `requirement_evidence`, `requirement_decisions`, objective records/mapping as needed; composite project/source keys; append-only triggers; RLS.
- Persist extraction attempts/status without making failed AI output appear successful.

**API changes**

- Start/retry extraction for an immutable submission version; list requirements/revisions/evidence; record owner decision for confirmation-required requirement revisions.
- Service/AI actors cannot create client decisions.

**Tests**

- Client-stated origins and source quotes/locators survive extraction.
- AI-suggested and inferred candidates default to required confirmation/pending; client-stated candidates default to no required confirmation/not-required.
- Extraction confidence cannot change agreement.
- Extraction and validation updates allocate from one shared per-revision status sequence under concurrent calls; stale expected sequence/prior state conflicts without changing state, and an identical idempotent retry creates no duplicate event.
- Rebuilding extraction/validation projections by replaying the shared sequence reproduces current state; sequence gaps, invalid transitions, or projection mismatch fail closed.
- Invalid project/source links and attempts to edit/delete history fail.
- Service-role calls with wrong-owner context fail explicit authorization tests.

**Acceptance criteria**

- Every persisted candidate has stable identity, immutable revision, origin, extraction state, and exact valid evidence.
- No AI-generated candidate is represented as client-stated or accepted.

**Risks to existing functionality**

- Current blueprint generation may assume one-shot JSON output and dataset grounding; keep extraction isolated and dataset optional.
- Source text can contain confidential material; persist only required excerpts/locators and apply project-owner access controls.

### 2D — Requirement issue analysis and clarification workflow

**Scope**

- Persist requirement issues, questions linked many-to-many to issues, immutable answers, and append-only per-issue resolution events.
- Support partial issue resolution and multiple question/answer rounds.
- Do not generate canonical normalized blueprints yet.

**Dependencies**

- 2A–2C.

**Expected files**

- New migration `supabase/migrations/<timestamp>_business_requirement_clarifications.sql`.
- Extend `backend/app/schemas/requirements.py`; new `backend/app/schemas/clarifications.py`.
- New `backend/app/services/clarification_service.py`; extend requirement service only for event-derived current summaries.
- New `backend/app/api/routes/clarifications.py`, registered in `backend/app/api/router.py`.
- New `frontend/src/services/api/clientClarifications.ts`; extend `frontend/src/pages/ProjectDetailPage.tsx` or add an owner-side clarification panel.
- Tests `backend/tests/test_requirement_clarifications.py`, focused database integrity tests, and frontend API/UI tests in existing conventions.

**Database changes**

- Add `requirement_issues`, `requirement_issue_events`, `clarification_questions`, `clarification_question_issues`, and `clarification_answers`.
- Add same-project composite FKs, append-only answer/event enforcement, issue/question link constraints, and RLS.

**API changes**

- Create/list questions scoped to a submission and issue set; submit immutable owner answer; resolve/partially resolve/reopen/dismiss issues with a recorded event.
- Answers do not implicitly accept AI suggestions. Acceptance remains a separate decision operation.

**Tests**

- One question maps to multiple issues; one issue maps to multiple questions.
- One answer partially resolves one issue and resolves another; unrelated issues remain open.
- Answer history and issue resolution/reopening history are preserved.
- Concurrent/retried validation updates after answers follow the same shared extraction/validation sequence, remain atomic with the projection, and reject stale or out-of-order transitions.
- Reject cross-project question/issue/answer links and unauthorized owner actions.
- Clarification of client-stated requirements does not change origin; clarification alone does not set AI acceptance.

**Acceptance criteria**

- The full question → answer → issue resolution graph is queryable and append-only.
- Submission readiness is blocked only by configured blocking open issues, not by every client-stated requirement lacking a confirmation event.

**Risks to existing functionality**

- Excessive issue/question coupling can make intake appear blocked; define which issue types block blueprint readiness and keep this policy explicit.
- Mutable status summaries can drift from history; updates must be transactional and tested against append-only event sequence.

### 2E — Normalized blueprint generation and traceability

**Scope**

- Make normalized module/task/dependency/mapping/deliverable/criterion rows canonical for new agent-generated blueprints.
- Generate compatibility `blueprint_json` from normalized rows; add consistency, round-trip, content-hash and complete trace validation.
- Keep legacy JSON blueprint path operational.
- Add owner review submission, but do not implement approval/publication integration in this milestone.

**Dependencies**

- 2A–2D, including eligible requirement/evidence state.

**Expected files**

- New migration `supabase/migrations/<timestamp>_normalized_blueprint_traceability.sql`.
- Extend `backend/app/schemas/blueprints.py`.
- Extend `backend/app/services/blueprint_service.py`; add a focused serializer/hash module such as `backend/app/services/blueprint_representation.py`.
- Extend `backend/app/api/routes/blueprints.py`.
- Extend `backend/app/services/materialization_service.py` only for read/projection compatibility if needed; actual strict publication gate is 2F.
- Tests `backend/tests/test_normalized_blueprint.py`, `backend/tests/test_blueprint_representation.py`; extend `backend/tests/test_blueprint_revision.py` and `backend/tests/test_blueprint_quality.py` only for directly related behavior; DB tests under `supabase/tests/`.

**Database changes**

- Normalized blueprint modules, tasks, dependencies, task/module requirement mappings, deliverables, acceptance criteria; representation/schema/hash fields and immutable review freeze.
- Composite unique/FK keys enforce same project/version, and deliverable-to-task-requirement.
- Deferred validation and append-only/freeze triggers where feasible; RLS.

**API changes**

- Generate normalized blueprint from eligible requirement revisions.
- Read normalized records plus compatibility projection; do not accept edits to `blueprint_json` for normalized representation.
- Submit an eligible normalized version for review and expose exact version/hash/trace information.

**Tests**

- Every task has at least one eligible mapping; every deliverable maps to its producing task's requirement; every deliverable has a criterion.
- Reject active requirement without evidence, ineligible AI suggestion, cross-project/version links, and dependency cycles.
- Projection consistency and normalized → JSON → normalized round-trip parity.
- Stored hash mismatch, JSON drift, and relational mutation after freeze are rejected.
- Legacy blueprints retain existing read/revision behavior.

**Acceptance criteria**

- Normalized rows alone deterministically reproduce the new blueprint projection and hash.
- New blueprint review cannot proceed until all traceability and completeness invariants pass.
- Legacy blueprints continue to render and materialize using their compatibility path.

**Risks to existing functionality**

- Existing generator and materializer expect legacy JSON shapes; isolate normalized serializer/adapter and add contract tests before switching.
- Existing JSON edit endpoint must not permit bypassing normalized canonical records.
- Broad changes to existing test fixtures could obscure legacy regressions; test both representations explicitly.

### 2F — Approval, version-bound hash verification, and publication integration

**Scope**

- Implement owner-only review decisions as append-only records bound to blueprint ID/hash.
- Integrate hash verification at approval, materialization, and publication; atomically update status/release/project pointer.
- Preserve legacy approval/publication behavior for legacy records.

**Dependencies**

- 2E complete and strict-path traceability tests passing.

**Expected files**

- New migration `supabase/migrations/<timestamp>_blueprint_review_hash_integrity.sql`.
- Extend `backend/app/api/routes/blueprints.py` and `backend/app/api/routes/projects.py`.
- Extend `backend/app/services/blueprint_service.py` and `backend/app/services/materialization_service.py`.
- Add review schema in `backend/app/schemas/blueprints.py` or a focused `backend/app/schemas/blueprint_reviews.py`.
- Tests `backend/tests/test_blueprint_approval.py`; extend `backend/tests/test_project_publishing.py` and relevant blueprint tests for strict-path behavior; database tests under `supabase/tests/`.
- Frontend review client/page files: `frontend/src/services/api/blueprints.ts`, `frontend/src/pages/ProjectDetailPage.tsx` (or the dedicated review page created in 2B), and focused tests in the existing frontend test convention.

**Database changes**

- Append-only `blueprint_reviews`; exact blueprint/project/hash linkage; unique authoritative approval; triggers guarding frozen content; release hash/provenance fields or equivalent exact source binding; transactional constraints compatible with existing release schema.
- Preserve existing rows and legacy status/hash absence.

**API changes**

- Owner-only approve/reject/request changes for exact blueprint ID/hash.
- Hash verification before materialize/publish, with atomic review, release, and published-pointer transitions.
- Return explicit conflict/integrity errors for stale version, mismatched hash, wrong owner, missing approval, or incomplete release.

**Tests**

- Wrong owner cannot approve, reject, materialize, or publish; caller-supplied actor IDs are ignored/rejected.
- Approved hash mismatch or post-freeze content change blocks materialization/publication.
- Concurrent approval/publication requests preserve a single authoritative result.
- Publication uses exact blueprint ID/hash and does not publish an older version accidentally.
- Legacy blueprint/release tests remain valid without fabricated hash/review records.

**Acceptance criteria**

- Approval and publication are atomic, exact-version operations with recomputed hash verification.
- No decision on one version authorizes another.
- Existing learner release behavior and legacy fallback remain intact.

**Risks to existing functionality**

- Locking/order changes may introduce deadlocks or stale publication behavior; define lock order and add concurrency tests.
- Existing status fields and policies have legacy assumptions; preserve a distinct compatibility path.
- Hash verification must serialize identically at every service boundary and include all approval-relevant relational content.

## 12. Risks and open design constraints

| Risk | Mitigation |
|---|---|
| Optional dataset UX conflicts with current dataset-required generation | Decouple dataset loading from core intake; require data only when a valid requirement needs it. Add no-dataset regression coverage. |
| Legacy project fields are mutable and lack proof | Preserve them as legacy context; never label as immutable, client-confirmed source. |
| Existing JSON blueprint shape differs from normalized structure | Keep explicit legacy adapter; new generation uses normalized canonical records and projection consistency tests. |
| RLS bypass under service-role backend | Explicit auth/owner checks in every service path, database triggers/constraints, negative service-role tests. |
| Composite FK requirements | Create referenced unique constraints matching exact composite FK column order; add migration tests that cross-project/version inserts fail. |
| Requirement state summary drifts from event/revision history | Append-only revision/event tables are authoritative; update current pointers/statuses within the same transaction and test replay/consistency. |
| Extraction/validation updates race or arrive out of order | Use one locked per-revision status sequence, expected-sequence/prior-state checks, unique idempotency keys, atomic event/projection commits, and replay validation. |
| Backend service-role connection loses the incoming user's auth context | User-attributed routines must receive the original verified JWT through the authenticated database gateway; otherwise block implementation pending an independently reviewed trusted-context design. Never rely on `auth.uid()` from a service-role call. |
| Cyclic task dependencies | Full graph validation before review and materialization plus deferred database enforcement. |
| Content hash omits meaningful information | Canonical hash includes all normalized review-visible and traceability content; hash recomputed at every trust boundary. |
| Approval/publication race | Lock project then blueprint/release consistently; perform state, review, release and pointer updates in one DB transaction. |
| Sensitive source/answers | Restrict to owner/admin, minimize copied text, define retention/export/erasure before production launch. |
| Pending uncommitted database work | Coordinate migration ordering and test assumptions; do not overwrite unrelated worktree changes. |

### Human decisions still required

- Product approval of this foundation design remains required before Phase 2A, as stated in §14.
- Before implementation, verify whether the actual backend connection path can forward the user's signed JWT to the database routine. This is a technical gate, not permission to fall back to caller-supplied identity. If it cannot, selecting any alternate trusted-context mechanism requires a separate security/design decision and approval.
- Product must define which issue types block `ready_for_blueprint`; the policy is intentionally not inferred from the data model.
- Retention, export, and erasure requirements for confidential submission and answer content must be settled before production launch.

## 13. Explicit list of design changes in this revision

1. Replaced the prior rule that every client-stated requirement is unresolved pending explicit confirmation. Client-stated origin/evidence are preserved; such requirements normally have `confirmation_required=false` and `client_decision=not_required`.
2. Split requirement origin, extraction status, confirmation requirement, client decision, validation status, and lifecycle into independent dimensions; defined eligibility and transitions.
3. Required explicit owner acceptance for all `ai_suggested` and `inferred` requirements before they can become agreed scope.
4. Clarified that client-stated requirements can still need clarification and that answers do not automatically accept an AI proposal.
5. Added immutable requirement revisions under stable requirement identity, exact-revision evidence and decisions, and explicit addition/modification/withdrawal/supersession representation.
6. Added many-to-many `clarification_question_issues`, immutable answer history, partial resolution, and append-only issue-resolution events.
7. Tightened traceability so each task maps to an eligible requirement; each deliverable is constrained to a requirement actually mapped to its producing task; every deliverable has at least one criterion.
8. Added project/version-bearing composite keys/FKs, consistency rules, deferred checks, cycle detection, and separate database/service enforcement.
9. Made normalized records the canonical source for all new generated blueprints. `blueprint_json` is now a generated, non-independently-editable compatibility projection, with consistency and round-trip tests specified.
10. Defined continued legacy JSON handling without fabricated hashes, approvals, requirement evidence, or normalization.
11. Defined the authenticated business project owner as the initial approving client; removed delegated external approvers from initial scope.
12. Expanded authorization, RLS and service-role rules, including explicit per-operation checks and negative tests.
13. Specified canonical blueprint hash inputs, recomputation gates, approval/publication transaction atomicity, and version-bound release verification.
14. Replaced the broad single Phase 2 proposal with milestones 2A–2F. Each has scope, dependencies, expected files, DB/API changes, tests, acceptance criteria, and existing-functionality risks.
15. Added explicit migration ordering, compatibility, rollback, and coordination with the pending release composite-integrity work.
16. Separated immutable requirement-revision content from append-only status, decision, and lifecycle event streams and transactionally maintained current-state projections; defined deterministic derivation and fail-closed eligibility checks.
17. Added `requirement_revision_id` to the task-requirement referenced unique key and deliverable composite FK so a deliverable cannot cite a different revision than its producing task mapping.
18. Changed the blueprint review diagram so `changes_requested` is a recorded immutable outcome and follow-up work starts as a separate blueprint version.
19. Made source-submission hash generation database-owned, specified the canonical input and SHA-256 format, validation/direct-write behavior, and row-lock/unique-constraint concurrency handling.
20. Allowed draft submission envelopes to exist without submitted versions, separated mutable envelope draft content from immutable submitted snapshots, and aligned the ER cardinality and lifecycle constraints.
21. Defined the client identity path end to end: validate the incoming signed JWT, forward that same JWT for client-attributed database routines, verify its database-derived subject against project ownership, and prohibit treating service-role context as the original user. Limited service-role writes to system-provenance processing; Phase 2A is gated on proving the deployed transport and grants.
22. Specified one shared extraction/validation status-event sequence per requirement revision, with row-lock allocation, expected-sequence and prior-state checks, idempotent retries, atomic event/projection updates, ordered replay, and fail-closed handling of gaps or inconsistent state.

## 14. Approval gate

This document is a design proposal only. No Phase 2 implementation is authorized by this revision. Wait for the user's review and explicit approval before starting Phase 2A.
