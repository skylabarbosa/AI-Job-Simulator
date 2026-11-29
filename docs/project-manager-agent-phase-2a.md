# Project Manager Agent — Phase 2A

Phase 2A adds authenticated, persistent learner conversations to the existing
Project Manager workspace. It does not change Phase 1A–1C context, progress, or
monitoring calculations and does not generate assistant replies.

Phase 2B extends this persistence flow with AI-generated, grounded assistant
replies; see [the Phase 2B documentation](./project-manager-agent-phase-2b.md).

## API

- `GET /api/learner/projects/{project_id}/manager/conversations` lists the
  learner's conversations for the active published project.
- `POST /api/learner/projects/{project_id}/manager/conversations` creates an
  empty conversation.
- `GET /api/learner/projects/{project_id}/manager/conversations/{conversation_id}`
  returns the conversation and its persisted messages in chronological order.
- `POST /api/learner/projects/{project_id}/manager/conversations/{conversation_id}/messages`
  persists a learner message.

Messages are limited to 4,000 characters, trimmed, and stored with a sender,
timestamp, and JSON metadata object. The first message becomes the conversation
title. The learner-facing UI supports conversation selection, creation,
follow-ups, starter questions, loading and retry states, and explicit send
errors. AI responses remain out of scope until Phase 2B.

## Access control

Conversation access requires an authenticated learner and the same active
published project release that the learner workspace exposes. Phase 1B documents
that there is no separate persisted team roster or assignment model; current
published-project visibility is therefore the platform's learner membership
boundary. The authenticated Supabase client is used for all conversation reads
and writes.

Database RLS additionally requires the caller to own the conversation, have the
learner application role, and retain access to the project's current published
release. Message ownership is tied to the conversation by a composite foreign
key. Authenticated learners may insert only their own learner messages, and the
database enforces the message size limit.

## Database and verification

Apply
`supabase/migrations/20261209000000_phase2a_project_manager_conversations.sql`
after Phase 8. The local database policy test is
`supabase/tests/database/phase2a_project_manager_conversations.sql`.

Run focused checks from the repository root:

```powershell
Set-Location backend
python -m pytest -q tests\test_project_manager_conversations.py

Set-Location ..\frontend
npm.cmd test
npm.cmd run build
```

The disposable local Supabase integration harness also applies this migration
after Phase 8 when running
`python -m pytest -q tests\integration\test_phase5a_database.py`.
With the local stack running, the pgTAP ownership and message-policy checks are
available through `npm.cmd exec supabase -- test db --local`.
