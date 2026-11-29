import {
  ArrowRight,
  CalendarCheck,
  CheckCircle2,
  Database,
  FileText,
  Folder,
  Layers,
  MessageSquareText,
  Network,
  Plus,
  Rocket,
  Search,
  Send,
  SlidersHorizontal,
} from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'

import { useAuth } from '../auth/useAuth'
import { BusinessAppShell } from '../components/BusinessAppShell'
import { BusinessProjectCard } from '../components/BusinessProjectCard'
import { Button } from '../components/ui/button'
import { ApiError } from '../services/api/client'
import {
  filterBusinessProjects,
  formatPadCount,
  getGreetingByTime,
  getWorkspaceSummaryWithFallback,
  type BusinessProjectSummary,
  type BusinessWorkspaceSummary,
  type ProjectFilterOption,
  type StageStatus,
} from '../services/api/businessWorkspace'
import { archiveProject, deleteProject } from '../services/api/projects'

interface WorkflowStepDef {
  key: keyof BusinessProjectSummary['workflow_stages']
  label: string
  description: string
  anchor: string
  icon: typeof MessageSquareText
}

const WORKFLOW_STEPS: WorkflowStepDef[] = [
  {
    key: 'client_agent',
    label: 'Client Agent (Chatbot)',
    description: 'Discuss the business problem and confirm scope with the AI Client Agent.',
    anchor: '#client-chat',
    icon: MessageSquareText,
  },
  {
    key: 'extraction',
    label: 'Requirements Extraction',
    description: 'Extract structured functional, non-functional, and constraint items from your brief.',
    anchor: '#extraction',
    icon: FileText,
  },
  {
    key: 'analysis',
    label: 'Requirement Analysis',
    description: 'Detect ambiguities, conflicts, and gaps, then resolve AI clarification questions.',
    anchor: '#analysis',
    icon: Search,
  },
  {
    key: 'dataset',
    label: 'Dataset Intelligence',
    description: 'Upload project CSV datasets and assess column coverage against requirements.',
    anchor: '#datasets',
    icon: Database,
  },
  {
    key: 'planning',
    label: 'Project Planning',
    description: 'Generate an immutable, requirement-linked module and task plan.',
    anchor: '#planning',
    icon: CalendarCheck,
  },
  {
    key: 'blueprint',
    label: 'Blueprint Generation',
    description: 'Produce and review a validated, traceable learner project blueprint.',
    anchor: '#blueprint',
    icon: Layers,
  },
  {
    key: 'publication',
    label: 'Publication',
    description: 'Approve the exact blueprint version, materialize tasks, and publish to learners.',
    anchor: '#blueprint',
    icon: Rocket,
  },
]

function ClientAgentRobotIllustration() {
  return (
    <svg
      className="biz-v2-robot-svg"
      viewBox="0 0 112 112"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <circle cx="56" cy="56" r="46" fill="url(#robotAura)" />
      <path d="M56 16V27" stroke="#0B7A6B" strokeWidth="4" strokeLinecap="round" />
      <circle cx="56" cy="14" r="5" fill="#10B981" />
      <path d="M36 22L31 15M76 22L81 15" stroke="#34D399" strokeWidth="2.5" strokeLinecap="round" />
      <rect x="24" y="29" width="64" height="50" rx="22" fill="#FFFFFF" stroke="#B7E4D4" strokeWidth="2.5" />
      <rect x="17" y="45" width="9" height="18" rx="4.5" fill="#0B7A6B" />
      <rect x="86" y="45" width="9" height="18" rx="4.5" fill="#0B7A6B" />
      <rect x="33" y="40" width="46" height="26" rx="12" fill="#06294F" />
      <circle cx="46" cy="52" r="4.5" fill="#6EE7B7" />
      <circle cx="66" cy="52" r="4.5" fill="#6EE7B7" />
      <path d="M49 59C51.5 61.5 60.5 61.5 63 59" stroke="#34D399" strokeWidth="2.5" strokeLinecap="round" />
      <path d="M36 84C36 78 44 74 56 74C68 74 76 78 76 84V90H36V84Z" fill="#0F8A65" />
      <defs>
        <radialGradient id="robotAura" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(56 56) rotate(90) scale(46)">
          <stop stopColor="#A7F3D0" stopOpacity="0.65" />
          <stop offset="1" stopColor="#ECFDF5" stopOpacity="0" />
        </radialGradient>
      </defs>
    </svg>
  )
}

export function BusinessDashboardPage() {
  const { profile } = useAuth()
  const [summary, setSummary] = useState<BusinessWorkspaceSummary | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [retryCount, setRetryCount] = useState(0)
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState<ProjectFilterOption>('all')
  const [selectedWorkflowStep, setSelectedWorkflowStep] = useState<WorkflowStepDef['key']>('client_agent')
  const [deletingProjectId, setDeletingProjectId] = useState<string | null>(null)
  const [archivingProjectId, setArchivingProjectId] = useState<string | null>(null)
  const [actionErrors, setActionErrors] = useState<Record<string, string>>({})

  useEffect(() => {
    let active = true
    void getWorkspaceSummaryWithFallback()
      .then((data) => {
        if (!active) return
        setSummary(data)
        const activeDraft = data.projects.find((item) => item.status === 'draft')
        if (activeDraft) {
          setSelectedWorkflowStep(
            (activeDraft.current_workflow_step as WorkflowStepDef['key']) || 'client_agent',
          )
        }
      })
      .catch((requestError) => {
        console.error('Unable to load business workspace summary.', requestError)
        if (active) setError('We could not load your business workspace right now.')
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

  const spotlightProject = useMemo(
    () => projects.find((project) => project.status === 'draft') ?? projects[0] ?? null,
    [projects],
  )

  const selectedStepDef = useMemo(
    () => WORKFLOW_STEPS.find((step) => step.key === selectedWorkflowStep) ?? WORKFLOW_STEPS[0],
    [selectedWorkflowStep],
  )

  const handleDeleteProject = async (project: BusinessProjectSummary) => {
    const confirmed = window.confirm(
      `Permanently delete "${project.name}"? Drafts with saved requirements or planning history cannot be deleted and should be archived instead.`,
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
    const confirmed = window.confirm(`Archive "${project.name}"? It will remain in your archived history.`)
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

  const displayName = profile?.display_name?.trim() || 'Business User'
  const greeting = getGreetingByTime()
  const canManageDraft = profile?.role === 'business'

  const spotlightStepLink = spotlightProject
    ? (selectedStepDef.key === 'client_agent' && canManageDraft
        ? `/business/client-agent?projectId=${spotlightProject.id}`
        : `/business/projects/${spotlightProject.id}${selectedStepDef.anchor}`)
    : '/business/projects/new'

  return (
    <BusinessAppShell>
      <main className="business-shell business-dashboard-shell">
        <section className="business-content business-dashboard-content" aria-labelledby="dashboard-greeting">
          {/* ── Greeting & Primary CTA ── */}
          <header className="biz-v2-header">
            <div className="biz-v2-header-copy">
              <div className="biz-eyebrow">Business workspace</div>
              <h1 id="dashboard-greeting">{greeting}, {displayName} 👋</h1>
              <p className="biz-sub">
                Manage your projects, work with the AI agents and create workplace learning experiences for learners.
              </p>
            </div>
            <Link className="biz-v2-create-btn" to="/business/projects/new">
              <Plus size={16} aria-hidden="true" />
              <span>Create Project</span>
            </Link>
          </header>

          {/* ── 4 KPI Summary Cards ── */}
          <section className="biz-v2-kpi-grid" aria-label="Workspace metrics">
            <button
              type="button"
              className={`biz-v2-kpi-card biz-v2-kpi-total${filter === 'all' ? ' biz-v2-kpi-selected' : ''}`}
              onClick={() => setFilter('all')}
            >
              <span className="biz-v2-kpi-icon biz-v2-kpi-icon-teal">
                <Folder size={20} aria-hidden="true" />
              </span>
              <span className="biz-v2-kpi-copy">
                <strong>{loading ? '—' : formatPadCount(totals.total)}</strong>
                <span>Total Projects</span>
              </span>
            </button>

            <button
              type="button"
              className={`biz-v2-kpi-card biz-v2-kpi-published${filter === 'active' ? ' biz-v2-kpi-selected' : ''}`}
              onClick={() => setFilter((curr) => (curr === 'active' ? 'all' : 'active'))}
            >
              <span className="biz-v2-kpi-icon biz-v2-kpi-icon-green">
                <Send size={20} aria-hidden="true" />
              </span>
              <span className="biz-v2-kpi-copy">
                <strong>{loading ? '—' : formatPadCount(totals.published)}</strong>
                <span>Published</span>
              </span>
            </button>

            <button
              type="button"
              className={`biz-v2-kpi-card biz-v2-kpi-drafts${filter === 'draft' ? ' biz-v2-kpi-selected' : ''}`}
              onClick={() => setFilter((curr) => (curr === 'draft' ? 'all' : 'draft'))}
            >
              <span className="biz-v2-kpi-icon biz-v2-kpi-icon-amber">
                <FileText size={20} aria-hidden="true" />
              </span>
              <span className="biz-v2-kpi-copy">
                <strong>{loading ? '—' : formatPadCount(totals.drafts)}</strong>
                <span>Drafts</span>
              </span>
            </button>

            <button
              type="button"
              className={`biz-v2-kpi-card biz-v2-kpi-approval${filter === 'awaiting_approval' ? ' biz-v2-kpi-selected' : ''}`}
              onClick={() => setFilter((curr) => (curr === 'awaiting_approval' ? 'all' : 'awaiting_approval'))}
            >
              <span className="biz-v2-kpi-icon biz-v2-kpi-icon-purple">
                <CheckCircle2 size={20} aria-hidden="true" />
              </span>
              <span className="biz-v2-kpi-copy">
                <strong>{loading ? '—' : formatPadCount(totals.awaiting_approval)}</strong>
                <span>Awaiting Approval</span>
              </span>
            </button>
          </section>

          {/* ── Feature Row: Start a New Project + Project Creation Workflow ── */}
          <section className="biz-v2-feature-row" aria-label="AI workflow launchpad">
            <article className="biz-v2-start-card">
              <ClientAgentRobotIllustration />
              <div className="biz-v2-start-copy">
                <h2>Start a New Project</h2>
                <p>
                  Submit a business problem, discuss requirements with the Client Agent, and generate a project blueprint.
                </p>
                <Link
                  className="biz-v2-agent-btn"
                  to={canManageDraft ? '/business/client-agent' : '/business/projects/new'}
                >
                  <span>Open Client Agent</span>
                  <ArrowRight size={15} aria-hidden="true" />
                </Link>
              </div>
            </article>

            <article className="biz-v2-workflow-card">
              <div className="biz-v2-workflow-head">
                <div className="biz-v2-workflow-title">
                  <span className="biz-v2-workflow-badge-icon">
                    <Network size={18} aria-hidden="true" />
                  </span>
                  <div>
                    <h2>Project Creation Workflow</h2>
                    <p>AI-powered workflow from business brief to publication.</p>
                  </div>
                </div>
                {spotlightProject && (
                  <span className="biz-v2-workflow-context">
                    Spotlight: <strong>{spotlightProject.name}</strong>
                  </span>
                )}
              </div>

              <div className="biz-v2-workflow-track" role="tablist" aria-label="Project creation stages">
                {WORKFLOW_STEPS.map((step, index) => {
                  const Icon = step.icon
                  const projectState: StageStatus = spotlightProject
                    ? spotlightProject.workflow_stages[step.key]
                    : (index === 0 ? 'in_progress' : 'pending')
                  const isSelected = selectedWorkflowStep === step.key
                  return (
                    <button
                      type="button"
                      role="tab"
                      aria-selected={isSelected}
                      key={step.key}
                      className={`biz-v2-wf-step biz-v2-wf-step-${projectState}${isSelected ? ' biz-v2-wf-step-selected' : ''}`}
                      onClick={() => setSelectedWorkflowStep(step.key)}
                    >
                      <span className="biz-v2-wf-circle">
                        <Icon size={17} aria-hidden="true" />
                      </span>
                      <span className="biz-v2-wf-label">{step.label}</span>
                    </button>
                  )
                })}
              </div>

              <div className="biz-v2-workflow-detail">
                <p>{selectedStepDef.description}</p>
                <Link className="biz-v2-wf-go-link" to={spotlightStepLink}>
                  <span>{spotlightProject ? `Go to ${selectedStepDef.label}` : 'Start project brief'}</span>
                  <ArrowRight size={14} aria-hidden="true" />
                </Link>
              </div>
            </article>
          </section>

          {/* ── Your Projects Section ── */}
          <section className="biz-v2-projects-section" aria-labelledby="your-projects-heading">
            <div className="biz-v2-projects-toolbar">
              <div>
                <h2 id="your-projects-heading">Your Projects</h2>
                <p>Track and manage your business projects.</p>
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
                {Array.from({ length: 3 }, (_, index) => (
                  <div className="biz-skeleton-card" key={index}>
                    <div className="biz-skeleton-line biz-skeleton-title" />
                    <div className="biz-skeleton-line biz-skeleton-body" />
                    <div className="biz-skeleton-line biz-skeleton-meta" />
                  </div>
                ))}
              </div>
            )}

            {!loading && !error && projects.length === 0 && (
              <div className="biz-empty-state">
                <span className="biz-empty-icon"><Folder size={28} aria-hidden="true" /></span>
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
                <p>Try clearing your search term or switching the status filter.</p>
                <Button
                  variant="outline"
                  onClick={() => {
                    setSearch('')
                    setFilter('all')
                  }}
                >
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
              </div>
            )}
          </section>
        </section>
      </main>
    </BusinessAppShell>
  )
}
