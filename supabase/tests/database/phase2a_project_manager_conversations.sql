begin;

select plan(13);

insert into auth.users (id, aud, role, email, encrypted_password, raw_app_meta_data, raw_user_meta_data)
values
  ('e9300000-0000-4000-8000-000000000001', 'authenticated', 'authenticated', 'pm-owner@test.invalid', '', '{}'::jsonb, '{"role":"business"}'::jsonb),
  ('e9300000-0000-4000-8000-000000000002', 'authenticated', 'authenticated', 'pm-learner@test.invalid', '', '{}'::jsonb, '{"role":"learner"}'::jsonb),
  ('e9300000-0000-4000-8000-000000000003', 'authenticated', 'authenticated', 'pm-other@test.invalid', '', '{}'::jsonb, '{"role":"learner"}'::jsonb);

insert into public.projects (id, name, slug, created_by, status)
values (
  'e9310000-0000-4000-8000-000000000001',
  'Project Manager conversation test',
  'project-manager-conversation-test',
  'e9300000-0000-4000-8000-000000000001',
  'active'
);

insert into public.project_blueprints (id, project_id, version, status, blueprint_json)
values (
  'e9320000-0000-4000-8000-000000000001',
  'e9310000-0000-4000-8000-000000000001',
  1,
  'approved',
  '{}'::jsonb
);

insert into public.project_releases (id, project_id, blueprint_id, status, published_at)
values (
  'e9330000-0000-4000-8000-000000000001',
  'e9310000-0000-4000-8000-000000000001',
  'e9320000-0000-4000-8000-000000000001',
  'published',
  timezone('utc', now())
);

update public.projects
   set published_release_id = 'e9330000-0000-4000-8000-000000000001'
 where id = 'e9310000-0000-4000-8000-000000000001';

create temporary table project_manager_chat_test_context (
  conversation_id uuid,
  invalid_message_inserted boolean not null default false,
  assistant_inserted boolean not null default false,
  exchange_inserted boolean not null default false,
  assistant_content text,
  cross_owner_message_inserted boolean not null default false,
  cross_owner_exchange_inserted boolean not null default false,
  cross_owner_conversation_inserted boolean not null default false,
  business_exchange_inserted boolean not null default false
);
grant select, insert, update on project_manager_chat_test_context to authenticated;

select pg_catalog.set_config(
  'request.jwt.claims',
  '{"sub":"e9300000-0000-4000-8000-000000000002","role":"authenticated"}',
  true
);
select pg_catalog.set_config('request.jwt.claim.sub', 'e9300000-0000-4000-8000-000000000002', true);
select pg_catalog.set_config('request.jwt.claim.role', 'authenticated', true);
set local role authenticated;

do $learner_chat$
declare
  created_conversation_id uuid;
  saved_assistant jsonb;
begin
  insert into public.project_manager_conversations (project_id, learner_id)
  values ('e9310000-0000-4000-8000-000000000001', auth.uid())
  returning id into created_conversation_id;

  insert into pg_temp.project_manager_chat_test_context (conversation_id)
  values (created_conversation_id);

  insert into public.project_manager_messages (
    conversation_id, learner_id, sender_id, sender_role, content
  ) values (
    created_conversation_id, auth.uid(), auth.uid(), 'learner', 'What should I work on next?'
  );

  saved_assistant := public.save_project_manager_exchange(
    created_conversation_id,
    'e9310000-0000-4000-8000-000000000001',
    'e9330000-0000-4000-8000-000000000001',
    'What should I work on next?',
    'Use the persisted project priorities.',
    '{"recommendations":[],"references":[]}'::jsonb
  );
  update pg_temp.project_manager_chat_test_context
     set exchange_inserted = saved_assistant ->> 'sender_role' = 'assistant',
         assistant_content = saved_assistant ->> 'content';

  begin
    insert into public.project_manager_messages (
      conversation_id, learner_id, sender_id, sender_role, content
    ) values (
      created_conversation_id, auth.uid(), auth.uid(), 'learner', repeat('x', 4001)
    );
    update pg_temp.project_manager_chat_test_context set invalid_message_inserted = true;
  exception when check_violation then
    null;
  end;

  begin
    insert into public.project_manager_messages (
      conversation_id, learner_id, sender_id, sender_role, content
    ) values (
      created_conversation_id, auth.uid(), auth.uid(), 'assistant', 'Forged assistant response'
    );
    update pg_temp.project_manager_chat_test_context set assistant_inserted = true;
  exception when insufficient_privilege or check_violation then
    null;
  end;
end;
$learner_chat$;

select is(
  (select count(*) from public.project_manager_messages m
   where m.conversation_id = (select conversation_id from pg_temp.project_manager_chat_test_context)),
  3::bigint,
  'learner can atomically persist a learner message and assistant response'
);
select is(
  (select title from public.project_manager_conversations
   where id = (select conversation_id from pg_temp.project_manager_chat_test_context)),
  'What should I work on next?',
  'first learner message names the conversation and updates its timestamp'
);
select ok(
  not (select invalid_message_inserted from pg_temp.project_manager_chat_test_context),
  'database rejects messages larger than the request limit'
);
select ok(
  not (select assistant_inserted from pg_temp.project_manager_chat_test_context),
  'authenticated learner cannot forge an assistant message'
);
select ok(
  (select exchange_inserted from pg_temp.project_manager_chat_test_context),
  'authorized exchange RPC stores an assistant turn with metadata in the learner-owned conversation'
);
select is(
  (select assistant_content from pg_temp.project_manager_chat_test_context),
  'Use the persisted project priorities.',
  'authorized exchange RPC returns the persisted assistant response'
);

select pg_catalog.set_config(
  'request.jwt.claims',
  '{"sub":"e9300000-0000-4000-8000-000000000003","role":"authenticated"}',
  true
);
select pg_catalog.set_config('request.jwt.claim.sub', 'e9300000-0000-4000-8000-000000000003', true);

select is(
  (select count(*) from public.project_manager_conversations
   where id = (select conversation_id from pg_temp.project_manager_chat_test_context)),
  0::bigint,
  'another learner cannot retrieve a conversation'
);
select is(
  (select count(*) from public.project_manager_messages
   where conversation_id = (select conversation_id from pg_temp.project_manager_chat_test_context)),
  0::bigint,
  'another learner cannot retrieve conversation history'
);

do $other_learner$
declare
  conversation_uuid uuid := (
    select conversation_id from pg_temp.project_manager_chat_test_context
  );
begin
  begin
    perform public.save_project_manager_exchange(
      conversation_uuid,
      'e9310000-0000-4000-8000-000000000001',
      'e9330000-0000-4000-8000-000000000001',
      'Unauthorized follow-up',
      'Unauthorized assistant response',
      '{}'::jsonb
    );
    update pg_temp.project_manager_chat_test_context
       set cross_owner_exchange_inserted = true;
  exception when insufficient_privilege or no_data_found then
    null;
  end;

  begin
    insert into public.project_manager_messages (
      conversation_id, learner_id, sender_id, sender_role, content
    ) values (conversation_uuid, auth.uid(), auth.uid(), 'learner', 'Unauthorized follow-up');
    update pg_temp.project_manager_chat_test_context
       set cross_owner_message_inserted = true;
  exception when insufficient_privilege or foreign_key_violation then
    null;
  end;

  begin
    insert into public.project_manager_conversations (project_id, learner_id)
    values ('e9310000-0000-4000-8000-000000000001', 'e9300000-0000-4000-8000-000000000002');
    update pg_temp.project_manager_chat_test_context
       set cross_owner_conversation_inserted = true;
  exception when insufficient_privilege then
    null;
  end;
end;
$other_learner$;

select ok(
  not (select cross_owner_message_inserted from pg_temp.project_manager_chat_test_context),
  'another learner cannot send a message to this conversation'
);
select ok(
  not (select cross_owner_exchange_inserted from pg_temp.project_manager_chat_test_context),
  'another learner cannot create an exchange in this conversation'
);
select ok(
  not (select cross_owner_conversation_inserted from pg_temp.project_manager_chat_test_context),
  'another learner cannot create a conversation owned by a different learner'
);

select pg_catalog.set_config(
  'request.jwt.claims',
  '{"sub":"e9300000-0000-4000-8000-000000000001","role":"authenticated"}',
  true
);
select pg_catalog.set_config('request.jwt.claim.sub', 'e9300000-0000-4000-8000-000000000001', true);

do $business_exchange$
declare
  conversation_uuid uuid := (
    select conversation_id from pg_temp.project_manager_chat_test_context
  );
begin
  begin
    perform public.save_project_manager_exchange(
      conversation_uuid,
      'e9310000-0000-4000-8000-000000000001',
      'e9330000-0000-4000-8000-000000000001',
      'Business user question',
      'Business user response',
      '{}'::jsonb
    );
    update pg_temp.project_manager_chat_test_context
       set business_exchange_inserted = true;
  exception when insufficient_privilege then
    null;
  end;
end;
$business_exchange$;

select is(
  (select count(*) from public.project_manager_conversations
   where id = (select conversation_id from pg_temp.project_manager_chat_test_context)),
  0::bigint,
  'business project owner cannot read learner conversation data'
);
select ok(
  not (select business_exchange_inserted from pg_temp.project_manager_chat_test_context),
  'business users cannot invoke learner Project Manager exchange persistence'
);

select * from finish();
rollback;
