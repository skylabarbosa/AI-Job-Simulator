begin;

select plan(1);

insert into auth.users (id, aud, role, email, encrypted_password, raw_app_meta_data, raw_user_meta_data)
values
  ('f0000000-0000-4000-8000-000000000001', 'authenticated', 'authenticated', 'client-owner@test.invalid', '', '{}'::jsonb, '{"role":"business"}'::jsonb),
  ('f0000000-0000-4000-8000-000000000002', 'authenticated', 'authenticated', 'other-business@test.invalid', '', '{}'::jsonb, '{"role":"business"}'::jsonb),
  ('f0000000-0000-4000-8000-000000000003', 'authenticated', 'authenticated', 'client-learner@test.invalid', '', '{}'::jsonb, '{"role":"learner"}'::jsonb);

update public.users
   set role = 'business'
 where id in (
   'f0000000-0000-4000-8000-000000000001',
   'f0000000-0000-4000-8000-000000000002'
 );

insert into public.projects (id, name, slug, created_by)
values
  ('f1000000-0000-4000-8000-000000000001', 'Submission owner project', 'submission-owner-project', 'f0000000-0000-4000-8000-000000000001'),
  ('f1000000-0000-4000-8000-000000000002', 'Submission learner project', 'submission-learner-project', 'f0000000-0000-4000-8000-000000000003');

do $privileges$
begin
  if pg_catalog.has_function_privilege(
    'anon',
    'public.submit_client_submission_version(uuid,text,jsonb,text)',
    'EXECUTE'
  ) then
    raise exception 'anon unexpectedly has submission routine access';
  end if;
  if pg_catalog.has_function_privilege(
    'service_role',
    'public.submit_client_submission_version(uuid,text,jsonb,text)',
    'EXECUTE'
  ) then
    raise exception 'service_role unexpectedly has submission routine access';
  end if;
  if pg_catalog.has_table_privilege('service_role', 'public.client_submissions', 'SELECT')
     or pg_catalog.has_table_privilege('service_role', 'public.client_submission_versions', 'SELECT')
     or pg_catalog.has_table_privilege('service_role', 'public.client_submission_versions', 'INSERT') then
    raise exception 'service_role unexpectedly has submission table access';
  end if;
  if pg_catalog.has_table_privilege('authenticated', 'public.client_submission_versions', 'INSERT') then
    raise exception 'authenticated unexpectedly has direct version insert access';
  end if;
  if pg_catalog.has_table_privilege('anon', 'public.client_submissions', 'INSERT')
     or pg_catalog.has_table_privilege('anon', 'public.client_submission_versions', 'SELECT') then
    raise exception 'anon unexpectedly has client submission table access';
  end if;
end;
$privileges$;

create temporary table submission_test_context (submission_id uuid);
grant select, insert on submission_test_context to authenticated;

select pg_catalog.set_config(
  'request.jwt.claims',
  '{"sub":"f0000000-0000-4000-8000-000000000001","role":"authenticated"}',
  true
);
select pg_catalog.set_config('request.jwt.claim.sub', 'f0000000-0000-4000-8000-000000000001', true);
select pg_catalog.set_config('request.jwt.claim.role', 'authenticated', true);
set local role authenticated;

do $owner_submission$
declare
  new_submission_id uuid;
  first_version public.client_submission_versions%rowtype;
  second_version public.client_submission_versions%rowtype;
begin
  if auth.uid() <> 'f0000000-0000-4000-8000-000000000001'::uuid then
    raise exception 'auth.uid() did not resolve the authenticated request subject';
  end if;

  insert into public.client_submissions (
    project_id,
    draft_raw_submission,
    draft_structured_payload,
    draft_domain_key
  )
  values (
    'f1000000-0000-4000-8000-000000000001',
    'owner source',
    '{"draft":true}'::jsonb,
    'ops'
  )
  returning id into new_submission_id;
  insert into pg_temp.submission_test_context (submission_id)
  values (new_submission_id);

  select * into first_version
    from public.submit_client_submission_version(
      new_submission_id,
      'owner source',
      '{"answer":1}'::jsonb,
      'ops'
    );
  select * into second_version
    from public.submit_client_submission_version(
      new_submission_id,
      'owner source v2',
      '{"answer":2}'::jsonb,
      'ops'
    );

  if first_version.version <> 1 or second_version.version <> 2 then
    raise exception 'submission versions were not allocated monotonically';
  end if;
  if first_version.created_by <> auth.uid() or second_version.created_by <> auth.uid() then
    raise exception 'submission actor was not derived from auth.uid()';
  end if;
  if first_version.content_hash_format <> 'source_submission_v1'
     or first_version.content_hash !~ '^[0-9a-f]{64}$' then
    raise exception 'submission hash format was not persisted correctly';
  end if;

  begin
    insert into public.client_submission_versions (
      submission_id,
      project_id,
      version,
      raw_submission,
      structured_payload,
      content_hash,
      content_hash_format,
      created_by,
      submitted_at
    )
    values (
      new_submission_id,
      'f1000000-0000-4000-8000-000000000001',
      3,
      'caller supplied',
      '{}'::jsonb,
      repeat('0', 64),
      'source_submission_v1',
      auth.uid(),
      timezone('utc', now())
    );
    raise exception 'an authenticated user directly inserted a submitted version';
  exception when insufficient_privilege then
    null;
  end;
end;
$owner_submission$;

select pg_catalog.set_config(
  'request.jwt.claims',
  '{"sub":"f0000000-0000-4000-8000-000000000002","role":"authenticated"}',
  true
);
select pg_catalog.set_config('request.jwt.claim.sub', 'f0000000-0000-4000-8000-000000000002', true);

do $wrong_owner$
begin
  begin
    perform public.submit_client_submission_version(
      (select submission_id from pg_temp.submission_test_context),
      'unauthorized',
      '{}'::jsonb,
      null
    );
    raise exception 'a different authenticated user submitted to another owner project';
  exception when insufficient_privilege then
    null;
  end;
end;
$wrong_owner$;

select pg_catalog.set_config(
  'request.jwt.claims',
  '{"sub":"f0000000-0000-4000-8000-000000000003","role":"authenticated"}',
  true
);
select pg_catalog.set_config('request.jwt.claim.sub', 'f0000000-0000-4000-8000-000000000003', true);

do $learner$
begin
  begin
    insert into public.client_submissions (project_id)
    values ('f1000000-0000-4000-8000-000000000002');
    raise exception 'a learner created a client submission';
  exception when insufficient_privilege then
    null;
  end;
  begin
    perform public.submit_client_submission_version(
      (select submission_id from pg_temp.submission_test_context),
      'learner submission',
      '{}'::jsonb,
      null
    );
    raise exception 'a learner submitted a client version';
  exception when insufficient_privilege then
    null;
  end;
end;
$learner$;

select pg_catalog.set_config(
  'request.jwt.claims',
  '{"role":"authenticated"}',
  true
);
select pg_catalog.set_config('request.jwt.claim.sub', '', true);

do $missing_subject$
begin
  if auth.uid() is not null then
    raise exception 'auth.uid() was non-null without a subject claim';
  end if;
  begin
    perform public.submit_client_submission_version(
      (select submission_id from pg_temp.submission_test_context),
      'unauthenticated',
      '{}'::jsonb,
      null
    );
    raise exception 'a request without an authenticated subject was accepted';
  exception when insufficient_privilege then
    null;
  end;
end;
$missing_subject$;

reset role;

do $hash_and_immutability$
declare
  crypto_schema text;
  canonical_input jsonb := pg_catalog.jsonb_build_object(
    'format', 'skillup.client-submission.v1',
    'version', 1,
    'domain_key', 'ops',
    'raw_submission', 'owner source',
    'structured_payload', '{"answer":1}'::jsonb
  );
  expected_hash text;
  stored_hash text;
  submission_version_id uuid;
begin
  select n.nspname
    into crypto_schema
    from pg_catalog.pg_extension e
    join pg_catalog.pg_namespace n on n.oid = e.extnamespace
   where e.extname = 'pgcrypto';

  execute pg_catalog.format(
    'select pg_catalog.encode(%I.digest(pg_catalog.convert_to($1::text, ''UTF8''), ''sha256''), ''hex'')',
    crypto_schema
  ) into expected_hash using canonical_input;

  select id, content_hash
    into submission_version_id, stored_hash
    from public.client_submission_versions
   where project_id = 'f1000000-0000-4000-8000-000000000001'
     and version = 1;

  if stored_hash is distinct from expected_hash then
    raise exception 'persisted submission hash differs from the Phase 1 canonical hash';
  end if;

  begin
    update public.client_submission_versions
       set raw_submission = 'mutated'
     where id = submission_version_id;
    raise exception 'submitted version UPDATE unexpectedly succeeded';
  exception when sqlstate '55000' then
    null;
  end;

  begin
    delete from public.client_submission_versions
     where id = submission_version_id;
    raise exception 'submitted version DELETE unexpectedly succeeded';
  exception when sqlstate '55000' then
    null;
  end;
end;
$hash_and_immutability$;

select pass('business client submission version checks completed');
select * from finish();

rollback;
