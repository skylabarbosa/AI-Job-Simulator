-- Phase 2A: authenticated business-owner submission snapshots.

create extension if not exists pgcrypto;

create table public.client_submissions (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null,
  status text not null default 'draft'
    check (status in ('draft', 'submitted', 'clarification_pending', 'ready_for_blueprint', 'withdrawn', 'closed')),
  created_by uuid not null default auth.uid(),
  draft_raw_submission text,
  draft_structured_payload jsonb,
  draft_domain_key text,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  submitted_at timestamptz,
  constraint client_submissions_project_fk
    foreign key (project_id) references public.projects(id) on delete restrict,
  constraint client_submissions_created_by_fk
    foreign key (created_by) references public.users(id) on delete restrict,
  constraint client_submissions_project_id_key unique (project_id),
  constraint client_submissions_id_project_id_key unique (id, project_id)
);

create table public.client_submission_versions (
  id uuid primary key default gen_random_uuid(),
  submission_id uuid not null,
  project_id uuid not null,
  version integer not null check (version > 0),
  raw_submission text not null,
  structured_payload jsonb not null,
  domain_key text,
  content_hash text not null check (content_hash ~ '^[0-9a-f]{64}$'),
  content_hash_format text not null check (content_hash_format = 'source_submission_v1'),
  created_by uuid not null,
  created_at timestamptz not null default timezone('utc', now()),
  submitted_at timestamptz not null,
  constraint client_submission_versions_submission_project_fk
    foreign key (submission_id, project_id)
    references public.client_submissions(id, project_id) on delete restrict,
  constraint client_submission_versions_created_by_fk
    foreign key (created_by) references public.users(id) on delete restrict,
  constraint client_submission_versions_submission_version_key unique (submission_id, version),
  constraint client_submission_versions_id_submission_key unique (id, submission_id),
  constraint client_submission_versions_id_project_key unique (id, project_id)
);

create index client_submission_versions_project_id_idx
  on public.client_submission_versions (project_id);

create or replace function public.set_client_submission_updated_at()
returns trigger
language plpgsql
set search_path = pg_catalog
as $function$
begin
  new.updated_at = timezone('utc', now());
  return new;
end;
$function$;

create trigger client_submissions_set_updated_at
before update on public.client_submissions
for each row execute function public.set_client_submission_updated_at();

revoke all on function public.set_client_submission_updated_at()
  from public, anon, authenticated, service_role;

create or replace function public.reject_client_submission_version_mutation()
returns trigger
language plpgsql
set search_path = pg_catalog
as $function$
begin
  raise exception 'Submitted client versions are immutable'
    using errcode = '55000';
end;
$function$;

create trigger client_submission_versions_immutable
before update or delete on public.client_submission_versions
for each row execute function public.reject_client_submission_version_mutation();

revoke all on function public.reject_client_submission_version_mutation()
  from public, anon, authenticated, service_role;

alter table public.client_submissions enable row level security;
alter table public.client_submission_versions enable row level security;

revoke all on table public.client_submissions
  from public, anon, authenticated, service_role;
revoke all on table public.client_submission_versions
  from public, anon, authenticated, service_role;

grant select on table public.client_submissions, public.client_submission_versions
  to authenticated;
grant insert (project_id, draft_raw_submission, draft_structured_payload, draft_domain_key)
  on table public.client_submissions to authenticated;
grant update (draft_raw_submission, draft_structured_payload, draft_domain_key)
  on table public.client_submissions to authenticated;

create policy client_submissions_select_owner
on public.client_submissions for select to authenticated
using (
  created_by = auth.uid()
  and public.current_app_role() = 'business'
  and exists (
    select 1
    from public.projects p
    where p.id = project_id
      and p.created_by = auth.uid()
  )
);

create policy client_submissions_insert_owner
on public.client_submissions for insert to authenticated
with check (
  status = 'draft'
  and created_by = auth.uid()
  and public.current_app_role() = 'business'
  and exists (
    select 1
    from public.projects p
    where p.id = project_id
      and p.created_by = auth.uid()
  )
);

create policy client_submissions_update_owner
on public.client_submissions for update to authenticated
using (
  created_by = auth.uid()
  and public.current_app_role() = 'business'
  and exists (
    select 1
    from public.projects p
    where p.id = project_id
      and p.created_by = auth.uid()
  )
)
with check (
  created_by = auth.uid()
  and public.current_app_role() = 'business'
  and exists (
    select 1
    from public.projects p
    where p.id = project_id
      and p.created_by = auth.uid()
  )
);

create policy client_submission_versions_select_owner
on public.client_submission_versions for select to authenticated
using (
  created_by = auth.uid()
  and public.current_app_role() = 'business'
  and exists (
    select 1
    from public.client_submissions s
    join public.projects p on p.id = s.project_id
    where s.id = submission_id
      and s.project_id = client_submission_versions.project_id
      and s.created_by = auth.uid()
      and p.created_by = auth.uid()
  )
);

-- Resolve pgcrypto's actual extension schema once, then pin it in this private
-- helper so SECURITY DEFINER code never searches an untrusted schema for digest.
do $migration$
declare
  crypto_schema text;
begin
  select n.nspname
    into crypto_schema
    from pg_catalog.pg_extension e
    join pg_catalog.pg_namespace n on n.oid = e.extnamespace
   where e.extname = 'pgcrypto';

  if crypto_schema is null then
    raise exception 'pgcrypto must be installed before client submission hashing';
  end if;

  execute pg_catalog.format(
    'create or replace function public.client_submission_source_hash(canonical_input jsonb)
       returns text
       language sql
       immutable
       strict
       set search_path = pg_catalog
     as $hash$
       select pg_catalog.encode(
         %I.digest(pg_catalog.convert_to(canonical_input::text, ''UTF8''), ''sha256''),
         ''hex''
       )
     $hash$',
    crypto_schema
  );
end;
$migration$;

revoke all on function public.client_submission_source_hash(jsonb)
  from public, anon, authenticated, service_role;

create or replace function public.submit_client_submission_version(
  target_submission_id uuid,
  raw_submission text,
  structured_payload jsonb,
  domain_key text
)
returns public.client_submission_versions
language plpgsql
security definer
set search_path = pg_catalog
as $function$
declare
  actor_id uuid;
  target_project_id uuid;
  next_version integer;
  submitted_time timestamptz := pg_catalog.clock_timestamp();
  canonical_input jsonb;
  inserted_version public.client_submission_versions%rowtype;
begin
  if auth.jwt() ->> 'role' is distinct from 'authenticated' then
    raise exception 'An authenticated user is required'
      using errcode = '42501';
  end if;

  actor_id := auth.uid();
  if actor_id is null then
    raise exception 'An authenticated user is required'
      using errcode = '42501';
  end if;

  if raw_submission is null or structured_payload is null then
    raise exception 'Submitted content is required'
      using errcode = '22023';
  end if;

  select s.project_id
    into target_project_id
    from public.client_submissions s
    join public.projects p on p.id = s.project_id
    join public.users u on u.id = actor_id
   where s.id = target_submission_id
     and s.created_by = actor_id
     and p.created_by = actor_id
     and u.role = 'business'
   for update of s;

  if not found then
    raise exception 'Submission is not owned by an authenticated business project owner'
      using errcode = '42501';
  end if;

  select coalesce(pg_catalog.max(v.version), 0) + 1
    into next_version
    from public.client_submission_versions v
   where v.submission_id = target_submission_id;

  canonical_input := pg_catalog.jsonb_build_object(
    'format', 'skillup.client-submission.v1',
    'version', next_version,
    'domain_key', domain_key,
    'raw_submission', raw_submission,
    'structured_payload', structured_payload
  );

  insert into public.client_submission_versions (
    submission_id,
    project_id,
    version,
    raw_submission,
    structured_payload,
    domain_key,
    content_hash,
    content_hash_format,
    created_by,
    created_at,
    submitted_at
  )
  values (
    target_submission_id,
    target_project_id,
    next_version,
    raw_submission,
    structured_payload,
    domain_key,
    public.client_submission_source_hash(canonical_input),
    'source_submission_v1',
    actor_id,
    submitted_time,
    submitted_time
  )
  returning * into inserted_version;

  update public.client_submissions
     set status = 'submitted',
         submitted_at = submitted_time
   where id = target_submission_id;

  return inserted_version;
end;
$function$;

revoke all on function public.submit_client_submission_version(uuid, text, jsonb, text)
  from public, anon, authenticated, service_role;
grant execute on function public.submit_client_submission_version(uuid, text, jsonb, text)
  to authenticated;
