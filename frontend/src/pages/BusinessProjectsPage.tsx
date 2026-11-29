import { FolderKanban, Plus, Search, SlidersHorizontal } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'

import { useAuth } from '../auth/useAuth'
import { BusinessAppShell } from '../components/BusinessAppShell'
import { BusinessProjectCard } from '../components/BusinessProjectCard'
import { Button } from '../components/ui/button'
import {
  filterBusinessProjects,
  formatPadCount,
  getWorkspaceSummaryWithFallback,
  type BusinessProjectSummary,
  type BusinessWorkspaceSummary,
  type ProjectFilterOption,
} from '../services/api/businessWorkspace'
import { ApiError } from '../services/api/client'
import { archiveProject, deleteProject } from '../services/api/projects'

export function BusinessProjectsPage() {
  const { profile } = useAuth()
  const [summary, setSummary] = useState<BusinessWorkspaceSummary | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [retryCount, setRetryCount] = useState(0)
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState<ProjectFilterOption>('all')
  const [deletingProjectId, setDeletingProjectId] = useState<string | null>(null)
  const [archivingProjectId, setArchivingProjectId] = useState<string | null>(null)
  const [actionErrors, setActionErrors] = useState<Record<string, string>>({})

  useEffect(() => {
    let active = true
    void getWorkspaceSummaryWithFallback()
      .then((data) => {
        if (active) setSummary(data)
      })
      .catch((requestError) => {
        console.error('Unable to load business projects.', requestError)
        if (active) setError('We could not load your projects right now.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [retryCount])

  const projects = summary?.projects ?? []
  const totals = summary?.totals ?? {
    total: 0,
    published: 0,
    drafts: 0,
    awaiting_approval: 0,
    archived: 0,
  }

  const filteredProjects = useMemo(
    () => filterBusinessProjects(projects, search, filter),
    [projects, search, filter],
  )

  const handleDeleteProject = async (project: BusinessProjectSummary) => {
    const confirmed = window.confirm(
      `Permanently delete "${project.name}"? This cannot be undone. Drafts with saved requirements or planning history cannot be deleted and should be archived instead.`,
    )
    if (!confirmed) return

    setDeletingProjectId(project.id)
    setActionErrors((current) => {
      const next = { ...current }
      delete next[project.id]
      return next
    })
    try {
      await deleteProject(project.id)
      setRetryCount((c) => c + 1)
    } catch (requestError) {
      const message = requestError instanceof ApiError
        ? requestError.message
        : 'We could not delete this project right now.'
      setActionErrors((current) => ({ ...current, [project.id]: message }))
    } finally {
      setDeletingProjectId(null)
    }
  }

  const handleArchiveProject = async (project: BusinessProjectSummary) => {
    const confirmed = window.confirm(`Archive "${project.name}"?`)
    if (!confirmed) return

    setArchivingProjectId(project.id)
    setActionErrors((current) => {
      const next = { ...current }
      delete next[project.id]
      return next
    })
    try {
      await archiveProject(project.id)
      setRetryCount((c) => c + 1)
    } catch (requestError) {
      const message = requestError instanceof ApiError
        ? requestError.message
        : 'We could not archive this project right now.'
      setActionErrors((current) => ({ ...current, [project.id]: message }))
    } finally {
      setArchivingProjectId(null)
    }
  }

  const canManageDraft = profile?.role === 'business'

  return (
    <BusinessAppShell>
      <main className="business-shell">
        <section className="business-content" aria-labelledby="projects-title">
          <div className="biz-v2-header">
            <div className="biz-v2-header-copy">
              <div className="biz-eyebrow">Business workspace</div>
              <h1 id="projects-title">Your Projects</h1>
              <p className="biz-sub">
                Shape workplace challenges into meaningful learning experiences for talented learners.
              </p>
            </div>
            <Link className="biz-v2-create-btn" to="/business/projects/new">
              <Plus size={16} aria-hidden="true" />
              <span>Create Project</span>
            </Link>
          </div>

          {!loading && !error && (
            <div className="biz-v2-projects-toolbar biz-v2-projects-toolbar-compact">
              <div className="biz-stats-row" aria-label="Project summary">
                <span className="biz-stat-chip">
                  <strong>{formatPadCount(totals.total)}</strong> Total
                </span>
                <span className="biz-stat-chip biz-stat-chip-green">
                  <strong>{formatPadCount(totals.published)}</strong> Published
                </span>
                <span className="biz-stat-chip biz-stat-chip-muted">
                  <strong>{formatPadCount(totals.drafts)}</strong> Drafts
                </span>
                <span className="biz-stat-chip">
                  <strong>{formatPadCount(totals.awaiting_approval)}</strong> Awaiting Approval
                </span>
              </div>
              <div className="biz-v2-filter-controls">
                <label className="biz-v2-search-box">
                  <Search size={16} aria-hidden="true" />
                  <input
                    type="search"
                    value={search}
                    onChange={(event) => setSearch(event.target.value)}
                    placeholder="Search projects..."
                    aria-label="Search projects"
                  />
                </label>
                <label className="biz-v2-filter-select">
                  <SlidersHorizontal size={15} aria-hidden="true" />
                  <select
                    value={filter}
                    onChange={(event) => setFilter(event.target.value as ProjectFilterOption)}
                    aria-label="Filter projects by status"
                  >
                    <option value="all">All Projects</option>
                    <option value="active">Published</option>
                    <option value="draft">Drafts</option>
                    <option value="awaiting_approval">Awaiting Approval</option>
                    <option value="archived">Archived</option>
                  </select>
                </label>
              </div>
            </div>
          )}

          {error && (
            <div className="biz-error-state" role="alert">
              <p>{error}</p>
              <Button
                variant="outline"
                onClick={() => {
                  setLoading(true)
                  setError(null)
                  setRetryCount((c) => c + 1)
                }}
              >
                Retry
              </Button>
            </div>
          )}

          {loading && (
            <div className="biz-v2-cards-grid" aria-live="polite" aria-label="Loading projects">
              {Array.from({ length: 3 }, (_, i) => (
                <div className="biz-skeleton-card" key={i}>
                  <div className="biz-skeleton-line biz-skeleton-title" />
                  <div className="biz-skeleton-line biz-skeleton-body" />
                  <div className="biz-skeleton-line biz-skeleton-meta" />
                </div>
              ))}
            </div>
          )}

          {!loading && !error && projects.length === 0 && (
            <div className="biz-empty-state">
              <span className="biz-empty-icon"><FolderKanban size={28} aria-hidden="true" /></span>
              <h2>No projects yet</h2>
              <p>Create your first project to start shaping a workplace learning experience for learners.</p>
              <Link className="biz-v2-create-btn" to="/business/projects/new">
                <Plus size={16} aria-hidden="true" />
                <span>Create your first project</span>
              </Link>
            </div>
          )}

          {!loading && !error && projects.length > 0 && filteredProjects.length === 0 && (
            <div className="biz-empty-state">
              <h2>No matching projects</h2>
              <p>Try adjusting your search or status filter.</p>
              <Button variant="outline" onClick={() => { setSearch(''); setFilter('all') }}>
                Reset filters
              </Button>
            </div>
          )}

          {!loading && !error && filteredProjects.length > 0 && (
            <div className="biz-v2-cards-grid">
              {filteredProjects.map((project) => (
                <BusinessProjectCard
                  key={project.id}
                  project={project}
                  canManageDraft={canManageDraft}
                  deleting={deletingProjectId === project.id}
                  archiving={archivingProjectId === project.id}
                  actionError={actionErrors[project.id] ?? null}
                  onDelete={(item) => void handleDeleteProject(item)}
                  onArchive={(item) => void handleArchiveProject(item)}
                />
              ))}

              <Link className="biz-add-card" to="/business/projects/new" aria-label="Create a new project">
                <span className="biz-add-icon"><Plus size={22} /></span>
                <span>Create new project</span>
              </Link>
            </div>
          )}
        </section>
      </main>
    </BusinessAppShell>
  )
}
