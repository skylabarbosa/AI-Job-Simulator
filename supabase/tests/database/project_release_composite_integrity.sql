begin;

select plan(1);

insert into public.projects (id, name, slug)
values
  ('a0000000-0000-4000-8000-000000000001', 'Integrity A', 'integrity-a'),
  ('a0000000-0000-4000-8000-000000000002', 'Integrity B', 'integrity-b');

insert into public.project_blueprints (id, project_id, version, blueprint_json)
values
  ('b0000000-0000-4000-8000-000000000001', 'a0000000-0000-4000-8000-000000000001', 1, '{}'::jsonb),
  ('b0000000-0000-4000-8000-000000000002', 'a0000000-0000-4000-8000-000000000002', 1, '{}'::jsonb),
  ('b0000000-0000-4000-8000-000000000003', 'a0000000-0000-4000-8000-000000000001', 2, '{}'::jsonb),
  ('b0000000-0000-4000-8000-000000000005', 'a0000000-0000-4000-8000-000000000001', 3, '{}'::jsonb);

insert into public.project_releases (id, project_id, blueprint_id)
values
  ('c0000000-0000-4000-8000-000000000001', 'a0000000-0000-4000-8000-000000000001', 'b0000000-0000-4000-8000-000000000001'),
  ('c0000000-0000-4000-8000-000000000002', 'a0000000-0000-4000-8000-000000000002', 'b0000000-0000-4000-8000-000000000002'),
  ('c0000000-0000-4000-8000-000000000003', 'a0000000-0000-4000-8000-000000000001', 'b0000000-0000-4000-8000-000000000003'),
  ('c0000000-0000-4000-8000-000000000004', 'a0000000-0000-4000-8000-000000000001', 'b0000000-0000-4000-8000-000000000005');

insert into public.modules (id, project_id, release_id, name, slug)
values
  ('d0000000-0000-4000-8000-000000000001', 'a0000000-0000-4000-8000-000000000001', 'c0000000-0000-4000-8000-000000000001', 'Release A module', 'release-a-module'),
  ('d0000000-0000-4000-8000-000000000002', 'a0000000-0000-4000-8000-000000000001', 'c0000000-0000-4000-8000-000000000003', 'Release A2 module', 'release-a2-module'),
  ('d0000000-0000-4000-8000-000000000003', 'a0000000-0000-4000-8000-000000000002', 'c0000000-0000-4000-8000-000000000002', 'Release B module', 'release-b-module'),
  ('d0000000-0000-4000-8000-000000000004', 'a0000000-0000-4000-8000-000000000001', null, 'Legacy module', 'legacy-module');

insert into public.tasks (id, project_id, release_id, module_id, title, task_type, reference_solution)
values
  ('e0000000-0000-4000-8000-000000000001', 'a0000000-0000-4000-8000-000000000001', 'c0000000-0000-4000-8000-000000000001', 'd0000000-0000-4000-8000-000000000001', 'Valid release task', 'other', '{"blueprint_task_key":"valid"}'::jsonb),
  ('e0000000-0000-4000-8000-000000000002', 'a0000000-0000-4000-8000-000000000001', null, 'd0000000-0000-4000-8000-000000000004', 'Legacy task', 'other', null),
  ('e0000000-0000-4000-8000-000000000003', 'a0000000-0000-4000-8000-000000000001', 'c0000000-0000-4000-8000-000000000001', null, 'Release task without module', 'other', '{"blueprint_task_key":"no-module"}'::jsonb);

do $$
declare
  actual_constraint text;
begin
  actual_constraint := null;
  begin
    insert into public.project_releases (id, project_id, blueprint_id)
    values ('c0000000-0000-4000-8000-000000000011', 'a0000000-0000-4000-8000-000000000001', 'b0000000-0000-4000-8000-000000000002');
  exception when foreign_key_violation then
    get stacked diagnostics actual_constraint = constraint_name;
  end;
  if actual_constraint is distinct from 'project_releases_blueprint_project_fk' then
    raise exception 'release/blueprint mismatch hit %, expected project_releases_blueprint_project_fk', actual_constraint;
  end if;

  actual_constraint := null;
  begin
    update public.projects
    set published_release_id = 'c0000000-0000-4000-8000-000000000002'
    where id = 'a0000000-0000-4000-8000-000000000001';
  exception when foreign_key_violation then
    get stacked diagnostics actual_constraint = constraint_name;
  end;
  if actual_constraint is distinct from 'projects_published_release_project_fk' then
    raise exception 'published-release mismatch hit %, expected projects_published_release_project_fk', actual_constraint;
  end if;

  actual_constraint := null;
  begin
    insert into public.modules (project_id, release_id, name, slug)
    values ('a0000000-0000-4000-8000-000000000001', 'c0000000-0000-4000-8000-000000000002', 'Wrong project module', 'wrong-project-module');
  exception when foreign_key_violation then
    get stacked diagnostics actual_constraint = constraint_name;
  end;
  if actual_constraint is distinct from 'modules_release_project_fk' then
    raise exception 'module/release mismatch hit %, expected modules_release_project_fk', actual_constraint;
  end if;

  actual_constraint := null;
  begin
    insert into public.tasks (project_id, release_id, title, task_type, reference_solution)
    values ('a0000000-0000-4000-8000-000000000001', 'c0000000-0000-4000-8000-000000000002', 'Wrong project task', 'other', '{"blueprint_task_key":"wrong-project"}'::jsonb);
  exception when foreign_key_violation then
    get stacked diagnostics actual_constraint = constraint_name;
  end;
  if actual_constraint is distinct from 'tasks_release_project_fk' then
    raise exception 'task/release mismatch hit %, expected tasks_release_project_fk', actual_constraint;
  end if;

  actual_constraint := null;
  begin
    insert into public.tasks (project_id, release_id, module_id, title, task_type, reference_solution)
    values ('a0000000-0000-4000-8000-000000000001', 'c0000000-0000-4000-8000-000000000003', 'd0000000-0000-4000-8000-000000000001', 'Wrong release task module', 'other', '{"blueprint_task_key":"wrong-release"}'::jsonb);
  exception when foreign_key_violation then
    get stacked diagnostics actual_constraint = constraint_name;
  end;
  if actual_constraint is distinct from 'tasks_module_release_fk' then
    raise exception 'task/module release mismatch hit %, expected tasks_module_release_fk', actual_constraint;
  end if;

  insert into public.projects (id, name, slug, published_release_id)
  values ('a0000000-0000-4000-8000-000000000003', 'Legacy pointer', 'integrity-legacy-pointer', null);
end;
$$;

do $$
declare
  release_delete_restricted boolean := false;
  orphan_release_immutable boolean := false;
begin
  begin
    delete from public.project_releases
    where id = 'c0000000-0000-4000-8000-000000000001';
  exception when foreign_key_violation then
    release_delete_restricted := true;
  end;
  begin
    delete from public.project_releases
    where id = 'c0000000-0000-4000-8000-000000000004';
    raise exception 'deleting an unreferenced historical release unexpectedly succeeded';
  exception when sqlstate '55000' then
    orphan_release_immutable := true;
  end;
  if not release_delete_restricted then
    raise exception 'deleting a referenced release did not preserve the existing RESTRICT behavior';
  end if;
  if not orphan_release_immutable then
    raise exception 'deleting an unreferenced historical release unexpectedly succeeded';
  end if;
end;
$$;

delete from public.modules
where id = 'd0000000-0000-4000-8000-000000000001';

do $$
begin
  if (select module_id from public.tasks where id = 'e0000000-0000-4000-8000-000000000001') is not null then
    raise exception 'deleting a module did not preserve the existing SET NULL behavior';
  end if;
  if (select count(*) from public.tasks where id = 'e0000000-0000-4000-8000-000000000002' and release_id is null) <> 1 then
    raise exception 'legacy NULL release_id was not preserved';
  end if;
  if (select count(*) from public.tasks where id = 'e0000000-0000-4000-8000-000000000001') <> 1 then
    raise exception 'deleting a module removed its task instead of preserving task history';
  end if;
  if (select count(*) from public.tasks where id = 'e0000000-0000-4000-8000-000000000003' and module_id is null and release_id = 'c0000000-0000-4000-8000-000000000001') <> 1 then
    raise exception 'a nullable task module_id did not preserve a valid release reference';
  end if;
end;
$$;

do $$
declare
  materialized_result jsonb;
  published_result jsonb;
  materialized_release_id uuid;
begin
  insert into public.projects (id, name, slug)
  values ('a0000000-0000-4000-8000-000000000004', 'RPC Integrity', 'integrity-rpc');

  insert into public.project_blueprints (id, project_id, version, status, blueprint_json)
  values (
    'b0000000-0000-4000-8000-000000000004',
    'a0000000-0000-4000-8000-000000000004',
    1,
    'approved',
    jsonb_build_object(
      'modules', jsonb_build_array(jsonb_build_object(
        'name', 'RPC Module',
        'description', 'A module created through normal materialization.',
        'competencies', jsonb_build_array(jsonb_build_object(
          'name', 'RPC Competency',
          'description', 'A competency created through normal materialization.',
          'concepts', jsonb_build_array(jsonb_build_object(
            'name', 'RPC Concept',
            'description', 'A concept created through normal materialization.'
          ))
        ))
      )),
      'tasks', jsonb_build_array(jsonb_build_object(
        'task_key', 'integrity-rpc-task',
        'title', 'RPC Task',
        'workplace_context', 'A normal materialization path.',
        'instruction', 'Complete the normal materialization path.',
        'expected_outcome', 'A valid release-scoped task.',
        'difficulty', 'easy',
        'task_kind', 'other',
        'related_module', 'RPC Module',
        'related_competencies', jsonb_build_array('RPC Competency'),
        'related_concepts', jsonb_build_array('RPC Concept'),
        'dataset_fields', jsonb_build_array(),
        'sql_tables', jsonb_build_array(),
        'sql_concepts', jsonb_build_array(),
        'evaluation_criteria', jsonb_build_array(jsonb_build_object(
          'name', 'Completion',
          'description', 'Check completion.',
          'what_should_be_checked', 'Check the result.',
          'evaluation_type', 'qualitative'
        ))
      ))
    )
  );

  materialized_result := public.materialize_approved_blueprint(
    'a0000000-0000-4000-8000-000000000004',
    'b0000000-0000-4000-8000-000000000004'
  );
  if materialized_result ->> 'status' is distinct from 'materialized' then
    raise exception 'materialize_approved_blueprint returned an unexpected result: %', materialized_result;
  end if;

  published_result := public.publish_materialized_release(
    'a0000000-0000-4000-8000-000000000004',
    'b0000000-0000-4000-8000-000000000004'
  );
  materialized_release_id := (published_result ->> 'release_id')::uuid;
  if materialized_release_id is null then
    raise exception 'publish_materialized_release returned no release id: %', published_result;
  end if;
  if not exists (
    select 1
    from public.projects p
    join public.project_releases r
      on r.id = p.published_release_id and r.project_id = p.id
    where p.id = 'a0000000-0000-4000-8000-000000000004'
      and p.status = 'active'
      and p.published_release_id = materialized_release_id
      and r.status = 'published'
  ) then
    raise exception 'normal materialization/publishing did not establish the project release relationship';
  end if;
  if not exists (
    select 1
    from public.tasks t
    join public.modules m
      on (t.module_id, t.project_id, t.release_id) = (m.id, m.project_id, m.release_id)
    where t.project_id = 'a0000000-0000-4000-8000-000000000004'
      and t.release_id = materialized_release_id
      and m.release_id = materialized_release_id
  ) then
    raise exception 'normal materialization did not create same-release module and task rows';
  end if;
end;
$$;

select pass('release constraints and materialization integrity are preserved');
select * from finish();

rollback;
