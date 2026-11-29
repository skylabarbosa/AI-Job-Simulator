begin;

select plan(1);

select ok(
  to_regclass('public.project_plans') is not null
  and to_regclass('public.project_plan_tasks') is not null
  and to_regclass('public.project_plan_dependencies') is not null
  and to_regclass('public.project_plan_validation_findings') is not null,
  'Phase 5 planning tables are present'
);

insert into auth.users (
  id, aud, role, email, encrypted_password, email_confirmed_at,
  raw_app_meta_data, raw_user_meta_data, created_at, updated_at
) values (
  'a7000000-0000-4000-8000-000000000001', 'authenticated', 'authenticated',
  'phase5-db@example.test', '', now(), '{"provider":"email","providers":["email"]}',
  '{"role":"business"}', now(), now()
);

insert into public.projects (id, name, slug, created_by)
values ('a7100000-0000-4000-8000-000000000001', 'Phase 5 DB', 'phase5-db',
        'a7000000-0000-4000-8000-000000000001');

rollback;
