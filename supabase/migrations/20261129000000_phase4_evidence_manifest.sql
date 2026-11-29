-- Phase 4: immutable application-owned clarification evidence manifests.

create table public.requirement_analysis_evidence_manifests (
  id uuid primary key default gen_random_uuid(),
  analysis_run_id uuid not null unique,
  response_ids jsonb not null
    check (jsonb_typeof(response_ids) = 'array'),
  responses jsonb not null
    check (jsonb_typeof(responses) = 'array'),
  evidence_hash text not null check (evidence_hash ~ '^[0-9a-f]{64}$'),
  created_at timestamptz not null default timezone('utc', now()),
  constraint requirement_analysis_evidence_manifest_run_fk
    foreign key (analysis_run_id)
    references public.requirement_analysis_runs(id) on delete restrict
);

alter table public.requirement_analysis_evidence_manifests enable row level security;

revoke all on table public.requirement_analysis_evidence_manifests
  from public, anon, authenticated, service_role;
grant select on table public.requirement_analysis_evidence_manifests
  to authenticated;
grant all on table public.requirement_analysis_evidence_manifests
  to service_role;

create policy requirement_analysis_evidence_manifests_select_owner
on public.requirement_analysis_evidence_manifests for select to authenticated
using (exists (
  select 1
    from public.requirement_analysis_runs r
   where r.id = analysis_run_id
     and r.requested_by = auth.uid()
     and public.current_app_role() = 'business'
));
