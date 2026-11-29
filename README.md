# SkillUp / AI Job Simulator

## Current product foundation (Phase 5.5)

SkillUp / AI Job Simulator is a project-agnostic workplace learning platform.
Business users create a draft project, upload private CSV resources, generate
or revise a blueprint, approve it, materialize the exact approved version, and
publish the resulting immutable runtime release. Learners discover published
projects, start required tasks, submit work, and receive deterministic and,
when needed, Gemini-assisted evaluation. Progress is evidence-based; adaptive
decisions change presentation support only, never the required project path.

Supported canonical task types are `analysis`, `sql`, `data_cleaning`,
`communication`, and `other`. `data_cleaning` flows from blueprint generation
through runtime routing to `DataCleaningEvaluator` without title-based logic.

### Lifecycle and safety

- Draft project data and draft blueprints are editable.
- Approved blueprints are immutable. A change begins with a new revision.
- Materialization creates a `project_release` explicitly tied to one approved
  blueprint ID. Runtime modules and tasks are append-only per release.
- Publishing accepts only the release materialized from the exact blueprint
  being published. Published datasets and runtime definitions cannot be
  changed in place.
- Existing historical records are not guessed or rewritten by the release
  migration. They remain readable as legacy releases.

The backend uses Supabase's service-role client only behind authenticated,
role-checked, ownership-scoped APIs. Do not expose the service-role key to the
frontend. Dataset storage uses the private `project-datasets` bucket and the
API authorizes project access before issuing a ten-minute signed URL.

### Business-client requirement extraction

Business clients can start requirement extraction from a submitted immutable
client-submission version on the project detail page. The API stores separate
attempts linked to that exact version:

- `POST /api/client-submissions/{submission_id}/versions/{version_id}/extractions`
  starts or reuses the successful run; send `{"force_new": true}` for a new run.
- `GET /api/client-submissions/{submission_id}/versions/{version_id}/extractions`
  returns run status, validated output, warnings, and provider metadata.

The additive database migration is
`supabase/migrations/20261127000000_phase3_requirement_extractions.sql`; apply
it to a development/test Supabase project before exercising these endpoints.
Extraction uses the configured Gemini provider, validates JSON against the
backend output models, and records the exact source reference and evidence for
each item. PDF, DOCX, TXT, CSV, XLS, and XLSX attachments are handled from the
existing private storage bucket. Unsupported or unreadable files produce
warnings. Spreadsheet extraction selects bounded business-text cells with
sheet/cell source references, filters common sensitive values, and profiles
dataset-shaped sheets without sending their individual records. Limits default
to 100 rows, 30 columns, and 12,000 extracted characters per spreadsheet and
can be adjusted with `SPREADSHEET_MAX_ROWS`, `SPREADSHEET_MAX_COLUMNS`, and
`SPREADSHEET_MAX_TEXT_CHARS`, up to safety caps of 1,000 rows, 100 columns,
and 24,000 characters.

### Phase 9B business-side client agent

`POST /api/client-chat/conversations/{conversation_id}/messages` saves the
client message, runs the existing extraction and analysis engines with recent
client chat evidence, and returns the persisted AI assistant reply. Clarifying
answers are linked through the existing clarification-response engine. Assistant
messages retain client-stated evidence separately from AI suggestions and
assumptions in `agent_metadata`; the project chat displays those labels and
evidence. Apply
`supabase/migrations/20261208000000_phase9b_client_agent.sql` after the Phase 9A
chat migration. Provider, malformed-response, or timeout failures return an
explicit service error; the client message remains saved for conversation
history.

### Project Manager Agent Phase 2A learner conversations

The Project Manager workspace stores learner-owned conversations separately
from the business-side Client Agent chat. It lists and resumes conversations,
persists learner messages and follow-ups, and displays project-management
starter questions. AI replies are intentionally not generated in Phase 2A.
Access is limited to authenticated learners with visibility of the active
published project release, and database RLS scopes both conversations and
messages to their learner owner.

Apply
`supabase/migrations/20261209000000_phase2a_project_manager_conversations.sql`.
See [`docs/project-manager-agent-phase-2a.md`](docs/project-manager-agent-phase-2a.md)
for API and local verification details. The local database integration harness
applies this migration after Phase 8.

### Project Manager Agent Phase 2C unified intelligence

Learner Project Manager conversations now answer from the current, authenticated
learner's published project context and reuse the Phase 1A–1C status,
dependency, workload/priority, monitoring, submission/evaluation, risk, and
requirement-impact analyses. Follow-ups use the saved conversation history.
Assistant messages persist recommendations with supporting evidence,
project/task references, and suggested next questions. The service remains
advisory; a database RPC atomically saves each learner/assistant exchange only
for the learner's own conversation and the release used to produce the answer.
Business-side Client Agent conversations remain separate.

Apply
`supabase/migrations/20261210000000_phase2c_project_manager_exchanges.sql`
after the Phase 2A conversation migration. See
[`docs/project-manager-agent-phase-2c.md`](docs/project-manager-agent-phase-2c.md)
for implementation boundaries and verification commands.

### Phase 5A plan persistence and local database tests

Phase 5A writes a complete plan through the `persist_project_plan` database
function. The function owns the transaction, enforces project ownership,
deduplicates concurrent requests by project and idempotency key, and marks a
plan stale when a newer Phase 4 analysis completes. The
`GET /api/client-submissions/plans/{plan_id}/freshness` boundary must be called
before a consumer uses a plan; a stored `validated` status alone is not proof
that its analysis, evidence manifest, and immutable submission version remain
current.

Database integration tests use only the isolated local Supabase database. They
reject non-loopback database URLs and never use the linked or hosted project:
`db reset --no-seed` recreates the local test database, so use it only for
disposable local data.

```powershell
# From the repository root; Docker Desktop must be running.
npm.cmd exec supabase -- start
npm.cmd exec supabase -- db reset --no-seed

Set-Location backend
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m pytest -q tests\integration\test_phase5a_database.py
```

The test default is
`postgresql://postgres:postgres@127.0.0.1:54322/postgres`; override it only
with another loopback address in `SUPABASE_DB_URL`. If the local database is
unavailable, the tests are skipped as blocked and do not count as verification.

Database idempotency protects writes only. Phase 5B's separate persisted
generation claim prevents concurrent duplicate model calls before persistence;
no database transaction is held open during that call.

### Phase 5B AI project planning

Phase 5B adds the `project_plan_generation_runs` claim lifecycle in
`supabase/migrations/20261202000000_phase5b_project_plan_generation.sql`.
Apply it after the Phase 5A migration. The authenticated business client sends
the exact selected completed analysis run to:

```text
POST /api/client-submissions/{submission_id}/versions/{version_id}/extractions/{extraction_run_id}/analyses/{analysis_run_id}/plans/generate
{"idempotency_key": "<caller-generated key>"}
GET  /api/projects/{project_id}/plans/runs
GET  /api/client-submissions/plans/{plan_id}
GET  /api/client-submissions/plans/{plan_id}/output
```

The generation claim is acquired before the Gemini request and binds the
idempotency identity to the exact submission version/hash, analysis, evidence
manifest/hash, prompt version, and planning schema. Failed claims can be retried
with the same key; concurrent requests share one active generation. A generated
plan is persisted through the Phase 5A atomic RPC, including deterministic
validation findings. The planning prompt is versioned as
`project-planning-v1`. Required and suggested tools/technologies are labeled
separately in task data. Phase 5A's persisted task contract remains authoritative:
`planned` is displayed as “not started,” and complexity uses `low`, `medium`,
and `high`.

The database integration suite clones the current local Supabase schema into a
disposable database, applies the Phase 5B, Phase 6, and Phase 7 migrations
there, and drops only that test database afterward. It does not reset or modify
the source local database. Run it with
`python -m pytest -q tests/integration/test_phase5a_database.py` from `backend`.
Phase 7's review, approval, publication, and learner-access boundary are
documented in [`docs/phase-7-blueprint-review-publication.md`](docs/phase-7-blueprint-review-publication.md).

### Configuration

Copy the example files and set values locally. The backend requires
`SUPABASE_URL`, `SUPABASE_ANON_KEY`, and `SUPABASE_SERVICE_ROLE_KEY`.
`SUPABASE_ANON_KEY` must belong to the same Supabase project as the URL; when
using the newer publishable-key format, set it to the frontend's
`VITE_SUPABASE_PUBLISHABLE_KEY`. Gemini is optional for deterministic
evaluation and needs `LLM_API_KEY` only for generation/semantic review.
Production must set `APP_ENV=production` and explicit comma-separated
HTTPS `CORS_ORIGINS`; wildcards are rejected while credentials are enabled.
`LLM_TIMEOUT_SECONDS` and `LLM_MAX_REQUESTS_PER_MINUTE` provide bounded
provider calls and a process-level cost guard.

### Verification

Run backend tests from an environment with `pytest` installed:

```powershell
Set-Location backend
python -m pytest -q
```

Run frontend checks:

```powershell
Set-Location frontend
npm.cmd test -- --run
npm.cmd run lint
npm.cmd run build
```

Hosted verifiers live in `backend/scripts/live_verification/`. They create
temporary records and clean them up, but refuse to run unless
`SKILLUP_RUN_LIVE_VERIFICATION=yes` is explicitly set. The revision example
also requires `SKILLUP_VERIFICATION_PROJECT_ID`; never point it at a real demo
or production project.

AI Job Simulator is an AI-powered workplace simulation and adaptive learning platform. The platform is designed to remain project-agnostic: businesses provide workplace context, datasets, tasks, and rubrics, while the platform handles simulation, validation, evaluation, skill modeling, and adaptive learning.

## Project Structure

```text
AI-Job-Simulator/
├── backend/
│   ├── app/
│   │   ├── api/       # FastAPI routers
│   │   ├── core/      # Configuration and shared concerns
│   │   ├── db/        # Server-side Supabase client boundary
│   │   └── schemas/   # Pydantic schemas
│   └── main.py        # FastAPI application entry point
├── supabase/
│   └── migrations/    # Versioned PostgreSQL migrations
└── frontend/
    └── src/
        ├── pages/     # Page-level views
        ├── routes/    # React Router composition
        ├── services/  # API communication
        └── types/     # Shared frontend types
```

## Technology Stack

Frontend: React, Vite, TypeScript, Tailwind CSS v4, shadcn/ui, React Router, React Hook Form, Zod, Recharts, and Lucide icons.

Backend: FastAPI, Python, and Pydantic.

## Setup

This workspace is configured to run its local frontend/backend against the
single hosted Supabase project `mzspsmeyhxxdunotqclf`. Do not overwrite the
existing ignored environment files with the examples.

Running the app locally uses hosted production data and writes. Treat every
local app action as a production action. The service-role key remains only in
the ignored backend `.env`; never put it in a frontend variable or source file.

### Supabase setup

The Supabase CLI link points to `mzspsmeyhxxdunotqclf`. The local Supabase
stack is stopped and is not used by the app. CLI commands such as
`supabase start`, `supabase status`, and `supabase migration list` target the
local stack unless `--remote` is explicitly supplied; inspect their target
before database operations. Raw `supabase status` output can contain local
development credentials; do not paste it into chat or logs.

Do not run `supabase db reset` against the hosted project. Any hosted migration
requires a separate reviewed deployment plan and explicit approval; confirm
the target is `mzspsmeyhxxdunotqclf` before applying it.

The migration creates a project-agnostic schema for users, projects, datasets,
modules, competencies, concepts, tasks, task mappings, rubrics, simulations,
submissions, evaluations, and user skills. Uploaded CSV files belong in
Supabase Storage; the `datasets` table stores their project relationship and
metadata rather than CSV contents.

Row Level Security is enabled on every Phase 2 table with no permissive public
policies. Phase 3 must add policies based on Supabase Auth identities before
authenticated application access is enabled.

### Start the backend

```powershell
Set-Location backend
.\venv\Scripts\Activate.ps1
uvicorn main:app --reload
```

The backend is available at `http://localhost:8000`. The Phase 1 health endpoint is `GET /api/health`.

### Start the frontend

In a second terminal:

```powershell
Set-Location frontend
npm run dev
```

The frontend is available at `http://localhost:5173/`.

### Deployment

Deploy the Vite frontend to Vercel with the `frontend` directory as the project
root and set `VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, and
`VITE_SUPABASE_PUBLISHABLE_KEY`. Deploy the FastAPI backend to Render with
`backend` as the root directory and `uvicorn main:app --host 0.0.0.0 --port
$PORT` as the start command; use `/api/health` for the health check. Set
`APP_ENV=production`, explicit HTTPS `CORS_ORIGINS` without trailing slashes,
the backend Supabase service-role credentials, and the backend-only Gemini key
in Render. Database, Auth, and Storage are provided by Supabase; Gemini is
backend-only.

Before deploying, never commit `.env`, `.env.local`, Supabase credentials, or
other secrets. The repository's example environment files contain variable
names only. GitHub Actions runs the frontend build and tests and the backend
test suite on every push and pull request.

## Phase 1 Status

Phase 1 establishes the project foundation only:

- scalable FastAPI package structure
- typed backend health endpoint
- React Router route foundation
- typed frontend API service boundary
- minimal professional landing page
- environment examples and repository ignore rules

## Phase 2 Status

Phase 2 establishes the database and Supabase foundation only:

- versioned, project-agnostic PostgreSQL migration
- relational tables, foreign keys, indexes, constraints, and timestamps
- RLS enabled as a closed foundation pending Phase 3 authorization policies
- server-only backend Supabase configuration boundary
- frontend-safe Supabase configuration boundary

Authentication, authorization policies, CRUD APIs, project management UI,
dataset upload UI, SQL execution, AI evaluation, skill calculations, and
adaptive learning are not implemented yet.

## Phase 3 Status

Phase 3 establishes authentication and authorization foundations only:

- Supabase Auth sign-up, sign-in, sign-out, session restoration, and auth state handling
- application profiles linked to `auth.users` through `public.users`
- validated `learner`, `business`, and `admin` application roles
- protected frontend routes and a minimal role-restricted route
- reusable FastAPI bearer-token, profile, and role dependencies
- least-privilege RLS policies based on `auth.uid()` and actual project relationships

Public signup can create learner or business profiles. It cannot create admin
profiles; admin access requires a secure server-side or Supabase administrative
operation. The Phase 3 migration is
`supabase/migrations/20260915010000_phase3_auth_roles_rls.sql` and should be
applied after the Phase 2 migration.

Live authentication and RLS behavior require configured Supabase credentials.
The local frontend and backend can still build and start without credentials,
but authenticated operations will report that Supabase is not configured.
