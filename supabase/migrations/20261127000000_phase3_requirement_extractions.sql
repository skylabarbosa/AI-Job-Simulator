-- Phase 3: append-only extraction attempts for immutable client submissions.

create table public.client_submission_extractions (
  id uuid primary key default gen_random_uuid(),
  submission_id uuid not null,
  submission_version_id uuid not null,
  project_id uuid not null,
  requested_by uuid not null,
  processing_actor text not null default 'system:requirement-extraction-engine'
    check (processing_actor = 'system:requirement-extraction-engine'),
  extraction_status text not null
    check (extraction_status in ('processing', 'completed', 'failed')),
  output_json jsonb,
  warnings jsonb not null default '[]'::jsonb
    check (jsonb_typeof(warnings) = 'array'),
  error_message text,
  provider text,
  model text,
  prompt_version text not null,
  started_at timestamptz not null default timezone('utc', now()),
  completed_at timestamptz,
  created_at timestamptz not null default timezone('utc', now()),
  constraint client_submission_extractions_submission_project_fk
    foreign key (submission_id, project_id)
    references public.client_submissions(id, project_id) on delete restrict,
  constraint client_submission_extractions_version_submission_fk
    foreign key (submission_version_id, submission_id)
    references public.client_submission_versions(id, submission_id) on delete restrict,
  constraint client_submission_extractions_version_project_fk
    foreign key (submission_version_id, project_id)
    references public.client_submission_versions(id, project_id) on delete restrict,
  constraint client_submission_extractions_requested_by_fk
    foreign key (requested_by) references public.users(id) on delete restrict,
  constraint client_submission_extractions_completed_shape_check
    check (
      (extraction_status = 'completed' and output_json is not null and completed_at is not null)
      or extraction_status <> 'completed'
    )
);

create index client_submission_extractions_version_created_idx
  on public.client_submission_extractions (submission_version_id, created_at desc);

create unique index client_submission_extractions_one_processing_version_idx
  on public.client_submission_extractions (submission_version_id)
  where extraction_status = 'processing';

alter table public.client_submission_extractions enable row level security;

revoke all on table public.client_submission_extractions
  from public, anon, authenticated, service_role;
grant select on table public.client_submission_extractions to authenticated;
grant all on table public.client_submission_extractions to service_role;

create policy client_submission_extractions_select_owner
on public.client_submission_extractions for select to authenticated
using (
  requested_by = auth.uid()
  and public.current_app_role() = 'business'
  and exists (
    select 1
      from public.client_submissions s
      join public.projects p on p.id = s.project_id
     where s.id = client_submission_extractions.submission_id
       and s.project_id = client_submission_extractions.project_id
       and s.created_by = auth.uid()
       and p.created_by = auth.uid()
  )
);
