-- Let restrictive foreign keys reject referenced releases before the
-- immutability guard rejects deletion of an otherwise-unreferenced release.
drop trigger if exists project_releases_guard_mutation on public.project_releases;

create trigger project_releases_guard_mutation
before update on public.project_releases
for each row execute function public.guard_project_release_mutation();

create trigger project_releases_guard_delete
after delete on public.project_releases
for each row execute function public.guard_project_release_mutation();
