# Learner-Facing Simulated Client Agent — Phase 1

Phase 1 adds a learner-facing conversational client persona. It is a separate
service from the Business-side Client Agent and the Project Manager Agent.
Learners interact with a simulated stakeholder that is grounded in the exact
published project release and, where applicable, the selected task.

This document is a design only. It introduces no application changes,
migrations, database objects, environment variables, or configuration.

## 1. Scope

### Essential conversational foundation

The first implementation must contain:

- Separate learner-client conversations and messages.
- Learner role authentication.
- Project and exact published-release binding.
- Optional task binding.
- Read-only, concise project context.
- Relevance-based retrieval of detailed task context.
- A learner-facing client persona.
- Grounded answers from approved published information.
- Clear handling of missing, contradictory, or ambiguous information.
- Explicit provider-failure behavior.
- Historical conversation preservation when releases change.
- A database RPC for atomic learner/assistant exchange persistence.
- RLS and API checks for learner isolation.

The first implementation does not require:

- Scenario discovery or activation APIs for learners.
- Scenario authoring, approval workflows, or scheduling.
- Requirement-change resolution logic.
- LLM tools that can create, approve, or modify requirements.
- Team, assignment, or workload information.
- Reuse of conversations between releases.
- A frontend for scenario simulation.
- Team collaboration behavior.

Later scenario-simulation implementation may add scenario definitions and
scenario instances. It must reuse the conversational foundation, message
history, release binding, grounding rules, and persistence RPC rather than
building a parallel chat system.

## 2. Separation from existing agents

The Simulated Client Agent uses:

- A distinct route namespace.
- Distinct conversation and message tables.
- A distinct context builder and prompt.
- A distinct persona.
- A separate history list and history limit.
- A separate exchange persistence function.

It must not use or read:

- `client_chat_conversations`
- `client_chat_messages`
- Business-side client submission evidence
- `project_manager_conversations`
- `project_manager_messages`
- Project Manager recommendations or workload context
- Unpublished blueprint versions
- Draft blueprint revision requests
- Teammate identities, assignments, or workload

Cross-agent reuse is prohibited at the application and database boundaries.
The agent may reuse generic published-release facts already materialized for
the learner runtime, but it must not reuse chat-history records or private
business-side evidence.

## 3. Architecture

```text
Learner frontend
  |
  | authenticated learner JWT
  v
FastAPI learner routes
  |
  +--> identity and role guard
  +--> exact project/release/task resolver
  +--> concise project context loader
  +--> optional relevant-detail context loader
  +--> persona and grounding prompt builder
  +--> provider adapter
  +--> atomic exchange persistence RPC

Existing published-release tables
  - project/release/blueprint identifiers
  - materialized runtime tasks and dependencies
  - approved deliverables and acceptance criteria
  - learner-owned simulations/submissions/evaluations

Learner Simulated Client tables
  - learner_client_conversations
  - learner_client_messages

Later scenario tables
  - learner_client_scenarios
  - learner_client_scenario_instances
```

The LLM has no write tools and no SQL or RPC access. It receives a structured,
read-only grounding payload and may return conversational text and controlled
metadata. Its output cannot change the approved blueprint or any runtime
requirement.

## 4. Context binding

Every conversation and every message is bound to:

- Authenticated learner ID.
- Project ID.
- Exact published `release_id`.
- Exact published blueprint ID and blueprint version.
- Optional task ID.
- Optional scenario-instance ID, only in the later scenario phase.

The service resolves the authenticated learner from the JWT. The caller may not
supply or override its learner identity.

A conversation may be associated with only one release. A new blueprint release
does not modify existing conversations:

- Existing messages remain readable as historical records.
- Existing conversations become `historical` or `superseded_by_release`.
- Their `release_id` remains the old release.
- They cannot receive new messages.
- They cannot be used to answer questions against a new release.
- A learner must create a new conversation for the new published release.
- The new release ID must match `projects.published_release_id`.

Conversation reads remain release-aware. A learner may read historical
conversations only for the same learner and project. The UI must label
historical content and hide it from active project chat.

## 5. Context retrieval

The context builder has two levels.

### Concise project-level context

Every task-specific conversation receives a small project summary containing:

- Project name.
- Approved project summary.
- Project objectives.
- Approved included/excluded scope summary.
- Blueprint ID and version.
- Release ID.
- Current task title and status.
- Selected task's title and concise objective.
- A content-hash or immutable release reference.
- A statement that only the published approved baseline is authoritative.

Detailed context is not sent merely because a task is present.

### Relevance-based detailed context

The service retrieves additional context only when the question, conversation,
or later scenario state indicates relevance:

- Clarification about a task: task description, deliverables, criteria.
- Dependency question: direct dependencies and affected task titles.
- Requirement question: approved requirements and direct traceability.
- Scope question: included/excluded scope and relevant requirements.
- Submission question: learner submission/evaluation facts only.
- Historical scenario question: scenario metadata already approved for that
  scenario instance.

The detailed payload must remain release-specific. If no relevant detail is
found, the agent says that the published context does not contain the answer.

## 6. Persona and grounded answers

The client persona is a client stakeholder associated with the project. A
persona may vary between project sponsor, product owner, operations lead, or
department representative, but persona metadata must be supplied by approved
project configuration or deterministic fallback. It must not be inferred by
the LLM from arbitrary learner text.

The persona may:

- Ask for clarification.
- Explain business needs in approved language.
- Identify apparent ambiguities.
- Describe priorities supplied by the scenario or project context.
- Request a learner explanation or revised deliverable.

The persona must not:

- Claim approval authority.
- Describe itself as the Project Manager.
- Assert an unapproved fact.
- Reveal draft or private business-side evidence.
- Reveal internal scenario definitions or expected answers.
- Mutate a requirement or accept a change.
- Disclose teammate or private team information.

When the published context supports a statement, the answer should include a
grounding reference. Metadata distinguishes:

- `grounded`: supported by released project facts.
- `clarification`: a request for missing learner or client information.
- `not_in_context`: no approved evidence was supplied.
- `contradiction`: approved context conflicts on the resolved release.
- `unauthorized_change_request`: the learner asked the agent to change project
  state or approved requirements.

## 7. Conversation behavior and edge cases

### Missing information

If an answer is missing from the published release:

1. State that the information is not present in the approved release.
2. Ask one concise clarification question if the identity of the missing fact
   can be determined.
3. Do not guess, infer a business policy, or invent a deadline.
4. Record the response as not grounded.

### Contradictory requirements

If approved context contains a genuine contradiction:

1. Report the conflicting source identifiers.
2. Do not choose an answer on behalf of the project owner.
3. Mark the contradiction in metadata.
4. Ask the learner or client to resolve the conflict before producing work.

The LLM may not repair contradictions or silently prefer one requirement.

### Ambiguous client requests

The agent should ask a focused clarification question and preserve the original
request. It should enumerate relevant alternatives only when they are derived
from approved context. It must not invent new requirements as answers.

### Provider failure

If the LLM provider is unavailable, malformed, timed out, or returns invalid
JSON:

- Return an explicit `503` or provider-specific service error.
- Do not save a partial assistant message.
- Preserve the learner message according to the atomic exchange policy.
- Do not substitute a fabricated answer.
- Do not mark a scenario communication or resolution as complete.

The implementation should follow the existing provider abstraction and retries,
but provider failures must remain visible rather than presented as client
answers.

### Unauthorized project-change requests

If a learner asks the agent to approve or modify scope, tasks, requirements,
blueprints, release content, submissions, evaluations, or publication state:

- Refuse to perform or imply that the action occurred.
- Explain that approved project changes require the existing business/client
  approval and publication lifecycle.
- Preserve the learner's conversational text.
- Record `unauthorized_change_request` as metadata.
- Do not create an approval, revision request, publication record, or scenario
  resolution.

## 8. Scenario model — later implementation

Scenario simulation is intentionally outside the essential first
implementation. When implemented, scenario discovery and activation will be
system-controlled.

Learners will not receive a scenario catalog or hidden scenario definitions.
Learners must not be able to inspect expected responses, rubric behavior,
resolution rules, or a scenario's future messages. The only learner-visible
data is the scenario communication delivered by the system.

### Scenario ownership

Use the platform as the system owner:

- Scenario records are owned by the system/admin context.
- Business users may not directly publish or activate scenarios in Phase 1.
- The system scenario service owns activation, expiry, and cancellation.
- There is no learner-created scenario lifecycle.

This avoids exposing business-private intake or implementation information and
keeps scenario definitions outside the agent conversation.

### Lifecycle permissions

| Operation | Learner | Business owner | Admin/system service |
|---|---|---|---|
| Create scenario | Denied | Draft authoring not exposed in Phase 1 | Allowed |
| Inspect hidden definition | Denied | Denied | Allowed |
| Approve scenario | Denied | Denied | Allowed, with exact release/task binding |
| Discover available scenarios | Denied | Denied | Internal only |
| Activate scenario | Denied | Denied | Allowed, for a learner instance |
| Communicate scenario | Denied | Denied | Agent service only |
| Cancel scenario | Denied | Denied | Allowed |
| Expire scenario | Denied | Denied | Allowed by deterministic service rule |
| Resolve scenario | Learner may respond; learner may not set resolution | Denied | Allowed from explicit, approved machine state |

Scenario cancellation or expiry must not alter the approved blueprint.

### Proposed later database shape

These names are proposals only and must not be implemented as part of Phase 1.

#### `learner_client_scenarios`

Stores an approved, private scenario definition:

- ID.
- Project ID.
- Exact release and blueprint IDs.
- Optional task ID.
- Scenario type.
- Admin/system owner.
- Approved client persona.
- Approved scenario communication.
- Simulated change payload.
- Original approved requirement reference.
- Resolution policy.
- Allowed state.
- Activation and expiry timestamps.
- Approval hash and lifecycle status.

#### `learner_client_scenario_instances`

Stores a learner-specific system activation:

- Scenario ID.
- Learner ID.
- Project ID.
- Release ID.
- Optional task ID.
- Conversation ID.
- Frozen scenario communication hash.
- Communication state.
- Current learner response state.
- Resolution state.
- Attempt count.
- Communication, resolution, expiry, and cancellation timestamps.

No scenario instance may be activated by a learner-facing endpoint.

### Conversation response versus resolution

Learner conversational response and scenario resolution are separate:

- The learner message is the learner's text.
- The LLM may classify the text as a `clarification_request`,
  `acceptance_candidate`, or `rejection_candidate`.
- The LLM classification is advisory metadata only.
- It cannot set the final scenario resolution.
- A deterministic backend state machine sets final resolution.
- Resolution can only use approved scenario policy and learner response state.
- A final resolution must never mutate real project requirements.

Allowed resolution states are:

- `pending`
- `communicated`
- `clarification_requested`
- `accepted_as_simulated`
- `rejected_as_simulated`
- `cancelled`
- `expired`

`accepted_as_simulated` means that the scenario was accepted as a scenario
exercise only. It must never mean that a real requirement was approved.

## 9. Proposed API contracts

The following contracts are Phase 1 proposals. Scenario endpoints are not part
of the essential first implementation.

### Project context

```http
GET /api/learner/projects/{project_id}/client-agent/context
```

Optional query parameters:

- `release_id`
- `task_id`

### Conversations

```http
GET /api/learner/projects/{project_id}/client-agent/conversations
POST /api/learner/projects/{project_id}/client-agent/conversations
GET /api/learner/projects/{project_id}/client-agent/conversations/{conversation_id}
POST /api/learner/projects/{project_id}/client-agent/conversations/{conversation_id}/messages
```

Conversation creation accepts only:

```json
{
  "release_id": "uuid",
  "task_id": "uuid|null"
}
```

The title may be generated from the first learner message. Learners do not
provide scenario IDs during Phase 1.

Message creation accepts only:

```json
{
  "content": "string",
  "release_id": "uuid",
  "task_id": "uuid|null"
}
```

The response includes:

- The assistant message.
- Grounding and release metadata.
- Scenario communication only if the later scenario phase is active.
- Suggested follow-up questions.

### Later internal scenario APIs

Scenario discovery and activation remain non-learner APIs. Only system/admin
endpoints may:

- Create or update private scenario definitions.
- Approve a scenario for an exact release/task.
- Create learner scenario instances.
- Communicate or cancel a scenario.
- Expire scenario instances.
- Read hidden expected responses.

Learners receive no scenario list endpoint.

## 10. Proposed database foundation

The Phase 1 database proposal is intentionally small:

### `learner_client_conversations`

- `id`
- `learner_id`
- `project_id`
- `release_id`
- `blueprint_id`
- `blueprint_version`
- `task_id` nullable
- `status`
- `title`
- `created_at`
- `updated_at`
- `archived_at` nullable

### `learner_client_messages`

- `id`
- `conversation_id`
- `learner_id`
- `project_id`
- `release_id`
- `task_id` nullable
- `sender_id`
- `sender_role`
- `content`
- `metadata`
- `created_at`

Allowed sender roles are `learner` and `assistant`. System scenario messages
are not needed in Phase 1.

Later scenario tables should reference these foundations instead of creating
new histories.

### Atomic exchange RPC

A later RPC stores one exchange only after validating:

- The authenticated learner role.
- Conversation ownership.
- Project and release status.
- Exact published release binding.
- Optional task/release membership.
- Active or historical status.
- User and assistant content.
- Object-shaped metadata.
- No unauthorized mutation fields.

The RPC must insert both messages in one transaction or no messages.

## 11. Permission model

| Capability | Learner | Business | Admin/system |
|---|---|---|---|
| Open own active conversation | Allowed | Denied | Audit-only |
| Read own historical conversation | Allowed | Denied | Audit-only |
| Send a message | Own active conversation only | Denied | No learner impersonation |
| Create conversation | Published active release only | Denied | Denied |
| Read another learner | Denied | Denied | Audit mechanism required |
| Read unpublished blueprint | Denied | Existing owner behavior only | Existing admin behavior |
| Read Business Chat history | Denied | Existing owner behavior only | Existing admin behavior |
| Read Project Manager history | Denied | Denied | Denied |
| Read teammate info | Denied | Existing private admin/owner behavior outside this agent | Existing behavior outside this agent |
| Resolve scenario | Conversational response only | Denied | System state machine |
| Mutate requirement/blueprint | Denied | Existing approval workflow only | Existing approval workflow only |

RLS and API authorization must both enforce identity and release constraints.

## 12. Data flow and access boundary

```text
Authenticated learner
        |
        v
Learner Client Agent API
        |
        +-- allowed: published project release
        |   +-- active release ID
        |   +-- approved blueprint summary
        |   +-- release-specific tasks/deliverables
        |   +-- learner submissions/evaluations
        |
        +-- blocked: Business Client chat history
        +-- blocked: Project Manager chat history
        +-- blocked: unpublished blueprint drafts/revisions
        +-- blocked: Business-only requirement evidence
        +-- blocked: teammate identity/workload/assignment
        |
        v
Read-only grounding payload
        |
        v
LLM provider
  - conversational text only
  - no SQL
  - no mutation tools
  - no approval capability
        |
        v
Grounded response metadata
        |
        v
Atomic learner/assistant persistence RPC
        |
        v
Learner conversation and message tables
```

The provider must receive no row IDs or content from inaccessible chat tables.
If a context-builder bug attempts to include prohibited data, the prompt builder
must reject the payload before calling the provider.

## 13. Test cases

### Foundation

- Learner can create a conversation for the active published release.
- Learner cannot override identity or supply another learner ID.
- Learner cannot bind a conversation to an old release.
- Learner cannot bind an unrelated task or a task from another release.
- Historical conversation remains readable but cannot accept new messages.
- Creating a conversation for a new release does not alter old history.
- The concise project context excludes unrelated tasks.
- Detailed task context is included only for a relevant task question.
- Project and task facts include exact release and blueprint references.
- The provider sees no Business Chat or Project Manager history.
- The provider sees no draft or unpublished blueprint.
- The provider sees no teammate or workload information.

### Missing and contradictory information

- Missing fact produces `not_in_context` instead of guessing.
- Contradictory requirements produce a contradiction response.
- Ambiguous learner request produces a focused clarification question.
- The agent does not select one approved requirement when sources conflict.
- Missing context is represented in metadata and user-visible text.

### Unauthorized changes

- Request to approve a requirement produces an unauthorized-change response.
- Request to modify scope, tasks, or release produces no mutation.
- Request to publish a blueprint creates no publication record.
- Scenario acceptance metadata does not imply real approval.
- LLM output with mutation instructions is rejected before persistence.

### Provider failures

- Provider timeout produces no assistant message.
- Malformed provider JSON produces no partial exchange.
- Provider failure does not mark a scenario communication or resolution.
- Learner message handling follows the atomic persistence policy.

### Scenario preparation

- Learner cannot list hidden scenario definitions.
- Learner cannot retrieve expected responses.
- Learner cannot activate a scenario.
- Learner response is persisted separately from scenario resolution.
- LLM classification cannot set final resolution.
- Scenario resolution cannot mutate approved requirements.
- Scenario cancellation and expiry leave the approved release unchanged.
- Scenario activation is possible only for exact project/release/task matches.

### Isolation

- Learner cannot read another learner's conversation.
- Learner cannot insert an assistant message directly.
- Learner cannot create or resolve a scenario.
- Direct service-role writes cannot forge learner or assistant identity.
- RLS and RPC reject mismatched project, release, task, and learner IDs.
- Old and new release conversations remain isolated.
- Business Chat and Project Manager tables are not queried by this service.

## 14. Phase 1 Final Architecture Decisions

### Separate agent and storage

**Decision:** Use separate routes, context services, prompts, tables, and
persistence functions.

**Rationale:** Existing Business-side and Project Manager histories must remain
isolated. Separate storage prevents accidental cross-persona context and makes
learner isolation independently verifiable.

### Essential foundation precedes scenario simulation

**Decision:** Implement the conversational agent, release binding, and
historical conversation behavior before scenario definitions or scenario
activation.

**Rationale:** The first implementation should validate grounding and isolation
without adding scenario workflows that are not required for the initial
conversation experience.

### Learner identity is always authenticated

**Decision:** The learner ID comes from the JWT and is never accepted as a
caller-controlled identity.

**Rationale:** This prevents cross-learner conversation access and maintains
consistency with existing learner-owned services.

### Exact release and blueprint binding

**Decision:** Every active conversation binds to the exact current published
release and blueprint version.

**Rationale:** Learners must receive answers from the immutable project
definition used to materialize their runtime tasks.

### Historical conversations are preserved

**Decision:** Publishing a new release supersedes old conversations for active
use but does not rewrite or delete their history.

**Rationale:** This preserves auditability and learner context while preventing
old chat history from contaminating answers for a new release.

### Concise project context plus relevance retrieval

**Decision:** Send concise project-level context in every task conversation and
add detailed task context only when relevant.

**Rationale:** This grounds all answers while reducing prompt size and limiting
the exposure of unrelated approved requirements.

### Scenario discovery and activation are system-controlled

**Decision:** Learners receive no hidden scenario catalog or expected-response
access. Admin/system services create, approve, activate, cancel, and expire
scenarios.

**Rationale:** Hidden scenario data would reveal educational expectations and
would allow learners to inspect or manipulate a test.

### Separate learner response from resolution

**Decision:** The LLM may classify or explain a learner's conversational
response, but only a backend state machine may set scenario resolution.

**Rationale:** Preventing the LLM from resolving the scenario avoids
independent acceptance or rejection and keeps scenario outcomes deterministic.

### Simulated changes never mutate approved requirements

**Decision:** A scenario change exists only in the scenario-instance overlay,
with no write capability to approved blueprints or runtime releases.

**Rationale:** This preserves the approved requirement lifecycle and prevents
the conversational agent from becoming a hidden implementation or approval
interface.

### Fail closed on missing or unsafe context

**Decision:** Missing facts, provider failures, contradictions, and prohibited
mutation requests produce explicit fallback behavior instead of inference.

**Rationale:** False or fabricated answers are more damaging than a limitation
message in a grounded educational workflow.

### No team-collaboration functionality

**Decision:** The first implementation excludes teammate identity, assignment,
workload, and team-chat behavior.

**Rationale:** These capabilities are not persisted or required for the
learner-facing single-person simulated-client conversation and are outside the
requested scope.

## 15. Unresolved decisions

1. Which exact persona fields should be project-configurable versus
   platform-defaulted.
2. Whether conversation histories should expire after a retention period.
3. The maximum number of persisted history messages included in each prompt.
4. Whether historical conversations remain visible indefinitely or should be
   grouped behind an explicit history screen.
5. Whether scenario approval should be a two-person administrative workflow.
6. Whether a scenario can be active on multiple learners simultaneously or
   requires one learner-specific instance per activation.
7. Whether scenario resolution should be deterministic from learner text,
   require an explicit learner confirmation, or require an admin/system rule.
8. Whether rejected scenario responses may be revisited or are terminal.
9. Whether a task-specific conversation may include related requirements outside
   the task after the learner asks for broader project context.
