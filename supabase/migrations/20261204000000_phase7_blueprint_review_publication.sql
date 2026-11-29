alter table public.project_blueprint_versions
  add constraint project_blueprint_versions_id_project_unique unique (id, project_id);

create table public.blueprint_revision_requests (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null,
  blueprint_id uuid not null,
  client_id uuid not null,
  requested_changes jsonb not null
    check (jsonb_typeof(requested_changes) = 'object'),
  comments text check (comments is null or length(comments) <= 5000),
  proposed_requirement_change boolean not null default false,
  request_status text not null
    check (request_status in ('submitted', 'proposed_requirement_change')),
  idempotency_key text not null check (length(btrim(idempotency_key)) > 0),
  created_at timestamptz not null default clock_timestamp(),
  constraint blueprint_revision_requests_project_fk
    foreign key (project_id) references public.projects(id) on delete restrict,
  constraint blueprint_revision_requests_blueprint_fk
    foreign key (blueprint_id, project_id)
    references public.project_blueprint_versions(id, project_id) on delete restrict,
  constraint blueprint_revision_requests_client_fk
    foreign key (client_id) references public.users(id) on delete restrict,
  constraint blueprint_revision_requests_idempotency_unique
    unique (project_id, client_id, idempotency_key),
  constraint blueprint_revision_requests_status_shape check (
    (proposed_requirement_change and request_status = 'proposed_requirement_change')
    or (not proposed_requirement_change and request_status = 'submitted')
  ),
  constraint blueprint_revision_requests_changes_shape check (
    jsonb_typeof(requested_changes->'sections') = 'array'
    and jsonb_array_length(requested_changes->'sections') > 0
    and jsonb_typeof(requested_changes->'task_ids') = 'array'
    and jsonb_typeof(requested_changes->'details') = 'string'
    and length(btrim(requested_changes->>'details')) > 0
    and length(requested_changes->>'details') <= 5000
  )
);

create table public.blueprint_approvals (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null,
  blueprint_id uuid not null,
  content_hash text not null check (content_hash ~ '^[0-9a-f]{64}$'),
  approved_by uuid not null,
  approved_at timestamptz not null default clock_timestamp(),
  constraint blueprint_approvals_project_fk
    foreign key (project_id) references public.projects(id) on delete restrict,
  constraint blueprint_approvals_blueprint_fk
    foreign key (blueprint_id, project_id)
    references public.project_blueprint_versions(id, project_id) on delete restrict,
  constraint blueprint_approvals_actor_fk
    foreign key (approved_by) references public.users(id) on delete restrict,
  constraint blueprint_approvals_one_per_version unique (blueprint_id)
);

create table public.blueprint_publications (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null,
  blueprint_id uuid not null,
  approval_id uuid not null,
  content_hash text not null check (content_hash ~ '^[0-9a-f]{64}$'),
  published_by uuid not null,
  published_at timestamptz not null default clock_timestamp(),
  constraint blueprint_publications_project_fk
    foreign key (project_id) references public.projects(id) on delete restrict,
  constraint blueprint_publications_blueprint_fk
    foreign key (blueprint_id, project_id)
    references public.project_blueprint_versions(id, project_id) on delete restrict,
  constraint blueprint_publications_approval_fk
    foreign key (approval_id) references public.blueprint_approvals(id) on delete restrict,
  constraint blueprint_publications_actor_fk
    foreign key (published_by) references public.users(id) on delete restrict,
  constraint blueprint_publications_one_per_approval unique (approval_id),
  constraint blueprint_publications_one_per_version unique (blueprint_id)
);

create table public.blueprint_revision_generations (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null,
  revision_request_id uuid not null,
  source_blueprint_id uuid not null,
  generated_blueprint_id uuid not null,
  created_by uuid not null,
  created_at timestamptz not null default clock_timestamp(),
  constraint blueprint_revision_generations_project_fk
    foreign key (project_id) references public.projects(id) on delete restrict,
  constraint blueprint_revision_generations_request_fk
    foreign key (revision_request_id) references public.blueprint_revision_requests(id)
    on delete restrict,
  constraint blueprint_revision_generations_source_fk
    foreign key (source_blueprint_id, project_id)
    references public.project_blueprint_versions(id, project_id) on delete restrict,
  constraint blueprint_revision_generations_generated_fk
    foreign key (generated_blueprint_id, project_id)
    references public.project_blueprint_versions(id, project_id) on delete restrict,
  constraint blueprint_revision_generations_actor_fk
    foreign key (created_by) references public.users(id) on delete restrict,
  constraint blueprint_revision_generations_request_unique
    unique (revision_request_id),
  constraint blueprint_revision_generations_blueprint_unique
    unique (generated_blueprint_id)
);

create table public.blueprint_lifecycle_events (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null,
  blueprint_id uuid not null,
  revision_request_id uuid,
  approval_id uuid,
  publication_id uuid,
  event_type text not null check (event_type in (
    'revision_requested', 'revision_generated', 'approved', 'published'
  )),
  actor_id uuid not null,
  details jsonb not null default '{}'::jsonb
    check (jsonb_typeof(details) = 'object'),
  created_at timestamptz not null default clock_timestamp(),
  constraint blueprint_lifecycle_events_project_fk
    foreign key (project_id) references public.projects(id) on delete restrict,
  constraint blueprint_lifecycle_events_blueprint_fk
    foreign key (blueprint_id, project_id)
    references public.project_blueprint_versions(id, project_id) on delete restrict,
  constraint blueprint_lifecycle_events_request_fk
    foreign key (revision_request_id) references public.blueprint_revision_requests(id)
    on delete restrict,
  constraint blueprint_lifecycle_events_approval_fk
    foreign key (approval_id) references public.blueprint_approvals(id) on delete restrict,
  constraint blueprint_lifecycle_events_publication_fk
    foreign key (publication_id) references public.blueprint_publications(id)
    on delete restrict
);

create index blueprint_revision_requests_project_time_idx
  on public.blueprint_revision_requests(project_id, created_at desc);
create index blueprint_approvals_project_time_idx
  on public.blueprint_approvals(project_id, approved_at desc);
create index blueprint_publications_project_time_idx
  on public.blueprint_publications(project_id, published_at desc);
create index blueprint_lifecycle_events_project_time_idx
  on public.blueprint_lifecycle_events(project_id, created_at desc);

alter table public.blueprint_revision_requests enable row level security;
alter table public.blueprint_approvals enable row level security;
alter table public.blueprint_publications enable row level security;
alter table public.blueprint_revision_generations enable row level security;
alter table public.blueprint_lifecycle_events enable row level security;

revoke all on table public.blueprint_revision_requests,
  public.blueprint_approvals, public.blueprint_publications,
  public.blueprint_revision_generations, public.blueprint_lifecycle_events
  from public, anon, authenticated, service_role;
grant select on table public.blueprint_revision_requests,
  public.blueprint_approvals, public.blueprint_publications,
  public.blueprint_revision_generations, public.blueprint_lifecycle_events
  to authenticated;

create policy blueprint_revision_requests_select_owner
on public.blueprint_revision_requests for select to authenticated
using (
  client_id = auth.uid()
  and public.current_app_role() = 'business'
  and exists (
    select 1 from public.projects p
    where p.id = project_id and p.created_by = auth.uid()
  )
);
create policy blueprint_approvals_select_owner
on public.blueprint_approvals for select to authenticated
using (
  approved_by = auth.uid()
  and public.current_app_role() = 'business'
  and exists (
    select 1 from public.projects p
    where p.id = project_id and p.created_by = auth.uid()
  )
);
create policy blueprint_publications_select_owner
on public.blueprint_publications for select to authenticated
using (
  published_by = auth.uid()
  and public.current_app_role() = 'business'
  and exists (
    select 1 from public.projects p
    where p.id = project_id and p.created_by = auth.uid()
  )
);
create policy blueprint_revision_generations_select_owner
on public.blueprint_revision_generations for select to authenticated
using (
  created_by = auth.uid()
  and public.current_app_role() = 'business'
  and exists (
    select 1 from public.projects p
    where p.id = project_id and p.created_by = auth.uid()
  )
);
create policy blueprint_lifecycle_events_select_owner
on public.blueprint_lifecycle_events for select to authenticated
using (
  actor_id = auth.uid()
  and public.current_app_role() = 'business'
  and exists (
    select 1 from public.projects p
    where p.id = project_id and p.created_by = auth.uid()
  )
);

create or replace function public.guard_phase7_blueprint_append_only()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $function$
begin
  raise exception 'Phase 7 blueprint review and publication records are append-only'
    using errcode = '55000';
end;
$function$;

revoke all on function public.guard_phase7_blueprint_append_only()
  from public, anon, authenticated, service_role;

create trigger blueprint_revision_requests_append_only
before update or delete on public.blueprint_revision_requests
for each row execute function public.guard_phase7_blueprint_append_only();
create trigger blueprint_approvals_append_only
before update or delete on public.blueprint_approvals
for each row execute function public.guard_phase7_blueprint_append_only();
create trigger blueprint_publications_append_only
before update or delete on public.blueprint_publications
for each row execute function public.guard_phase7_blueprint_append_only();
create trigger blueprint_revision_generations_append_only
before update or delete on public.blueprint_revision_generations
for each row execute function public.guard_phase7_blueprint_append_only();
create trigger blueprint_lifecycle_events_append_only
before update or delete on public.blueprint_lifecycle_events
for each row execute function public.guard_phase7_blueprint_append_only();

create or replace function public.phase7_blueprint_source_is_current(target_blueprint_id uuid)
returns boolean
language sql
security definer
set search_path = pg_catalog, public
as $function$
  select exists (
    select 1
      from public.project_blueprint_versions b
      join public.project_plans p
        on p.id = b.source_plan_id and p.project_id = b.project_id
      join public.requirement_analysis_runs r
        on r.id = b.source_analysis_run_id
       and r.project_id = b.project_id
      join public.requirement_analysis_evidence_manifests m
        on m.id = b.source_evidence_manifest_id
       and m.analysis_run_id = r.id
      join public.client_submission_versions v
        on v.id = b.source_submission_version_id
       and v.submission_id = b.source_submission_id
       and v.project_id = b.project_id
     where b.id = target_blueprint_id
       and b.lifecycle_status = 'valid'
       and b.generation_status = 'generated'
       and b.validation_status = 'valid'
       and b.content_hash is not null
       and p.lifecycle_status = 'validated'
       and p.planner_schema_version = 'project_plan_v1'
       and coalesce((p.validation_summary->>'valid')::boolean, false)
       and p.source_analysis_run_id = b.source_analysis_run_id
       and p.evidence_manifest_id = b.source_evidence_manifest_id
       and p.source_evidence_hash = b.source_evidence_hash
       and p.submission_id = b.source_submission_id
       and p.submission_version_id = b.source_submission_version_id
       and p.source_submission_hash = b.source_submission_hash
       and p.plan_version = b.source_plan_version
       and r.analysis_status = 'completed'
       and r.completed_at is not null
       and r.evidence_hash = b.source_evidence_hash
       and m.evidence_hash = b.source_evidence_hash
       and v.version = p.source_submission_version
       and v.content_hash = b.source_submission_hash
       and r.id = (
         select latest.id
           from public.requirement_analysis_runs latest
          where latest.project_id = b.project_id
            and latest.analysis_status = 'completed'
          order by latest.completed_at desc, latest.created_at desc, latest.id desc
          limit 1
       )
  );
$function$;

revoke all on function public.phase7_blueprint_source_is_current(uuid)
  from public, anon, authenticated, service_role;

create or replace function public.request_project_blueprint_revision(
  p_project_id uuid,
  p_blueprint_id uuid,
  p_requested_changes jsonb,
  p_comments text,
  p_proposed_requirement_change boolean,
  p_idempotency_key text
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
declare
  actor uuid := auth.uid();
  target public.project_blueprint_versions%rowtype;
  existing public.blueprint_revision_requests%rowtype;
  request_id uuid;
begin
  if actor is null or public.current_app_role() <> 'business' then
    raise exception 'Authenticated business user required' using errcode = '42501';
  end if;
  if p_idempotency_key is null or length(btrim(p_idempotency_key)) = 0
     or p_requested_changes is null
     or jsonb_typeof(p_requested_changes) <> 'object'
     or jsonb_typeof(p_requested_changes->'sections') <> 'array'
     or jsonb_array_length(p_requested_changes->'sections') = 0
     or (p_comments is not null and length(p_comments) > 5000) then
    raise exception 'Invalid blueprint revision request' using errcode = '22023';
  end if;

  select b.* into target
    from public.project_blueprint_versions b
    join public.projects p on p.id = b.project_id
   where b.id = p_blueprint_id and b.project_id = p_project_id
     and p.created_by = actor
   for update of b;
  if not found then
    raise exception 'Project blueprint not found' using errcode = 'P0002';
  end if;
  select * into existing
    from public.blueprint_revision_requests r
   where r.project_id = p_project_id
     and r.client_id = actor
     and r.idempotency_key = p_idempotency_key;
  if found then
    if existing.blueprint_id <> p_blueprint_id
       or existing.requested_changes <> p_requested_changes
       or existing.comments is distinct from p_comments
       or existing.proposed_requirement_change is distinct from p_proposed_requirement_change then
      raise exception 'The idempotency key was used for a different revision request'
        using errcode = '22023';
    end if;
    return jsonb_build_object('revision_request_id', existing.id);
  end if;
  if exists (
    select 1
      from jsonb_array_elements_text(p_requested_changes->'sections') as sections(value)
     where sections.value not in (
       'project_overview', 'objectives', 'scope', 'requirements', 'modules',
       'tasks', 'dependencies', 'deliverables', 'acceptance_criteria',
       'assumptions', 'constraints'
     )
  )
     or exists (
       select 1
         from jsonb_array_elements_text(p_requested_changes->'task_ids') as task_ids(value)
        where task_ids.value !~* '^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$'
           or not exists (
             select 1
               from public.project_plan_tasks t
              where t.plan_id = target.source_plan_id
                and t.id::text = task_ids.value
           )
     )
     or (
       not p_proposed_requirement_change
       and exists (
         select 1
           from jsonb_array_elements_text(p_requested_changes->'sections') as sections(value)
          where sections.value in ('scope', 'requirements', 'objectives')
       )
     ) then
    raise exception 'Revision sections or task references are invalid or bypass Phase 4'
      using errcode = '22023';
  end if;
  if not public.phase7_blueprint_source_is_current(target.id)
     or exists (
       select 1 from public.blueprint_approvals a where a.blueprint_id = target.id
     )
     or exists (
       select 1 from public.blueprint_publications p where p.blueprint_id = target.id
     )
     or exists (
       select 1 from public.project_blueprint_versions newer
        where newer.project_id = p_project_id
          and newer.blueprint_version > target.blueprint_version
          and newer.generation_status = 'generated'
          and newer.validation_status = 'valid'
          and public.phase7_blueprint_source_is_current(newer.id)
     ) then
    raise exception 'Only a current, non-superseded valid blueprint can be revised'
      using errcode = '55000';
  end if;

  insert into public.blueprint_revision_requests (
    project_id, blueprint_id, client_id, requested_changes, comments,
    proposed_requirement_change, request_status, idempotency_key
  ) values (
    p_project_id, p_blueprint_id, actor, p_requested_changes, p_comments,
    p_proposed_requirement_change,
    case when p_proposed_requirement_change
      then 'proposed_requirement_change' else 'submitted' end,
    p_idempotency_key
  ) returning id into request_id;

  insert into public.blueprint_lifecycle_events (
    project_id, blueprint_id, revision_request_id, event_type, actor_id, details
  ) values (
    p_project_id, p_blueprint_id, request_id, 'revision_requested', actor,
    jsonb_build_object(
      'request_status', case when p_proposed_requirement_change
        then 'proposed_requirement_change' else 'submitted' end
    )
  );
  return jsonb_build_object('revision_request_id', request_id);
end;
$function$;

revoke all on function public.request_project_blueprint_revision(
  uuid, uuid, jsonb, text, boolean, text
) from public, anon;
grant execute on function public.request_project_blueprint_revision(
  uuid, uuid, jsonb, text, boolean, text
) to authenticated;

create or replace function public.record_project_blueprint_revision_generation(
  p_project_id uuid,
  p_revision_request_id uuid,
  p_generated_blueprint_id uuid
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
declare
  actor uuid := auth.uid();
  revision public.blueprint_revision_requests%rowtype;
  source_blueprint public.project_blueprint_versions%rowtype;
  generated public.project_blueprint_versions%rowtype;
  existing public.blueprint_revision_generations%rowtype;
  generation_id uuid;
begin
  if actor is null or public.current_app_role() <> 'business' then
    raise exception 'Authenticated business user required' using errcode = '42501';
  end if;
  select r.* into revision
    from public.blueprint_revision_requests r
    join public.projects p on p.id = r.project_id
   where r.id = p_revision_request_id
     and r.project_id = p_project_id
     and r.client_id = actor
     and p.created_by = actor
   for update of r;
  if not found then
    raise exception 'Blueprint revision request not found' using errcode = 'P0002';
  end if;
  if revision.proposed_requirement_change or revision.request_status <> 'submitted' then
    raise exception 'Proposed requirement changes must be confirmed and analyzed through Phase 4'
      using errcode = '55000';
  end if;
  select * into source_blueprint
    from public.project_blueprint_versions
   where id = revision.blueprint_id and project_id = p_project_id;
  select * into generated
    from public.project_blueprint_versions
   where id = p_generated_blueprint_id and project_id = p_project_id;
  if not found or generated.generation_status <> 'generated'
     or generated.validation_status <> 'valid'
     or not public.phase7_blueprint_source_is_current(generated.id)
     or generated.blueprint_version <= source_blueprint.blueprint_version
     or generated.source_plan_version <= source_blueprint.source_plan_version
     or generated.source_submission_id <> source_blueprint.source_submission_id
     or generated.source_submission_version_id <> source_blueprint.source_submission_version_id
     or generated.source_analysis_run_id <> source_blueprint.source_analysis_run_id
     or generated.source_evidence_manifest_id <> source_blueprint.source_evidence_manifest_id
     or generated.source_evidence_hash <> source_blueprint.source_evidence_hash
     or generated.source_submission_hash <> source_blueprint.source_submission_hash then
    raise exception 'The revised blueprint must use a newer, valid plan with unchanged Phase 4 sources'
      using errcode = '55000';
  end if;

  select * into existing
    from public.blueprint_revision_generations g
   where g.revision_request_id = p_revision_request_id;
  if found then
    if existing.generated_blueprint_id <> p_generated_blueprint_id then
      raise exception 'This revision request already generated a different blueprint'
        using errcode = '55000';
    end if;
    return jsonb_build_object(
      'revision_generation_id', existing.id,
      'generated_blueprint_id', existing.generated_blueprint_id
    );
  end if;

  insert into public.blueprint_revision_generations (
    project_id, revision_request_id, source_blueprint_id,
    generated_blueprint_id, created_by
  ) values (
    p_project_id, p_revision_request_id, source_blueprint.id,
    generated.id, actor
  ) returning id into generation_id;

  insert into public.blueprint_lifecycle_events (
    project_id, blueprint_id, revision_request_id, event_type, actor_id, details
  ) values (
    p_project_id, generated.id, revision.id, 'revision_generated', actor,
    jsonb_build_object(
      'source_blueprint_id', source_blueprint.id,
      'source_plan_id', source_blueprint.source_plan_id,
      'generated_plan_id', generated.source_plan_id
    )
  );
  return jsonb_build_object(
    'revision_generation_id', generation_id,
    'generated_blueprint_id', generated.id
  );
end;
$function$;

revoke all on function public.record_project_blueprint_revision_generation(
  uuid, uuid, uuid
) from public, anon;
grant execute on function public.record_project_blueprint_revision_generation(
  uuid, uuid, uuid
) to authenticated;

create or replace function public.approve_project_blueprint(
  p_project_id uuid,
  p_blueprint_id uuid,
  p_content_hash text
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
declare
  actor uuid := auth.uid();
  target public.project_blueprint_versions%rowtype;
  existing public.blueprint_approvals%rowtype;
  approval_id uuid;
begin
  if actor is null or public.current_app_role() <> 'business' then
    raise exception 'Authenticated business user required' using errcode = '42501';
  end if;
  if p_content_hash is null or p_content_hash !~ '^[0-9a-f]{64}$' then
    raise exception 'A valid blueprint content hash is required' using errcode = '22023';
  end if;
  select b.* into target
    from public.project_blueprint_versions b
    join public.projects p on p.id = b.project_id
   where b.id = p_blueprint_id and b.project_id = p_project_id
     and p.created_by = actor
   for update of b;
  if not found then
    raise exception 'Project blueprint not found' using errcode = 'P0002';
  end if;
  if target.content_hash <> p_content_hash then
    raise exception 'The supplied content hash does not match the stored blueprint'
      using errcode = '55000';
  end if;
  select * into existing
    from public.blueprint_approvals a
   where a.blueprint_id = target.id;
  if found then
    if existing.content_hash <> p_content_hash then
      raise exception 'This blueprint version was approved with a different hash'
        using errcode = '55000';
    end if;
    return jsonb_build_object(
      'approval_id', existing.id, 'blueprint_id', existing.blueprint_id,
      'content_hash', existing.content_hash, 'approved_by', existing.approved_by,
      'approved_at', existing.approved_at
    );
  end if;
  if not public.phase7_blueprint_source_is_current(target.id)
     or exists (
       select 1 from public.project_blueprint_versions newer
        where newer.project_id = p_project_id
          and newer.blueprint_version > target.blueprint_version
          and newer.generation_status = 'generated'
          and newer.validation_status = 'valid'
          and public.phase7_blueprint_source_is_current(newer.id)
     )
     or exists (
       select 1 from public.blueprint_revision_requests r
        where r.blueprint_id = target.id
     ) then
    raise exception 'The blueprint is stale, invalid, superseded, revision-requested, or its hash changed'
      using errcode = '55000';
  end if;

  insert into public.blueprint_approvals (
    project_id, blueprint_id, content_hash, approved_by
  ) values (
    p_project_id, target.id, p_content_hash, actor
  ) returning id into approval_id;
  insert into public.blueprint_lifecycle_events (
    project_id, blueprint_id, approval_id, event_type, actor_id, details
  ) values (
    p_project_id, target.id, approval_id, 'approved', actor,
    jsonb_build_object('content_hash', p_content_hash)
  );
  return jsonb_build_object(
    'approval_id', approval_id, 'blueprint_id', target.id,
    'content_hash', p_content_hash, 'approved_by', actor,
    'approved_at', (
      select a.approved_at from public.blueprint_approvals a where a.id = approval_id
    )
  );
end;
$function$;

revoke all on function public.approve_project_blueprint(uuid, uuid, text)
  from public, anon;
grant execute on function public.approve_project_blueprint(uuid, uuid, text)
  to authenticated;

create or replace function public.publish_approved_project_blueprint(
  p_project_id uuid,
  p_blueprint_id uuid,
  p_approval_id uuid,
  p_content_hash text
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
declare
  actor uuid := auth.uid();
  approval public.blueprint_approvals%rowtype;
  target public.project_blueprint_versions%rowtype;
  existing public.blueprint_publications%rowtype;
  publication_id uuid;
begin
  if actor is null or public.current_app_role() <> 'business' then
    raise exception 'Authenticated business user required' using errcode = '42501';
  end if;
  select a.* into approval
    from public.blueprint_approvals a
    join public.projects p on p.id = a.project_id
   where a.id = p_approval_id
     and a.project_id = p_project_id
     and a.blueprint_id = p_blueprint_id
     and a.content_hash = p_content_hash
     and p.created_by = actor
   for update of a;
  if not found then
    raise exception 'Exact blueprint approval not found' using errcode = '55000';
  end if;
  select * into target
    from public.project_blueprint_versions b
   where b.id = p_blueprint_id and b.project_id = p_project_id
   for update;
  if not found or target.content_hash <> approval.content_hash then
    raise exception 'The approved blueprint hash no longer matches'
      using errcode = '55000';
  end if;
  select * into existing
    from public.blueprint_publications p
   where p.approval_id = approval.id;
  if found then
    return jsonb_build_object(
      'publication_id', existing.id, 'blueprint_id', existing.blueprint_id,
      'approval_id', existing.approval_id, 'content_hash', existing.content_hash,
      'published_by', existing.published_by, 'published_at', existing.published_at
    );
  end if;
  if not public.phase7_blueprint_source_is_current(target.id)
     or exists (
       select 1 from public.project_blueprint_versions newer
        where newer.project_id = p_project_id
          and newer.blueprint_version > target.blueprint_version
          and newer.generation_status = 'generated'
          and newer.validation_status = 'valid'
          and public.phase7_blueprint_source_is_current(newer.id)
     ) then
    raise exception 'The approved blueprint hash or source freshness no longer matches'
      using errcode = '55000';
  end if;

  insert into public.blueprint_publications (
    project_id, blueprint_id, approval_id, content_hash, published_by
  ) values (
    p_project_id, p_blueprint_id, approval.id, approval.content_hash, actor
  ) returning id into publication_id;
  insert into public.blueprint_lifecycle_events (
    project_id, blueprint_id, approval_id, publication_id,
    event_type, actor_id, details
  ) values (
    p_project_id, target.id, approval.id, publication_id, 'published', actor,
    jsonb_build_object('content_hash', approval.content_hash)
  );
  return jsonb_build_object(
    'publication_id', publication_id, 'blueprint_id', target.id,
    'approval_id', approval.id, 'content_hash', approval.content_hash,
    'published_by', actor,
    'published_at', (
      select p.published_at from public.blueprint_publications p
       where p.id = publication_id
    )
  );
end;
$function$;

revoke all on function public.publish_approved_project_blueprint(
  uuid, uuid, uuid, text
) from public, anon;
grant execute on function public.publish_approved_project_blueprint(
  uuid, uuid, uuid, text
) to authenticated;

create or replace function public.get_current_published_project_blueprint(
  p_project_id uuid
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
declare
  published public.blueprint_publications%rowtype;
  result jsonb;
begin
  if auth.uid() is null or public.current_app_role() <> 'learner' then
    raise exception 'Authenticated learner account required' using errcode = '42501';
  end if;
  select publication.* into published
    from public.blueprint_publications publication
    join public.blueprint_approvals approval
      on approval.id = publication.approval_id
     and approval.blueprint_id = publication.blueprint_id
     and approval.content_hash = publication.content_hash
    join public.project_blueprint_versions blueprint
      on blueprint.id = publication.blueprint_id
     and blueprint.project_id = publication.project_id
     and blueprint.content_hash = publication.content_hash
    join public.projects project on project.id = publication.project_id
   where publication.project_id = p_project_id
      and project.status <> 'archived'
     and public.phase7_blueprint_source_is_current(blueprint.id)
   order by publication.published_at desc, publication.id desc
   limit 1;
  if not found then
    raise exception 'Published blueprint not found for an available project'
      using errcode = 'P0002';
  end if;
  select jsonb_build_object(
    'id', b.id,
    'project_id', b.project_id,
    'blueprint_version', b.blueprint_version,
    'schema_version', b.schema_version,
    'content_hash', b.content_hash,
    'content', b.content,
    'source_plan_id', b.source_plan_id,
    'source_plan_version', b.source_plan_version,
    'approved_at', a.approved_at,
    'published_at', published.published_at
  ) into result
    from public.project_blueprint_versions b
    join public.blueprint_approvals a on a.id = published.approval_id
   where b.id = published.blueprint_id
     and b.project_id = published.project_id
     and b.content_hash = published.content_hash;
  return result;
end;
$function$;

revoke all on function public.get_current_published_project_blueprint(uuid)
  from public, anon;
grant execute on function public.get_current_published_project_blueprint(uuid)
  to authenticated;
