-- Phase A: persistent, versioned, client-confirmed requirement baselines.

create table public.requirement_baselines (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null,
  submission_id uuid not null,
  submission_version_id uuid not null,
  baseline_version integer not null check (baseline_version >= 1),
  revision integer not null default 1 check (revision >= 1),
  status text not null default 'draft'
    check (status in ('draft', 'confirmed')),
  is_current boolean not null default true,
  source_extraction_run_id uuid,
  created_by uuid not null references public.users(id) on delete restrict,
  confirmed_by uuid references public.users(id) on delete restrict,
  confirmed_at timestamptz,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  constraint requirement_baselines_submission_project_fk
    foreign key (submission_id, project_id)
    references public.client_submissions(id, project_id) on delete restrict,
  constraint requirement_baselines_version_submission_fk
    foreign key (submission_version_id, submission_id)
    references public.client_submission_versions(id, submission_id) on delete restrict,
  constraint requirement_baselines_version_project_fk
    foreign key (submission_version_id, project_id)
    references public.client_submission_versions(id, project_id) on delete restrict,
  constraint requirement_baselines_extraction_version_fk
    foreign key (source_extraction_run_id, submission_version_id)
    references public.client_submission_extractions(id, submission_version_id) on delete restrict,
  constraint requirement_baselines_confirmed_shape_check
    check (
      (status = 'confirmed' and confirmed_by is not null and confirmed_at is not null)
      or (status = 'draft' and confirmed_by is null and confirmed_at is null)
    ),
  constraint requirement_baselines_version_key unique (submission_id, submission_version_id, baseline_version)
);

create unique index requirement_baselines_one_current_submission_version_idx
  on public.requirement_baselines (submission_id, submission_version_id)
  where is_current;
create index requirement_baselines_project_current_idx
  on public.requirement_baselines (project_id, is_current, baseline_version desc);

create table public.requirement_baseline_items (
  id uuid primary key default gen_random_uuid(),
  baseline_id uuid not null references public.requirement_baselines(id) on delete cascade,
  requirement_id text not null check (length(btrim(requirement_id)) > 0),
  state text not null check (state in ('ai_proposed', 'client_confirmed', 'rejected', 'removed')),
  category text not null check (length(btrim(category)) > 0),
  description text not null check (length(btrim(description)) > 0),
  priority text,
  source_type text not null check (source_type in ('field', 'attachment', 'client', 'clarification', 'correction')),
  source_reference text not null,
  evidence_text text,
  provenance text not null check (
    provenance in ('client_stated', 'document_extracted', 'ai_inferred', 'client_clarification', 'client_correction')
  ),
  source_requirement_ids jsonb not null default '[]'::jsonb
    check (jsonb_typeof(source_requirement_ids) = 'array'),
  clarification_notes jsonb not null default '[]'::jsonb
    check (jsonb_typeof(clarification_notes) = 'array'),
  confirmed_by uuid references public.users(id) on delete restrict,
  confirmed_at timestamptz,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  constraint requirement_baseline_items_confirmed_shape_check
    check (
      (state = 'client_confirmed' and confirmed_by is not null and confirmed_at is not null)
      or (state <> 'client_confirmed')
    ),
  constraint requirement_baseline_items_baseline_requirement_key
    unique (baseline_id, requirement_id)
);

create index requirement_baseline_items_baseline_state_idx
  on public.requirement_baseline_items (baseline_id, state);

create table public.requirement_baseline_change_history (
  id uuid primary key default gen_random_uuid(),
  baseline_id uuid not null references public.requirement_baselines(id) on delete restrict,
  previous_baseline_id uuid references public.requirement_baselines(id) on delete restrict,
  requirement_id text,
  action text not null check (
    action in ('sync', 'add', 'clarify', 'correct', 'reject', 'remove', 'confirm')
  ),
  actor_id uuid not null references public.users(id) on delete restrict,
  actor_role text not null,
  request_id uuid not null,
  before_json jsonb not null,
  after_json jsonb not null,
  provenance text not null,
  created_at timestamptz not null default timezone('utc', now()),
  constraint requirement_baseline_change_history_request_key
    unique (actor_id, request_id)
);

create index requirement_baseline_change_history_baseline_created_idx
  on public.requirement_baseline_change_history (baseline_id, created_at desc);

create table public.requirement_baseline_confirmations (
  id uuid primary key default gen_random_uuid(),
  baseline_id uuid not null references public.requirement_baselines(id) on delete restrict,
  confirmed_by uuid not null references public.users(id) on delete restrict,
  requirement_ids jsonb not null
    check (jsonb_typeof(requirement_ids) = 'array'),
  request_id uuid not null,
  confirmed_at timestamptz not null default timezone('utc', now()),
  constraint requirement_baseline_confirmations_request_key
    unique (baseline_id, confirmed_by, request_id)
);

create index requirement_baseline_confirmations_baseline_created_idx
  on public.requirement_baseline_confirmations (baseline_id, confirmed_at desc);

alter table public.requirement_baselines enable row level security;
alter table public.requirement_baseline_items enable row level security;
alter table public.requirement_baseline_change_history enable row level security;
alter table public.requirement_baseline_confirmations enable row level security;

revoke all on table public.requirement_baselines,
  public.requirement_baseline_items, public.requirement_baseline_change_history,
  public.requirement_baseline_confirmations
  from public, anon, authenticated;

grant select on table public.requirement_baselines,
  public.requirement_baseline_items, public.requirement_baseline_change_history,
  public.requirement_baseline_confirmations
  to authenticated;

grant all on table public.requirement_baselines,
  public.requirement_baseline_items, public.requirement_baseline_change_history,
  public.requirement_baseline_confirmations
  to service_role;

create policy requirement_baselines_select_owner
on public.requirement_baselines for select to authenticated
using (
  created_by = auth.uid()
  and public.current_app_role() = 'business'
);

create policy requirement_baseline_items_select_owner
on public.requirement_baseline_items for select to authenticated
using (
  exists (
    select 1 from public.requirement_baselines b
    where b.id = requirement_baseline_items.baseline_id
      and b.created_by = auth.uid()
  )
  and public.current_app_role() = 'business'
);

create policy requirement_baseline_change_history_select_owner
on public.requirement_baseline_change_history for select to authenticated
using (
  exists (
    select 1 from public.requirement_baselines b
    where b.id = requirement_baseline_change_history.baseline_id
      and b.created_by = auth.uid()
  )
  and public.current_app_role() = 'business'
);

create policy requirement_baseline_confirmations_select_owner
on public.requirement_baseline_confirmations for select to authenticated
using (
  exists (
    select 1 from public.requirement_baselines b
    where b.id = requirement_baseline_confirmations.baseline_id
      and b.created_by = auth.uid()
  )
  and public.current_app_role() = 'business'
);

create or replace function public.sync_requirement_baseline(
  target_submission_id uuid,
  target_version_id uuid,
  target_extraction_run_id uuid,
  proposed_requirements jsonb
)
returns uuid
language plpgsql
security definer
set search_path = pg_catalog
as $function$
declare
  extraction_row public.client_submission_extractions%rowtype;
  target_project_id uuid;
  actor_id uuid;
  latest_baseline public.requirement_baselines%rowtype;
  new_baseline_id uuid;
  next_version integer;
  proposal jsonb;
  existing_item public.requirement_baseline_items%rowtype;
  stable_id text;
begin
  if auth.role() <> 'service_role' then
    raise exception 'Service role required' using errcode = '42501';
  end if;
  if pg_catalog.jsonb_typeof(proposed_requirements) <> 'array' then
    raise exception 'Proposed requirements must be a JSON array' using errcode = '22023';
  end if;

  select * into extraction_row
    from public.client_submission_extractions
   where id = target_extraction_run_id
     and submission_id = target_submission_id
     and submission_version_id = target_version_id
     and extraction_status = 'completed'
  for share;
  if not found then
    raise exception 'Completed extraction run not found' using errcode = 'P0002';
  end if;

  target_project_id := extraction_row.project_id;
  actor_id := extraction_row.requested_by;

  select * into latest_baseline
    from public.requirement_baselines
   where submission_id = target_submission_id
     and submission_version_id = target_version_id
     and is_current
  for update;

  if found then
    next_version := latest_baseline.baseline_version + 1;
  else
    next_version := 1;
  end if;

  update public.requirement_baselines
     set is_current = false, updated_at = pg_catalog.clock_timestamp()
   where submission_id = target_submission_id
     and submission_version_id = target_version_id
     and is_current;

  insert into public.requirement_baselines (
    project_id, submission_id, submission_version_id, baseline_version,
    revision, status, is_current, source_extraction_run_id, created_by
  ) values (
    target_project_id, target_submission_id, target_version_id, next_version,
    1, 'draft', true, target_extraction_run_id, actor_id
  ) returning id into new_baseline_id;

  if latest_baseline.id is not null then
    insert into public.requirement_baseline_items (
      baseline_id, requirement_id, state, category, description, priority,
      source_type, source_reference, evidence_text, provenance,
      source_requirement_ids, clarification_notes, confirmed_by, confirmed_at
    )
    select
      new_baseline_id, requirement_id, state, category, description, priority,
      source_type, source_reference, evidence_text, provenance,
      source_requirement_ids, clarification_notes, confirmed_by, confirmed_at
      from public.requirement_baseline_items
     where baseline_id = latest_baseline.id;
  end if;

  for proposal in select value from pg_catalog.jsonb_array_elements(proposed_requirements)
  loop
    stable_id := proposal->>'requirement_id';
    if stable_id is null or pg_catalog.length(pg_catalog.btrim(stable_id)) = 0 then
      continue;
    end if;
    if not exists (
      select 1
        from public.requirement_baseline_items i
       where i.baseline_id = new_baseline_id
         and i.requirement_id = stable_id
    ) then
      if latest_baseline.id is not null then
        select i.* into existing_item
          from public.requirement_baseline_items i
         where i.baseline_id = latest_baseline.id
           and (
             i.requirement_id = stable_id
             or i.source_requirement_ids @> pg_catalog.jsonb_build_array(stable_id)
             or (
               pg_catalog.lower(pg_catalog.btrim(i.description)) =
               pg_catalog.lower(pg_catalog.btrim(proposal->>'description'))
               and i.category = proposal->>'category'
             )
           )
         limit 1;
      end if;
      if found and existing_item.requirement_id is not null then
        update public.requirement_baseline_items
           set source_requirement_ids =
             case when source_requirement_ids @> pg_catalog.jsonb_build_array(stable_id)
                  then source_requirement_ids
                  else source_requirement_ids || pg_catalog.jsonb_build_array(stable_id)
             end,
               updated_at = pg_catalog.clock_timestamp()
         where baseline_id = new_baseline_id
           and requirement_id = existing_item.requirement_id;
      else
        insert into public.requirement_baseline_items (
          baseline_id, requirement_id, state, category, description, priority,
          source_type, source_reference, evidence_text, provenance,
          source_requirement_ids
        ) values (
          new_baseline_id, stable_id, 'ai_proposed', proposal->>'category',
          proposal->>'description', proposal->>'priority',
          proposal->>'source_type', proposal->>'source_reference',
          proposal->>'evidence_text', proposal->>'provenance',
          pg_catalog.jsonb_build_array(stable_id)
        );
      end if;
    end if;
  end loop;

  insert into public.requirement_baseline_change_history (
    baseline_id, previous_baseline_id, action, actor_id, actor_role,
    request_id, before_json, after_json, provenance
  ) values (
    new_baseline_id,
    nullif(latest_baseline.id, '00000000-0000-0000-0000-000000000000'::uuid),
    'sync', actor_id, 'system', gen_random_uuid(), '[]'::jsonb,
    proposed_requirements, 'ai_inferred'
  );

  return new_baseline_id;
end;
$function$;

revoke all on function public.sync_requirement_baseline(uuid, uuid, uuid, jsonb) from public, anon, authenticated;
grant execute on function public.sync_requirement_baseline(uuid, uuid, uuid, jsonb) to service_role;

create or replace function public.apply_requirement_baseline_change(
  target_baseline_id uuid,
  expected_revision integer,
  client_request_id uuid,
  change_payload jsonb
)
returns uuid
language plpgsql
security definer
set search_path = pg_catalog
as $function$
declare
  actor_id uuid := auth.uid();
  target_baseline public.requirement_baselines%rowtype;
  previous_item public.requirement_baseline_items%rowtype;
  new_baseline_id uuid;
  action_name text := change_payload->>'action';
  stable_id text := change_payload->>'requirement_id';
  duplicate_change public.requirement_baseline_change_history%rowtype;
begin
  if actor_id is null or public.current_app_role() <> 'business' then
    raise exception 'Business client authentication is required' using errcode = '42501';
  end if;

  select * into target_baseline
    from public.requirement_baselines
   where id = target_baseline_id
     and is_current
  for update;
  if not found or target_baseline.created_by <> actor_id then
    raise exception 'Requirement baseline not found' using errcode = 'P0002';
  end if;
  if target_baseline.revision <> expected_revision then
    raise exception 'Requirement baseline changed concurrently' using errcode = '40001';
  end if;
  if target_baseline.status = 'confirmed' then
    raise exception 'Confirmed baselines require a new draft baseline version' using errcode = '55000';
  end if;

  select * into duplicate_change
    from public.requirement_baseline_change_history
   where actor_id = actor_id
     and request_id = client_request_id;
  if found then
    return duplicate_change.baseline_id;
  end if;
  if action_name not in ('add','clarify','correct','reject','remove') then
    raise exception 'Unsupported baseline action' using errcode = '22023';
  end if;

  insert into public.requirement_baselines (
    project_id, submission_id, submission_version_id, baseline_version,
    revision, status, is_current, source_extraction_run_id, created_by
  ) values (
    target_baseline.project_id, target_baseline.submission_id, target_baseline.submission_version_id,
    target_baseline.baseline_version + 1, target_baseline.revision + 1,
    'draft', true, target_baseline.source_extraction_run_id, target_baseline.created_by
  ) returning id into new_baseline_id;

  update public.requirement_baselines
     set is_current = false, updated_at = pg_catalog.clock_timestamp()
   where id = target_baseline_id;

  insert into public.requirement_baseline_items (
    baseline_id, requirement_id, state, category, description, priority,
    source_type, source_reference, evidence_text, provenance,
    source_requirement_ids, clarification_notes, confirmed_by, confirmed_at
  )
  select
    new_baseline_id, requirement_id, state, category, description, priority,
    source_type, source_reference, evidence_text, provenance,
    source_requirement_ids, clarification_notes, confirmed_by, confirmed_at
    from public.requirement_baseline_items
   where baseline_id = target_baseline_id;

  if action_name = 'add' then
    stable_id := change_payload->>'requirement_id';
    if stable_id is null or pg_catalog.length(pg_catalog.btrim(stable_id)) = 0 then
      raise exception 'A requirement ID is required' using errcode = '22023';
    end if;
    if exists (
      select 1 from public.requirement_baseline_items
      where baseline_id = new_baseline_id and requirement_id = stable_id
    ) then
      raise exception 'Requirement ID already exists' using errcode = '23505';
    end if;
    insert into public.requirement_baseline_items (
      baseline_id, requirement_id, state, category, description, priority,
      source_type, source_reference, evidence_text, provenance,
      source_requirement_ids, confirmed_by, confirmed_at
    ) values (
      new_baseline_id, stable_id, 'client_confirmed',
      change_payload->>'category', change_payload->>'description',
      change_payload->>'priority', 'client', 'client-request',
      change_payload->>'description', 'client_stated',
      pg_catalog.jsonb_build_array(stable_id), actor_id, pg_catalog.clock_timestamp()
    );
  elsif action_name in ('reject','remove','clarify','correct') then
    select * into previous_item
      from public.requirement_baseline_items
     where baseline_id = new_baseline_id and requirement_id = stable_id
    for update;
    if not found then
      raise exception 'Baseline requirement not found' using errcode = 'P0002';
    end if;
    if action_name = 'reject' then
      update public.requirement_baseline_items
         set state = 'rejected', confirmed_by = null, confirmed_at = null,
             updated_at = pg_catalog.clock_timestamp()
       where id = previous_item.id;
    elsif action_name = 'remove' then
      update public.requirement_baseline_items
         set state = 'removed', confirmed_by = null, confirmed_at = null,
             updated_at = pg_catalog.clock_timestamp()
       where id = previous_item.id;
    elsif action_name = 'clarify' then
      update public.requirement_baseline_items
         set clarification_notes =
               clarification_notes || pg_catalog.jsonb_build_array(
                 pg_catalog.jsonb_build_object(
                   'text', change_payload->>'text',
                   'actor_id', actor_id,
                   'created_at', pg_catalog.clock_timestamp()
                 )
               ),
             source_type = 'clarification',
             provenance = 'client_clarification',
             updated_at = pg_catalog.clock_timestamp()
       where id = previous_item.id;
    elsif action_name = 'correct' then
      update public.requirement_baseline_items
         set description = coalesce(change_payload->>'description', description),
             category = coalesce(change_payload->>'category', category),
             priority = change_payload->>'priority',
             state = 'client_confirmed',
             source_type = 'correction',
             provenance = 'client_correction',
             confirmed_by = actor_id,
             confirmed_at = pg_catalog.clock_timestamp(),
             updated_at = pg_catalog.clock_timestamp()
       where id = previous_item.id;
    end if;
  end if;

  insert into public.requirement_baseline_change_history (
    baseline_id, previous_baseline_id, requirement_id, action,
    actor_id, actor_role, request_id, before_json, after_json, provenance
  ) values (
    new_baseline_id, target_baseline_id, stable_id, action_name,
    actor_id, 'business', client_request_id,
    pg_catalog.to_jsonb(previous_item),
    change_payload,
    case when action_name = 'clarify' then 'client_clarification'
         when action_name = 'correct' then 'client_correction'
         else 'client_stated' end
  );

  return new_baseline_id;
end;
$function$;

revoke all on function public.apply_requirement_baseline_change(uuid, integer, uuid, jsonb) from public, anon, service_role;
grant execute on function public.apply_requirement_baseline_change(uuid, integer, uuid, jsonb) to authenticated;

create or replace function public.confirm_requirement_baseline(
  target_baseline_id uuid,
  expected_revision integer,
  client_request_id uuid,
  requirement_ids jsonb
)
returns uuid
language plpgsql
security definer
set search_path = pg_catalog
as $function$
declare
  actor_id uuid := auth.uid();
  target_baseline public.requirement_baselines%rowtype;
  selected_count integer;
  duplicate_confirmation public.requirement_baseline_confirmations%rowtype;
begin
  if actor_id is null or public.current_app_role() <> 'business' then
    raise exception 'Business client authentication is required' using errcode = '42501';
  end if;
  if pg_catalog.jsonb_typeof(requirement_ids) <> 'array'
     or pg_catalog.jsonb_array_length(requirement_ids) = 0 then
    raise exception 'At least one requirement must be explicitly confirmed' using errcode = '22023';
  end if;

  select * into target_baseline
    from public.requirement_baselines
   where id = target_baseline_id and is_current
  for update;
  if not found or target_baseline.created_by <> actor_id then
    raise exception 'Requirement baseline not found' using errcode = 'P0002';
  end if;
  if target_baseline.revision <> expected_revision then
    raise exception 'Requirement baseline changed concurrently' using errcode = '40001';
  end if;

  select count(*) into selected_count
    from public.requirement_baseline_items i
   where i.baseline_id = target_baseline_id
     and i.state in ('ai_proposed','client_confirmed')
     and requirement_ids @> pg_catalog.jsonb_build_array(i.requirement_id);
  if selected_count = 0 then
    raise exception 'No active requirements were selected for confirmation' using errcode = 'P0002';
  end if;

  select * into duplicate_confirmation
    from public.requirement_baseline_confirmations
   where baseline_id = target_baseline_id
     and confirmed_by = actor_id
     and request_id = client_request_id;
  if found then
    return target_baseline_id;
  end if;

  update public.requirement_baseline_items
     set state = 'client_confirmed',
         confirmed_by = actor_id,
         confirmed_at = pg_catalog.clock_timestamp(),
         updated_at = pg_catalog.clock_timestamp()
   where baseline_id = target_baseline_id
     and state = 'ai_proposed'
     and requirement_ids @> pg_catalog.jsonb_build_array(requirement_id);

  insert into public.requirement_baseline_confirmations (
    baseline_id, confirmed_by, requirement_ids, request_id
  ) values (
    target_baseline_id, actor_id, requirement_ids, client_request_id
  );

  if not exists (
    select 1 from public.requirement_baseline_items
    where baseline_id = target_baseline_id and state = 'ai_proposed'
  ) then
    update public.requirement_baselines
       set status = 'confirmed',
           confirmed_by = actor_id,
           confirmed_at = pg_catalog.clock_timestamp(),
           updated_at = pg_catalog.clock_timestamp()
     where id = target_baseline_id;
  end if;

  insert into public.requirement_baseline_change_history (
    baseline_id, previous_baseline_id, action, actor_id, actor_role,
    request_id, before_json, after_json, provenance
  ) values (
    target_baseline_id, null, 'confirm', actor_id, 'business',
    client_request_id, '[]'::jsonb, requirement_ids, 'client_confirmation'
  );
  return target_baseline_id;
end;
$function$;

revoke all on function public.confirm_requirement_baseline(uuid, integer, uuid, jsonb) from public, anon, service_role;
grant execute on function public.confirm_requirement_baseline(uuid, integer, uuid, jsonb) to authenticated;
