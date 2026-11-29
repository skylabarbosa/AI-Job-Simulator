-- pg-delta: transaction=false

-- Enforce that release-scoped rows stay within their owning project and
-- that a task's module belongs to the task's release.
--
-- Do not wrap this migration in a transaction block: concurrent index builds
-- reduce write blocking on existing tables.
--
-- NOT VALID installs each foreign key before checking existing rows, so new
-- writes are protected while VALIDATE CONSTRAINT checks the existing data.
-- Validation permits ordinary reads and writes.
--
-- No rows are rewritten. Legacy NULL release_id values remain valid.
--
-- Recovery: if a rollback is required, drop the five constraints below and
-- then the five indexes below. No data restoration is needed:
--   project_releases_blueprint_project_fk
--   projects_published_release_project_fk
--   modules_release_project_fk, tasks_release_project_fk
--   tasks_module_release_fk
--   project_blueprints_id_project_id_uidx
--   project_releases_id_project_id_uidx
--   modules_id_project_id_release_id_uidx
--   project_releases_blueprint_id_idx
--   projects_published_release_id_idx

create unique index concurrently project_blueprints_id_project_id_uidx
  on public.project_blueprints (id, project_id);

create unique index concurrently project_releases_id_project_id_uidx
  on public.project_releases (id, project_id);

create unique index concurrently modules_id_project_id_release_id_uidx
  on public.modules (id, project_id, release_id);

create index concurrently project_releases_blueprint_id_idx
  on public.project_releases (blueprint_id);

create index concurrently projects_published_release_id_idx
  on public.projects (published_release_id);

alter table public.project_releases
  add constraint project_releases_blueprint_project_fk
  foreign key (blueprint_id, project_id)
  references public.project_blueprints (id, project_id)
  on delete restrict
  not valid;

alter table public.projects
  add constraint projects_published_release_project_fk
  foreign key (published_release_id, id)
  references public.project_releases (id, project_id)
  on delete restrict
  not valid;

alter table public.modules
  add constraint modules_release_project_fk
  foreign key (release_id, project_id)
  references public.project_releases (id, project_id)
  on delete restrict
  not valid;

alter table public.tasks
  add constraint tasks_release_project_fk
  foreign key (release_id, project_id)
  references public.project_releases (id, project_id)
  on delete restrict
  not valid;

alter table public.tasks
  add constraint tasks_module_release_fk
  foreign key (module_id, project_id, release_id)
  references public.modules (id, project_id, release_id)
  on delete set null (module_id)
  not valid;

alter table public.project_releases
  validate constraint project_releases_blueprint_project_fk;

alter table public.projects
  validate constraint projects_published_release_project_fk;

alter table public.modules
  validate constraint modules_release_project_fk;

alter table public.tasks
  validate constraint tasks_release_project_fk;

alter table public.tasks
  validate constraint tasks_module_release_fk;
