-- Phase 2A: learner-owned persistent conversations for the Project Manager Agent.

create table public.project_manager_conversations (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.projects(id) on delete restrict,
  learner_id uuid not null references public.users(id) on delete restrict,
  title text not null default 'New conversation'
    check (length(btrim(title)) > 0 and length(title) <= 120),
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  constraint project_manager_conversations_id_learner_key unique (id, learner_id)
);

create index project_manager_conversations_learner_project_updated_idx
  on public.project_manager_conversations (learner_id, project_id, updated_at desc);

create table public.project_manager_messages (
  id uuid primary key default gen_random_uuid(),
  conversation_id uuid not null,
  learner_id uuid not null,
  sender_id uuid not null references public.users(id) on delete restrict,
  sender_role text not null check (sender_role in ('learner', 'assistant')),
  content text not null check (
    length(btrim(content)) > 0 and length(content) <= 4000
  ),
  metadata jsonb not null default '{}'::jsonb
    check (jsonb_typeof(metadata) = 'object'),
  created_at timestamptz not null default timezone('utc', now()),
  constraint project_manager_messages_conversation_learner_fk
    foreign key (conversation_id, learner_id)
    references public.project_manager_conversations(id, learner_id) on delete restrict
);

create index project_manager_messages_conversation_created_idx
  on public.project_manager_messages (conversation_id, created_at, id);

create or replace function public.update_project_manager_conversation_after_message()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
begin
  update public.project_manager_conversations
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

revoke all on function public.update_project_manager_conversation_after_message()
  from public, anon, authenticated;

create trigger project_manager_messages_update_conversation
after insert on public.project_manager_messages
for each row execute function public.update_project_manager_conversation_after_message();

alter table public.project_manager_conversations enable row level security;
alter table public.project_manager_messages enable row level security;

revoke all on table public.project_manager_conversations
  from public, anon, authenticated, service_role;
revoke all on table public.project_manager_messages
  from public, anon, authenticated, service_role;

grant select, insert on table public.project_manager_conversations to authenticated;
grant select, insert on table public.project_manager_messages to authenticated;

create policy project_manager_conversations_select_learner
on public.project_manager_conversations for select to authenticated
using (
  learner_id = auth.uid()
  and public.current_app_role() = 'learner'
  and exists (
    select 1
      from public.projects p
     where p.id = project_id
       and p.status = 'active'
       and public.can_view_runtime_release(p.published_release_id)
  )
);

create policy project_manager_conversations_insert_learner
on public.project_manager_conversations for insert to authenticated
with check (
  learner_id = auth.uid()
  and public.current_app_role() = 'learner'
  and exists (
    select 1
      from public.projects p
     where p.id = project_id
       and p.status = 'active'
       and public.can_view_runtime_release(p.published_release_id)
  )
);

create policy project_manager_messages_select_learner
on public.project_manager_messages for select to authenticated
using (
  learner_id = auth.uid()
  and exists (
    select 1
      from public.project_manager_conversations c
     where c.id = conversation_id
       and c.learner_id = auth.uid()
       and public.current_app_role() = 'learner'
  )
);

create policy project_manager_messages_insert_learner
on public.project_manager_messages for insert to authenticated
with check (
  learner_id = auth.uid()
  and sender_id = auth.uid()
  and sender_role = 'learner'
  and exists (
    select 1
      from public.project_manager_conversations c
     where c.id = conversation_id
       and c.learner_id = auth.uid()
       and public.current_app_role() = 'learner'
  )
);
