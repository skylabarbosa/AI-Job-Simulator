create table public.project_blueprint_versions (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null,
  source_submission_id uuid not null,
  source_submission_version_id uuid not null,
  source_analysis_run_id uuid not null,
  source_evidence_manifest_id uuid not null,
  source_plan_id uuid not null,
  source_plan_version integer not null check (source_plan_version > 0),
  source_evidence_hash text not null check (source_evidence_hash ~ '^[0-9a-f]{64}$'),
  source_submission_hash text not null check (source_submission_hash ~ '^[0-9a-f]{64}$'),
  source_plan_hash text not null check (source_plan_hash ~ '^[0-9a-f]{64}$'),
  blueprint_version integer not null check (blueprint_version > 0),
  schema_version text not null check (schema_version = 'project_blueprint_v1'),
  lifecycle_status text not null
    check (lifecycle_status in ('pending', 'valid', 'invalid', 'stale')),
  generation_status text not null
    check (generation_status in ('pending', 'generated', 'failed')),
  validation_status text not null
    check (validation_status in ('pending', 'valid', 'invalid')),
  content jsonb not null default '{}'::jsonb
    check (jsonb_typeof(content) = 'object'),
  content_hash text
    check (content_hash is null or content_hash ~ '^[0-9a-f]{64}$'),
  validation_findings jsonb not null default '[]'::jsonb
    check (jsonb_typeof(validation_findings) = 'array'),
  idempotency_key text not null check (length(btrim(idempotency_key)) > 0),
  idempotency_hash text not null check (idempotency_hash ~ '^[0-9a-f]{64}$'),
  prompt_version text not null check (length(btrim(prompt_version)) > 0),
  generation_provider text,
  generation_model text,
  error_code text check (error_code is null or error_code in (
    'configuration_error', 'provider_unavailable', 'provider_timeout',
    'invalid_model_output', 'persistence_error'
  )),
  lease_expires_at timestamptz,
  created_by uuid not null,
  created_at timestamptz not null default timezone('utc', now()),
  generated_at timestamptz,
  constraint project_blueprint_versions_project_fk
    foreign key (project_id) references public.projects(id) on delete restrict,
  constraint project_blueprint_versions_created_by_fk
    foreign key (created_by) references public.users(id) on delete restrict,
  constraint project_blueprint_versions_submission_fk
    foreign key (source_submission_id, project_id)
    references public.client_submissions(id, project_id) on delete restrict,
  constraint project_blueprint_versions_version_fk
    foreign key (source_submission_version_id, source_submission_id, project_id)
    references public.client_submission_versions(id, submission_id, project_id) on delete restrict,
  constraint project_blueprint_versions_analysis_fk
    foreign key (
      source_analysis_run_id, source_submission_id, source_submission_version_id, project_id
    )
    references public.requirement_analysis_runs(
      id, submission_id, submission_version_id, project_id
    ) on delete restrict,
  constraint project_blueprint_versions_manifest_fk
    foreign key (source_evidence_manifest_id, source_analysis_run_id)
    references public.requirement_analysis_evidence_manifests(id, analysis_run_id)
    on delete restrict,
  constraint project_blueprint_versions_plan_fk
    foreign key (project_id, source_plan_id)
    references public.project_plans(project_id, id) on delete restrict,
  constraint project_blueprint_versions_version_unique
    unique (project_id, blueprint_version),
  constraint project_blueprint_versions_idempotency_unique
    unique (project_id, idempotency_key),
  constraint project_blueprint_versions_generation_shape_check check (
    (generation_status = 'generated' and content_hash is not null and generated_at is not null)
    or (generation_status <> 'generated' and content_hash is null and generated_at is null)
  ),
  constraint project_blueprint_versions_validation_shape_check check (
    (generation_status <> 'generated' and validation_status = 'pending')
    or (generation_status = 'generated' and validation_status in ('valid', 'invalid'))
  ),
  constraint project_blueprint_versions_lifecycle_shape_check check (
    (lifecycle_status = 'pending' and generation_status in ('pending', 'failed'))
    or (lifecycle_status = 'valid' and generation_status = 'generated' and validation_status = 'valid')
    or (lifecycle_status = 'invalid' and generation_status = 'generated' and validation_status = 'invalid')
    or lifecycle_status = 'stale'
  )
);

create index project_blueprint_versions_project_version_idx
  on public.project_blueprint_versions(project_id, blueprint_version desc);
create index project_blueprint_versions_source_plan_idx
  on public.project_blueprint_versions(source_plan_id);

alter table public.project_blueprint_versions enable row level security;
revoke all on table public.project_blueprint_versions
  from public, anon, authenticated, service_role;
grant select on table public.project_blueprint_versions to authenticated;

create policy project_blueprint_versions_select_owner
on public.project_blueprint_versions for select to authenticated
using (
  created_by = auth.uid()
  and public.current_app_role() = 'business'
  and exists (
    select 1 from public.projects p
    where p.id = project_id and p.created_by = auth.uid()
  )
);

create or replace function public.guard_project_blueprint_mutation()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $function$
begin
  if tg_op = 'DELETE' then
    raise exception 'Project blueprint versions are immutable'
      using errcode = '55000';
  end if;
  if old.lifecycle_status = 'stale'
     and new.lifecycle_status is distinct from old.lifecycle_status then
    raise exception 'A stale project blueprint cannot leave the stale state'
      using errcode = '55000';
  end if;
  if old.generation_status = 'generated' then
    if new.id is distinct from old.id
       or new.project_id is distinct from old.project_id
       or new.source_submission_id is distinct from old.source_submission_id
       or new.source_submission_version_id is distinct from old.source_submission_version_id
       or new.source_analysis_run_id is distinct from old.source_analysis_run_id
       or new.source_evidence_manifest_id is distinct from old.source_evidence_manifest_id
       or new.source_plan_id is distinct from old.source_plan_id
       or new.source_plan_version is distinct from old.source_plan_version
       or new.source_evidence_hash is distinct from old.source_evidence_hash
       or new.source_submission_hash is distinct from old.source_submission_hash
       or new.source_plan_hash is distinct from old.source_plan_hash
       or new.blueprint_version is distinct from old.blueprint_version
       or new.schema_version is distinct from old.schema_version
       or new.content is distinct from old.content
       or new.content_hash is distinct from old.content_hash
       or new.validation_findings is distinct from old.validation_findings
       or new.validation_status is distinct from old.validation_status
       or new.generation_status is distinct from old.generation_status
       or new.idempotency_key is distinct from old.idempotency_key
       or new.idempotency_hash is distinct from old.idempotency_hash
       or new.prompt_version is distinct from old.prompt_version
       or new.generation_provider is distinct from old.generation_provider
       or new.generation_model is distinct from old.generation_model
       or new.error_code is distinct from old.error_code
       or new.lease_expires_at is distinct from old.lease_expires_at
       or new.created_by is distinct from old.created_by
       or new.created_at is distinct from old.created_at
       or new.generated_at is distinct from old.generated_at then
      raise exception 'Generated project blueprint versions are immutable'
        using errcode = '55000';
    end if;
  end if;
  return new;
end;
$function$;

create trigger project_blueprint_versions_immutable
before update or delete on public.project_blueprint_versions
for each row execute function public.guard_project_blueprint_mutation();
revoke all on function public.guard_project_blueprint_mutation()
  from public, anon, authenticated, service_role;

create or replace function public.mark_project_blueprint_versions_stale_after_plan()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
begin
  if old.lifecycle_status is distinct from new.lifecycle_status
     and new.lifecycle_status = 'stale' then
    update public.project_blueprint_versions
       set lifecycle_status = 'stale'
     where source_plan_id = new.id
       and project_id = new.project_id
       and lifecycle_status <> 'stale';
  end if;
  return new;
end;
$function$;

create trigger project_plan_stales_blueprint_versions
after update of lifecycle_status on public.project_plans
for each row execute function public.mark_project_blueprint_versions_stale_after_plan();
revoke all on function public.mark_project_blueprint_versions_stale_after_plan()
  from public, anon, authenticated, service_role;

create or replace function public.claim_project_blueprint_generation(
  p_actor_id uuid,
  p_project_id uuid,
  p_plan_id uuid,
  p_idempotency_key text,
  p_idempotency_hash text,
  p_prompt_version text,
  p_schema_version text,
  p_source_plan_hash text
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
declare
  target_plan public.project_plans%rowtype;
  project_owner_id uuid;
  latest_analysis_id uuid;
  existing public.project_blueprint_versions%rowtype;
  new_id uuid;
  new_version integer;
begin
  if coalesce(auth.role(), '') <> 'service_role' then
    raise exception 'Trusted backend role required' using errcode = '42501';
  end if;
  if p_actor_id is null or p_project_id is null or p_plan_id is null
     or p_idempotency_key is null or length(btrim(p_idempotency_key)) = 0
     or p_idempotency_hash is null or p_idempotency_hash !~ '^[0-9a-f]{64}$'
     or p_source_plan_hash is null or p_source_plan_hash !~ '^[0-9a-f]{64}$'
     or p_prompt_version is null or length(btrim(p_prompt_version)) = 0
     or p_schema_version is distinct from 'project_blueprint_v1' then
    raise exception 'Invalid project blueprint generation request'
      using errcode = '22023';
  end if;

  select p.created_by into project_owner_id
    from public.projects p
   where p.id = p_project_id
   for update;
  if not found or project_owner_id <> p_actor_id
     or not exists (
       select 1 from public.users u
        where u.id = p_actor_id and u.role = 'business'
     ) then
    raise exception 'The authenticated business user does not own this project'
      using errcode = '42501';
  end if;

  select * into target_plan
    from public.project_plans p
   where p.id = p_plan_id and p.project_id = p_project_id
   for update;
  if not found or target_plan.lifecycle_status <> 'validated'
     or target_plan.planner_schema_version <> 'project_plan_v1'
     or coalesce((target_plan.validation_summary->>'valid')::boolean, false) is not true then
    raise exception 'The selected Phase 5B plan is not valid'
      using errcode = '55000';
  end if;

  select r.id into latest_analysis_id
    from public.requirement_analysis_runs r
   where r.project_id = p_project_id and r.analysis_status = 'completed'
   order by r.completed_at desc, r.created_at desc, r.id desc
   limit 1;
  if latest_analysis_id is distinct from target_plan.source_analysis_run_id
     or not exists (
       select 1
         from public.requirement_analysis_runs r
         join public.requirement_analysis_evidence_manifests m
           on m.analysis_run_id = r.id
         join public.client_submission_versions v
           on v.id = target_plan.submission_version_id
          and v.submission_id = target_plan.submission_id
          and v.project_id = target_plan.project_id
        where r.id = target_plan.source_analysis_run_id
          and r.analysis_status = 'completed'
          and r.completed_at is not null
          and r.evidence_hash = target_plan.source_evidence_hash
          and m.id = target_plan.evidence_manifest_id
          and m.evidence_hash = target_plan.source_evidence_hash
          and v.version = target_plan.source_submission_version
          and v.content_hash = target_plan.source_submission_hash
     ) then
    raise exception 'The selected Phase 5B plan is stale or its source changed'
      using errcode = '55000';
  end if;

  select * into existing
    from public.project_blueprint_versions b
   where b.project_id = p_project_id
     and b.idempotency_key = p_idempotency_key
   for update;
  if found then
    if existing.idempotency_hash <> p_idempotency_hash
       or existing.source_plan_id <> p_plan_id then
      raise exception 'The idempotency key was used for a different blueprint'
        using errcode = '22023';
    end if;
    if existing.generation_status = 'generated' then
      return jsonb_build_object(
        'blueprint_id', existing.id, 'blueprint_version', existing.blueprint_version,
        'lifecycle_status', existing.lifecycle_status,
        'generation_status', existing.generation_status, 'claimed', false
      );
    end if;
    if existing.lifecycle_status = 'stale' then
      raise exception 'The source plan is stale' using errcode = '55000';
    end if;
    if existing.lease_expires_at > clock_timestamp()
       and existing.generation_status = 'pending' then
      return jsonb_build_object(
        'blueprint_id', existing.id, 'blueprint_version', existing.blueprint_version,
        'lifecycle_status', existing.lifecycle_status,
        'generation_status', existing.generation_status, 'claimed', false
      );
    end if;
    update public.project_blueprint_versions
       set generation_status = 'pending',
           validation_status = 'pending',
           error_code = null,
           lease_expires_at = clock_timestamp() + interval '20 minutes'
     where id = existing.id;
    return jsonb_build_object(
      'blueprint_id', existing.id, 'blueprint_version', existing.blueprint_version,
      'lifecycle_status', 'pending', 'generation_status', 'pending',
      'claimed', true
    );
  end if;

  select coalesce(max(blueprint_version), 0) + 1
    into new_version
    from public.project_blueprint_versions
   where project_id = p_project_id;
  insert into public.project_blueprint_versions (
    project_id, source_submission_id, source_submission_version_id,
    source_analysis_run_id, source_evidence_manifest_id, source_plan_id,
    source_plan_version, source_evidence_hash, source_submission_hash,
    source_plan_hash, blueprint_version, schema_version, lifecycle_status,
    generation_status, validation_status, idempotency_key, idempotency_hash,
    prompt_version, lease_expires_at, created_by
  ) values (
    p_project_id, target_plan.submission_id, target_plan.submission_version_id,
    target_plan.source_analysis_run_id, target_plan.evidence_manifest_id,
    target_plan.id, target_plan.plan_version, target_plan.source_evidence_hash,
    target_plan.source_submission_hash, p_source_plan_hash, new_version,
    p_schema_version, 'pending', 'pending', 'pending', p_idempotency_key,
    p_idempotency_hash, p_prompt_version,
    clock_timestamp() + interval '20 minutes', p_actor_id
  ) returning id into new_id;
  return jsonb_build_object(
    'blueprint_id', new_id, 'blueprint_version', new_version,
    'lifecycle_status', 'pending', 'generation_status', 'pending',
    'claimed', true
  );
end;
$function$;

revoke all on function public.claim_project_blueprint_generation(
  uuid, uuid, uuid, text, text, text, text, text
) from public, anon, authenticated;
grant execute on function public.claim_project_blueprint_generation(
  uuid, uuid, uuid, text, text, text, text, text
) to service_role;

create or replace function public.finish_project_blueprint_generation(
  p_blueprint_id uuid,
  p_error_code text
)
returns void
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
declare
  target public.project_blueprint_versions%rowtype;
begin
  if coalesce(auth.role(), '') <> 'service_role' then
    raise exception 'Trusted backend role required' using errcode = '42501';
  end if;
  if p_error_code not in (
    'configuration_error', 'provider_unavailable', 'provider_timeout',
    'invalid_model_output', 'persistence_error'
  ) then
    raise exception 'Invalid blueprint generation error code'
      using errcode = '22023';
  end if;
  select * into target
    from public.project_blueprint_versions where id = p_blueprint_id for update;
  if not found or target.generation_status <> 'pending'
     or target.lifecycle_status not in ('pending', 'stale') then
    raise exception 'Blueprint generation is no longer pending'
      using errcode = '55000';
  end if;
  update public.project_blueprint_versions
     set generation_status = 'failed',
         validation_status = 'pending',
         error_code = p_error_code,
         lease_expires_at = null
   where id = p_blueprint_id;
end;
$function$;

revoke all on function public.finish_project_blueprint_generation(uuid, text)
  from public, anon, authenticated;
grant execute on function public.finish_project_blueprint_generation(uuid, text)
  to service_role;

create or replace function public.persist_project_blueprint(
  p_blueprint_id uuid,
  p_content jsonb,
  p_content_hash text,
  p_validation_status text,
  p_validation_findings jsonb,
  p_generation_provider text,
  p_generation_model text
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
declare
  target public.project_blueprint_versions%rowtype;
  target_plan public.project_plans%rowtype;
  latest_analysis_id uuid;
  next_lifecycle text;
begin
  if coalesce(auth.role(), '') <> 'service_role' then
    raise exception 'Trusted backend role required' using errcode = '42501';
  end if;
  if p_content is null or jsonb_typeof(p_content) <> 'object'
     or p_content->>'schema_version' is distinct from 'project_blueprint_v1'
     or p_content_hash is null or p_content_hash !~ '^[0-9a-f]{64}$'
     or p_validation_status not in ('valid', 'invalid')
     or p_validation_findings is null
     or jsonb_typeof(p_validation_findings) <> 'array'
     or p_generation_provider is null
     or p_generation_model is null then
    raise exception 'Invalid project blueprint persistence request'
      using errcode = '22023';
  end if;

  select * into target
    from public.project_blueprint_versions where id = p_blueprint_id for update;
  if not found or target.lifecycle_status <> 'pending'
     or target.generation_status <> 'pending'
     or target.lease_expires_at <= clock_timestamp()
     or p_content->'project'->>'id' is distinct from target.project_id::text
     or p_content->'source'->>'plan_id' is distinct from target.source_plan_id::text
     or p_content->'source'->>'submission_id' is distinct from target.source_submission_id::text
     or p_content->'source'->>'submission_version_id' is distinct from target.source_submission_version_id::text
     or p_content->'source'->>'analysis_run_id' is distinct from target.source_analysis_run_id::text
     or p_content->'source'->>'evidence_manifest_id' is distinct from target.source_evidence_manifest_id::text
     or p_content->'source'->>'evidence_hash' is distinct from target.source_evidence_hash
     or p_content->'source'->>'submission_content_hash' is distinct from target.source_submission_hash then
    raise exception 'Blueprint content does not match its claimed source'
      using errcode = '55000';
  end if;

  select * into target_plan
    from public.project_plans p
   where p.id = target.source_plan_id
     and p.project_id = target.project_id
   for share;
  if not found then
    raise exception 'The source plan is unavailable'
      using errcode = '55000';
  end if;
  select r.id into latest_analysis_id
    from public.requirement_analysis_runs r
   where r.project_id = target.project_id and r.analysis_status = 'completed'
   order by r.completed_at desc, r.created_at desc, r.id desc
   limit 1;
  if not found or target_plan.lifecycle_status <> 'validated'
     or target_plan.source_analysis_run_id is distinct from target.source_analysis_run_id
     or latest_analysis_id is distinct from target.source_analysis_run_id
     or not exists (
       select 1
         from public.requirement_analysis_runs r
         join public.requirement_analysis_evidence_manifests m
           on m.analysis_run_id = r.id
         join public.client_submission_versions v
           on v.id = target.source_submission_version_id
          and v.submission_id = target.source_submission_id
          and v.project_id = target.project_id
        where r.id = target.source_analysis_run_id
          and r.analysis_status = 'completed'
          and r.evidence_hash = target.source_evidence_hash
          and m.id = target.source_evidence_manifest_id
          and m.evidence_hash = target.source_evidence_hash
          and v.content_hash = target.source_submission_hash
     ) then
    raise exception 'The source plan became stale before blueprint persistence'
      using errcode = '55000';
  end if;

  next_lifecycle := p_validation_status;
  update public.project_blueprint_versions
     set content = p_content,
         content_hash = p_content_hash,
         lifecycle_status = next_lifecycle,
         generation_status = 'generated',
         validation_status = p_validation_status,
         validation_findings = p_validation_findings,
         generation_provider = p_generation_provider,
         generation_model = p_generation_model,
         error_code = null,
         lease_expires_at = null,
         generated_at = clock_timestamp()
   where id = p_blueprint_id;
  return jsonb_build_object('blueprint_id', p_blueprint_id);
end;
$function$;

revoke all on function public.persist_project_blueprint(
  uuid, jsonb, text, text, jsonb, text, text
) from public, anon, authenticated;
grant execute on function public.persist_project_blueprint(
  uuid, jsonb, text, text, jsonb, text, text
) to service_role;
