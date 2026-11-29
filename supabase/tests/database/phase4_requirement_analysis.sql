begin;

select plan(1);

do $$
declare
  missing_tables integer;
  policy_count integer;
begin
  select count(*)
    into missing_tables
    from (values
      ('requirement_analysis_runs'),
      ('requirement_analysis_findings'),
      ('requirement_clarification_questions'),
      ('requirement_clarification_responses'),
      ('requirement_analysis_status_history'),
      ('requirement_analysis_evidence_manifests')
    ) expected(name)
   where to_regclass('public.' || expected.name) is null;
  if missing_tables <> 0 then
    raise exception 'Phase 4 analysis tables are missing';
  end if;

  select count(*)
    into policy_count
    from pg_policies
   where schemaname = 'public'
     and tablename in (
       'requirement_analysis_runs', 'requirement_analysis_findings',
       'requirement_clarification_questions',
       'requirement_clarification_responses',
       'requirement_analysis_status_history',
       'requirement_analysis_evidence_manifests'
     )
     and cmd = 'SELECT';
  if policy_count <> 6 then
    raise exception 'Phase 4 owner-scoped select policies are missing';
  end if;

  if not has_table_privilege('authenticated', 'public.requirement_analysis_runs', 'SELECT')
     or has_table_privilege('authenticated', 'public.requirement_analysis_runs', 'INSERT')
     or has_table_privilege('authenticated', 'public.requirement_clarification_responses', 'INSERT')
     or has_table_privilege('anon', 'public.requirement_analysis_runs', 'SELECT') then
    raise exception 'Phase 4 table grants do not match least privilege';
  end if;
end;
$$;

insert into auth.users (
  id, aud, role, email, encrypted_password, email_confirmed_at,
  raw_app_meta_data, raw_user_meta_data, created_at, updated_at
)
values
  (
    'a6000000-0000-4000-8000-000000000001', 'authenticated', 'authenticated',
    'phase4-db-a@example.test', '', now(), '{"provider":"email","providers":["email"]}',
    '{"role":"business"}', now(), now()
  ),
  (
    'a6000000-0000-4000-8000-000000000002', 'authenticated', 'authenticated',
    'phase4-db-b@example.test', '', now(), '{"provider":"email","providers":["email"]}',
    '{"role":"business"}', now(), now()
  );

insert into public.projects (id, name, slug, created_by)
values
  ('a6100000-0000-4000-8000-000000000001', 'Phase 4 DB A', 'phase4-db-a', 'a6000000-0000-4000-8000-000000000001'),
  ('a6100000-0000-4000-8000-000000000002', 'Phase 4 DB B', 'phase4-db-b', 'a6000000-0000-4000-8000-000000000002');

insert into public.client_submissions (id, project_id, status, created_by)
values
  ('a6200000-0000-4000-8000-000000000001', 'a6100000-0000-4000-8000-000000000001', 'submitted', 'a6000000-0000-4000-8000-000000000001'),
  ('a6200000-0000-4000-8000-000000000002', 'a6100000-0000-4000-8000-000000000002', 'submitted', 'a6000000-0000-4000-8000-000000000002');

insert into public.client_submission_versions (
  id, submission_id, project_id, version, raw_submission, structured_payload,
  content_hash, content_hash_format, created_by, submitted_at
)
values
  (
    'a6300000-0000-4000-8000-000000000001',
    'a6200000-0000-4000-8000-000000000001',
    'a6100000-0000-4000-8000-000000000001',
    1, 'Phase 4 original submission A', '{"requirements":"A"}', repeat('a', 64),
    'source_submission_v1', 'a6000000-0000-4000-8000-000000000001', now()
  ),
  (
    'a6300000-0000-4000-8000-000000000002',
    'a6200000-0000-4000-8000-000000000002',
    'a6100000-0000-4000-8000-000000000002',
    1, 'Phase 4 original submission B', '{"requirements":"B"}', repeat('b', 64),
    'source_submission_v1', 'a6000000-0000-4000-8000-000000000002', now()
  );

insert into public.client_submission_extractions (
  id, submission_id, submission_version_id, project_id, requested_by,
  extraction_status, output_json, prompt_version, completed_at
)
values
  (
    'a6400000-0000-4000-8000-000000000001',
    'a6200000-0000-4000-8000-000000000001',
    'a6300000-0000-4000-8000-000000000001',
    'a6100000-0000-4000-8000-000000000001',
    'a6000000-0000-4000-8000-000000000001',
    'completed', '{"schema_version":"requirement_extraction_v1"}',
    'requirement-extraction-v1', now()
  ),
  (
    'a6400000-0000-4000-8000-000000000002',
    'a6200000-0000-4000-8000-000000000002',
    'a6300000-0000-4000-8000-000000000002',
    'a6100000-0000-4000-8000-000000000002',
    'a6000000-0000-4000-8000-000000000002',
    'completed', '{"schema_version":"requirement_extraction_v1"}',
    'requirement-extraction-v1', now()
  );

insert into public.requirement_analysis_runs (
  id, extraction_run_id, submission_id, submission_version_id, project_id,
  requested_by, analysis_mode, evidence_hash, analysis_status, prompt_version, completed_at
)
values
  (
    'a6500000-0000-4000-8000-000000000001',
    'a6400000-0000-4000-8000-000000000001',
    'a6200000-0000-4000-8000-000000000001',
    'a6300000-0000-4000-8000-000000000001',
    'a6100000-0000-4000-8000-000000000001',
    'a6000000-0000-4000-8000-000000000001',
    'initial', repeat('c', 64), 'completed', 'requirement-analysis-v1', now()
  ),
  (
    'a6500000-0000-4000-8000-000000000002',
    'a6400000-0000-4000-8000-000000000002',
    'a6200000-0000-4000-8000-000000000002',
    'a6300000-0000-4000-8000-000000000002',
    'a6100000-0000-4000-8000-000000000002',
    'a6000000-0000-4000-8000-000000000002',
    'initial', repeat('d', 64), 'completed', 'requirement-analysis-v1', now()
  );

insert into public.requirement_analysis_findings (
  id, analysis_run_id, finding_index, category, description, related_requirement_ids,
  supporting_evidence, why_clarification_is_necessary, severity, clarification_required,
  analysis_status, suggested_question
)
values
  (
    'a6600000-0000-4000-8000-000000000001',
    'a6500000-0000-4000-8000-000000000001',
    0, 'missing_information', 'The acceptance measure is missing.', '["REQ-A"]',
    '[{"source_reference":"field:requirements","quote":"Measure","provenance":"client_stated"}]',
    'The answer defines how success will be judged.', 'high', true,
    'clarification_pending', 'What measure should define success?'
  ),
  (
    'a6600000-0000-4000-8000-000000000002',
    'a6500000-0000-4000-8000-000000000002',
    0, 'ambiguity', 'The scope needs clarification.', '["REQ-B"]',
    '[{"source_reference":"field:requirements","quote":"Scope","provenance":"client_stated"}]',
    'The answer defines project scope.', 'medium', true,
    'clarification_pending', 'Which scope should be included?'
  );

insert into public.requirement_clarification_questions (
  id, analysis_run_id, finding_id, question, why_needed, related_requirement_ids, priority
)
values
  (
    'a6700000-0000-4000-8000-000000000001',
    'a6500000-0000-4000-8000-000000000001',
    'a6600000-0000-4000-8000-000000000001',
    'What measure should define success?', 'The answer defines how success will be judged.',
    '["REQ-A"]', 'high'
  ),
  (
    'a6700000-0000-4000-8000-000000000002',
    'a6500000-0000-4000-8000-000000000002',
    'a6600000-0000-4000-8000-000000000002',
    'Which scope should be included?', 'The answer defines project scope.',
    '["REQ-B"]', 'medium'
  );

set local role authenticated;
select set_config('request.jwt.claim.sub', 'a6000000-0000-4000-8000-000000000001', true);
select set_config('request.jwt.claim.role', 'authenticated', true);

do $$
declare
  visible_runs integer;
  visible_findings integer;
  first_response public.requirement_clarification_responses%rowtype;
  duplicate_response public.requirement_clarification_responses%rowtype;
  visible_response_count integer;
begin
  select count(*) into visible_runs from public.requirement_analysis_runs;
  select count(*) into visible_findings from public.requirement_analysis_findings;
  if visible_runs <> 1 or visible_findings <> 1 then
    raise exception 'RLS exposed another client''s requirement analysis';
  end if;

  select * into first_response
    from public.submit_requirement_clarification_response(
      'a6700000-0000-4000-8000-000000000001',
      'a6800000-0000-4000-8000-000000000001',
      'Track forecast accuracy weekly.'
    );
  select * into duplicate_response
    from public.submit_requirement_clarification_response(
      'a6700000-0000-4000-8000-000000000001',
      'a6800000-0000-4000-8000-000000000001',
      'Track forecast accuracy weekly.'
    );
  if first_response.id is distinct from duplicate_response.id
     or first_response.answered_by <> auth.uid()
     or first_response.response_text <> 'Track forecast accuracy weekly.' then
    raise exception 'Clarification response identity or idempotency is incorrect';
  end if;

  select count(*) into visible_response_count
    from public.requirement_clarification_responses;
  if visible_response_count <> 1 then
    raise exception 'Clarification response was not preserved exactly once';
  end if;

  begin
    perform public.submit_requirement_clarification_response(
      'a6700000-0000-4000-8000-000000000002',
      'a6800000-0000-4000-8000-000000000002',
      'Attempt to answer another client''s question.'
    );
    raise exception 'Cross-client response unexpectedly succeeded';
  exception when sqlstate 'P0002' then
    null;
  end;
end;
$$;

reset role;
select pass('Phase 4 analysis database checks completed');
select * from finish();

rollback;
