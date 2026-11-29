-- Phase 5A corrections: atomic persistence, database idempotency, and freshness.

alter table public.project_plans
  drop constraint if exists project_plans_lifecycle_status_check;
alter table public.project_plans
  add constraint project_plans_lifecycle_status_check
  check (lifecycle_status in (
    'draft', 'validated', 'invalid', 'consumed', 'archived', 'stale'
  ));

alter table public.project_plans
  add column source_evidence_hash text,
  add column source_submission_hash text,
  add column source_submission_version integer;

update public.project_plans p
   set source_evidence_hash = m.evidence_hash,
       source_submission_hash = v.content_hash,
       source_submission_version = v.version
  from public.requirement_analysis_evidence_manifests m,
       public.client_submission_versions v
 where m.id = p.evidence_manifest_id
   and v.id = p.submission_version_id;

alter table public.project_plans
  alter column source_evidence_hash set not null,
  alter column source_submission_hash set not null,
  alter column source_submission_version set not null,
  add constraint project_plans_source_evidence_hash_check
    check (source_evidence_hash ~ '^[0-9a-f]{64}$'),
  add constraint project_plans_source_submission_hash_check
    check (source_submission_hash ~ '^[0-9a-f]{64}$'),
  add constraint project_plans_source_submission_version_check
    check (source_submission_version > 0);

with latest_completed_analyses as (
  select distinct on (r.project_id) r.project_id, r.id
    from public.requirement_analysis_runs r
   where r.analysis_status = 'completed'
   order by r.project_id, r.created_at desc, r.completed_at desc, r.id desc
)
update public.project_plans p
   set lifecycle_status = 'stale',
       updated_at = pg_catalog.clock_timestamp()
 where p.lifecycle_status <> 'stale'
   and not exists (
     select 1
       from latest_completed_analyses latest
      where latest.project_id = p.project_id
        and latest.id = p.source_analysis_run_id
   );

alter table public.project_plan_requirements
  add column source_references jsonb not null default '[]'::jsonb
    check (jsonb_typeof(source_references) = 'array');

create index requirement_analysis_runs_latest_completed_project_idx
  on public.requirement_analysis_runs (project_id, created_at desc, completed_at desc, id desc)
  where analysis_status = 'completed';

revoke insert, update, delete on public.project_plans,
  public.project_plan_modules, public.project_plan_tasks,
  public.project_plan_dependencies, public.project_plan_deliverables,
  public.project_plan_deliverable_tasks, public.project_plan_acceptance_criteria,
  public.project_plan_requirements, public.project_plan_requirement_coverage,
  public.project_plan_validation_findings
  from service_role;

create or replace function public.reject_project_plan_stale_transition()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $function$
begin
  if old.lifecycle_status = 'stale'
     and new.lifecycle_status is distinct from old.lifecycle_status then
    raise exception 'A stale project plan cannot leave the stale state'
      using errcode = '55000';
  end if;
  return new;
end;
$function$;

create trigger project_plans_stale_status_terminal
before update of lifecycle_status on public.project_plans
for each row execute function public.reject_project_plan_stale_transition();

revoke all on function public.reject_project_plan_stale_transition()
  from public, anon, authenticated, service_role;

create or replace function public.mark_project_plans_stale_after_analysis_completion()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
declare
  latest_analysis_id uuid;
begin
  perform 1
    from public.projects p
   where p.id = new.project_id
   for update;

  select r.id
    into latest_analysis_id
    from public.requirement_analysis_runs r
   where r.project_id = new.project_id
     and r.analysis_status = 'completed'
   order by r.created_at desc, r.completed_at desc, r.id desc
   limit 1;

  update public.project_plans p
     set lifecycle_status = 'stale',
         updated_at = pg_catalog.clock_timestamp()
   where p.project_id = new.project_id
     and p.source_analysis_run_id is distinct from latest_analysis_id
     and p.lifecycle_status <> 'stale';
  return new;
end;
$function$;

create trigger requirement_analysis_completion_stales_plans
after update of analysis_status on public.requirement_analysis_runs
for each row
when (old.analysis_status is distinct from new.analysis_status
  and new.analysis_status = 'completed')
execute function public.mark_project_plans_stale_after_analysis_completion();

revoke all on function public.mark_project_plans_stale_after_analysis_completion()
  from public, anon, authenticated, service_role;

create or replace function public.persist_project_plan(
  p_actor_id uuid,
  p_analysis_run_id uuid,
  p_idempotency_key text,
  p_idempotency_hash text,
  p_plan_version integer,
  p_planner_schema_version text,
  p_lifecycle_status text,
  p_validation_summary jsonb,
  p_blocking_findings_count integer,
  p_warning_count integer,
  p_bundle jsonb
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
  source_analysis_status text;
  source_analysis_hash text;
  source_completed_at timestamptz;
  source_manifest_id uuid;
  source_evidence_hash text;
  source_content_hash text;
  source_version integer;
  project_owner_id uuid;
  latest_analysis_id uuid;
  plan_id uuid;
  existing_hash text;
  effective_status text;
  item jsonb;
begin
  if coalesce(auth.role(), '') <> 'service_role' then
    raise exception 'Trusted backend role required' using errcode = '42501';
  end if;
  if p_actor_id is null
     or p_idempotency_key is null
     or pg_catalog.length(pg_catalog.btrim(p_idempotency_key)) = 0
     or p_idempotency_hash is null
     or p_idempotency_hash !~ '^[0-9a-f]{64}$'
     or p_plan_version is null
     or p_plan_version < 1
     or p_planner_schema_version is null
     or p_planner_schema_version <> 'project_plan_v1'
     or p_lifecycle_status is null
     or p_lifecycle_status not in ('validated', 'invalid')
     or p_validation_summary is null
     or jsonb_typeof(p_validation_summary) <> 'object'
     or p_blocking_findings_count is null
     or p_blocking_findings_count < 0
     or p_warning_count is null
     or p_warning_count < 0
     or p_bundle is null
     or jsonb_typeof(p_bundle) <> 'object' then
    raise exception 'Invalid project plan persistence request' using errcode = '22023';
  end if;

  select r.project_id, r.submission_id, r.submission_version_id,
         r.analysis_status, r.evidence_hash, r.completed_at
    into source_project_id, source_submission_id, source_version_id,
         source_analysis_status, source_analysis_hash, source_completed_at
    from public.requirement_analysis_runs r
   where r.id = p_analysis_run_id
   for share;
  if not found or source_analysis_status <> 'completed'
     or source_completed_at is null then
    raise exception 'Planning source analysis is not completed'
      using errcode = '55000';
  end if;

  select p.created_by
    into project_owner_id
    from public.projects p
   where p.id = source_project_id
   for update;
  if not found or project_owner_id <> p_actor_id
     or not exists (
       select 1 from public.users u
        where u.id = project_owner_id
          and u.role = 'business'
     ) then
    raise exception 'The authenticated business user does not own this project'
      using errcode = '42501';
  end if;

  select m.id, m.evidence_hash
    into source_manifest_id, source_evidence_hash
    from public.requirement_analysis_evidence_manifests m
   where m.analysis_run_id = p_analysis_run_id
   for share;
  if not found or source_analysis_hash <> source_evidence_hash then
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

  select r.id
    into latest_analysis_id
    from public.requirement_analysis_runs r
   where r.project_id = source_project_id
     and r.analysis_status = 'completed'
   order by r.created_at desc, r.completed_at desc, r.id desc
   limit 1;

  effective_status := case
    when latest_analysis_id = p_analysis_run_id then p_lifecycle_status
    else 'stale'
  end;

  insert into public.project_plans (
    project_id, submission_id, submission_version_id, source_analysis_run_id,
    evidence_manifest_id, source_evidence_hash, source_submission_hash,
    source_submission_version, plan_version, planner_schema_version,
    lifecycle_status, validation_summary, blocking_findings_count,
    warning_count, idempotency_key, idempotency_hash, created_by
  ) values (
    source_project_id, source_submission_id, source_version_id, p_analysis_run_id,
    source_manifest_id, source_evidence_hash, source_content_hash,
    source_version, p_plan_version, p_planner_schema_version,
    effective_status, p_validation_summary, p_blocking_findings_count,
    p_warning_count, p_idempotency_key, p_idempotency_hash, project_owner_id
  )
  on conflict (project_id, idempotency_key) do nothing
  returning id into plan_id;

  if plan_id is null then
    select p.id, p.idempotency_hash
      into plan_id, existing_hash
      from public.project_plans p
     where p.project_id = source_project_id
       and p.idempotency_key = p_idempotency_key
     for share;
    if not found then
      raise exception 'Idempotent project plan could not be resolved'
        using errcode = '40001';
    end if;
    if existing_hash <> p_idempotency_hash then
      raise exception 'The idempotency key was used for a different plan'
        using errcode = '22023';
    end if;
    return pg_catalog.jsonb_build_object(
      'plan_id', plan_id,
      'created', false
    );
  end if;

  for item in
    select value from pg_catalog.jsonb_array_elements(
      coalesce(p_bundle->'modules', '[]'::jsonb)
    )
  loop
    insert into public.project_plan_modules (
      id, plan_id, project_id, name, description, objective,
      requirement_ids, expected_outputs, position
    ) values (
      (item->>'id')::uuid, plan_id, source_project_id, item->>'name',
      item->>'description', item->>'objective',
      coalesce(item->'requirement_ids', '[]'::jsonb),
      coalesce(item->'expected_outputs', '[]'::jsonb),
      coalesce((item->>'position')::integer, 0)
    );
  end loop;

  for item in
    select value from pg_catalog.jsonb_array_elements(
      coalesce(p_bundle->'tasks', '[]'::jsonb)
    )
  loop
    insert into public.project_plan_tasks (
      id, plan_id, project_id, module_id, title, description, objective,
      task_type, requirement_ids, required_skills, technologies, tools,
      expected_output, complexity, initial_status,
      supporting_justification, position
    ) values (
      (item->>'id')::uuid, plan_id, source_project_id,
      (item->>'module_id')::uuid, item->>'title', item->>'description',
      item->>'objective', item->>'task_type',
      coalesce(item->'requirement_ids', '[]'::jsonb),
      coalesce(item->'required_skills', '[]'::jsonb),
      coalesce(item->'technologies', '[]'::jsonb),
      coalesce(item->'tools', '[]'::jsonb),
      item->>'expected_output', item->>'complexity',
      item->>'initial_status', item->>'supporting_justification',
      coalesce((item->>'position')::integer, 0)
    );
  end loop;

  for item in
    select value from pg_catalog.jsonb_array_elements(
      coalesce(p_bundle->'dependencies', '[]'::jsonb)
    )
  loop
    insert into public.project_plan_dependencies (
      plan_id, project_id, source_task_id, prerequisite_task_id, dependency_type
    ) values (
      plan_id, source_project_id, (item->>'source_task_id')::uuid,
      (item->>'prerequisite_task_id')::uuid, item->>'dependency_type'
    );
  end loop;

  for item in
    select value from pg_catalog.jsonb_array_elements(
      coalesce(p_bundle->'deliverables', '[]'::jsonb)
    )
  loop
    insert into public.project_plan_deliverables (
      id, plan_id, project_id, description, format_type, requirement_ids
    ) values (
      (item->>'id')::uuid, plan_id, source_project_id, item->>'description',
      item->>'format_type', coalesce(item->'requirement_ids', '[]'::jsonb)
    );
  end loop;

  for item in
    select value from pg_catalog.jsonb_array_elements(
      coalesce(p_bundle->'deliverable_tasks', '[]'::jsonb)
    )
  loop
    insert into public.project_plan_deliverable_tasks (
      plan_id, project_id, deliverable_id, task_id
    ) values (
      plan_id, source_project_id, (item->>'deliverable_id')::uuid,
      (item->>'task_id')::uuid
    );
  end loop;

  for item in
    select value from pg_catalog.jsonb_array_elements(
      coalesce(p_bundle->'acceptance_criteria', '[]'::jsonb)
    )
  loop
    insert into public.project_plan_acceptance_criteria (
      id, plan_id, project_id, description, task_id, deliverable_id,
      validation_metadata
    ) values (
      (item->>'id')::uuid, plan_id, source_project_id, item->>'description',
      (item->>'task_id')::uuid, (item->>'deliverable_id')::uuid,
      coalesce(item->'validation_metadata', '{}'::jsonb)
    );
  end loop;

  for item in
    select value from pg_catalog.jsonb_array_elements(
      coalesce(p_bundle->'requirements', '[]'::jsonb)
    )
  loop
    insert into public.project_plan_requirements (
      plan_id, project_id, requirement_id, provenance, extraction_status,
      lifecycle_status, eligibility_reason, eligible, description, category,
      source_references
    ) values (
      plan_id, source_project_id, item->>'requirement_id',
      item->>'provenance', item->>'extraction_status',
      item->>'lifecycle_status', item->>'eligibility_reason',
      (item->>'eligible')::boolean, item->>'description', item->>'category',
      coalesce(item->'source_references', '[]'::jsonb)
    );
  end loop;

  for item in
    select value from pg_catalog.jsonb_array_elements(
      coalesce(p_bundle->'requirement_coverage', '[]'::jsonb)
    )
  loop
    insert into public.project_plan_requirement_coverage (
      plan_id, project_id, requirement_id, status, module_ids, task_ids
    ) values (
      plan_id, source_project_id, item->>'requirement_id', item->>'status',
      coalesce(item->'module_ids', '[]'::jsonb),
      coalesce(item->'task_ids', '[]'::jsonb)
    );
  end loop;

  for item in
    select value from pg_catalog.jsonb_array_elements(
      coalesce(p_bundle->'findings', '[]'::jsonb)
    )
  loop
    insert into public.project_plan_validation_findings (
      id, plan_id, project_id, category, severity, description,
      related_requirement_ids, related_module_ids, related_task_ids,
      blocks_phase6
    ) values (
      (item->>'id')::uuid, plan_id, source_project_id, item->>'category',
      item->>'severity', item->>'description',
      coalesce(item->'related_requirement_ids', '[]'::jsonb),
      coalesce(item->'related_module_ids', '[]'::jsonb),
      coalesce(item->'related_task_ids', '[]'::jsonb),
      (item->>'blocks_phase6')::boolean
    );
  end loop;

  return pg_catalog.jsonb_build_object(
    'plan_id', plan_id,
    'created', true
  );
end;
$function$;

revoke all on function public.persist_project_plan(
  uuid, uuid, text, text, integer, text, text, jsonb, integer, integer, jsonb
) from public, anon, authenticated;
grant execute on function public.persist_project_plan(
  uuid, uuid, text, text, integer, text, text, jsonb, integer, integer, jsonb
) to service_role;

create or replace function public.project_plan_freshness(target_plan_id uuid)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
declare
  target_plan public.project_plans%rowtype;
  project_owner_id uuid;
  latest_analysis_id uuid;
  result_reason text;
begin
  if auth.uid() is null or not exists (
    select 1
      from public.users u
     where u.id = auth.uid()
       and u.role = 'business'
  ) then
    raise exception 'Authenticated business user required' using errcode = '42501';
  end if;

  select p.*
    into target_plan
    from public.project_plans p
    join public.projects project on project.id = p.project_id
   where p.id = target_plan_id
     and project.created_by = auth.uid();
  if not found then
    raise exception 'Project plan not found' using errcode = 'P0002';
  end if;

  select p.created_by
    into project_owner_id
    from public.projects p
   where p.id = target_plan.project_id;
  if project_owner_id <> auth.uid() then
    raise exception 'Project plan not found' using errcode = 'P0002';
  end if;

  if target_plan.lifecycle_status <> 'validated' then
    result_reason := 'status_not_validated';
  else
    select r.id
      into latest_analysis_id
      from public.requirement_analysis_runs r
     where r.project_id = target_plan.project_id
       and r.analysis_status = 'completed'
     order by r.completed_at desc, r.created_at desc, r.id desc
     limit 1;

    if latest_analysis_id is distinct from target_plan.source_analysis_run_id then
      result_reason := 'analysis_superseded';
    elsif not exists (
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
         and m.id = target_plan.evidence_manifest_id
         and r.evidence_hash = m.evidence_hash
         and m.evidence_hash = target_plan.source_evidence_hash
    ) then
      result_reason := 'evidence_changed';
    elsif not exists (
      select 1
        from public.client_submission_versions v
       where v.id = target_plan.submission_version_id
         and v.submission_id = target_plan.submission_id
         and v.project_id = target_plan.project_id
         and v.version = target_plan.source_submission_version
         and v.content_hash = target_plan.source_submission_hash
    ) then
      result_reason := 'submission_changed';
    else
      result_reason := 'current';
    end if;
  end if;

  return pg_catalog.jsonb_build_object(
    'plan_id', target_plan.id,
    'eligible', result_reason = 'current',
    'reason', result_reason
  );
end;
$function$;

revoke all on function public.project_plan_freshness(uuid)
  from public, anon, service_role;
grant execute on function public.project_plan_freshness(uuid)
  to authenticated;
