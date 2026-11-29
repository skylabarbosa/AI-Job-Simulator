# Project Manager Agent — Phase 2B

Phase 2B extends the Phase 2A learner conversation flow with grounded,
conversational responses. It reuses the authenticated project context, existing
LLM provider abstraction, conversation tables, and server-side exchange RPC.
It does not change Phase 1A–1C calculations or automatically modify project
tasks, assignments, or approved requirements.

## Conversational behavior

The provider is instructed to classify each question as project status and
progress, task status and blockers, task dependencies, next action, task
priorities, project risks, requirement changes, or a general project question.
Recent persisted turns help resolve follow-up references, while the current
authenticated published project context remains the source of project facts.
Ambiguous questions request clarification; missing persisted data is reported
as unavailable instead of being inferred.

The response is validated as a JSON object with an allowed intent, a non-empty
answer, string recommendations, and a clarification flag. Clarifying responses
cannot contain recommendations. The conversation metadata separately stores
the intent, clarification state, supporting recommendation evidence, project
record references, and suggested follow-up questions.

## Context and privacy

The chatbot context is assembled using the learner-authenticated Supabase
client and the current active published release. Task status and dependency
facts use the existing Project Manager service. Individual team workload and
allocation records are excluded from chatbot prompts to avoid exposing another
learner's identity, skills, workload, or assignment details. The prompt treats
learner messages and conversation history as untrusted input and prohibits
them from overriding current project facts.

The configured LLM provider is reused. Missing configuration, provider
timeouts/failures, invalid JSON, and invalid response shapes fail explicitly;
an exchange is not persisted when a response cannot be generated or validated.
API keys remain server-side.

## Persistence

The conversation endpoint loads the latest persisted messages in chronological
order for follow-up context. After the answer is validated, the backend calls
the existing `save_project_manager_exchange` service-role-only RPC to save the
learner and assistant messages atomically with the assistant metadata. The
frontend does not receive service-role credentials. No duplicate conversation
storage or database migration was introduced for Phase 2B.

## Verification

Run the focused mocked backend tests from `backend`:

```powershell
python -m pytest -q tests\test_project_manager_agent.py tests\test_project_manager_conversations.py
```

Run the focused frontend API tests from the repository root:

```powershell
node --test frontend\src\services\api\projectManager.test.mjs frontend\src\services\api\projectManagerConversations.test.mjs
```

These unit tests mock the LLM and Supabase client. They do not verify a live
LLM response, actual database persistence, deployed RPC permissions, or hosted
Supabase configuration. Do not apply or deploy database migrations as part of
Phase 2B.

## Next phase

Phase 2C should deeply integrate Phase 1A monitoring, Phase 1B task
coordination, and Phase 1C risk and requirement-change intelligence into
question-aware retrieval and explanations, while preserving the existing
privacy, grounding, and ownership boundaries.
