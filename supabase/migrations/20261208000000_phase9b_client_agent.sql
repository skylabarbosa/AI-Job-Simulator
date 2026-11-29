-- Phase 9B: persist evidence and provenance for orchestrated AI client replies.

alter table public.client_chat_messages
  add column agent_metadata jsonb not null default '{}'::jsonb;

grant insert on table public.client_chat_messages to service_role;
