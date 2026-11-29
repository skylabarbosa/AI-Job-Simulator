begin;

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
         or (
           public.current_app_role() = 'business'
           and p.created_by = auth.uid()
         )
         or (
           public.current_app_role() = 'learner'
           and (
             (
               p.status = 'active'
               and p.published_release_id = r.id
               and (
                 r.source_blueprint_version_id is null
                 or public.phase7_blueprint_source_is_current(
                   r.source_blueprint_version_id
                 )
               )
             )
             or exists (
               select 1
                 from public.simulations s
                where s.learner_id = auth.uid()
                  and s.project_id = r.project_id
                  and s.release_id = r.id
             )
           )
         )
       )
  );
$function$;

revoke all on function public.can_view_runtime_release(uuid)
  from public, anon;
grant execute on function public.can_view_runtime_release(uuid)
  to authenticated;

revoke all on table public.project_releases
  from public, anon, authenticated, service_role;
grant select on table public.project_releases to authenticated;

drop policy if exists project_releases_select_allowed
  on public.project_releases;
drop policy if exists project_releases_insert_legacy_materialized
  on public.project_releases;
drop policy if exists project_releases_update_legacy
  on public.project_releases;
drop policy if exists project_releases_select_admin
  on public.project_releases;
drop policy if exists project_releases_select_business_owner
  on public.project_releases;
drop policy if exists project_releases_select_learner
  on public.project_releases;

create policy project_releases_select_admin
on public.project_releases for select to authenticated
using (public.current_app_role() = 'admin');

create policy project_releases_select_business_owner
on public.project_releases for select to authenticated
using (
  public.current_app_role() = 'business'
  and exists (
    select 1
      from public.projects p
     where p.id = project_id
       and p.created_by = auth.uid()
  )
);

create policy project_releases_select_learner
on public.project_releases for select to authenticated
using (
  public.current_app_role() = 'learner'
  and public.can_view_runtime_release(id)
);

create or replace function public.guard_project_published_release_pointer()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $function$
declare
  materializer_owner name;
begin
  if new.published_release_id is distinct from old.published_release_id then
    select role.rolname into materializer_owner
      from pg_catalog.pg_proc routine
      join pg_catalog.pg_roles role on role.oid = routine.proowner
     where routine.oid =
       'public.materialize_published_project_blueprint(uuid,uuid)'::regprocedure;

    if current_user is distinct from materializer_owner
       and current_user <> 'postgres' then
      raise exception 'Published release pointers may only be changed by the publication lifecycle'
        using errcode = '42501';
    end if;
  end if;
  return new;
end;
$function$;

drop trigger if exists projects_guard_published_release_pointer
  on public.projects;
create trigger projects_guard_published_release_pointer
before update of published_release_id on public.projects
for each row execute function public.guard_project_published_release_pointer();

revoke all on function public.materialize_approved_blueprint(uuid, uuid)
  from public, anon, authenticated, service_role;
revoke all on function public.publish_materialized_release(uuid, uuid)
  from public, anon, authenticated, service_role;

drop policy if exists modules_select_allowed on public.modules;
create policy modules_select_allowed
on public.modules for select to authenticated
using (
  public.can_view_project(project_id)
  and (
    public.current_app_role() <> 'learner'
    or (
      release_id is not null
      and public.can_view_runtime_release(release_id)
    )
  )
);

drop policy if exists tasks_select_allowed on public.tasks;
create policy tasks_select_allowed
on public.tasks for select to authenticated
using (
  public.can_view_project(project_id)
  and (
    public.current_app_role() <> 'learner'
    or (
      release_id is not null
      and public.can_view_runtime_release(release_id)
    )
  )
);

drop policy if exists competencies_select_allowed on public.competencies;
create policy competencies_select_allowed
on public.competencies for select to authenticated
using (exists (
  select 1
    from public.modules m
   where m.id = module_id
     and public.can_view_project(m.project_id)
     and (
       public.current_app_role() <> 'learner'
       or (
         m.release_id is not null
         and public.can_view_runtime_release(m.release_id)
       )
     )
));

drop policy if exists concepts_select_allowed on public.concepts;
create policy concepts_select_allowed
on public.concepts for select to authenticated
using (exists (
  select 1
    from public.competencies c
    join public.modules m on m.id = c.module_id
   where c.id = competency_id
     and public.can_view_project(m.project_id)
     and (
       public.current_app_role() <> 'learner'
       or (
         m.release_id is not null
         and public.can_view_runtime_release(m.release_id)
       )
     )
));

drop policy if exists task_competencies_select_allowed
  on public.task_competencies;
drop policy if exists task_competencies_manage_owner_or_admin
  on public.task_competencies;
create policy task_competencies_select_allowed
on public.task_competencies for select to authenticated
using (exists (
  select 1
    from public.tasks t
   where t.id = task_id
     and public.can_view_project(t.project_id)
     and (
       public.current_app_role() <> 'learner'
       or (
         t.release_id is not null
         and public.can_view_runtime_release(t.release_id)
       )
     )
));

drop policy if exists task_concepts_select_allowed on public.task_concepts;
drop policy if exists task_concepts_manage_owner_or_admin on public.task_concepts;
create policy task_concepts_select_allowed
on public.task_concepts for select to authenticated
using (exists (
  select 1
    from public.tasks t
   where t.id = task_id
     and public.can_view_project(t.project_id)
     and (
       public.current_app_role() <> 'learner'
       or (
         t.release_id is not null
         and public.can_view_runtime_release(t.release_id)
       )
     )
));

drop policy if exists rubrics_select_allowed on public.rubrics;
drop policy if exists rubrics_manage_owner_or_admin on public.rubrics;
create policy rubrics_select_allowed
on public.rubrics for select to authenticated
using (exists (
  select 1
    from public.tasks t
   where t.id = task_id
     and public.can_view_project(t.project_id)
     and (
       public.current_app_role() <> 'learner'
       or (
         t.release_id is not null
         and public.can_view_runtime_release(t.release_id)
       )
     )
));

revoke all on table public.modules, public.tasks, public.competencies,
  public.concepts, public.task_competencies, public.task_concepts, public.rubrics
  from public, anon, authenticated;
grant select on table public.modules, public.tasks, public.competencies,
  public.concepts, public.task_competencies, public.task_concepts, public.rubrics
  to authenticated;

drop policy if exists task_dependencies_visible_release
  on public.task_dependencies;
create policy task_dependencies_visible_release
on public.task_dependencies for select to authenticated
using (public.can_view_runtime_release(release_id));

drop policy if exists project_release_deliverables_visible_release
  on public.project_release_deliverables;
create policy project_release_deliverables_visible_release
on public.project_release_deliverables for select to authenticated
using (public.can_view_runtime_release(release_id));

drop policy if exists project_release_deliverable_tasks_visible_release
  on public.project_release_deliverable_tasks;
create policy project_release_deliverable_tasks_visible_release
on public.project_release_deliverable_tasks for select to authenticated
using (public.can_view_runtime_release(release_id));

drop policy if exists project_release_acceptance_criteria_visible_release
  on public.project_release_acceptance_criteria;
create policy project_release_acceptance_criteria_visible_release
on public.project_release_acceptance_criteria for select to authenticated
using (public.can_view_runtime_release(release_id));

drop policy if exists project_release_resources_visible_release
  on public.project_release_resources;
create policy project_release_resources_visible_release
on public.project_release_resources for select to authenticated
using (public.can_view_runtime_release(release_id));

revoke insert, update, delete on table public.project_manager_messages
  from public, anon, authenticated, service_role;
grant select on table public.project_manager_messages to authenticated;
drop policy if exists project_manager_messages_insert_learner
  on public.project_manager_messages;

drop function if exists public.save_project_manager_exchange(
  uuid, uuid, uuid, text, text, jsonb
);

create or replace function public.save_project_manager_exchange(
  p_conversation_id uuid,
  p_project_id uuid,
  p_release_id uuid,
  p_learner_id uuid,
  p_user_content text,
  p_assistant_content text,
  p_assistant_metadata jsonb
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
declare
  assistant_message public.project_manager_messages%rowtype;
begin
  if coalesce(auth.role(), '') <> 'service_role' then
    raise exception 'Trusted service-role execution is required'
      using errcode = '42501';
  end if;

  if p_learner_id is null
     or not exists (
       select 1
         from public.users u
        where u.id = p_learner_id
          and u.role = 'learner'
     ) then
    raise exception 'Project Manager learner is invalid'
      using errcode = '42501';
  end if;

  if length(btrim(coalesce(p_user_content, ''))) = 0
     or length(p_user_content) > 4000
     or length(btrim(coalesce(p_assistant_content, ''))) = 0
     or length(p_assistant_content) > 4000
     or p_assistant_metadata is null
     or jsonb_typeof(p_assistant_metadata) <> 'object' then
    raise exception 'Project Manager exchange content is invalid'
      using errcode = '22023';
  end if;

  if not exists (
    select 1
      from public.project_manager_conversations c
      join public.projects p on p.id = c.project_id
      join public.project_releases r
        on r.id = p_release_id
       and r.project_id = p.id
       and r.status = 'published'
     where c.id = p_conversation_id
       and c.project_id = p_project_id
       and c.learner_id = p_learner_id
       and p.id = p_project_id
       and p.status = 'active'
       and p.published_release_id = p_release_id
       and (
         r.source_blueprint_version_id is null
         or (
           public.phase7_blueprint_source_is_current(
             r.source_blueprint_version_id
           )
           and exists (
             select 1
               from public.blueprint_publications publication
               join public.blueprint_approvals approval
                 on approval.id = publication.approval_id
                and approval.project_id = publication.project_id
                and approval.blueprint_id = publication.blueprint_id
                and approval.content_hash = publication.content_hash
              where publication.id = r.source_publication_id
                and publication.project_id = r.project_id
                and publication.blueprint_id = r.source_blueprint_version_id
                and publication.content_hash = r.source_content_hash
           )
         )
       )
  ) then
    raise exception 'Project Manager conversation, learner, project, or release is not available'
      using errcode = 'P0002';
  end if;

  insert into public.project_manager_messages (
    conversation_id, learner_id, sender_id, sender_role, content, created_at
  ) values (
    p_conversation_id, p_learner_id, p_learner_id, 'learner',
    p_user_content, clock_timestamp()
  );

  insert into public.project_manager_messages (
    conversation_id, learner_id, sender_id, sender_role, content, metadata, created_at
  ) values (
    p_conversation_id, p_learner_id, p_learner_id, 'assistant',
    p_assistant_content, p_assistant_metadata, clock_timestamp()
  )
  returning * into assistant_message;

  return to_jsonb(assistant_message);
end;
$function$;

revoke all on function public.save_project_manager_exchange(
  uuid, uuid, uuid, uuid, text, text, jsonb
) from public, anon, authenticated, service_role;
grant execute on function public.save_project_manager_exchange(
  uuid, uuid, uuid, uuid, text, text, jsonb
) to service_role;

commit;
