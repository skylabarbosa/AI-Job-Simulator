create or replace function public.save_project_manager_exchange(
  p_conversation_id uuid,
  p_project_id uuid,
  p_release_id uuid,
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
  assistant_message public.project_manager_messages%rowtype;
begin
  if learner_uuid is null or public.current_app_role() <> 'learner' then
    raise exception 'Project Manager conversations are available to learners only'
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
     where c.id = p_conversation_id
       and c.project_id = p_project_id
       and c.learner_id = learner_uuid
       and p.status = 'active'
       and p.published_release_id = p_release_id
       and public.can_view_runtime_release(p.published_release_id)
  ) then
    raise exception 'Project Manager conversation is not available'
      using errcode = 'P0002';
  end if;

  insert into public.project_manager_messages (
    conversation_id, learner_id, sender_id, sender_role, content, created_at
  ) values (
    p_conversation_id, learner_uuid, learner_uuid, 'learner', p_user_content,
    clock_timestamp()
  );

  insert into public.project_manager_messages (
    conversation_id, learner_id, sender_id, sender_role, content, metadata, created_at
  ) values (
    p_conversation_id, learner_uuid, learner_uuid, 'assistant',
    p_assistant_content, p_assistant_metadata, clock_timestamp()
  )
  returning * into assistant_message;

  return to_jsonb(assistant_message);
end;
$function$;

revoke all on function public.save_project_manager_exchange(
  uuid, uuid, uuid, text, text, jsonb
) from public, anon, service_role, authenticated;
grant execute on function public.save_project_manager_exchange(
  uuid, uuid, uuid, text, text, jsonb
) to authenticated;
