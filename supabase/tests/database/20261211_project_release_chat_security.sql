begin;

select plan(26);

insert into auth.users (
  id, aud, role, email, encrypted_password, raw_app_meta_data, raw_user_meta_data
)
values
  ('a1000000-0000-4000-8000-000000000001', 'authenticated', 'authenticated', 'security-owner-a@test.invalid', '', '{}'::jsonb, '{"role":"business"}'::jsonb),
  ('a1000000-0000-4000-8000-000000000002', 'authenticated', 'authenticated', 'security-owner-b@test.invalid', '', '{}'::jsonb, '{"role":"business"}'::jsonb),
  ('a1000000-0000-4000-8000-000000000003', 'authenticated', 'authenticated', 'security-learner-a@test.invalid', '', '{}'::jsonb, '{"role":"learner"}'::jsonb),
  ('a1000000-0000-4000-8000-000000000004', 'authenticated', 'authenticated', 'security-learner-b@test.invalid', '', '{}'::jsonb, '{"role":"learner"}'::jsonb),
  ('a1000000-0000-4000-8000-000000000005', 'authenticated', 'authenticated', 'security-admin@test.invalid', '', '{}'::jsonb, '{"role":"learner"}'::jsonb);

update public.users set role = 'admin'
where id = 'a1000000-0000-4000-8000-000000000005';

insert into public.projects (id, name, slug, created_by, status)
values
  ('a2000000-0000-4000-8000-000000000001', 'Release security A', 'release-security-a', 'a1000000-0000-4000-8000-000000000001', 'active'),
  ('a2000000-0000-4000-8000-000000000002', 'Release security B', 'release-security-b', 'a1000000-0000-4000-8000-000000000002', 'active');

insert into public.project_blueprints (id, project_id, version, status, blueprint_json)
values
  ('a3000000-0000-4000-8000-000000000001', 'a2000000-0000-4000-8000-000000000001', 1, 'approved', '{}'::jsonb),
  ('a3000000-0000-4000-8000-000000000002', 'a2000000-0000-4000-8000-000000000001', 2, 'approved', '{}'::jsonb),
  ('a3000000-0000-4000-8000-000000000003', 'a2000000-0000-4000-8000-000000000001', 3, 'approved', '{}'::jsonb),
  ('a3000000-0000-4000-8000-000000000004', 'a2000000-0000-4000-8000-000000000002', 1, 'approved', '{}'::jsonb),
  ('a3000000-0000-4000-8000-000000000005', 'a2000000-0000-4000-8000-000000000002', 2, 'approved', '{}'::jsonb);

insert into public.project_releases (id, project_id, blueprint_id, status)
values
  ('a4000000-0000-4000-8000-000000000001', 'a2000000-0000-4000-8000-000000000001', 'a3000000-0000-4000-8000-000000000001', 'materialized'),
  ('a4000000-0000-4000-8000-000000000002', 'a2000000-0000-4000-8000-000000000001', 'a3000000-0000-4000-8000-000000000002', 'materialized'),
  ('a4000000-0000-4000-8000-000000000003', 'a2000000-0000-4000-8000-000000000001', 'a3000000-0000-4000-8000-000000000003', 'materialized'),
  ('a4000000-0000-4000-8000-000000000004', 'a2000000-0000-4000-8000-000000000002', 'a3000000-0000-4000-8000-000000000004', 'materialized'),
  ('a4000000-0000-4000-8000-000000000005', 'a2000000-0000-4000-8000-000000000002', 'a3000000-0000-4000-8000-000000000005', 'materialized');

insert into public.simulations (id, learner_id, project_id, release_id, status)
values
  ('a5000000-0000-4000-8000-000000000001', 'a1000000-0000-4000-8000-000000000003', 'a2000000-0000-4000-8000-000000000001', 'a4000000-0000-4000-8000-000000000002', 'completed'),
  ('a5000000-0000-4000-8000-000000000002', 'a1000000-0000-4000-8000-000000000004', 'a2000000-0000-4000-8000-000000000002', 'a4000000-0000-4000-8000-000000000005', 'abandoned');

insert into public.modules (id, project_id, release_id, name, slug)
values
  ('a6000000-0000-4000-8000-000000000001', 'a2000000-0000-4000-8000-000000000001', 'a4000000-0000-4000-8000-000000000001', 'Current A', 'current-a'),
  ('a6000000-0000-4000-8000-000000000002', 'a2000000-0000-4000-8000-000000000001', 'a4000000-0000-4000-8000-000000000002', 'Historical A', 'historical-a'),
  ('a6000000-0000-4000-8000-000000000003', 'a2000000-0000-4000-8000-000000000001', 'a4000000-0000-4000-8000-000000000003', 'Unrelated A', 'unrelated-a'),
  ('a6000000-0000-4000-8000-000000000004', 'a2000000-0000-4000-8000-000000000002', 'a4000000-0000-4000-8000-000000000005', 'Historical B', 'historical-b');

insert into public.tasks (
  id, project_id, release_id, module_id, title, task_type, status, reference_solution
)
values
  ('a7000000-0000-4000-8000-000000000001', 'a2000000-0000-4000-8000-000000000001', 'a4000000-0000-4000-8000-000000000001', 'a6000000-0000-4000-8000-000000000001', 'Current task A', 'other', 'active', '{"blueprint_task_key":"security-current-a"}'::jsonb),
  ('a7000000-0000-4000-8000-000000000002', 'a2000000-0000-4000-8000-000000000001', 'a4000000-0000-4000-8000-000000000002', 'a6000000-0000-4000-8000-000000000002', 'Historical task A', 'other', 'active', '{"blueprint_task_key":"security-historical-a"}'::jsonb),
  ('a7000000-0000-4000-8000-000000000003', 'a2000000-0000-4000-8000-000000000001', 'a4000000-0000-4000-8000-000000000003', 'a6000000-0000-4000-8000-000000000003', 'Unrelated task A', 'other', 'active', '{"blueprint_task_key":"security-unrelated-a"}'::jsonb),
  ('a7000000-0000-4000-8000-000000000004', 'a2000000-0000-4000-8000-000000000002', 'a4000000-0000-4000-8000-000000000005', 'a6000000-0000-4000-8000-000000000004', 'Historical task B', 'other', 'active', '{"blueprint_task_key":"security-historical-b"}'::jsonb);

insert into public.project_release_resources (release_id, resource_kind, resource_snapshot)
values
  ('a4000000-0000-4000-8000-000000000001', 'optional_dataset', '{"fixture":"current"}'::jsonb),
  ('a4000000-0000-4000-8000-000000000002', 'optional_dataset', '{"fixture":"historical"}'::jsonb),
  ('a4000000-0000-4000-8000-000000000003', 'optional_dataset', '{"fixture":"unrelated"}'::jsonb);

update public.project_releases set status = 'published'
 where id = 'a4000000-0000-4000-8000-000000000001';
update public.project_releases set status = 'published'
 where id = 'a4000000-0000-4000-8000-000000000004';
update public.project_releases set status = 'abandoned'
 where id in (
   'a4000000-0000-4000-8000-000000000002',
   'a4000000-0000-4000-8000-000000000003',
   'a4000000-0000-4000-8000-000000000005'
 );
update public.projects
   set published_release_id = 'a4000000-0000-4000-8000-000000000001'
 where id = 'a2000000-0000-4000-8000-000000000001';
update public.projects
   set published_release_id = 'a4000000-0000-4000-8000-000000000004'
 where id = 'a2000000-0000-4000-8000-000000000002';

insert into public.project_manager_conversations (
  id, project_id, learner_id
)
values (
  'a8000000-0000-4000-8000-000000000001',
  'a2000000-0000-4000-8000-000000000001',
  'a1000000-0000-4000-8000-000000000003'
);

select ok(
  (select relrowsecurity from pg_catalog.pg_class where oid = 'public.project_releases'::regclass),
  'RLS is explicitly enabled on project_releases'
);
select ok(
  not has_table_privilege('authenticated', 'public.project_releases', 'INSERT')
  and not has_table_privilege('authenticated', 'public.project_releases', 'UPDATE')
  and not has_table_privilege('authenticated', 'public.project_releases', 'DELETE')
  and not has_table_privilege('anon', 'public.project_releases', 'SELECT'),
  'release table permissions are limited to authenticated reads'
);
select ok(
  not has_function_privilege(
    'authenticated', 'public.materialize_approved_blueprint(uuid,uuid)', 'EXECUTE'
  )
  and not has_function_privilege(
    'authenticated', 'public.publish_materialized_release(uuid,uuid)', 'EXECUTE'
  ),
  'legacy materialize and publish RPCs cannot bypass the release lifecycle'
);
select ok(
  has_function_privilege(
    'authenticated', 'public.approve_project_blueprint(uuid,uuid,text)', 'EXECUTE'
  )
  and has_function_privilege(
    'authenticated', 'public.publish_approved_project_blueprint(uuid,uuid,uuid,text)', 'EXECUTE'
  )
  and has_function_privilege(
    'authenticated', 'public.materialize_published_project_blueprint(uuid,uuid)', 'EXECUTE'
  ),
  'Phase 7 approval/publication and Phase 8 materialization RPCs remain callable'
);
select ok(
  not has_table_privilege('authenticated', 'public.project_manager_messages', 'INSERT')
  and not has_function_privilege(
    'authenticated',
    'public.save_project_manager_exchange(uuid,uuid,uuid,uuid,text,text,jsonb)',
    'EXECUTE'
  )
  and has_function_privilege(
    'service_role',
    'public.save_project_manager_exchange(uuid,uuid,uuid,uuid,text,text,jsonb)',
    'EXECUTE'
  ),
  'only service_role can persist Project Manager messages'
);
select ok(
  (select count(*)::integer = 12
     from pg_catalog.pg_policies
    where schemaname = 'public'
      and cmd = 'SELECT'
      and tablename in (
        'modules', 'tasks', 'competencies', 'concepts', 'task_competencies',
        'task_concepts', 'rubrics', 'task_dependencies',
        'project_release_deliverables', 'project_release_deliverable_tasks',
        'project_release_acceptance_criteria', 'project_release_resources'
      )
      and qual like '%can_view_runtime_release%'),
  'all runtime definition and release child SELECT policies apply release scoping'
);

select set_config(
  'request.jwt.claims',
  '{"sub":"a1000000-0000-4000-8000-000000000003","role":"authenticated"}',
  true
);
select set_config('request.jwt.claim.sub', 'a1000000-0000-4000-8000-000000000003', true);
select set_config('request.jwt.claim.role', 'authenticated', true);
set local role authenticated;

select is(
  (select count(*)::integer from public.project_releases
    where project_id = 'a2000000-0000-4000-8000-000000000001'),
  2,
  'learner sees current and own completed-simulation historical releases only'
);
select is(
  (select count(*)::integer from public.modules
    where project_id = 'a2000000-0000-4000-8000-000000000001'),
  2,
  'module child rows are limited to visible releases'
);
select is(
  (select count(*)::integer from public.tasks
    where project_id = 'a2000000-0000-4000-8000-000000000001'),
  2,
  'task child rows are limited to visible releases'
);
select is(
  (select count(*)::integer from public.project_release_resources),
  2,
  'release resource children do not expose unrelated historical releases'
);
select throws_ok(
  $$insert into public.project_manager_messages
      (conversation_id, learner_id, sender_id, sender_role, content, metadata)
    values
      ('a8000000-0000-4000-8000-000000000001',
       'a1000000-0000-4000-8000-000000000003',
       'a1000000-0000-4000-8000-000000000003',
       'assistant', 'forged assistant', '{"trusted":true}'::jsonb)$$,
  '42501',
  'permission denied for table project_manager_messages',
  'learner cannot forge an assistant sender role directly'
);
select throws_ok(
  $$insert into public.project_manager_messages
      (conversation_id, learner_id, sender_id, sender_role, content, metadata)
    values
      ('a8000000-0000-4000-8000-000000000001',
       'a1000000-0000-4000-8000-000000000003',
       'a1000000-0000-4000-8000-000000000003',
       'learner', 'forged trusted metadata', '{"trusted":true}'::jsonb)$$,
  '42501',
  'permission denied for table project_manager_messages',
  'learner cannot supply trusted metadata on direct writes'
);
select throws_ok(
  $$select public.save_project_manager_exchange(
      'a8000000-0000-4000-8000-000000000001',
      'a2000000-0000-4000-8000-000000000001',
      'a4000000-0000-4000-8000-000000000001',
      'a1000000-0000-4000-8000-000000000003',
      'question', 'forged answer', '{}'::jsonb)$$,
  '42501',
  'permission denied for function save_project_manager_exchange',
  'authenticated learner cannot call trusted assistant persistence RPC'
);
reset role;

select set_config(
  'request.jwt.claims',
  '{"sub":"a1000000-0000-4000-8000-000000000001","role":"authenticated"}',
  true
);
select set_config('request.jwt.claim.sub', 'a1000000-0000-4000-8000-000000000001', true);
select set_config('request.jwt.claim.role', 'authenticated', true);
set local role authenticated;
select is(
  (select count(*)::integer from public.project_releases
    where project_id = 'a2000000-0000-4000-8000-000000000001'),
  3,
  'business owner sees all releases for their own project'
);
select is(
  (select count(*)::integer from public.project_releases
    where project_id = 'a2000000-0000-4000-8000-000000000002'),
  0,
  'business owner cannot see another owner''s releases'
);
reset role;

select set_config(
  'request.jwt.claims',
  '{"sub":"a1000000-0000-4000-8000-000000000005","role":"authenticated"}',
  true
);
select set_config('request.jwt.claim.sub', 'a1000000-0000-4000-8000-000000000005', true);
select set_config('request.jwt.claim.role', 'authenticated', true);
set local role authenticated;
select is(
  (select count(*)::integer from public.project_releases
    where project_id in (
      'a2000000-0000-4000-8000-000000000001',
      'a2000000-0000-4000-8000-000000000002'
    )),
  5,
  'administrator can read all releases'
);
reset role;

select set_config(
  'request.jwt.claims',
  '{"sub":"a1000000-0000-4000-8000-000000000004","role":"authenticated"}',
  true
);
select set_config('request.jwt.claim.sub', 'a1000000-0000-4000-8000-000000000004', true);
select set_config('request.jwt.claim.role', 'authenticated', true);
set local role authenticated;
select is(
  (select count(*)::integer from public.project_releases
    where project_id = 'a2000000-0000-4000-8000-000000000002'),
  2,
  'a second learner sees their own historical release'
);
reset role;

select set_config(
  'request.jwt.claims',
  '{"sub":"a1000000-0000-4000-8000-000000000000","role":"service_role"}',
  true
);
select set_config('request.jwt.claim.sub', 'a1000000-0000-4000-8000-000000000000', true);
select set_config('request.jwt.claim.role', 'service_role', true);
set local role service_role;
select is(auth.role(), 'service_role', 'PostgREST JWT role remains visible to a service-role call');
select throws_ok(
  $$update public.projects
       set published_release_id = 'a4000000-0000-4000-8000-000000000002'
     where id = 'a2000000-0000-4000-8000-000000000001'$$,
  '42501',
  'Published release pointers may only be changed by the publication lifecycle',
  'service role cannot directly change the published release pointer'
);
select lives_ok(
  $$select public.save_project_manager_exchange(
      'a8000000-0000-4000-8000-000000000001',
      'a2000000-0000-4000-8000-000000000001',
      'a4000000-0000-4000-8000-000000000001',
      'a1000000-0000-4000-8000-000000000003',
      'valid question', 'trusted answer', '{"provider":"test"}'::jsonb)$$,
  'service role can persist a validated atomic exchange'
);
select throws_ok(
  $$select public.save_project_manager_exchange(
      'a8000000-0000-4000-8000-000000000001',
      'a2000000-0000-4000-8000-000000000001',
      'a4000000-0000-4000-8000-000000000001',
      'a1000000-0000-4000-8000-000000000004',
      'forged learner', 'answer', '{}'::jsonb)$$,
  'P0002',
  'Project Manager conversation, learner, project, or release is not available',
  'service role RPC rejects another learner''s conversation'
);
select throws_ok(
  $$select public.save_project_manager_exchange(
      'a8000000-0000-4000-8000-000000000001',
      'a2000000-0000-4000-8000-000000000002',
      'a4000000-0000-4000-8000-000000000001',
      'a1000000-0000-4000-8000-000000000003',
      'wrong project', 'answer', '{}'::jsonb)$$,
  'P0002',
  'Project Manager conversation, learner, project, or release is not available',
  'service role RPC rejects a cross-project release'
);
select throws_ok(
  $$select public.save_project_manager_exchange(
      'a8000000-0000-4000-8000-000000000001',
      'a2000000-0000-4000-8000-000000000001',
      'a4000000-0000-4000-8000-000000000002',
      'a1000000-0000-4000-8000-000000000003',
      'stale release', 'answer', '{}'::jsonb)$$,
  'P0002',
  'Project Manager conversation, learner, project, or release is not available',
  'service role RPC rejects a non-current release'
);
select throws_ok(
  $$select public.save_project_manager_exchange(
      'a8000000-0000-4000-8000-000000000001',
      'a2000000-0000-4000-8000-000000000001',
      'a4000000-0000-4000-8000-000000000001',
      'a1000000-0000-4000-8000-000000000003',
      'blank answer', ' ', '{}'::jsonb)$$,
  '22023',
  'Project Manager exchange content is invalid',
  'invalid exchange content is rejected before persistence'
);
reset role;

create function public.reject_test_assistant_message()
returns trigger
language plpgsql
as $function$
begin
  if new.sender_role = 'assistant' and new.content = 'force rollback' then
    raise exception 'forced assistant insert failure';
  end if;
  return new;
end;
$function$;
create trigger reject_test_assistant_message
before insert on public.project_manager_messages
for each row execute function public.reject_test_assistant_message();

select set_config(
  'request.jwt.claims',
  '{"sub":"a1000000-0000-4000-8000-000000000000","role":"service_role"}',
  true
);
select set_config('request.jwt.claim.sub', 'a1000000-0000-4000-8000-000000000000', true);
select set_config('request.jwt.claim.role', 'service_role', true);
set local role service_role;
select throws_ok(
  $$select public.save_project_manager_exchange(
      'a8000000-0000-4000-8000-000000000001',
      'a2000000-0000-4000-8000-000000000001',
      'a4000000-0000-4000-8000-000000000001',
      'a1000000-0000-4000-8000-000000000003',
      'rollback question', 'force rollback', '{}'::jsonb)$$,
  'P0001',
  'forced assistant insert failure',
  'assistant persistence failure aborts the atomic exchange'
);
reset role;
drop trigger reject_test_assistant_message on public.project_manager_messages;
drop function public.reject_test_assistant_message();

select is(
  (select count(*)::integer from public.project_manager_messages),
  2,
  'failed persistence attempts leave the successful learner/assistant pair unchanged'
);

select * from finish();
rollback;
