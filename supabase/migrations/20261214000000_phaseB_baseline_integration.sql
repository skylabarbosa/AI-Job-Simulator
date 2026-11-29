-- Phase B: make confirmed requirement baselines the authoritative planning source.

create unique index requirement_baselines_id_version_idx
  on public.requirement_baselines (id, baseline_version);

alter table public.client_submission_extractions
  add column source_baseline_id uuid,
  add column source_baseline_version integer;

alter table public.requirement_analysis_runs
  add column source_baseline_id uuid,
  add column source_baseline_version integer;

alter table public.project_plans
  add column source_baseline_id uuid,
  add column source_baseline_version integer;

alter table public.project_plan_generation_runs
  add column source_baseline_id uuid,
  add column source_baseline_version integer;

alter table public.project_blueprint_versions
  add column source_baseline_id uuid,
  add column source_baseline_version integer;

alter table public.project_plan_acceptance_criteria
  add column requirement_ids jsonb not null default '[]'::jsonb
    check (jsonb_typeof(requirement_ids) = 'array');

alter table public.project_plans
  add constraint project_plans_confirmed_baseline_shape_check
    check (
      (lifecycle_status <> 'validated')
      or (source_baseline_id is not null and source_baseline_version is not null)
    ) not valid;

alter table public.project_plans
  add constraint project_plans_source_baseline_fk
    foreign key (source_baseline_id, source_baseline_version)
    references public.requirement_baselines(id, baseline_version) on delete restrict;

alter table public.project_plan_generation_runs
  add constraint project_plan_generation_runs_baseline_fk
    foreign key (source_baseline_id, source_baseline_version)
    references public.requirement_baselines(id, baseline_version) on delete restrict;

alter table public.project_blueprint_versions
  add constraint project_blueprint_versions_baseline_fk
    foreign key (source_baseline_id, source_baseline_version)
    references public.requirement_baselines(id, baseline_version) on delete restrict;

alter table public.client_submission_extractions
  add constraint client_submission_extractions_baseline_fk
    foreign key (source_baseline_id, source_baseline_version)
    references public.requirement_baselines(id, baseline_version) on delete restrict;

alter table public.requirement_analysis_runs
  add constraint requirement_analysis_runs_baseline_fk
    foreign key (source_baseline_id, source_baseline_version)
    references public.requirement_baselines(id, baseline_version) on delete restrict;

update public.project_plans p
   set source_baseline_id = b.id,
       source_baseline_version = b.baseline_version
  from public.requirement_baselines b
 where b.submission_id = p.submission_id
   and b.submission_version_id = p.submission_version_id
   and b.status = 'confirmed'
   and b.is_current
   and p.source_baseline_id is null;

create or replace function public.assign_project_plan_confirmed_baseline()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $function$
declare
  confirmed_baseline public.requirement_baselines%rowtype;
begin
  select b.*
    into confirmed_baseline
    from public.requirement_baselines b
   where b.submission_id = new.submission_id
     and b.submission_version_id = new.submission_version_id
     and b.status = 'confirmed'
     and b.is_current
   order by b.baseline_version desc
   limit 1;

  if new.lifecycle_status = 'validated' then
    if not found then
      raise exception 'A valid confirmed requirement baseline is required'
        using errcode = '55000';
    end if;
    new.source_baseline_id := confirmed_baseline.id;
    new.source_baseline_version := confirmed_baseline.baseline_version;
  end if;
  return new;
end;
$function$;

create trigger project_plans_assign_confirmed_baseline
before insert on public.project_plans
for each row execute function public.assign_project_plan_confirmed_baseline();

create or replace function public.assign_generation_confirmed_baseline()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $function$
declare
  confirmed_baseline public.requirement_baselines%rowtype;
begin
  select b.*
    into confirmed_baseline
    from public.requirement_baselines b
   where b.submission_id = new.submission_id
     and b.submission_version_id = new.submission_version_id
     and b.status = 'confirmed'
     and b.is_current
   order by b.baseline_version desc
   limit 1;
  if not found then
    raise exception 'A valid confirmed requirement baseline is required'
      using errcode = '55000';
  end if;
  new.source_baseline_id := confirmed_baseline.id;
  new.source_baseline_version := confirmed_baseline.baseline_version;
  return new;
end;
$function$;

create trigger plan_generation_runs_assign_confirmed_baseline
before insert on public.project_plan_generation_runs
for each row execute function public.assign_generation_confirmed_baseline();

create or replace function public.assign_blueprint_confirmed_baseline()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $function$
declare
  source_plan public.project_plans%rowtype;
  confirmed_baseline public.requirement_baselines%rowtype;
begin
  select p.* into source_plan
    from public.project_plans p
   where p.id = new.source_plan_id
     and p.project_id = new.project_id
     and p.lifecycle_status = 'validated';
  if not found or source_plan.source_baseline_id is null then
    raise exception 'A validated plan linked to a confirmed baseline is required'
      using errcode = '55000';
  end if;
  select b.* into confirmed_baseline
    from public.requirement_baselines b
   where b.id = source_plan.source_baseline_id
     and b.status = 'confirmed'
     and b.is_current;
  if not found then
    raise exception 'The blueprint source baseline is stale or unconfirmed'
      using errcode = '55000';
  end if;
  new.source_baseline_id := confirmed_baseline.id;
  new.source_baseline_version := confirmed_baseline.baseline_version;
  return new;
end;
$function$;

create trigger blueprint_versions_assign_confirmed_baseline
before insert on public.project_blueprint_versions
for each row execute function public.assign_blueprint_confirmed_baseline();

create or replace function public.mark_baseline_downstream_stale()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
begin
  update public.project_plans p
     set lifecycle_status = 'stale',
         updated_at = pg_catalog.clock_timestamp()
   where p.submission_id = new.submission_id
     and p.submission_version_id = new.submission_version_id
     and p.source_baseline_id is distinct from new.id
     and p.lifecycle_status <> 'stale';
  return new;
end;
$function$;

create trigger requirement_baselines_mark_downstream_stale
after insert or update of status, revision, is_current
on public.requirement_baselines
for each row execute function public.mark_baseline_downstream_stale();

create or replace function public.mark_baseline_item_downstream_stale()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
declare
  baseline_row public.requirement_baselines%rowtype;
begin
  if tg_op = 'DELETE' then
    select b.* into baseline_row
      from public.requirement_baselines b
     where b.id = old.baseline_id;
  else
    select b.* into baseline_row
      from public.requirement_baselines b
     where b.id = new.baseline_id;
  end if;

  update public.project_plans p
     set lifecycle_status = 'stale',
         updated_at = pg_catalog.clock_timestamp()
   where p.submission_id = baseline_row.submission_id
     and p.submission_version_id = baseline_row.submission_version_id
     and p.source_baseline_id is distinct from baseline_row.id
     and p.lifecycle_status <> 'stale';
  if tg_op = 'DELETE' then
    return old;
  end if;
  return new;
end;
$function$;

create trigger requirement_baseline_items_mark_downstream_stale
after insert or update or delete on public.requirement_baseline_items
for each row execute function public.mark_baseline_item_downstream_stale();
