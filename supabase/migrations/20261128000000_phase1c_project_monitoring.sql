-- Phase 1C: approved publication history lookup for read-only project monitoring.

create or replace function public.get_previous_published_project_blueprint(p_project_id uuid)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
declare
  current_blueprint_id uuid;
  current_published_at timestamptz;
  result jsonb;
begin
  if auth.uid() is null or public.current_app_role() <> 'learner' then
    raise exception 'Authenticated learner account required' using errcode = '42501';
  end if;

  select r.source_blueprint_version_id, publication.published_at
    into current_blueprint_id, current_published_at
  from public.projects project
  join public.project_releases r
    on r.id = project.published_release_id
   and r.project_id = project.id
   and r.status = 'published'
  join public.blueprint_publications publication
    on publication.id = r.source_publication_id
   and publication.project_id = r.project_id
  where project.id = p_project_id
    and project.status = 'active';

  if not found then
    raise exception 'No current published runtime release is available' using errcode = 'P0002';
  end if;

  select jsonb_build_object(
    'id', blueprint.id,
    'project_id', blueprint.project_id,
    'blueprint_version', blueprint.blueprint_version,
    'content_hash', blueprint.content_hash,
    'content', blueprint.content,
    'published_at', publication.published_at
  )
    into result
  from public.blueprint_publications publication
  join public.project_blueprint_versions blueprint
    on blueprint.id = publication.blueprint_id
   and blueprint.project_id = publication.project_id
  join public.blueprint_approvals approval
    on approval.id = publication.approval_id
   and approval.blueprint_id = publication.blueprint_id
   and approval.content_hash = publication.content_hash
  where publication.project_id = p_project_id
    and publication.published_at < coalesce(current_published_at, publication.published_at)
    and publication.blueprint_id <> current_blueprint_id
  order by publication.published_at desc
  limit 1;

  return result;
end;
$function$;

revoke all on function public.get_previous_published_project_blueprint(uuid)
  from public, anon;
grant execute on function public.get_previous_published_project_blueprint(uuid)
  to authenticated;
