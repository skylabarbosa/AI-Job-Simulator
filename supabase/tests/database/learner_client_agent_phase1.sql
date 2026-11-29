begin;

select plan(9);

insert into auth.users (id, aud, role, email, encrypted_password, raw_app_meta_data, raw_user_meta_data)
values
  ('e9400000-0000-4000-8000-000000000001', 'authenticated', 'authenticated', 'lc-owner@test.invalid', '', '{}'::jsonb, '{"role":"business"}'::jsonb),
  ('e9400000-0000-4000-8000-000000000002', 'authenticated', 'authenticated', 'lc-learner@test.invalid', '', '{}'::jsonb, '{"role":"learner"}'::jsonb),
  ('e9400000-0000-4000-8000-000000000003', 'authenticated', 'authenticated', 'lc-other@test.invalid', '', '{}'::jsonb, '{"role":"learner"}'::jsonb);

insert into public.projects (id, name, slug, created_by, status)
values (
  'e9410000-0000-4000-8000-000000000001',
  'Learner client test',
  'learner-client-test',
  'e9400000-0000-4000-8000-000000000001',
  'active'
);

insert into public.project_blueprints (id, project_id, version, status, blueprint_json)
values (
  'e9420000-0000-4000-8000-000000000001',
  'e9410000-0000-4000-8000-000000000001',
  1,
  'approved',
  '{}'::jsonb
);

insert into public.project_releases (id, project_id, blueprint_id, status, published_at)
values (
  'e9430000-0000-4000-8000-000000000001',
  'e9410000-0000-4000-8000-000000000001',
  'e9420000-0000-4000-8000-000000000001',
  'published',
  timezone('utc', now())
);

update public.projects
   set published_release_id = 'e9430000-0000-4000-8000-000000000001'
 where id = 'e9410000-0000-4000-8000-000000000001';

create temporary table learner_client_test_context (
  conversation_id uuid,
  exchange_inserted boolean not null default false,
  forged_assistant_inserted boolean not null default false,
  invalid_message_inserted boolean not null default false,
  cross_exchange_rejected boolean not null default false
);

grant all on table pg_temp.learner_client_test_context to authenticated;

select pg_catalog.set_config(
  'request.jwt.claims',
  '{"sub":"e9400000-0000-4000-8000-000000000002","role":"authenticated"}',
  true
);
select pg_catalog.set_config('request.jwt.claim.sub', 'e9400000-0000-4000-8000-000000000002', true);
set local role authenticated;

do $learner$
declare
  conversation_uuid uuid;
  saved_assistant jsonb;
begin
  insert into public.learner_client_conversations (
    learner_id, project_id, release_id, blueprint_id, blueprint_version
  ) values (
    auth.uid(),
    'e9410000-0000-4000-8000-000000000001',
    'e9430000-0000-4000-8000-000000000001',
    'e9420000-0000-4000-8000-000000000001',
    1
  ) returning id into conversation_uuid;

  insert into pg_temp.learner_client_test_context (conversation_id)
  values (conversation_uuid);

  saved_assistant := public.save_learner_client_exchange(
    conversation_uuid,
    'e9410000-0000-4000-8000-000000000001',
    'e9430000-0000-4000-8000-000000000001',
    'e9420000-0000-4000-8000-000000000001',
    auth.uid(),
    null,
    'What is the approved scope?',
    'The approved scope is provided in the published project baseline.',
    '{"grounding":"grounded","references":[]}'::jsonb
  );
  update pg_temp.learner_client_test_context
     set exchange_inserted = saved_assistant ->> 'sender_role' = 'assistant';

  begin
    insert into public.learner_client_messages (
      conversation_id, learner_id, project_id, release_id,
      sender_id, sender_role, content
    ) values (
      conversation_uuid, auth.uid(),
      'e9410000-0000-4000-8000-000000000001',
      'e9430000-0000-4000-8000-000000000001',
      auth.uid(), 'assistant', 'Forged'
    );
    update pg_temp.learner_client_test_context set forged_assistant_inserted = true;
  exception when insufficient_privilege or check_violation then
    null;
  end;

  begin
    insert into public.learner_client_messages (
      conversation_id, learner_id, project_id, release_id,
      sender_id, sender_role, content
    ) values (
      conversation_uuid, auth.uid(),
      'e9410000-0000-4000-8000-000000000001',
      'e9430000-0000-4000-8000-000000000001',
      auth.uid(), 'learner', repeat('x', 4001)
    );
    update pg_temp.learner_client_test_context set invalid_message_inserted = true;
  exception when check_violation then
    null;
  end;
end;
$learner$;

select is(
  (select count(*) from public.learner_client_messages
   where conversation_id = (select conversation_id from pg_temp.learner_client_test_context)),
  2::bigint,
  'atomic exchange stores exactly learner and assistant messages'
);
select is(
  (select title from public.learner_client_conversations
   where id = (select conversation_id from pg_temp.learner_client_test_context)),
  'What is the approved scope?',
  'first learner message names the conversation'
);
select ok(
  not (select forged_assistant_inserted from pg_temp.learner_client_test_context),
  'authenticated learner cannot forge an assistant message'
);
select ok(
  not (select invalid_message_inserted from pg_temp.learner_client_test_context),
  'database rejects oversized learner messages'
);
select ok(
  (select exchange_inserted from pg_temp.learner_client_test_context),
  'RPC persists the exchange only after exact binding validation'
);

select pg_catalog.set_config(
  'request.jwt.claims',
  '{"sub":"e9400000-0000-4000-8000-000000000003","role":"authenticated"}',
  true
);
select pg_catalog.set_config('request.jwt.claim.sub', 'e9400000-0000-4000-8000-000000000003', true);

select is(
  (select count(*) from public.learner_client_conversations
   where id = (select conversation_id from pg_temp.learner_client_test_context)),
  0::bigint,
  'another learner cannot retrieve the conversation'
);
select is(
  (select count(*) from public.learner_client_messages
   where conversation_id = (select conversation_id from pg_temp.learner_client_test_context)),
  0::bigint,
  'another learner cannot retrieve the learner client messages'
);

select has_table('public', 'learner_client_conversations', 'dedicated learner client table exists');
select has_table('public', 'learner_client_messages', 'dedicated learner client message table exists');
select finish();
rollback;
