-- Phase 1: learner-facing simulated client agent conversation foundation.

create table public.learner_client_conversations (
  id uuid primary key default gen_random_uuid(),
  learner_id uuid not null references public.users(id) on delete restrict,
  project_id uuid not null references public.projects(id) on delete restrict,
  release_id uuid not null,
  blueprint_id uuid not null,
  blueprint_version integer not null check (blueprint_version >= 1),
  task_id uuid,
  status text not null default 'active'
    check (status in ('active', 'historical', 'superseded_by_release')),
  title text not null default 'New conversation'
    check (length(btrim(title)) > 0 and length(title) <= 120),
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  archived_at timestamptz,
  constraint learner_client_conversations_id_learner_key unique (id, learner_id),
  constraint learner_client_conversations_id_project_release_key
    unique (id, project_id, release_id),
  constraint learner_client_conversations_project_release_fk
    foreign key (project_id, release_id)
    references public.project_releases(project_id, id) on delete restrict
);

create index learner_client_conversations_learner_project_updated_idx
  on public.learner_client_conversations (learner_id, project_id, updated_at desc);
create index learner_client_conversations_release_idx
  on public.learner_client_conversations (release_id);
create index learner_client_conversations_task_idx
  on public.learner_client_conversations (task_id);

create table public.learner_client_messages (
  id uuid primary key default gen_random_uuid(),
  conversation_id uuid not null,
  learner_id uuid not null,
  project_id uuid not null,
  release_id uuid not null,
  task_id uuid,
  sender_id uuid not null references public.users(id) on delete restrict,
  sender_role text not null check (sender_role in ('learner', 'assistant')),
  content text not null check (
    length(btrim(content)) > 0 and length(content) <= 4000
  ),
  metadata jsonb not null default '{}'::jsonb
    check (jsonb_typeof(metadata) = 'object'),
  created_at timestamptz not null default timezone('utc', now()),
  constraint learner_client_messages_conversation_learner_fk
    foreign key (conversation_id, learner_id)
    references public.learner_client_conversations(id, learner_id) on delete restrict,
  constraint learner_client_messages_conversation_project_release_fk
    foreign key (conversation_id, project_id, release_id)
    references public.learner_client_conversations(id, project_id, release_id) on delete restrict
);

create index learner_client_messages_conversation_created_idx
  on public.learner_client_messages (conversation_id, created_at, id);

create or replace function public.update_learner_client_conversation_after_message()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
begin
  update public.learner_client_conversations
     set updated_at = new.created_at,
         title = case
           when title = 'New conversation' then left(btrim(new.content), 120)
           else title
         end
   where id = new.conversation_id
     and learner_id = new.learner_id;
  return new;
end;
$function$;

revoke all on function public.update_learner_client_conversation_after_message()
  from public, anon, authenticated;

create trigger learner_client_messages_update_conversation
after insert on public.learner_client_messages
for each row execute function public.update_learner_client_conversation_after_message();

create or replace function public.supersede_learner_client_conversations()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
begin
  if new.published_release_id is distinct from old.published_release_id then
    update public.learner_client_conversations
       set status = 'superseded_by_release',
           archived_at = coalesce(archived_at, timezone('utc', now()))
     where project_id = new.id
       and status = 'active'
       and release_id is distinct from new.published_release_id;
  end if;
  return new;
end;
$function$;

revoke all on function public.supersede_learner_client_conversations()
  from public, anon, authenticated;

create trigger projects_supersede_learner_client_conversations
after update of published_release_id on public.projects
for each row execute function public.supersede_learner_client_conversations();

alter table public.learner_client_conversations enable row level security;
alter table public.learner_client_messages enable row level security;

revoke all on table public.learner_client_conversations
  from public, anon, authenticated, service_role;
revoke all on table public.learner_client_messages
  from public, anon, authenticated, service_role;

grant select, insert on table public.learner_client_conversations to authenticated;
grant select, insert on table public.learner_client_messages to authenticated;

create policy learner_client_conversations_select_learner
on public.learner_client_conversations for select to authenticated
using (
  learner_id = auth.uid()
  and public.current_app_role() = 'learner'
  and exists (
    select 1
      from public.projects p
     where p.id = project_id
       and (p.status = 'active' or status <> 'active')
  )
);

create policy learner_client_conversations_insert_learner
on public.learner_client_conversations for insert to authenticated
with check (
  learner_id = auth.uid()
  and public.current_app_role() = 'learner'
  and exists (
    select 1
      from public.projects p
      join public.project_releases r
        on r.id = p.published_release_id
       and r.project_id = p.id
     where p.id = project_id
       and p.status = 'active'
       and p.published_release_id = release_id
       and r.status = 'published'
       and public.can_view_runtime_release(r.id)
       and (
          (r.source_blueprint_version_id is not null
           and r.source_blueprint_version_id = blueprint_id)
          or
          (r.source_blueprint_version_id is null
           and r.blueprint_id = blueprint_id)
        )
        and (
          task_id is null
         or exists (
           select 1
             from public.tasks t
            where t.id = task_id
              and t.project_id = p.id
              and t.release_id = r.id
              and t.status = 'active'
         )
       )
  )
);

create policy learner_client_messages_select_learner
on public.learner_client_messages for select to authenticated
using (
  learner_id = auth.uid()
  and sender_id = auth.uid()
  and public.current_app_role() = 'learner'
  and exists (
    select 1
      from public.learner_client_conversations c
     where c.id = conversation_id
       and c.learner_id = auth.uid()
       and c.project_id = project_id
       and c.release_id = release_id
  )
);

create policy learner_client_messages_insert_learner
on public.learner_client_messages for insert to authenticated
with check (
  learner_id = auth.uid()
  and sender_id = auth.uid()
  and sender_role = 'learner'
  and public.current_app_role() = 'learner'
  and exists (
    select 1
      from public.learner_client_conversations c
      join public.projects p on p.id = c.project_id
     where c.id = conversation_id
       and c.learner_id = auth.uid()
       and c.project_id = project_id
       and c.release_id = release_id
       and c.status = 'active'
       and p.status = 'active'
       and p.published_release_id = c.release_id
       and public.can_view_runtime_release(c.release_id)
  )
);

create or replace function public.save_learner_client_exchange(
  p_conversation_id uuid,
  p_project_id uuid,
  p_release_id uuid,
  p_blueprint_id uuid,
  p_learner_id uuid,
  p_task_id uuid,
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
  learner_uuid uuid := auth.uid();
  assistant_message public.learner_client_messages%rowtype;
  conversation_row public.learner_client_conversations%rowtype;
begin
  if learner_uuid is null
     or public.current_app_role() <> 'learner'
     or p_learner_id <> learner_uuid then
    raise exception 'Learner client conversations are available to the authenticated learner only'
      using errcode = '42501';
  end if;

  if length(btrim(coalesce(p_user_content, ''))) = 0
     or length(p_user_content) > 4000
     or length(btrim(coalesce(p_assistant_content, ''))) = 0
     or length(p_assistant_content) > 4000
     or p_assistant_metadata is null
     or jsonb_typeof(p_assistant_metadata) <> 'object' then
    raise exception 'Learner client exchange content is invalid'
      using errcode = '22023';
  end if;

  select c.* into conversation_row
    from public.learner_client_conversations c
   where c.id = p_conversation_id
     and c.learner_id = learner_uuid
     and c.project_id = p_project_id
     and c.release_id = p_release_id
     and c.blueprint_id = p_blueprint_id
     and c.task_id is not distinct from p_task_id
     and c.status = 'active';

  if not found then
    raise exception 'Learner client conversation is not available'
      using errcode = 'P0002';
  end if;

  if not exists (
    select 1
      from public.projects p
      join public.project_releases r
        on r.id = p.published_release_id
       and r.project_id = p.id
     where p.id = p_project_id
       and p.status = 'active'
       and p.published_release_id = p_release_id
       and r.status = 'published'
       and public.can_view_runtime_release(r.id)
       and (
         (r.source_blueprint_version_id is not null
          and r.source_blueprint_version_id = p_blueprint_id)
         or
         (r.source_blueprint_version_id is null
          and r.blueprint_id = p_blueprint_id)
       )
  ) then
    raise exception 'Exact active published release is not available'
      using errcode = 'P0002';
  end if;

  if p_task_id is not null
     and not exists (
       select 1
         from public.tasks t
        where t.id = p_task_id
          and t.project_id = p_project_id
          and t.release_id = p_release_id
          and t.status = 'active'
     ) then
    raise exception 'Task is not part of the exact published release'
      using errcode = 'P0002';
  end if;

  insert into public.learner_client_messages (
    conversation_id, learner_id, project_id, release_id, task_id,
    sender_id, sender_role, content, created_at
  ) values (
    p_conversation_id, learner_uuid, p_project_id, p_release_id, p_task_id,
    learner_uuid, 'learner', p_user_content, clock_timestamp()
  );

  insert into public.learner_client_messages (
    conversation_id, learner_id, project_id, release_id, task_id,
    sender_id, sender_role, content, metadata, created_at
  ) values (
    p_conversation_id, learner_uuid, p_project_id, p_release_id, p_task_id,
    learner_uuid, 'assistant', p_assistant_content, p_assistant_metadata,
    clock_timestamp()
  )
  returning * into assistant_message;

  return to_jsonb(assistant_message);
end;
$function$;

revoke all on function public.save_learner_client_exchange(
  uuid, uuid, uuid, uuid, uuid, uuid, text, text, jsonb
) from public, anon, service_role;
grant execute on function public.save_learner_client_exchange(
  uuid, uuid, uuid, uuid, uuid, uuid, text, text, jsonb
) to authenticated;
