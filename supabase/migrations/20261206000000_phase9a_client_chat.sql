-- Phase 9A: persistent business-side client chat foundation.

create table public.client_chat_conversations (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null,
  submission_id uuid not null,
  client_id uuid not null references public.users(id) on delete restrict,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  constraint client_chat_conversations_submission_project_fk
    foreign key (submission_id, project_id)
    references public.client_submissions(id, project_id) on delete restrict,
  constraint client_chat_conversations_submission_client_key
    unique (submission_id, client_id),
  constraint client_chat_conversations_id_client_key
    unique (id, client_id)
);

create index client_chat_conversations_project_id_idx
  on public.client_chat_conversations (project_id);

create table public.client_chat_messages (
  id uuid primary key default gen_random_uuid(),
  conversation_id uuid not null references public.client_chat_conversations(id) on delete restrict,
  sender_id uuid not null references public.users(id) on delete restrict,
  sender_role text not null check (sender_role in ('client', 'assistant')),
  content text not null check (length(btrim(content)) > 0 and length(content) <= 4000),
  created_at timestamptz not null default timezone('utc', now())
);

create index client_chat_messages_conversation_created_idx
  on public.client_chat_messages (conversation_id, created_at, id);

alter table public.client_chat_conversations enable row level security;
alter table public.client_chat_messages enable row level security;

revoke all on table public.client_chat_conversations
  from public, anon, authenticated, service_role;
revoke all on table public.client_chat_messages
  from public, anon, authenticated, service_role;

grant select, insert on table public.client_chat_conversations to authenticated;
grant select, insert on table public.client_chat_messages to authenticated;

create policy client_chat_conversations_select_owner
on public.client_chat_conversations for select to authenticated
using (
  client_id = auth.uid()
  and public.current_app_role() = 'business'
  and exists (
    select 1
    from public.client_submissions s
    join public.projects p on p.id = s.project_id
    where s.id = client_chat_conversations.submission_id
      and s.project_id = client_chat_conversations.project_id
      and s.created_by = auth.uid()
      and p.created_by = auth.uid()
  )
);

create policy client_chat_conversations_insert_owner
on public.client_chat_conversations for insert to authenticated
with check (
  client_id = auth.uid()
  and public.current_app_role() = 'business'
  and exists (
    select 1
    from public.client_submissions s
    join public.projects p on p.id = s.project_id
    where s.id = client_chat_conversations.submission_id
      and s.project_id = client_chat_conversations.project_id
      and s.created_by = auth.uid()
      and p.created_by = auth.uid()
  )
);

create policy client_chat_messages_select_owner
on public.client_chat_messages for select to authenticated
using (
  exists (
    select 1
    from public.client_chat_conversations c
    where c.id = conversation_id
      and c.client_id = auth.uid()
      and public.current_app_role() = 'business'
  )
);

create policy client_chat_messages_insert_client_owner
on public.client_chat_messages for insert to authenticated
with check (
  sender_id = auth.uid()
  and sender_role = 'client'
  and exists (
    select 1
    from public.client_chat_conversations c
    where c.id = conversation_id
      and c.client_id = auth.uid()
      and public.current_app_role() = 'business'
  )
);
