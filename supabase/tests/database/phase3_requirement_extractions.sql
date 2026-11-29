begin;

select plan(1);

do $$
declare
  missing_foreign_keys integer;
  missing_constraints integer;
  missing_indexes integer;
  policy_definition text;
begin
  if to_regclass('public.client_submission_extractions') is null then
    raise exception 'client_submission_extractions table was not created';
  end if;

  select count(*)
    into missing_foreign_keys
    from (values
      ('client_submission_extractions_submission_project_fk'),
      ('client_submission_extractions_version_submission_fk'),
      ('client_submission_extractions_version_project_fk'),
      ('client_submission_extractions_requested_by_fk')
    ) expected(name)
   where not exists (
     select 1
       from pg_constraint c
      where c.conrelid = 'public.client_submission_extractions'::regclass
        and c.conname = expected.name
        and c.contype = 'f'
   );
  if missing_foreign_keys <> 0 then
    raise exception 'expected Phase 3 extraction foreign keys are missing';
  end if;

  select count(*)
    into missing_constraints
    from (values
      ('client_submission_extractions_processing_actor_check'),
      ('client_submission_extractions_extraction_status_check'),
      ('client_submission_extractions_warnings_check'),
      ('client_submission_extractions_completed_shape_check')
    ) expected(name)
   where not exists (
     select 1
       from pg_constraint c
      where c.conrelid = 'public.client_submission_extractions'::regclass
        and c.conname = expected.name
        and c.contype = 'c'
   );
  if missing_constraints <> 0 then
    raise exception 'expected Phase 3 extraction check constraints are missing';
  end if;

  select count(*)
    into missing_indexes
    from (values
      ('client_submission_extractions_version_created_idx'),
      ('client_submission_extractions_one_processing_version_idx')
    ) expected(name)
   where not exists (
     select 1
       from pg_index i
       join pg_class idx on idx.oid = i.indexrelid
      where i.indrelid = 'public.client_submission_extractions'::regclass
        and idx.relname = expected.name
        and i.indisvalid
   );
  if missing_indexes <> 0 then
    raise exception 'expected Phase 3 extraction indexes are missing';
  end if;

  if not (
    select relrowsecurity
      from pg_class
     where oid = 'public.client_submission_extractions'::regclass
  ) then
    raise exception 'row-level security is not enabled for extraction records';
  end if;

  select qual
    into policy_definition
    from pg_policies
   where schemaname = 'public'
     and tablename = 'client_submission_extractions'
     and policyname = 'client_submission_extractions_select_owner'
     and roles = array['authenticated']::name[];
  if policy_definition is null
     or policy_definition not like '%requested_by = auth.uid()%'
     or policy_definition not like '%created_by = auth.uid()%' then
    raise exception 'owner-scoped extraction read policy is missing or incomplete';
  end if;

  if not has_table_privilege('authenticated', 'public.client_submission_extractions', 'SELECT')
     or has_table_privilege('authenticated', 'public.client_submission_extractions', 'INSERT')
     or has_table_privilege('anon', 'public.client_submission_extractions', 'SELECT') then
    raise exception 'extraction table grants do not match the least-privilege policy';
  end if;
end;
$$;

insert into auth.users (
  id, aud, role, email, encrypted_password, email_confirmed_at,
  raw_app_meta_data, raw_user_meta_data, created_at, updated_at
)
values
  (
    'a1000000-0000-4000-8000-000000000001', 'authenticated', 'authenticated',
    'phase3-db-a@example.test', '', now(), '{"provider":"email","providers":["email"]}',
    '{"role":"business"}', now(), now()
  ),
  (
    'a1000000-0000-4000-8000-000000000002', 'authenticated', 'authenticated',
    'phase3-db-b@example.test', '', now(), '{"provider":"email","providers":["email"]}',
    '{"role":"business"}', now(), now()
  );

insert into public.projects (id, name, slug, created_by)
values
  ('a2000000-0000-4000-8000-000000000001', 'Phase 3 DB A', 'phase3-db-a', 'a1000000-0000-4000-8000-000000000001'),
  ('a2000000-0000-4000-8000-000000000002', 'Phase 3 DB B', 'phase3-db-b', 'a1000000-0000-4000-8000-000000000002');

insert into public.client_submissions (id, project_id, status, created_by)
values
  ('a3000000-0000-4000-8000-000000000001', 'a2000000-0000-4000-8000-000000000001', 'submitted', 'a1000000-0000-4000-8000-000000000001'),
  ('a3000000-0000-4000-8000-000000000002', 'a2000000-0000-4000-8000-000000000002', 'submitted', 'a1000000-0000-4000-8000-000000000002');

insert into public.client_submission_versions (
  id, submission_id, project_id, version, raw_submission, structured_payload,
  content_hash, content_hash_format, created_by, submitted_at
)
values
  (
    'a4000000-0000-4000-8000-000000000001',
    'a3000000-0000-4000-8000-000000000001',
    'a2000000-0000-4000-8000-000000000001',
    1, 'Phase 3 DB A', '{"requirements":"A"}', repeat('a', 64),
    'source_submission_v1', 'a1000000-0000-4000-8000-000000000001', now()
  ),
  (
    'a4000000-0000-4000-8000-000000000002',
    'a3000000-0000-4000-8000-000000000002',
    'a2000000-0000-4000-8000-000000000002',
    1, 'Phase 3 DB B', '{"requirements":"B"}', repeat('b', 64),
    'source_submission_v1', 'a1000000-0000-4000-8000-000000000002', now()
  );

insert into public.client_submission_extractions (
  id, submission_id, submission_version_id, project_id, requested_by,
  extraction_status, output_json, prompt_version, completed_at
)
values
  (
    'a5000000-0000-4000-8000-000000000001',
    'a3000000-0000-4000-8000-000000000001',
    'a4000000-0000-4000-8000-000000000001',
    'a2000000-0000-4000-8000-000000000001',
    'a1000000-0000-4000-8000-000000000001',
    'completed', '{"schema_version":"requirement_extraction_v1"}',
    'requirement-extraction-v1', now()
  ),
  (
    'a5000000-0000-4000-8000-000000000002',
    'a3000000-0000-4000-8000-000000000002',
    'a4000000-0000-4000-8000-000000000002',
    'a2000000-0000-4000-8000-000000000002',
    'a1000000-0000-4000-8000-000000000002',
    'completed', '{"schema_version":"requirement_extraction_v1"}',
    'requirement-extraction-v1', now()
  );

do $$
declare
  actual_constraint text;
begin
  begin
    insert into public.client_submission_extractions (
      submission_id, submission_version_id, project_id, requested_by,
      extraction_status, prompt_version
    )
    values (
      'a3000000-0000-4000-8000-000000000001',
      'a4000000-0000-4000-8000-000000000001',
      'a2000000-0000-4000-8000-000000000002',
      'a1000000-0000-4000-8000-000000000001',
      'processing', 'requirement-extraction-v1'
    );
  exception when foreign_key_violation then
    get stacked diagnostics actual_constraint = constraint_name;
  end;
  if actual_constraint is distinct from 'client_submission_extractions_submission_project_fk' then
    raise exception 'submission/project mismatch did not hit its composite foreign key';
  end if;

  actual_constraint := null;
  begin
    insert into public.client_submission_extractions (
      submission_id, submission_version_id, project_id, requested_by,
      extraction_status, prompt_version
    )
    values (
      'a3000000-0000-4000-8000-000000000001',
      'a4000000-0000-4000-8000-000000000001',
      'a2000000-0000-4000-8000-000000000001',
      'a1000000-0000-4000-8000-000000000001',
      'completed', 'requirement-extraction-v1'
    );
  exception when check_violation then
    actual_constraint := 'completed_shape';
  end;
  if actual_constraint is distinct from 'completed_shape' then
    raise exception 'completed extraction without output and completion time was accepted';
  end if;
end;
$$;

set local role authenticated;
select set_config('request.jwt.claim.sub', 'a1000000-0000-4000-8000-000000000001', true);
select set_config('request.jwt.claim.role', 'authenticated', true);

do $$
begin
  if (select count(*) from public.client_submission_extractions) <> 1
     or not exists (
       select 1 from public.client_submission_extractions
        where id = 'a5000000-0000-4000-8000-000000000001'
     )
     or exists (
       select 1 from public.client_submission_extractions
        where id = 'a5000000-0000-4000-8000-000000000002'
     ) then
    raise exception 'business account A could read another client extraction';
  end if;
end;
$$;

select set_config('request.jwt.claim.sub', 'a1000000-0000-4000-8000-000000000002', true);

do $$
begin
  if (select count(*) from public.client_submission_extractions) <> 1
     or not exists (
       select 1 from public.client_submission_extractions
        where id = 'a5000000-0000-4000-8000-000000000002'
     )
     or exists (
       select 1 from public.client_submission_extractions
        where id = 'a5000000-0000-4000-8000-000000000001'
     ) then
    raise exception 'business account B could read another client extraction';
  end if;
end;
$$;

reset role;
select pass('Phase 3 extraction database checks completed');
select * from finish();

rollback;
