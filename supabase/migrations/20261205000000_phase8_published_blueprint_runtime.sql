-- Phase 8: connect immutable Phase 6/7 blueprint versions to learner releases.

alter table public.project_releases
  alter column blueprint_id drop not null,
  add column source_blueprint_version_id uuid,
  add column source_publication_id uuid,
  add column source_content_hash text;

alter table public.project_releases
  add constraint project_releases_source_blueprint_fk
    foreign key (source_blueprint_version_id) references public.project_blueprint_versions(id) on delete restrict,
  add constraint project_releases_source_publication_fk
    foreign key (source_publication_id) references public.blueprint_publications(id) on delete restrict,
  add constraint project_releases_source_content_hash_check
    check (source_content_hash is null or source_content_hash ~ '^[0-9a-f]{64}$'),
  add constraint project_releases_blueprint_source_shape_check
    check (
      (blueprint_id is not null and source_blueprint_version_id is null and source_publication_id is null)
      or
      (blueprint_id is null and source_blueprint_version_id is not null
       and source_publication_id is not null and source_content_hash is not null)
    );

create unique index project_releases_source_blueprint_uidx
  on public.project_releases(source_blueprint_version_id)
  where source_blueprint_version_id is not null;

alter table public.modules
  add column source_blueprint_version_id uuid,
  add column source_blueprint_module_id uuid,
  add column source_requirement_ids jsonb not null default '[]'::jsonb
    check (jsonb_typeof(source_requirement_ids) = 'array'),
  add column expected_outputs jsonb not null default '[]'::jsonb
    check (jsonb_typeof(expected_outputs) = 'array');

alter table public.modules
  add constraint modules_source_blueprint_fk
    foreign key (source_blueprint_version_id) references public.project_blueprint_versions(id) on delete restrict;

create unique index modules_release_source_uidx
  on public.modules(release_id, source_blueprint_module_id)
  where release_id is not null and source_blueprint_module_id is not null;
create unique index modules_id_release_uidx on public.modules(id, release_id);

alter table public.tasks
  add column source_blueprint_version_id uuid,
  add column source_blueprint_task_id uuid,
  add column source_requirement_ids jsonb not null default '[]'::jsonb
    check (jsonb_typeof(source_requirement_ids) = 'array'),
  add column required_skills jsonb not null default '[]'::jsonb
    check (jsonb_typeof(required_skills) = 'array'),
  add column required_technologies jsonb not null default '[]'::jsonb
    check (jsonb_typeof(required_technologies) = 'array'),
  add column required_tools jsonb not null default '[]'::jsonb
    check (jsonb_typeof(required_tools) = 'array'),
  add column source_task_status text,
  add column source_complexity text;

alter table public.tasks
  add constraint tasks_source_blueprint_fk
    foreign key (source_blueprint_version_id) references public.project_blueprint_versions(id) on delete restrict;

create unique index tasks_release_source_uidx
  on public.tasks(release_id, source_blueprint_task_id)
  where release_id is not null and source_blueprint_task_id is not null;
create unique index tasks_id_release_uidx on public.tasks(id, release_id);

create table public.task_dependencies (
  id uuid primary key default gen_random_uuid(),
  release_id uuid not null references public.project_releases(id) on delete restrict,
  task_id uuid not null,
  prerequisite_task_id uuid not null,
  source_blueprint_dependency_id text not null,
  dependency_type text not null check (dependency_type in ('finish_to_start', 'start_to_start')),
  created_at timestamptz not null default timezone('utc', now()),
  constraint task_dependencies_task_release_fk
    foreign key (task_id, release_id) references public.tasks(id, release_id) on delete restrict,
  constraint task_dependencies_prerequisite_release_fk
    foreign key (prerequisite_task_id, release_id) references public.tasks(id, release_id) on delete restrict,
  constraint task_dependencies_not_self check (task_id <> prerequisite_task_id),
  constraint task_dependencies_source_unique unique (release_id, source_blueprint_dependency_id)
);

create table public.project_release_deliverables (
  id uuid primary key default gen_random_uuid(),
  release_id uuid not null references public.project_releases(id) on delete restrict,
  source_blueprint_deliverable_id uuid not null,
  description text not null,
  format_type text,
  requirement_ids jsonb not null default '[]'::jsonb check (jsonb_typeof(requirement_ids) = 'array'),
  source_task_ids jsonb not null default '[]'::jsonb check (jsonb_typeof(source_task_ids) = 'array'),
  created_at timestamptz not null default timezone('utc', now()),
  constraint project_release_deliverables_source_unique unique (release_id, source_blueprint_deliverable_id),
  constraint project_release_deliverables_id_release_unique unique (id, release_id)
);

create table public.project_release_deliverable_tasks (
  release_id uuid not null references public.project_releases(id) on delete restrict,
  deliverable_id uuid not null,
  task_id uuid not null,
  primary key (release_id, deliverable_id, task_id),
  constraint project_release_deliverable_tasks_task_fk
    foreign key (task_id, release_id) references public.tasks(id, release_id) on delete restrict,
  constraint project_release_deliverable_tasks_deliverable_fk
    foreign key (deliverable_id, release_id)
    references public.project_release_deliverables(id, release_id) on delete restrict
);

create table public.project_release_acceptance_criteria (
  id uuid primary key default gen_random_uuid(),
  release_id uuid not null references public.project_releases(id) on delete restrict,
  source_blueprint_criterion_id uuid not null,
  task_id uuid,
  deliverable_id uuid,
  description text not null,
  validation_metadata jsonb not null default '{}'::jsonb check (jsonb_typeof(validation_metadata) = 'object'),
  created_at timestamptz not null default timezone('utc', now()),
  constraint project_release_acceptance_criteria_source_unique unique (release_id, source_blueprint_criterion_id),
  constraint project_release_acceptance_criteria_task_fk
    foreign key (task_id, release_id) references public.tasks(id, release_id) on delete restrict,
  constraint project_release_acceptance_criteria_deliverable_fk
    foreign key (deliverable_id, release_id)
    references public.project_release_deliverables(id, release_id) on delete restrict
);

create table public.project_release_resources (
  id uuid primary key default gen_random_uuid(),
  release_id uuid not null references public.project_releases(id) on delete restrict,
  resource_kind text not null check (resource_kind in ('client_provided', 'optional_dataset')),
  source_reference text,
  resource_snapshot jsonb not null check (jsonb_typeof(resource_snapshot) = 'object'),
  created_at timestamptz not null default timezone('utc', now()),
  constraint project_release_resources_snapshot_unique unique (release_id, resource_kind, source_reference)
);

alter table public.simulations
  add column release_id uuid references public.project_releases(id) on delete restrict;
create index simulations_learner_project_release_idx
  on public.simulations(learner_id, project_id, release_id);

create index task_dependencies_release_idx on public.task_dependencies(release_id);
create index project_release_deliverables_release_idx on public.project_release_deliverables(release_id);
create index project_release_acceptance_criteria_release_idx on public.project_release_acceptance_criteria(release_id);
create index project_release_resources_release_idx on public.project_release_resources(release_id);

alter table public.task_dependencies enable row level security;
alter table public.project_release_deliverables enable row level security;
alter table public.project_release_deliverable_tasks enable row level security;
alter table public.project_release_acceptance_criteria enable row level security;
alter table public.project_release_resources enable row level security;
alter table public.project_releases enable row level security;

create or replace function public.can_view_runtime_release(target_release_id uuid)
returns boolean
language sql
stable
security definer
set search_path = pg_catalog, public
as $function$
  select exists (
    select 1
      from public.project_releases r
      join public.projects p on p.id = r.project_id
     where r.id = target_release_id
       and (
         public.current_app_role() = 'admin'
         or (public.current_app_role() = 'business' and p.created_by = auth.uid())
         or (
           public.current_app_role() = 'learner'
           and p.status = 'active'
           and (
             (
               p.published_release_id = r.id
               and (
                 r.source_blueprint_version_id is null
                 or public.phase7_blueprint_source_is_current(r.source_blueprint_version_id)
               )
             )
             or exists (
               select 1 from public.simulations s
                where s.learner_id = auth.uid()
                  and s.project_id = r.project_id
                  and s.release_id = r.id
                  and s.status in ('active', 'paused')
             )
           )
         )
       )
  );
$function$;
revoke all on function public.can_view_runtime_release(uuid) from public, anon;
grant execute on function public.can_view_runtime_release(uuid) to authenticated;

revoke all on table public.project_releases from public, anon, authenticated, service_role;
grant select, insert, update on table public.project_releases to authenticated;
create policy project_releases_select_allowed
on public.project_releases for select to authenticated
using (public.can_view_runtime_release(id));
create policy project_releases_insert_legacy_materialized
on public.project_releases for insert to authenticated
with check (
  public.can_manage_project(project_id)
  and source_blueprint_version_id is null
  and source_publication_id is null
  and status = 'materialized'
  and exists (
    select 1 from public.project_blueprints b
    where b.id = blueprint_id and b.project_id = project_releases.project_id and b.status = 'approved'
  )
);
create policy project_releases_update_legacy
on public.project_releases for update to authenticated
using (public.can_manage_project(project_id) and source_blueprint_version_id is null)
with check (
  public.can_manage_project(project_id)
  and source_blueprint_version_id is null
  and source_publication_id is null
);

create or replace function public.guard_project_release_mutation()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $function$
begin
  if tg_op = 'DELETE' then
    raise exception 'Runtime releases are historical records and cannot be deleted'
      using errcode = '55000';
  end if;
  if new.id is distinct from old.id
     or new.project_id is distinct from old.project_id
     or new.blueprint_id is distinct from old.blueprint_id
     or new.source_blueprint_version_id is distinct from old.source_blueprint_version_id
     or new.source_publication_id is distinct from old.source_publication_id
     or new.source_content_hash is distinct from old.source_content_hash
     or new.created_at is distinct from old.created_at then
    raise exception 'Runtime release provenance is immutable'
      using errcode = '55000';
  end if;
  if not (
    (old.status = new.status)
    or (old.status = 'materialized' and new.status in ('published', 'abandoned'))
    or (old.status = 'published' and new.status = 'superseded')
  ) then
    raise exception 'Invalid runtime release lifecycle transition'
      using errcode = '55000';
  end if;
  return new;
end;
$function$;
create trigger project_releases_guard_mutation
before update or delete on public.project_releases
for each row execute function public.guard_project_release_mutation();

create or replace function public.guard_published_runtime_definition()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $function$
declare
  target_release_id uuid;
begin
  target_release_id := case when tg_op = 'DELETE' then old.release_id else new.release_id end;
  if target_release_id is not null and exists (
    select 1 from public.project_releases r
     where r.id = target_release_id and r.status in ('published', 'superseded')
  ) then
    raise exception 'Published runtime definitions are immutable'
      using errcode = '55000';
  end if;
  if tg_op = 'DELETE' then return old; end if;
  return new;
end;
$function$;
create trigger modules_guard_published_release
before insert or update or delete on public.modules
for each row execute function public.guard_published_runtime_definition();
create trigger tasks_guard_published_release
before insert or update or delete on public.tasks
for each row execute function public.guard_published_runtime_definition();

drop policy if exists modules_select_allowed on public.modules;
create policy modules_select_allowed
on public.modules for select to authenticated
using (
  public.can_view_project(project_id)
  and (
    public.current_app_role() <> 'learner'
    or release_id is null
    or public.can_view_runtime_release(release_id)
  )
);
drop policy if exists tasks_select_allowed on public.tasks;
create policy tasks_select_allowed
on public.tasks for select to authenticated
using (
  public.can_view_project(project_id)
  and (
    public.current_app_role() <> 'learner'
    or release_id is null
    or public.can_view_runtime_release(release_id)
  )
);

create or replace function public.can_view_release_child(target_release_id uuid)
returns boolean
language sql
stable
security definer
set search_path = pg_catalog, public
as $function$
  select public.can_view_runtime_release(target_release_id);
$function$;
revoke all on function public.can_view_release_child(uuid) from public, anon;
grant execute on function public.can_view_release_child(uuid) to authenticated;

revoke all on table public.task_dependencies, public.project_release_deliverables,
  public.project_release_deliverable_tasks, public.project_release_acceptance_criteria,
  public.project_release_resources from public, anon, authenticated, service_role;
grant select on table public.task_dependencies, public.project_release_deliverables,
  public.project_release_deliverable_tasks, public.project_release_acceptance_criteria,
  public.project_release_resources to authenticated;

create policy task_dependencies_visible_release
on public.task_dependencies for select to authenticated
using (public.can_view_release_child(release_id));
create policy project_release_deliverables_visible_release
on public.project_release_deliverables for select to authenticated
using (public.can_view_release_child(release_id));
create policy project_release_deliverable_tasks_visible_release
on public.project_release_deliverable_tasks for select to authenticated
using (public.can_view_release_child(release_id));
create policy project_release_acceptance_criteria_visible_release
on public.project_release_acceptance_criteria for select to authenticated
using (public.can_view_release_child(release_id));
create policy project_release_resources_visible_release
on public.project_release_resources for select to authenticated
using (public.can_view_release_child(release_id));

create or replace function public.materialize_published_project_blueprint(
  p_project_id uuid,
  p_blueprint_id uuid
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
declare
  actor uuid := auth.uid();
  target public.project_blueprint_versions%rowtype;
  publication public.blueprint_publications%rowtype;
  approval public.blueprint_approvals%rowtype;
  project_row public.projects%rowtype;
  release_row public.project_releases%rowtype;
  module_item jsonb;
  task_item jsonb;
  dependency_item jsonb;
  deliverable_item jsonb;
  criterion_item jsonb;
  resource_item jsonb;
  module_runtime_id uuid;
  task_runtime_id uuid;
  prerequisite_runtime_id uuid;
  deliverable_runtime_id uuid;
  skill_name text;
  module_slug text;
  skill_slug text;
  mapped_task_ids jsonb := '{}'::jsonb;
  mapped_deliverable_ids jsonb := '{}'::jsonb;
  dependency_key text;
  previous_release_id uuid;
begin
  if actor is null or public.current_app_role() <> 'business' then
    raise exception 'Authenticated business user required' using errcode = '42501';
  end if;

  select * into project_row from public.projects
   where id = p_project_id and created_by = actor and status in ('draft', 'active')
   for update;
  if not found then
    raise exception 'Owned project not found or unavailable' using errcode = 'P0002';
  end if;

  select b.* into target
    from public.project_blueprint_versions b
   where b.id = p_blueprint_id and b.project_id = p_project_id
   for update;
  if not found or target.lifecycle_status <> 'valid'
     or target.generation_status <> 'generated'
     or target.validation_status <> 'valid'
     or target.schema_version <> 'project_blueprint_v1'
     or target.content_hash is null then
    raise exception 'Blueprint is invalid, stale, or not fully generated' using errcode = '55000';
  end if;

  select p.* into publication
    from public.blueprint_publications p
    join public.blueprint_approvals a
      on a.id = p.approval_id and a.project_id = p.project_id
     and a.blueprint_id = p.blueprint_id and a.content_hash = p.content_hash
   where p.project_id = p_project_id and p.blueprint_id = p_blueprint_id
     and p.content_hash = target.content_hash
   for update of p;
  if not found then
    raise exception 'Exact blueprint approval and publication are required' using errcode = '55000';
  end if;

  select * into approval from public.blueprint_approvals
   where id = publication.approval_id and project_id = p_project_id
     and blueprint_id = p_blueprint_id and content_hash = target.content_hash;
  if not found or publication.content_hash <> approval.content_hash
     or publication.blueprint_id <> approval.blueprint_id then
    raise exception 'Approval and publication do not attest the same blueprint version and hash' using errcode = '55000';
  end if;
  if not public.phase7_blueprint_source_is_current(target.id) then
    raise exception 'The blueprint source plan is stale or no longer eligible' using errcode = '55000';
  end if;
  if exists (
    select 1
      from public.blueprint_publications newer_publication
      join public.project_blueprint_versions newer
        on newer.id = newer_publication.blueprint_id
       and newer.project_id = newer_publication.project_id
       and newer.content_hash = newer_publication.content_hash
     where newer_publication.project_id = p_project_id
       and (newer_publication.published_at, newer_publication.id) > (publication.published_at, publication.id)
       and newer.lifecycle_status = 'valid'
       and newer.generation_status = 'generated'
       and newer.validation_status = 'valid'
       and public.phase7_blueprint_source_is_current(newer.id)
  ) then
    raise exception 'A newer eligible blueprint version has already been published' using errcode = '55000';
  end if;

  if jsonb_typeof(target.content->'modules') <> 'array'
     or jsonb_array_length(target.content->'modules') = 0
     or jsonb_typeof(target.content->'tasks') <> 'array'
     or jsonb_array_length(target.content->'tasks') = 0
     or jsonb_typeof(target.content->'dependencies') <> 'array'
     or jsonb_typeof(target.content->'deliverables') <> 'array'
     or jsonb_typeof(target.content->'acceptance_criteria') <> 'array' then
    raise exception 'Blueprint does not contain all runtime-mappable sections' using errcode = '22023';
  end if;
  if exists (
    select 1 from jsonb_array_elements(target.content->'tasks') t
     where nullif(t->>'module_id', '') is null
  ) then
    raise exception 'Every runtime task must reference a blueprint module' using errcode = '22023';
  end if;

  select * into release_row from public.project_releases
   where project_id = p_project_id and source_blueprint_version_id = target.id
   for update;
  if found then
    if release_row.source_publication_id <> publication.id
       or release_row.source_content_hash <> target.content_hash then
      raise exception 'Existing release provenance does not match the publication' using errcode = '55000';
    end if;
    if release_row.status <> 'published' or project_row.published_release_id <> release_row.id then
      raise exception 'This blueprint version already has a historical release' using errcode = '55000';
    end if;
    return jsonb_build_object(
      'status', 'already_materialized', 'release_id', release_row.id,
      'blueprint_id', target.id, 'blueprint_version', target.blueprint_version,
      'content_hash', target.content_hash
    );
  end if;

  previous_release_id := project_row.published_release_id;
  insert into public.project_releases (
    project_id, blueprint_id, source_blueprint_version_id, source_publication_id,
    source_content_hash, status, published_at
  ) values (
    p_project_id, null, target.id, publication.id, target.content_hash,
    'materialized', null
  ) returning * into release_row;

  for module_item in select value from jsonb_array_elements(target.content->'modules') loop
    module_slug := lower(regexp_replace(trim(module_item->>'name'), '[^a-zA-Z0-9]+', '-', 'g'));
    if module_slug = '' then
      raise exception 'Blueprint module has an invalid runtime name' using errcode = '22023';
    end if;
    insert into public.modules (
      project_id, release_id, name, slug, description, position, status,
      source_blueprint_version_id, source_blueprint_module_id,
      source_requirement_ids, expected_outputs
    ) values (
      p_project_id, release_row.id, module_item->>'name', module_slug,
      concat_ws(E'\n\n', nullif(module_item->>'description', ''), nullif(module_item->>'objective', '')),
      (module_item->>'position')::integer, 'active', target.id,
      (module_item->>'id')::uuid,
      coalesce(module_item->'requirement_ids', '[]'::jsonb),
      coalesce(module_item->'expected_outputs', '[]'::jsonb)
    ) returning id into module_runtime_id;

    for skill_name in
      select min(skills.skill_name)
        from jsonb_array_elements(target.content->'tasks') t
        cross join lateral jsonb_array_elements_text(coalesce(t->'required_skills', '[]'::jsonb)) as skills(skill_name)
       where t->>'module_id' = module_item->>'id'
       group by lower(regexp_replace(trim(skills.skill_name), '[^a-zA-Z0-9]+', '-', 'g'))
    loop
      skill_slug := lower(regexp_replace(trim(skill_name), '[^a-zA-Z0-9]+', '-', 'g'));
      if skill_slug = '' then
        raise exception 'Blueprint required skill has an invalid runtime name' using errcode = '22023';
      end if;
      insert into public.competencies (module_id, name, slug, description, position, status)
      values (module_runtime_id, skill_name, skill_slug, skill_name, 0, 'active');
    end loop;
  end loop;

  for task_item in select value from jsonb_array_elements(target.content->'tasks') loop
    select id into module_runtime_id from public.modules
     where release_id = release_row.id
       and source_blueprint_module_id = (task_item->>'module_id')::uuid;
    if not found then
      raise exception 'Blueprint task references an unknown module' using errcode = '22023';
    end if;
    insert into public.tasks (
      project_id, release_id, module_id, title, description, instructions,
      task_type, difficulty, expected_outcome, reference_solution, position, status,
      source_blueprint_version_id, source_blueprint_task_id, source_requirement_ids,
      required_skills, required_technologies, required_tools, source_task_status, source_complexity
    ) values (
      p_project_id, release_row.id, module_runtime_id, task_item->>'title',
      task_item->>'description', task_item->>'objective', task_item->>'task_type',
      case task_item->>'complexity'
        when 'low' then 'beginner' when 'medium' then 'intermediate'
        when 'high' then 'advanced' else 'beginner' end,
      task_item->>'expected_output',
      jsonb_build_object(
        'blueprint_task_key', task_item->>'id',
        'phase8_source', jsonb_build_object(
          'blueprint_version_id', target.id,
          'plan_task_id', task_item->>'id',
          'requirement_ids', coalesce(task_item->'requirement_ids', '[]'::jsonb),
          'status', task_item->>'status',
          'supporting_justification', task_item->'supporting_justification'
        )
      ),
      (task_item->>'position')::integer, 'active', target.id,
      (task_item->>'id')::uuid, coalesce(task_item->'requirement_ids', '[]'::jsonb),
      coalesce(task_item->'required_skills', '[]'::jsonb),
      coalesce(task_item->'technologies', '[]'::jsonb),
      coalesce(task_item->'tools', '[]'::jsonb),
      task_item->>'status', task_item->>'complexity'
    ) returning id into task_runtime_id;
    mapped_task_ids := mapped_task_ids || jsonb_build_object(task_item->>'id', task_runtime_id);

    for skill_name in
      select distinct skills.skill_name
        from jsonb_array_elements_text(coalesce(task_item->'required_skills', '[]'::jsonb)) as skills(skill_name)
    loop
      skill_slug := lower(regexp_replace(trim(skill_name), '[^a-zA-Z0-9]+', '-', 'g'));
      insert into public.task_competencies (task_id, competency_id)
      select task_runtime_id, c.id
        from public.competencies c
        join public.modules m on m.id = c.module_id
       where m.release_id = release_row.id
         and m.source_blueprint_module_id = (task_item->>'module_id')::uuid
         and c.slug = skill_slug;
    end loop;
  end loop;

  for dependency_item in select value from jsonb_array_elements(target.content->'dependencies') loop
    dependency_key := (dependency_item->>'source_task_id') || ':' || (dependency_item->>'prerequisite_task_id');
    task_runtime_id := (mapped_task_ids->>(dependency_item->>'source_task_id'))::uuid;
    prerequisite_runtime_id := (mapped_task_ids->>(dependency_item->>'prerequisite_task_id'))::uuid;
    if task_runtime_id is null or prerequisite_runtime_id is null then
      raise exception 'Blueprint dependency references an unknown task' using errcode = '22023';
    end if;
    insert into public.task_dependencies (
      release_id, task_id, prerequisite_task_id, source_blueprint_dependency_id, dependency_type
    ) values (
      release_row.id, task_runtime_id, prerequisite_runtime_id, dependency_key,
      dependency_item->>'dependency_type'
    );
  end loop;

  for deliverable_item in select value from jsonb_array_elements(target.content->'deliverables') loop
    insert into public.project_release_deliverables (
      release_id, source_blueprint_deliverable_id, description, format_type,
      requirement_ids, source_task_ids
    ) values (
      release_row.id, (deliverable_item->>'id')::uuid, deliverable_item->>'description',
      deliverable_item->>'format_type', coalesce(deliverable_item->'requirement_ids', '[]'::jsonb),
      coalesce(deliverable_item->'task_ids', '[]'::jsonb)
    ) returning id into deliverable_runtime_id;
    mapped_deliverable_ids := mapped_deliverable_ids || jsonb_build_object(deliverable_item->>'id', deliverable_runtime_id);
    for dependency_key in
      select task_ids.task_id
        from jsonb_array_elements_text(coalesce(deliverable_item->'task_ids', '[]'::jsonb)) as task_ids(task_id)
    loop
      task_runtime_id := (mapped_task_ids->>dependency_key)::uuid;
      if task_runtime_id is null then
        raise exception 'Blueprint deliverable references an unknown task' using errcode = '22023';
      end if;
      insert into public.project_release_deliverable_tasks (release_id, deliverable_id, task_id)
      values (release_row.id, deliverable_runtime_id, task_runtime_id);
    end loop;
  end loop;

  for criterion_item in select value from jsonb_array_elements(target.content->'acceptance_criteria') loop
    task_runtime_id := case when nullif(criterion_item->>'task_id', '') is null
      then null else (mapped_task_ids->>(criterion_item->>'task_id'))::uuid end;
    deliverable_runtime_id := case when nullif(criterion_item->>'deliverable_id', '') is null
      then null else (mapped_deliverable_ids->>(criterion_item->>'deliverable_id'))::uuid end;
    if nullif(criterion_item->>'task_id', '') is not null and task_runtime_id is null then
      raise exception 'Acceptance criterion references an unknown task' using errcode = '22023';
    end if;
    if nullif(criterion_item->>'deliverable_id', '') is not null and deliverable_runtime_id is null then
      raise exception 'Acceptance criterion references an unknown deliverable' using errcode = '22023';
    end if;
    insert into public.project_release_acceptance_criteria (
      release_id, source_blueprint_criterion_id, task_id, deliverable_id,
      description, validation_metadata
    ) values (
      release_row.id, (criterion_item->>'id')::uuid, task_runtime_id,
      deliverable_runtime_id, criterion_item->>'description',
      coalesce(criterion_item->'validation_metadata', '{}'::jsonb)
    );
  end loop;

  for task_item in select value from jsonb_array_elements(target.content->'tasks') loop
    task_runtime_id := (mapped_task_ids->>(task_item->>'id'))::uuid;
    insert into public.rubrics (task_id, version, criteria, scoring_guidance, max_score, status)
    select task_runtime_id, 1,
      coalesce(jsonb_agg(jsonb_build_object(
        'name', c.description,
        'description', c.description,
        'what_should_be_checked', c.description,
        'evaluation_type', 'qualitative',
        'source_blueprint_criterion_id', c.source_blueprint_criterion_id,
        'validation_metadata', c.validation_metadata
      ) order by c.source_blueprint_criterion_id), '[]'::jsonb),
      null, 100, 'active'
      from public.project_release_acceptance_criteria c
     where c.release_id = release_row.id
       and (c.task_id = task_runtime_id or (c.task_id is null and c.deliverable_id in (
         select dt.deliverable_id from public.project_release_deliverable_tasks dt
          where dt.release_id = release_row.id and dt.task_id = task_runtime_id
       )));
  end loop;

  for resource_item in select value from jsonb_array_elements(
    coalesce(target.content#>'{resources,client_provided}', '[]'::jsonb)
  ) loop
    insert into public.project_release_resources (
      release_id, resource_kind, source_reference, resource_snapshot
    ) values (
      release_row.id, 'client_provided', resource_item->>'id', resource_item
    );
  end loop;
  for resource_item in select value from jsonb_array_elements(
    coalesce(target.content#>'{resources,optional_datasets}', '[]'::jsonb)
  ) loop
    insert into public.project_release_resources (
      release_id, resource_kind, source_reference, resource_snapshot
    ) values (
      release_row.id, 'optional_dataset', resource_item->>'id', resource_item
    );
  end loop;

  if not exists (
    select 1 from public.tasks where release_id = release_row.id and status = 'active'
  ) then
    raise exception 'Blueprint release has no executable tasks' using errcode = '22023';
  end if;

  if previous_release_id is not null then
    update public.project_releases
       set status = 'superseded'
     where id = previous_release_id and project_id = p_project_id and status = 'published';
  end if;
  update public.project_releases
     set status = 'published', published_at = timezone('utc', now())
   where id = release_row.id and project_id = p_project_id;
  update public.projects
     set status = 'active', published_release_id = release_row.id
   where id = p_project_id;

  return jsonb_build_object(
    'status', 'materialized', 'release_id', release_row.id,
    'blueprint_id', target.id, 'blueprint_version', target.blueprint_version,
    'content_hash', target.content_hash,
    'modules_created', jsonb_array_length(target.content->'modules'),
    'tasks_created', jsonb_array_length(target.content->'tasks')
  );
end;
$function$;

revoke all on function public.materialize_published_project_blueprint(uuid, uuid)
  from public, anon;
grant execute on function public.materialize_published_project_blueprint(uuid, uuid)
  to authenticated;

create or replace function public.get_current_published_project_blueprint(p_project_id uuid)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
declare
  result jsonb;
begin
  if auth.uid() is null or public.current_app_role() <> 'learner' then
    raise exception 'Authenticated learner account required' using errcode = '42501';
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
    'published_at', p.published_at,
    'release_id', r.id
  ) into result
    from public.projects project
    join public.project_releases r
      on r.id = project.published_release_id
     and r.project_id = project.id
     and r.status = 'published'
    join public.blueprint_publications p
      on p.id = r.source_publication_id
     and p.project_id = r.project_id
     and p.blueprint_id = r.source_blueprint_version_id
     and p.content_hash = r.source_content_hash
    join public.blueprint_approvals a
      on a.id = p.approval_id
     and a.project_id = p.project_id
     and a.blueprint_id = p.blueprint_id
     and a.content_hash = p.content_hash
    join public.project_blueprint_versions b
      on b.id = p.blueprint_id
     and b.project_id = p.project_id
     and b.content_hash = p.content_hash
   where project.id = p_project_id
     and project.status = 'active'
     and public.phase7_blueprint_source_is_current(b.id);
  if not found then
    raise exception 'No current published runtime release is available' using errcode = 'P0002';
  end if;
  return result;
end;
$function$;

revoke all on function public.get_current_published_project_blueprint(uuid)
  from public, anon;
grant execute on function public.get_current_published_project_blueprint(uuid)
  to authenticated;

create or replace function public.list_learner_published_runtime_projects()
returns setof jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
begin
  if auth.uid() is null or public.current_app_role() <> 'learner' then
    raise exception 'Authenticated learner account required' using errcode = '42501';
  end if;
  return query
    select jsonb_build_object(
      'id', p.id,
      'name', p.name,
      'slug', p.slug,
      'release_id', r.id,
      'blueprint_id', b.id,
      'blueprint_version', b.blueprint_version,
      'schema_version', b.schema_version,
      'content_hash', b.content_hash,
      'content', b.content,
      'published_at', publication.published_at,
      'total_tasks', (
        select count(*) from public.tasks t
         where t.release_id = r.id and t.status = 'active'
      )
    )
      from public.projects p
      join public.project_releases r
        on r.id = p.published_release_id and r.project_id = p.id and r.status = 'published'
      join public.blueprint_publications publication
        on publication.id = r.source_publication_id
       and publication.project_id = r.project_id
       and publication.blueprint_id = r.source_blueprint_version_id
       and publication.content_hash = r.source_content_hash
      join public.blueprint_approvals approval
        on approval.id = publication.approval_id
       and approval.project_id = publication.project_id
       and approval.blueprint_id = publication.blueprint_id
       and approval.content_hash = publication.content_hash
      join public.project_blueprint_versions b
        on b.id = publication.blueprint_id
       and b.project_id = publication.project_id
       and b.content_hash = publication.content_hash
     where p.status = 'active'
       and b.lifecycle_status = 'valid'
       and b.generation_status = 'generated'
       and b.validation_status = 'valid'
       and public.phase7_blueprint_source_is_current(b.id)
     order by p.created_at desc;
  return query
    select jsonb_build_object(
      'id', p.id,
      'name', p.name,
      'slug', p.slug,
      'release_id', r.id,
      'blueprint_id', legacy.id,
      'blueprint_version', legacy.version,
      'schema_version', 'legacy_project_blueprint',
      'legacy_blueprint', legacy.blueprint_json,
      'published_at', r.published_at,
      'total_tasks', (
        select count(*) from public.tasks t
         where t.release_id = r.id and t.status = 'active'
      )
    )
      from public.projects p
      join public.project_releases r
        on r.id = p.published_release_id and r.project_id = p.id
       and r.status = 'published' and r.source_blueprint_version_id is null
      join public.project_blueprints legacy
        on legacy.id = r.blueprint_id and legacy.project_id = p.id
       and legacy.status = 'approved'
     where p.status = 'active'
     order by p.created_at desc;
end;
$function$;

revoke all on function public.list_learner_published_runtime_projects()
  from public, anon;
grant execute on function public.list_learner_published_runtime_projects()
  to authenticated;
