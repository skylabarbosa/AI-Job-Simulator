begin;

select plan(5);

insert into auth.users (id, aud, role, email, encrypted_password, raw_app_meta_data, raw_user_meta_data)
values
  ('e9000000-0000-4000-8000-000000000001', 'authenticated', 'authenticated', 'chat-owner@test.invalid', '', '{}'::jsonb, '{"role":"business"}'::jsonb),
  ('e9000000-0000-4000-8000-000000000002', 'authenticated', 'authenticated', 'chat-other@test.invalid', '', '{}'::jsonb, '{"role":"business"}'::jsonb);

update public.users
   set role = 'business'
 where id in (
   'e9000000-0000-4000-8000-000000000001',
   'e9000000-0000-4000-8000-000000000002'
 );

insert into public.projects (id, name, slug, created_by)
values
  ('e9100000-0000-4000-8000-000000000001', 'Chat owner project', 'chat-owner-project', 'e9000000-0000-4000-8000-000000000001'),
  ('e9100000-0000-4000-8000-000000000002', 'Chat other project', 'chat-other-project', 'e9000000-0000-4000-8000-000000000002');

insert into public.client_submissions (id, project_id, created_by)
values
  ('e9200000-0000-4000-8000-000000000001', 'e9100000-0000-4000-8000-000000000001', 'e9000000-0000-4000-8000-000000000001'),
  ('e9200000-0000-4000-8000-000000000002', 'e9100000-0000-4000-8000-000000000002', 'e9000000-0000-4000-8000-000000000002');

create temporary table client_chat_test_context (
  conversation_id uuid,
  cross_owner_inserted boolean not null default false,
  cross_message_inserted boolean not null default false
);
grant select, insert, update on client_chat_test_context to authenticated;

select pg_catalog.set_config(
  'request.jwt.claims',
  '{"sub":"e9000000-0000-4000-8000-000000000001","role":"authenticated"}',
  true
);
select pg_catalog.set_config('request.jwt.claim.sub', 'e9000000-0000-4000-8000-000000000001', true);
select pg_catalog.set_config('request.jwt.claim.role', 'authenticated', true);
set local role authenticated;

do $owner_chat$
declare
  created_conversation_id uuid;
  affected_rows integer;
begin
  insert into public.client_chat_conversations (project_id, submission_id, client_id)
  values (
    'e9100000-0000-4000-8000-000000000001',
    'e9200000-0000-4000-8000-000000000001',
    auth.uid()
  )
  returning id into created_conversation_id;

  insert into pg_temp.client_chat_test_context (conversation_id)
  values (created_conversation_id);
  insert into public.client_chat_messages (conversation_id, sender_id, sender_role, content)
  values (created_conversation_id, auth.uid(), 'client', 'Hello');

  begin
    insert into public.client_chat_conversations (project_id, submission_id, client_id)
    values (
      'e9100000-0000-4000-8000-000000000002',
      'e9200000-0000-4000-8000-000000000002',
      auth.uid()
    );
    get diagnostics affected_rows = row_count;
    update pg_temp.client_chat_test_context
       set cross_owner_inserted = affected_rows > 0;
  exception when insufficient_privilege then
    null;
  end;
end;
$owner_chat$;

select is(
  (select count(*) from public.client_chat_messages m
   where m.conversation_id = (select conversation_id from pg_temp.client_chat_test_context)),
  1::bigint,
  'owner can create and read a message in their conversation'
);
select ok(
  not (select cross_owner_inserted from pg_temp.client_chat_test_context),
  'owner cannot create a conversation for another client submission'
);

select pg_catalog.set_config(
  'request.jwt.claims',
  '{"sub":"e9000000-0000-4000-8000-000000000002","role":"authenticated"}',
  true
);
select pg_catalog.set_config('request.jwt.claim.sub', 'e9000000-0000-4000-8000-000000000002', true);

select is(
  (select count(*) from public.client_chat_conversations c
   where c.id = (select conversation_id from pg_temp.client_chat_test_context)),
  0::bigint,
  'another client cannot read the conversation'
);
select is(
  (select count(*) from public.client_chat_messages m
   where m.conversation_id = (select conversation_id from pg_temp.client_chat_test_context)),
  0::bigint,
  'another client cannot read conversation messages'
);

do $other_client$
declare
  affected_rows integer;
begin
  begin
    insert into public.client_chat_messages (conversation_id, sender_id, sender_role, content)
    values (
      (select conversation_id from pg_temp.client_chat_test_context),
      auth.uid(),
      'client',
      'Unauthorized'
    );
    get diagnostics affected_rows = row_count;
    update pg_temp.client_chat_test_context
       set cross_message_inserted = affected_rows > 0;
  exception when insufficient_privilege then
    null;
  end;
end;
$other_client$;

select ok(
  not (select cross_message_inserted from pg_temp.client_chat_test_context),
  'another client cannot insert a message into this conversation'
);

select * from finish();
rollback;
