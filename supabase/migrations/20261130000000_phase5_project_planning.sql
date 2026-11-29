-- Phase 5A: deterministic project planning foundation.

create unique index requirement_analysis_runs_source_identity_idx
  on public.requirement_analysis_runs(
    id, submission_id, submission_version_id, project_id
  );
create unique index requirement_analysis_evidence_manifest_source_identity_idx
  on public.requirement_analysis_evidence_manifests(id, analysis_run_id);
create unique index client_submission_versions_source_identity_idx
  on public.client_submission_versions(id, submission_id, project_id);

create table public.project_plans (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null,
  submission_id uuid not null,
  submission_version_id uuid not null,
  source_analysis_run_id uuid not null,
  evidence_manifest_id uuid not null,
  plan_version integer not null check (plan_version > 0),
  planner_schema_version text not null check (planner_schema_version = 'project_plan_v1'),
  lifecycle_status text not null
    check (lifecycle_status in ('draft', 'validated', 'invalid', 'consumed', 'archived')),
  validation_summary jsonb not null
    check (jsonb_typeof(validation_summary) = 'object'),
  blocking_findings_count integer not null default 0 check (blocking_findings_count >= 0),
  warning_count integer not null default 0 check (warning_count >= 0),
  idempotency_key text not null check (length(btrim(idempotency_key)) > 0),
  idempotency_hash text not null check (idempotency_hash ~ '^[0-9a-f]{64}$'),
  created_by uuid not null,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  constraint project_plans_project_fk foreign key (project_id)
    references public.projects(id) on delete restrict,
  constraint project_plans_created_by_fk foreign key (created_by)
    references public.users(id) on delete restrict,
  constraint project_plans_submission_project_fk
    foreign key (submission_id, project_id)
    references public.client_submissions(id, project_id) on delete restrict,
  constraint project_plans_version_submission_project_fk
    foreign key (submission_version_id, submission_id, project_id)
    references public.client_submission_versions(id, submission_id, project_id) on delete restrict,
  constraint project_plans_analysis_source_fk
    foreign key (source_analysis_run_id, submission_id, submission_version_id, project_id)
    references public.requirement_analysis_runs(id, submission_id, submission_version_id, project_id) on delete restrict,
  constraint project_plans_manifest_source_fk
    foreign key (evidence_manifest_id, source_analysis_run_id)
    references public.requirement_analysis_evidence_manifests(id, analysis_run_id) on delete restrict,
  constraint project_plans_project_id_key unique (project_id, id),
  constraint project_plans_idempotency_key unique (project_id, idempotency_key)
);

create table public.project_plan_modules (
  id uuid primary key,
  plan_id uuid not null,
  project_id uuid not null,
  name text not null check (length(btrim(name)) > 0),
  description text not null check (length(btrim(description)) > 0),
  objective text not null check (length(btrim(objective)) > 0),
  requirement_ids jsonb not null default '[]'::jsonb,
  expected_outputs jsonb not null default '[]'::jsonb,
  position integer not null default 0 check (position >= 0),
  constraint project_plan_modules_plan_fk
    foreign key (plan_id, project_id)
    references public.project_plans(id, project_id) on delete cascade,
  constraint project_plan_modules_id_plan_key unique (id, plan_id)
);

create table public.project_plan_tasks (
  id uuid primary key,
  plan_id uuid not null,
  project_id uuid not null,
  module_id uuid,
  title text not null check (length(btrim(title)) > 0),
  description text not null check (length(btrim(description)) > 0),
  objective text not null,
  task_type text not null check (task_type in ('functional', 'technical', 'supporting')),
  requirement_ids jsonb not null default '[]'::jsonb,
  required_skills jsonb not null default '[]'::jsonb,
  technologies jsonb not null default '[]'::jsonb,
  tools jsonb not null default '[]'::jsonb,
  expected_output text not null,
  complexity text not null check (complexity in ('low', 'medium', 'high')),
  initial_status text not null check (initial_status in ('planned', 'blocked', 'ready')),
  supporting_justification text,
  position integer not null default 0 check (position >= 0),
  constraint project_plan_tasks_plan_fk
    foreign key (plan_id, project_id)
    references public.project_plans(id, project_id) on delete cascade,
  constraint project_plan_tasks_module_fk
    foreign key (module_id, plan_id)
    references public.project_plan_modules(id, plan_id) on delete restrict,
  constraint project_plan_tasks_id_plan_key unique (id, plan_id)
);

create table public.project_plan_dependencies (
  plan_id uuid not null,
  project_id uuid not null,
  source_task_id uuid not null,
  prerequisite_task_id uuid not null,
  dependency_type text not null
    check (dependency_type in ('finish_to_start', 'start_to_start')),
  constraint project_plan_dependencies_plan_fk
    foreign key (plan_id, project_id)
    references public.project_plans(id, project_id) on delete cascade,
  constraint project_plan_dependencies_source_plan_fk
    foreign key (source_task_id, plan_id)
    references public.project_plan_tasks(id, plan_id) on delete cascade,
  constraint project_plan_dependencies_prerequisite_plan_fk
    foreign key (prerequisite_task_id, plan_id)
    references public.project_plan_tasks(id, plan_id) on delete cascade,
  constraint project_plan_dependencies_not_self
    check (source_task_id <> prerequisite_task_id),
  constraint project_plan_dependencies_unique unique (plan_id, source_task_id, prerequisite_task_id)
);

create table public.project_plan_deliverables (
  id uuid primary key,
  plan_id uuid not null,
  project_id uuid not null,
  description text not null check (length(btrim(description)) > 0),
  format_type text,
  requirement_ids jsonb not null default '[]'::jsonb,
  constraint project_plan_deliverables_plan_fk
    foreign key (plan_id, project_id)
    references public.project_plans(id, project_id) on delete cascade,
  constraint project_plan_deliverables_id_plan_key unique (id, plan_id)
);

create table public.project_plan_deliverable_tasks (
  plan_id uuid not null,
  project_id uuid not null,
  deliverable_id uuid not null,
  task_id uuid not null,
  constraint project_plan_deliverable_tasks_plan_fk
    foreign key (plan_id, project_id)
    references public.project_plans(id, project_id) on delete cascade,
  constraint project_plan_deliverable_tasks_deliverable_fk
    foreign key (deliverable_id, plan_id)
    references public.project_plan_deliverables(id, plan_id) on delete cascade,
  constraint project_plan_deliverable_tasks_task_fk
    foreign key (task_id, plan_id)
    references public.project_plan_tasks(id, plan_id) on delete cascade,
  constraint project_plan_deliverable_tasks_unique unique (plan_id, deliverable_id, task_id)
);

create table public.project_plan_acceptance_criteria (
  id uuid primary key,
  plan_id uuid not null,
  project_id uuid not null,
  description text not null check (length(btrim(description)) > 0),
  task_id uuid,
  deliverable_id uuid,
  validation_metadata jsonb not null default '{}'::jsonb,
  constraint project_plan_acceptance_plan_fk
    foreign key (plan_id, project_id)
    references public.project_plans(id, project_id) on delete cascade,
  constraint project_plan_acceptance_task_fk
    foreign key (task_id, plan_id)
    references public.project_plan_tasks(id, plan_id) on delete cascade,
  constraint project_plan_acceptance_deliverable_fk
    foreign key (deliverable_id, plan_id)
    references public.project_plan_deliverables(id, plan_id) on delete cascade,
  constraint project_plan_acceptance_target_check
    check (task_id is not null or deliverable_id is not null)
);

create table public.project_plan_requirements (
  plan_id uuid not null,
  project_id uuid not null,
  requirement_id text not null,
  provenance text not null
    check (provenance in ('client_stated', 'document_extracted', 'ai_inferred', 'client_clarification')),
  extraction_status text not null
    check (extraction_status in ('extracted', 'needs_analysis')),
  lifecycle_status text not null
    check (lifecycle_status in ('eligible', 'excluded', 'withdrawn', 'out_of_scope')),
  eligibility_reason text not null,
  eligible boolean not null,
  description text,
  category text,
  constraint project_plan_requirements_plan_fk
    foreign key (plan_id, project_id)
    references public.project_plans(id, project_id) on delete cascade,
  constraint project_plan_requirements_unique unique (plan_id, requirement_id)
);

create table public.project_plan_requirement_coverage (
  plan_id uuid not null,
  project_id uuid not null,
  requirement_id text not null,
  status text not null check (status in ('covered', 'uncovered', 'excluded')),
  module_ids jsonb not null default '[]'::jsonb,
  task_ids jsonb not null default '[]'::jsonb,
  constraint project_plan_requirement_coverage_plan_fk
    foreign key (plan_id, project_id)
    references public.project_plans(id, project_id) on delete cascade,
  constraint project_plan_requirement_coverage_requirement_fk
    foreign key (plan_id, requirement_id)
    references public.project_plan_requirements(plan_id, requirement_id) on delete cascade,
  constraint project_plan_requirement_coverage_unique unique (plan_id, requirement_id)
);

create table public.project_plan_validation_findings (
  id uuid primary key,
  plan_id uuid not null,
  project_id uuid not null,
  category text not null check (length(btrim(category)) > 0),
  severity text not null check (severity in ('critical', 'high', 'medium', 'low')),
  description text not null check (length(btrim(description)) > 0),
  related_requirement_ids jsonb not null default '[]'::jsonb,
  related_module_ids jsonb not null default '[]'::jsonb,
  related_task_ids jsonb not null default '[]'::jsonb,
  blocks_phase6 boolean not null,
  created_at timestamptz not null default timezone('utc', now()),
  constraint project_plan_validation_findings_plan_fk
    foreign key (plan_id, project_id)
    references public.project_plans(id, project_id) on delete cascade
);

create unique index project_plan_tasks_id_plan_project_idx
  on public.project_plan_tasks(id, plan_id, project_id);
create index project_plan_validation_findings_plan_idx
  on public.project_plan_validation_findings(plan_id, severity);

alter table public.project_plans enable row level security;
alter table public.project_plan_modules enable row level security;
alter table public.project_plan_tasks enable row level security;
alter table public.project_plan_dependencies enable row level security;
alter table public.project_plan_deliverables enable row level security;
alter table public.project_plan_deliverable_tasks enable row level security;
alter table public.project_plan_acceptance_criteria enable row level security;
alter table public.project_plan_requirements enable row level security;
alter table public.project_plan_requirement_coverage enable row level security;
alter table public.project_plan_validation_findings enable row level security;

revoke all on table public.project_plans,
  public.project_plan_modules, public.project_plan_tasks,
  public.project_plan_dependencies, public.project_plan_deliverables,
  public.project_plan_deliverable_tasks, public.project_plan_acceptance_criteria,
  public.project_plan_requirements, public.project_plan_requirement_coverage,
  public.project_plan_validation_findings
  from public, anon, authenticated, service_role;

grant select on table public.project_plans,
  public.project_plan_modules, public.project_plan_tasks,
  public.project_plan_dependencies, public.project_plan_deliverables,
  public.project_plan_deliverable_tasks, public.project_plan_acceptance_criteria,
  public.project_plan_requirements, public.project_plan_requirement_coverage,
  public.project_plan_validation_findings
  to authenticated;

grant all on table public.project_plans,
  public.project_plan_modules, public.project_plan_tasks,
  public.project_plan_dependencies, public.project_plan_deliverables,
  public.project_plan_deliverable_tasks, public.project_plan_acceptance_criteria,
  public.project_plan_requirements, public.project_plan_requirement_coverage,
  public.project_plan_validation_findings
  to service_role;

create policy project_plans_select_owner
on public.project_plans for select to authenticated
using (
  created_by = auth.uid()
  and public.current_app_role() = 'business'
  and exists (
    select 1 from public.projects p
    where p.id = project_id
      and p.created_by = auth.uid()
  )
);

create policy project_plan_modules_select_owner
on public.project_plan_modules for select to authenticated
using (exists (
  select 1 from public.project_plans p
  where p.id = plan_id and p.created_by = auth.uid()
));

create policy project_plan_tasks_select_owner
on public.project_plan_tasks for select to authenticated
using (exists (
  select 1 from public.project_plans p
  where p.id = plan_id and p.created_by = auth.uid()
));

create policy project_plan_dependencies_select_owner
on public.project_plan_dependencies for select to authenticated
using (exists (
  select 1 from public.project_plans p
  where p.id = plan_id and p.created_by = auth.uid()
));

create policy project_plan_deliverables_select_owner
on public.project_plan_deliverables for select to authenticated
using (exists (
  select 1 from public.project_plans p
  where p.id = plan_id and p.created_by = auth.uid()
));

create policy project_plan_deliverable_tasks_select_owner
on public.project_plan_deliverable_tasks for select to authenticated
using (exists (
  select 1 from public.project_plans p
  where p.id = plan_id and p.created_by = auth.uid()
));

create policy project_plan_acceptance_criteria_select_owner
on public.project_plan_acceptance_criteria for select to authenticated
using (exists (
  select 1 from public.project_plans p
  where p.id = plan_id and p.created_by = auth.uid()
));

create policy project_plan_requirements_select_owner
on public.project_plan_requirements for select to authenticated
using (exists (
  select 1 from public.project_plans p
  where p.id = plan_id and p.created_by = auth.uid()
));

create policy project_plan_requirement_coverage_select_owner
on public.project_plan_requirement_coverage for select to authenticated
using (exists (
  select 1 from public.project_plans p
  where p.id = plan_id and p.created_by = auth.uid()
));

create policy project_plan_validation_findings_select_owner
on public.project_plan_validation_findings for select to authenticated
using (exists (
  select 1 from public.project_plans p
  where p.id = plan_id and p.created_by = auth.uid()
));
