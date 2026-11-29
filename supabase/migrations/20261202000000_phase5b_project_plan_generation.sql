create table public.project_plan_generation_runs (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null,
  source_analysis_run_id uuid not null,
  extraction_run_id uuid not null,
  submission_id uuid not null,
  submission_version_id uuid not null,
  evidence_manifest_id uuid not null,
  source_evidence_hash text not null check (source_evidence_hash ~ '^[0-9a-f]{64}$'),
  source_submission_hash text not null check (source_submission_hash ~ '^[0-9a-f]{64}$'),
  source_submission_version integer not null check (source_submission_version > 0),
  prompt_version text not null check (length(btrim(prompt_version)) > 0),
  planner_schema_version text not null check (planner_schema_version = 'project_plan_v1'),
  idempotency_key text not null check (length(btrim(idempotency_key)) > 0),
  idempotency_hash text not null check (idempotency_hash ~ '^[0-9a-f]{64}$'),
  status text not null check (status in ('processing', 'completed', 'failed')),
  plan_id uuid,
  error_code text,
  lease_expires_at timestamptz,
  created_by uuid not null,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  constraint project_plan_generation_runs_project_fk
    foreign key (project_id) references public.projects(id) on delete restrict,
  constraint project_plan_generation_runs_analysis_fk
    foreign key (source_analysis_run_id, submission_id, submission_version_id, project_id)
    references public.requirement_analysis_runs(id, submission_id, submission_version_id, project_id)
    on delete restrict,
  constraint project_plan_generation_runs_manifest_fk
    foreign key (evidence_manifest_id, source_analysis_run_id)
    references public.requirement_analysis_evidence_manifests(id, analysis_run_id)
    on delete restrict,
  constraint project_plan_generation_runs_version_fk
    foreign key (submission_version_id, submission_id, project_id)
    references public.client_submission_versions(id, submission_id, project_id)
    on delete restrict,
  constraint project_plan_generation_runs_owner_fk
    foreign key (created_by) references public.users(id) on delete restrict,
  constraint project_plan_generation_runs_plan_fk
    foreign key (project_id, plan_id)
    references public.project_plans(project_id, id) on delete restrict,
  constraint project_plan_generation_runs_idempotency_key
    unique (project_id, idempotency_key)
);

create index project_plan_generation_runs_project_created_idx
  on public.project_plan_generation_runs(project_id, created_at desc);

alter table public.project_plan_generation_runs enable row level security;
revoke all on table public.project_plan_generation_runs
  from public, anon, authenticated, service_role;
grant select on table public.project_plan_generation_runs to authenticated;

create policy project_plan_generation_runs_select_owner
on public.project_plan_generation_runs for select to authenticated
using (
  created_by = auth.uid()
  and public.current_app_role() = 'business'
  and exists (
    select 1 from public.projects p
    where p.id = project_id and p.created_by = auth.uid()
  )
);

create or replace function public.claim_project_plan_generation(
  p_actor_id uuid,
  p_analysis_run_id uuid,
  p_extraction_run_id uuid,
  p_idempotency_key text,
  p_idempotency_hash text,
  p_prompt_version text,
  p_planner_schema_version text
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
declare
  source_project_id uuid;
  source_submission_id uuid;
  source_version_id uuid;
  source_evidence_hash text;
  source_manifest_id uuid;
  source_content_hash text;
  source_version integer;
  project_owner_id uuid;
  latest_analysis_id uuid;
  generation_id uuid;
  existing_hash text;
  current_status text;
  current_plan_id uuid;
  current_lease timestamptz;
begin
  if coalesce(auth.role(), '') <> 'service_role' then
    raise exception 'Trusted backend role required' using errcode = '42501';
  end if;
  if p_actor_id is null
     or p_analysis_run_id is null
     or p_extraction_run_id is null
     or p_idempotency_key is null
     or length(btrim(p_idempotency_key)) = 0
     or p_idempotency_hash is null
     or p_idempotency_hash !~ '^[0-9a-f]{64}$'
     or p_prompt_version is null
     or length(btrim(p_prompt_version)) = 0
     or p_planner_schema_version <> 'project_plan_v1' then
    raise exception 'Invalid project plan generation request' using errcode = '22023';
  end if;

  select r.project_id, r.submission_id, r.submission_version_id, r.evidence_hash
    into source_project_id, source_submission_id, source_version_id, source_evidence_hash
    from public.requirement_analysis_runs r
   where r.id = p_analysis_run_id
     and r.extraction_run_id = p_extraction_run_id
     and r.analysis_status = 'completed'
     and r.completed_at is not null
   for share;
  if not found then
    raise exception 'Planning source analysis is not completed' using errcode = '55000';
  end if;

  select p.created_by into project_owner_id
    from public.projects p where p.id = source_project_id for update;
  if not found or project_owner_id <> p_actor_id
     or not exists (
       select 1 from public.users u
        where u.id = project_owner_id and u.role = 'business'
     ) then
    raise exception 'The authenticated business user does not own this project'
      using errcode = '42501';
  end if;

  select m.id, m.evidence_hash into source_manifest_id, source_evidence_hash
    from public.requirement_analysis_evidence_manifests m
   where m.analysis_run_id = p_analysis_run_id for share;
  if not found or not exists (
    select 1 from public.requirement_analysis_runs r
     where r.id = p_analysis_run_id and r.evidence_hash = source_evidence_hash
  ) then
    raise exception 'Planning source evidence manifest is inconsistent'
      using errcode = '55000';
  end if;

  select v.content_hash, v.version
    into source_content_hash, source_version
    from public.client_submission_versions v
   where v.id = source_version_id
     and v.submission_id = source_submission_id
     and v.project_id = source_project_id
   for share;
  if not found then
    raise exception 'Planning source submission version is unavailable'
      using errcode = '55000';
  end if;

  select r.id into latest_analysis_id
    from public.requirement_analysis_runs r
   where r.project_id = source_project_id
     and r.analysis_status = 'completed'
   order by r.completed_at desc, r.created_at desc, r.id desc
   limit 1;
  if latest_analysis_id is distinct from p_analysis_run_id then
    raise exception 'The selected Phase 4 analysis has been superseded'
      using errcode = '55000';
  end if;

  insert into public.project_plan_generation_runs (
    project_id, source_analysis_run_id, extraction_run_id, submission_id,
    submission_version_id, evidence_manifest_id, source_evidence_hash,
    source_submission_hash, source_submission_version, prompt_version,
    planner_schema_version, idempotency_key, idempotency_hash, status,
    lease_expires_at, created_by
  ) values (
    source_project_id, p_analysis_run_id, p_extraction_run_id, source_submission_id,
    source_version_id, source_manifest_id, source_evidence_hash,
    source_content_hash, source_version, p_prompt_version,
    p_planner_schema_version, p_idempotency_key, p_idempotency_hash, 'processing',
    clock_timestamp() + interval '20 minutes', project_owner_id
  )
  on conflict (project_id, idempotency_key) do nothing
  returning id into generation_id;

  if generation_id is null then
    select g.id, g.idempotency_hash, g.status, g.plan_id, g.lease_expires_at
      into generation_id, existing_hash, current_status, current_plan_id, current_lease
      from public.project_plan_generation_runs g
     where g.project_id = source_project_id
       and g.idempotency_key = p_idempotency_key
     for update;
    if not found or existing_hash <> p_idempotency_hash then
      raise exception 'The idempotency key was used for a different plan'
        using errcode = '22023';
    end if;

    if current_plan_id is null then
      select p.id into current_plan_id
        from public.project_plans p
       where p.project_id = source_project_id
         and p.idempotency_key = p_idempotency_key
         and p.idempotency_hash = p_idempotency_hash
       limit 1;
    end if;
    if current_plan_id is not null then
      update public.project_plan_generation_runs
         set status = 'completed', plan_id = current_plan_id, error_code = null,
             lease_expires_at = null, updated_at = clock_timestamp()
       where id = generation_id;
      current_status := 'completed';
    elsif current_status = 'processing' and current_lease > clock_timestamp() then
      current_status := 'processing';
    else
      update public.project_plan_generation_runs
         set status = 'processing', error_code = null,
             lease_expires_at = clock_timestamp() + interval '20 minutes',
             updated_at = clock_timestamp()
       where id = generation_id;
      current_status := 'processing';
    end if;

    return jsonb_build_object(
      'run_id', generation_id, 'status', current_status, 'plan_id', current_plan_id,
      'claimed', current_status = 'processing' and (
        current_lease is null or current_lease <= clock_timestamp()
      )
    );
  end if;

  return jsonb_build_object(
    'run_id', generation_id, 'status', 'processing', 'plan_id', null, 'claimed', true
  );
end;
$function$;

revoke all on function public.claim_project_plan_generation(
  uuid, uuid, uuid, text, text, text, text
) from public, anon, authenticated;
grant execute on function public.claim_project_plan_generation(
  uuid, uuid, uuid, text, text, text, text
) to service_role;

create or replace function public.finish_project_plan_generation(
  p_run_id uuid,
  p_status text,
  p_plan_id uuid default null,
  p_error_code text default null
)
returns void
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
declare
  target_run public.project_plan_generation_runs%rowtype;
begin
  if coalesce(auth.role(), '') <> 'service_role' then
    raise exception 'Trusted backend role required' using errcode = '42501';
  end if;
  if p_status not in ('completed', 'failed')
     or (p_status = 'completed' and (p_plan_id is null or p_error_code is not null))
     or (p_status = 'failed' and (p_plan_id is not null or p_error_code is null))
     or (p_error_code is not null and p_error_code not in (
       'provider_unavailable', 'provider_timeout', 'invalid_model_output',
       'configuration_error', 'persistence_error', 'generation_error'
     )) then
    raise exception 'Invalid generation completion request' using errcode = '22023';
  end if;

  select * into target_run from public.project_plan_generation_runs
   where id = p_run_id for update;
  if not found then
    raise exception 'Project plan generation run not found' using errcode = 'P0002';
  end if;
  if p_status = 'completed' and not exists (
    select 1 from public.project_plans p
     where p.id = p_plan_id
       and p.project_id = target_run.project_id
       and p.source_analysis_run_id = target_run.source_analysis_run_id
       and p.idempotency_key = target_run.idempotency_key
       and p.idempotency_hash = target_run.idempotency_hash
  ) then
    raise exception 'Generated plan does not match the claimed source'
      using errcode = '55000';
  end if;

  update public.project_plan_generation_runs
     set status = p_status, plan_id = p_plan_id, error_code = p_error_code,
         lease_expires_at = null, updated_at = clock_timestamp()
   where id = p_run_id;
end;
$function$;

revoke all on function public.finish_project_plan_generation(uuid, text, uuid, text)
  from public, anon, authenticated;
grant execute on function public.finish_project_plan_generation(uuid, text, uuid, text)
  to service_role;
