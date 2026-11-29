-- Phase 4: append-only analysis runs and client clarification evidence.

create unique index client_submission_extractions_id_version_idx
  on public.client_submission_extractions (id, submission_version_id);

create table public.requirement_analysis_runs (
  id uuid primary key default gen_random_uuid(),
  extraction_run_id uuid not null,
  submission_id uuid not null,
  submission_version_id uuid not null,
  project_id uuid not null,
  requested_by uuid not null,
  analysis_mode text not null check (analysis_mode in ('initial', 'reanalysis')),
  evidence_hash text not null check (evidence_hash ~ '^[0-9a-f]{64}$'),
  analysis_status text not null check (analysis_status in ('processing', 'completed', 'failed')),
  provider text,
  model text,
  prompt_version text not null,
  error_message text,
  started_at timestamptz not null default timezone('utc', now()),
  completed_at timestamptz,
  created_at timestamptz not null default timezone('utc', now()),
  constraint requirement_analysis_runs_extraction_version_fk
    foreign key (extraction_run_id, submission_version_id)
    references public.client_submission_extractions(id, submission_version_id) on delete restrict,
  constraint requirement_analysis_runs_submission_project_fk
    foreign key (submission_id, project_id)
    references public.client_submissions(id, project_id) on delete restrict,
  constraint requirement_analysis_runs_version_submission_fk
    foreign key (submission_version_id, submission_id)
    references public.client_submission_versions(id, submission_id) on delete restrict,
  constraint requirement_analysis_runs_version_project_fk
    foreign key (submission_version_id, project_id)
    references public.client_submission_versions(id, project_id) on delete restrict,
  constraint requirement_analysis_runs_requested_by_fk
    foreign key (requested_by) references public.users(id) on delete restrict,
  constraint requirement_analysis_runs_completed_shape_check
    check (analysis_status <> 'completed' or completed_at is not null)
);

create unique index requirement_analysis_runs_id_version_idx
  on public.requirement_analysis_runs (id, submission_version_id);
create index requirement_analysis_runs_extraction_created_idx
  on public.requirement_analysis_runs (extraction_run_id, created_at desc);
create unique index requirement_analysis_runs_one_processing_evidence_idx
  on public.requirement_analysis_runs (extraction_run_id, evidence_hash)
  where analysis_status = 'processing';

create table public.requirement_analysis_findings (
  id uuid primary key default gen_random_uuid(),
  analysis_run_id uuid not null,
  finding_index integer not null check (finding_index >= 0),
  category text not null check (
    category in (
      'missing_information', 'ambiguity', 'conflict',
      'incomplete_acceptance_criteria', 'unclear_dependency'
    )
  ),
  description text not null check (length(btrim(description)) > 0),
  related_requirement_ids jsonb not null
    check (jsonb_typeof(related_requirement_ids) = 'array'),
  supporting_evidence jsonb not null
    check (jsonb_typeof(supporting_evidence) = 'array'),
  why_clarification_is_necessary text not null check (length(btrim(why_clarification_is_necessary)) > 0),
  severity text not null check (severity in ('critical', 'high', 'medium', 'low')),
  provenance text not null default 'ai_inferred' check (provenance = 'ai_inferred'),
  clarification_required boolean not null,
  analysis_status text not null check (
    analysis_status in ('open', 'clarification_pending', 'answered', 'resolved')
  ) default 'open',
  suggested_question text,
  created_at timestamptz not null default timezone('utc', now()),
  constraint requirement_analysis_findings_run_index_key unique (analysis_run_id, finding_index),
  constraint requirement_analysis_findings_id_run_key unique (id, analysis_run_id),
  constraint requirement_analysis_findings_run_fk
    foreign key (analysis_run_id) references public.requirement_analysis_runs(id) on delete restrict,
  constraint requirement_analysis_findings_question_check
    check (not clarification_required or suggested_question is not null)
);

create index requirement_analysis_findings_run_idx
  on public.requirement_analysis_findings (analysis_run_id, severity);

create table public.requirement_clarification_questions (
  id uuid primary key default gen_random_uuid(),
  analysis_run_id uuid not null,
  finding_id uuid not null,
  question text not null check (length(btrim(question)) > 0),
  why_needed text not null check (length(btrim(why_needed)) > 0),
  related_requirement_ids jsonb not null
    check (jsonb_typeof(related_requirement_ids) = 'array'),
  suggested_answer_options jsonb not null default '[]'::jsonb
    check (jsonb_typeof(suggested_answer_options) = 'array'),
  allows_free_text boolean not null default true check (allows_free_text),
  priority text not null check (priority in ('critical', 'high', 'medium', 'low')),
  status text not null default 'awaiting_answer'
    check (status in ('awaiting_answer', 'answered')),
  created_at timestamptz not null default timezone('utc', now()),
  constraint requirement_clarification_questions_finding_run_fk
    foreign key (finding_id, analysis_run_id)
    references public.requirement_analysis_findings(id, analysis_run_id) on delete restrict,
  constraint requirement_clarification_questions_id_finding_run_key
    unique (id, finding_id, analysis_run_id)
);

create index requirement_clarification_questions_run_status_idx
  on public.requirement_clarification_questions (analysis_run_id, status);

create table public.requirement_clarification_responses (
  id uuid primary key default gen_random_uuid(),
  question_id uuid not null,
  finding_id uuid not null,
  analysis_run_id uuid not null,
  answered_by uuid not null,
  request_id uuid not null,
  response_text text not null check (length(btrim(response_text)) > 0),
  created_at timestamptz not null default timezone('utc', now()),
  constraint requirement_clarification_responses_question_fk
    foreign key (question_id, finding_id, analysis_run_id)
    references public.requirement_clarification_questions(id, finding_id, analysis_run_id) on delete restrict,
  constraint requirement_clarification_responses_answered_by_fk
    foreign key (answered_by) references public.users(id) on delete restrict,
  constraint requirement_clarification_responses_idempotency_key
    unique (question_id, answered_by, request_id)
);

create index requirement_clarification_responses_question_created_idx
  on public.requirement_clarification_responses (question_id, created_at);

create table public.requirement_analysis_status_history (
  id uuid primary key default gen_random_uuid(),
  analysis_run_id uuid not null,
  finding_id uuid not null,
  status text not null check (
    status in ('open', 'clarification_pending', 'answered', 'resolved')
  ),
  changed_by uuid references public.users(id) on delete restrict,
  response_id uuid references public.requirement_clarification_responses(id) on delete restrict,
  created_at timestamptz not null default timezone('utc', now()),
  constraint requirement_analysis_status_history_finding_run_fk
    foreign key (finding_id, analysis_run_id)
    references public.requirement_analysis_findings(id, analysis_run_id) on delete restrict
);

create index requirement_analysis_status_history_finding_created_idx
  on public.requirement_analysis_status_history (finding_id, created_at);

alter table public.requirement_analysis_runs enable row level security;
alter table public.requirement_analysis_findings enable row level security;
alter table public.requirement_clarification_questions enable row level security;
alter table public.requirement_clarification_responses enable row level security;
alter table public.requirement_analysis_status_history enable row level security;

revoke all on table public.requirement_analysis_runs,
  public.requirement_analysis_findings, public.requirement_clarification_questions,
  public.requirement_clarification_responses, public.requirement_analysis_status_history
  from public, anon, authenticated, service_role;
grant select on table public.requirement_analysis_runs,
  public.requirement_analysis_findings, public.requirement_clarification_questions,
  public.requirement_clarification_responses, public.requirement_analysis_status_history
  to authenticated;
grant all on table public.requirement_analysis_runs,
  public.requirement_analysis_findings, public.requirement_clarification_questions,
  public.requirement_clarification_responses, public.requirement_analysis_status_history
  to service_role;

create policy requirement_analysis_runs_select_owner
on public.requirement_analysis_runs for select to authenticated
using (
  requested_by = auth.uid()
  and public.current_app_role() = 'business'
  and exists (
    select 1
      from public.client_submissions s
      join public.projects p on p.id = s.project_id
     where s.id = requirement_analysis_runs.submission_id
       and s.project_id = requirement_analysis_runs.project_id
       and s.created_by = auth.uid()
       and p.created_by = auth.uid()
  )
);

create policy requirement_analysis_findings_select_owner
on public.requirement_analysis_findings for select to authenticated
using (exists (
  select 1 from public.requirement_analysis_runs r
   where r.id = analysis_run_id and r.requested_by = auth.uid()
));

create policy requirement_clarification_questions_select_owner
on public.requirement_clarification_questions for select to authenticated
using (exists (
  select 1 from public.requirement_analysis_runs r
   where r.id = analysis_run_id and r.requested_by = auth.uid()
));

create policy requirement_clarification_responses_select_owner
on public.requirement_clarification_responses for select to authenticated
using (exists (
  select 1 from public.requirement_analysis_runs r
   where r.id = analysis_run_id
     and r.requested_by = auth.uid()
     and answered_by = auth.uid()
));

create policy requirement_analysis_status_history_select_owner
on public.requirement_analysis_status_history for select to authenticated
using (exists (
  select 1 from public.requirement_analysis_runs r
   where r.id = analysis_run_id and r.requested_by = auth.uid()
));

create or replace function public.submit_requirement_clarification_response(
  target_question_id uuid,
  client_request_id uuid,
  response_text text
)
returns public.requirement_clarification_responses
language plpgsql
security definer
set search_path = pg_catalog
as $function$
declare
  actor_id uuid := auth.uid();
  target_question public.requirement_clarification_questions%rowtype;
  saved_response public.requirement_clarification_responses%rowtype;
begin
  if actor_id is null or public.current_app_role() <> 'business' then
    raise exception 'Business client authentication is required' using errcode = '42501';
  end if;
  if response_text is null or pg_catalog.length(pg_catalog.btrim(response_text)) = 0 then
    raise exception 'A response is required' using errcode = '22023';
  end if;

  select * into target_question
    from public.requirement_clarification_questions
   where id = target_question_id
   for update;
  if not found or not exists (
    select 1
      from public.requirement_analysis_runs r
      join public.projects p on p.id = r.project_id
     where r.id = target_question.analysis_run_id
       and r.requested_by = actor_id
       and p.created_by = actor_id
  ) then
    raise exception 'Clarification question not found' using errcode = 'P0002';
  end if;

  select * into saved_response
    from public.requirement_clarification_responses
   where question_id = target_question_id
     and answered_by = actor_id
     and request_id = client_request_id;
  if found then
    if saved_response.response_text <> pg_catalog.btrim(response_text) then
      raise exception 'The request ID was already used for a different response'
        using errcode = '22023';
    end if;
    return saved_response;
  end if;
  if target_question.status <> 'awaiting_answer' then
    raise exception 'This clarification question has already been answered' using errcode = '23505';
  end if;

  insert into public.requirement_clarification_responses (
    question_id, finding_id, analysis_run_id, answered_by, request_id, response_text
  ) values (
    target_question.id, target_question.finding_id, target_question.analysis_run_id,
    actor_id, client_request_id, pg_catalog.btrim(response_text)
  ) returning * into saved_response;

  update public.requirement_clarification_questions
     set status = 'answered'
   where id = target_question.id;
  update public.requirement_analysis_findings
     set analysis_status = 'answered'
   where id = target_question.finding_id
     and analysis_run_id = target_question.analysis_run_id;
  insert into public.requirement_analysis_status_history (
    analysis_run_id, finding_id, status, changed_by, response_id
  ) values (
    target_question.analysis_run_id, target_question.finding_id,
    'answered', actor_id, saved_response.id
  );
  return saved_response;
end;
$function$;

revoke all on function public.submit_requirement_clarification_response(uuid, uuid, text)
  from public, anon, service_role;
grant execute on function public.submit_requirement_clarification_response(uuid, uuid, text)
  to authenticated;

create or replace function public.complete_requirement_analysis(
  target_analysis_run_id uuid,
  finding_payloads jsonb,
  provider_name text,
  model_name text
)
returns void
language plpgsql
security definer
set search_path = pg_catalog
as $function$
declare
  finding_item jsonb;
  question_item jsonb;
  finding_id uuid;
begin
  if auth.role() <> 'service_role' then
    raise exception 'Service role required' using errcode = '42501';
  end if;
  if pg_catalog.jsonb_typeof(finding_payloads) <> 'array' then
    raise exception 'Findings must be a JSON array' using errcode = '22023';
  end if;

  for finding_item in select value from pg_catalog.jsonb_array_elements(finding_payloads)
  loop
    finding_id := (finding_item->>'id')::uuid;
    insert into public.requirement_analysis_findings (
      id, analysis_run_id, finding_index, category, description,
      related_requirement_ids, supporting_evidence, why_clarification_is_necessary,
      severity, provenance, clarification_required, analysis_status, suggested_question
    ) values (
      finding_id, target_analysis_run_id, (finding_item->>'finding_index')::integer,
      finding_item->>'category', finding_item->>'description',
      finding_item->'related_requirement_ids', finding_item->'supporting_evidence',
      finding_item->>'why_clarification_is_necessary', finding_item->>'severity',
      'ai_inferred',
      (finding_item->>'clarification_required')::boolean,
      case when (finding_item->>'clarification_required')::boolean
        then 'clarification_pending' else 'open' end,
      finding_item->>'suggested_question'
    );
    if (finding_item->'question') is not null and finding_item->'question' <> 'null'::jsonb then
      question_item := finding_item->'question';
      insert into public.requirement_clarification_questions (
        id, analysis_run_id, finding_id, question, why_needed,
        related_requirement_ids, suggested_answer_options, allows_free_text, priority
      ) values (
        (question_item->>'id')::uuid, target_analysis_run_id, finding_id,
        question_item->>'question', question_item->>'why_needed',
        question_item->'related_requirement_ids',
        coalesce(question_item->'suggested_answer_options', '[]'::jsonb),
        true, question_item->>'priority'
      );
    end if;
    insert into public.requirement_analysis_status_history (
      analysis_run_id, finding_id, status
    ) values (
      target_analysis_run_id, finding_id,
      case when (finding_item->>'clarification_required')::boolean
        then 'clarification_pending' else 'open' end
    );
  end loop;

  update public.requirement_analysis_runs
     set analysis_status = 'completed',
         provider = provider_name,
         model = model_name,
         completed_at = pg_catalog.clock_timestamp()
   where id = target_analysis_run_id
     and analysis_status = 'processing';
  if not found then
    raise exception 'Analysis run is not processing' using errcode = '55000';
  end if;
end;
$function$;

revoke all on function public.complete_requirement_analysis(uuid, jsonb, text, text)
  from public, anon, authenticated;
grant execute on function public.complete_requirement_analysis(uuid, jsonb, text, text)
  to service_role;
