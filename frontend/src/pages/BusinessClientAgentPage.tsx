import {
  ArrowRight,
  Bot,
  CalendarDays,
  Check,
  ChartNoAxesCombined,
  Database,
  FileText,
  FolderKanban,
  Info,
  Map,
  MessageSquareText,
  Plus,
  Rocket,
  Search,
  Sparkles,
  X,
} from 'lucide-react'
import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import { useAuth } from '../auth/useAuth'
import { BusinessAppShell } from '../components/BusinessAppShell'
import { Button } from '../components/ui/button'
import {
  getClientAgentProjects,
  type BusinessProjectSummary,
} from '../services/api/businessWorkspace'
import { ApiError } from '../services/api/client'
import {
  createClientSubmission,
  getClientSubmissionByProject,
  submitClientSubmissionVersion,
  type ClientSubmissionDraftInput,
} from '../services/api/clientSubmissions'
import { createProject } from '../services/api/projects'
import { ClientChatSection } from './ClientChatSection'

/* ------------------------------------------------------------------ */
/*  Workflow step config                                               */
/* ------------------------------------------------------------------ */
const WORKFLOW_STEPS = [
  { key: 'brief', label: 'Business Brief', icon: FileText },
  { key: 'requirements', label: 'Requirements', icon: Check },
  { key: 'dataset', label: 'Dataset Check', icon: Database },
  { key: 'plan', label: 'Project Plan', icon: CalendarDays },
  { key: 'blueprint', label: 'Blueprint', icon: Map },
  { key: 'approval', label: 'Approval', icon: Rocket },
] as const

function statusLabel(status: string) {
  switch (status) {
    case 'active':
      return 'In Progress'
    case 'archived':
      return 'Published'
    default:
      return 'Draft'
  }
}

/* ------------------------------------------------------------------ */
/*  Page                                                               */
/* ------------------------------------------------------------------ */
export function BusinessClientAgentPage() {
  const { profile } = useAuth()
  const [searchParams, setSearchParams] = useSearchParams()
  const [projects, setProjects] = useState<BusinessProjectSummary[]>([])
  const [loadingProjects, setLoadingProjects] = useState(true)
  const [projectsError, setProjectsError] = useState<string | null>(null)
  const [submissionId, setSubmissionId] = useState<string | null>(null)
  const [submissionLoading, setSubmissionLoading] = useState(false)
  const [submissionError, setSubmissionError] = useState<string | null>(null)
  const [submissionRetry, setSubmissionRetry] = useState(0)
  const [initializingChat, setInitializingChat] = useState(false)
  const [initializeChatError, setInitializeChatError] = useState<string | null>(null)
  const [projectQuery, setProjectQuery] = useState('')

  const [quickModalOpen, setQuickModalOpen] = useState(false)
  const [quickTitle, setQuickTitle] = useState('')
  const [quickIndustry, setQuickIndustry] = useState('Data Analytics')
  const [quickProblem, setQuickProblem] = useState('')
  const [quickRequirements, setQuickRequirements] = useState('')
  const [quickOutcome, setQuickOutcome] = useState('')
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)

  const requestedProjectId = searchParams.get('projectId')

  /* ---- load projects ---- */
  useEffect(() => {
    let active = true
    void getClientAgentProjects()
      .then((loadedProjects) => {
        if (!active) return
        setProjects(loadedProjects)
      })
      .catch((err) => {
        console.error('Unable to load projects for Client Agent.', err)
        if (active) setProjectsError('Could not load your projects right now.')
      })
      .finally(() => {
        if (active) setLoadingProjects(false)
      })
    return () => {
      active = false
    }
  }, [])

  const selectedProject = useMemo(() => {
    if (requestedProjectId) {
      const found = projects.find((item) => item.id === requestedProjectId)
      if (found) return found
    }
    return projects.find((item) => item.status === 'draft') ?? projects[0] ?? null
  }, [projects, requestedProjectId])

  const filteredProjects = useMemo(() => {
    const query = projectQuery.trim().toLowerCase()
    return query
      ? projects.filter((project) =>
          `${project.name} ${project.domain}`.toLowerCase().includes(query),
        )
      : projects
  }, [projectQuery, projects])

  /* ---- load submission ---- */
  useEffect(() => {
    if (!selectedProject || profile?.role !== 'business') {
      setSubmissionId(null)
      setSubmissionLoading(false)
      setSubmissionError(null)
      return
    }
    let active = true
    setSubmissionLoading(true)
    setSubmissionError(null)
    void getClientSubmissionByProject(selectedProject.id)
      .then((result) => {
        if (active) setSubmissionId(result.submission.id)
      })
      .catch((err) => {
        if (!active) return
        if (err instanceof ApiError && err.status === 404) {
          setSubmissionId(null)
          setSubmissionError(null)
          return
        }
        console.error('Unable to load client submission for Client Agent.', err)
        setSubmissionError('Could not load the client submission for this project.')
      })
      .finally(() => {
        if (active) setSubmissionLoading(false)
      })
    return () => {
      active = false
    }
  }, [profile?.role, selectedProject, submissionRetry])

  /* ---- quick-create ---- */
  const handleQuickCreateAndChat = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!quickTitle.trim() || !quickProblem.trim() || creating) return
    setCreating(true)
    setCreateError(null)
    try {
      const created = await createProject({
        name: quickTitle.trim(),
        business_problem: quickProblem.trim(),
        work_requirements: quickRequirements.trim() || quickProblem.trim(),
        desired_outcome: quickOutcome.trim() || 'Deliver a validated learner simulation project.',
      })
      const draft: ClientSubmissionDraftInput = {
        project_title: quickTitle.trim(),
        business_problem: quickProblem.trim(),
        industry: quickIndustry.trim() || 'Data Analytics',
        current_situation: quickProblem.trim(),
        expected_outcome: quickOutcome.trim() || 'Actionable workplace simulation blueprint',
        requirements: quickRequirements.trim() || quickProblem.trim(),
        constraints: '',
      }
      const submission = await createClientSubmission(created.id, draft)
      await submitClientSubmissionVersion(submission.submission.id)
      setProjects(await getClientAgentProjects())
      setSearchParams({ projectId: created.id })
      setQuickModalOpen(false)
      setQuickTitle('')
      setQuickProblem('')
      setQuickRequirements('')
      setQuickOutcome('')
    } catch (err) {
      console.error('Unable to initialize Client Agent project.', err)
      setCreateError('Could not create the project and submission. Please try again.')
    } finally {
      setCreating(false)
    }
  }

  /* ---- initialize chat ---- */
  const handleInitializeChat = async () => {
    if (!selectedProject || initializingChat) return

    setInitializingChat(true)
    setInitializeChatError(null)
    try {
      const businessProblem =
        selectedProject.business_problem?.trim() ||
        'Clarify the business problem and the outcome this project should achieve.'
      const requirements = selectedProject.work_requirements?.trim() || businessProblem
      const expectedOutcome =
        selectedProject.desired_outcome?.trim() ||
        'A clear, validated project brief and learner simulation blueprint.'
      const created = await createClientSubmission(selectedProject.id, {
        project_title: selectedProject.name,
        business_problem: businessProblem,
        industry: selectedProject.domain?.trim() || 'General business',
        current_situation: businessProblem,
        expected_outcome: expectedOutcome,
        requirements,
        constraints: '',
      })
      await submitClientSubmissionVersion(created.submission.id)
      setSubmissionId(created.submission.id)
      setSubmissionRetry((count) => count + 1)
    } catch (error) {
      console.error('Unable to initialize Client Agent chat.', error)
      setInitializeChatError(
        'We could not start the chat from this project brief. Please try again or complete the intake manually.',
      )
    } finally {
      setInitializingChat(false)
    }
  }

  /* ================================================================ */
  /*  Render                                                           */
  /* ================================================================ */
  return (
    <BusinessAppShell>
      <main className="business-shell">
        <section className="business-content" aria-labelledby="client-agent-page-title">
          {/* ---- Header ---- */}
          <header className="ca-header">
            <div className="ca-header-left">
              <span className="ca-avatar">
                <Bot size={28} aria-hidden="true" />
              </span>
              <div>
                <span className="ca-eyebrow">AI Client Agent</span>
                <h1 id="client-agent-page-title">Client Agent</h1>
                <p className="ca-subtitle">
                  Collaborate with the AI Client Agent to clarify requirements, assess feasibility,
                  and shape a project blueprint.
                </p>
              </div>
            </div>
            <div className="ca-header-right">
              {profile?.role === 'business' && (
                <Button
                  className="ca-create-btn"
                  type="button"
                  onClick={() => setQuickModalOpen((open) => !open)}
                >
                  <Plus size={16} aria-hidden="true" />
                  <span>{quickModalOpen ? 'Close' : 'Start with Client Agent'}</span>
                </Button>
              )}
            </div>
          </header>

          {/* ---- Quick brief modal ---- */}
          {quickModalOpen && (
            <div className="ca-modal-backdrop" onClick={() => setQuickModalOpen(false)}>
              <form
                className="ca-quick-brief"
                onClick={(e) => e.stopPropagation()}
                onSubmit={(event) => void handleQuickCreateAndChat(event)}
              >
                <div className="ca-quick-brief-head">
                  <div className="ca-quick-brief-title">
                    <Sparkles size={20} aria-hidden="true" />
                    <div>
                      <h2>Launch a New Project</h2>
                      <p>Enter a quick brief to spin up a submission and start chatting.</p>
                    </div>
                  </div>
                  <button
                    type="button"
                    className="ca-quick-brief-close"
                    onClick={() => setQuickModalOpen(false)}
                    aria-label="Close"
                  >
                    <X size={18} />
                  </button>
                </div>

                {createError && (
                  <p className="ca-inline-error" role="alert">
                    {createError}
                  </p>
                )}

                <div className="ca-form-row">
                  <label className="ca-field">
                    <span className="ca-field-label">Project title</span>
                    <input
                      value={quickTitle}
                      onChange={(event) => setQuickTitle(event.target.value)}
                      placeholder="e.g. Customer Churn Prediction"
                      required
                      maxLength={200}
                    />
                  </label>
                  <label className="ca-field">
                    <span className="ca-field-label">Domain / Industry</span>
                    <input
                      value={quickIndustry}
                      onChange={(event) => setQuickIndustry(event.target.value)}
                      placeholder="Data Analytics"
                      required
                      maxLength={120}
                    />
                  </label>
                </div>

                <label className="ca-field">
                  <span className="ca-field-label">Business problem</span>
                  <textarea
                    value={quickProblem}
                    onChange={(event) => setQuickProblem(event.target.value)}
                    placeholder="Describe the workplace problem learners should solve..."
                    rows={3}
                    required
                  />
                </label>

                <div className="ca-form-row">
                  <label className="ca-field">
                    <span className="ca-field-label">Initial requirements</span>
                    <textarea
                      value={quickRequirements}
                      onChange={(event) => setQuickRequirements(event.target.value)}
                      placeholder="Key deliverables, metrics, or tasks..."
                      rows={2}
                    />
                  </label>
                  <label className="ca-field">
                    <span className="ca-field-label">Desired outcome</span>
                    <textarea
                      value={quickOutcome}
                      onChange={(event) => setQuickOutcome(event.target.value)}
                      placeholder="What success looks like..."
                      rows={2}
                    />
                  </label>
                </div>

                <div className="ca-form-actions">
                  <Button type="submit" disabled={creating}>
                    {creating ? 'Creating & Connecting…' : 'Create & Open Chat'}
                  </Button>
                  <Button type="button" variant="outline" onClick={() => setQuickModalOpen(false)}>
                    Cancel
                  </Button>
                </div>
              </form>
            </div>
          )}

          {/* ---- Error state ---- */}
          {projectsError && (
            <div className="ca-error-banner" role="alert">
              <p>{projectsError}</p>
              <Button type="button" variant="outline" onClick={() => window.location.reload()}>
                Try again
              </Button>
            </div>
          )}

          {/* ---- Loading skeleton ---- */}
          {loadingProjects ? (
            <div className="ca-skeleton-layout" aria-busy="true" aria-label="Loading your projects">
              <aside className="ca-skeleton-sidebar">
                <span className="ca-skel ca-skel-title" />
                <span className="ca-skel ca-skel-text" />
                <span className="ca-skel ca-skel-search" />
                <span className="ca-skel ca-skel-card" />
                <span className="ca-skel ca-skel-card" />
              </aside>
              <section className="ca-skeleton-chat">
                <span className="ca-skel ca-skel-title" />
                <span className="ca-skel ca-skel-stepper" />
                <span className="ca-skel ca-skel-bubble" />
                <span className="ca-skel ca-skel-bubble ca-skel-bubble-right" />
                <span className="ca-skel ca-skel-compose" />
              </section>
            </div>
          ) : !projectsError && projects.length === 0 ? (
            /* ---- Empty state ---- */
            <div className="ca-empty">
              <div className="ca-empty-icon">
                <Bot size={32} aria-hidden="true" />
              </div>
              <h2>No projects ready for Client Agent</h2>
              <p>
                Create a project brief first or use &ldquo;Start with Client Agent&rdquo; above to
                begin chatting.
              </p>
              <Link className="ca-create-btn" to="/business/projects/new">
                <Plus size={16} aria-hidden="true" />
                <span>Create Project Brief</span>
              </Link>
            </div>
          ) : (
            /* ---- Main workspace ---- */
            <div className="ca-workspace">
              {/* ---- Sidebar ---- */}
              <aside className="ca-sidebar" aria-label="Select project">
                <div className="ca-sidebar-head">
                  <FolderKanban size={16} aria-hidden="true" />
                  <h2>Your Projects</h2>
                </div>
                <p className="ca-sidebar-hint">
                  Choose a project to chat with the Client Agent.
                </p>

                {profile?.role === 'business' && (
                  <button
                    className="ca-new-convo-btn"
                    type="button"
                    onClick={() => setQuickModalOpen(true)}
                  >
                    <Plus size={16} aria-hidden="true" />
                    New Conversation
                  </button>
                )}

                <label className="ca-search">
                  <Search size={16} aria-hidden="true" />
                  <span className="sr-only">Search projects</span>
                  <input
                    value={projectQuery}
                    onChange={(event) => setProjectQuery(event.target.value)}
                    placeholder="Search projects..."
                  />
                </label>

                <ul className="ca-project-list">
                  {filteredProjects.map((project) => {
                    const active = selectedProject?.id === project.id
                    return (
                      <li key={project.id}>
                        <button
                          type="button"
                          className={`ca-project-item${active ? ' ca-project-item--active' : ''}`}
                          onClick={() => setSearchParams({ projectId: project.id })}
                        >
                          <span className="ca-project-icon">
                            <ChartNoAxesCombined size={16} aria-hidden="true" />
                          </span>
                          <span className="ca-project-info">
                            <strong>{project.name}</strong>
                            <span>{project.domain}</span>
                          </span>
                          <em
                            className={`ca-status-pill ca-status-pill--${project.status}`}
                          >
                            {statusLabel(project.status)}
                          </em>
                        </button>
                      </li>
                    )
                  })}
                </ul>
              </aside>

              {/* ---- Chat main area ---- */}
              <div className="ca-main">
                {selectedProject && (
                  <>
                    {/* Project bar */}
                    <div className="ca-project-bar">
                      <div className="ca-project-bar-left">
                        <span className="ca-project-bar-icon">
                          <ChartNoAxesCombined size={18} aria-hidden="true" />
                        </span>
                        <div className="ca-project-bar-meta">
                          <h2>{selectedProject.name}</h2>
                          <span>
                            {selectedProject.domain}
                            <b>·</b>
                            <em className={`ca-status-inline ca-status-inline--${selectedProject.status}`}>
                              {statusLabel(selectedProject.status)}
                            </em>
                          </span>
                        </div>
                      </div>
                      <Link
                        className="ca-project-link"
                        to={`/business/projects/${selectedProject.id}`}
                      >
                        Project Details
                        <ArrowRight size={14} aria-hidden="true" />
                      </Link>
                    </div>

                    {/* Workflow stepper */}
                    <div className="ca-stepper" aria-label="Project workflow">
                      {WORKFLOW_STEPS.map(({ key, label, icon: Icon }) => {
                        const complete =
                          key === 'brief' && Boolean(selectedProject.business_problem)
                        const current =
                          key === 'requirements' && selectedProject.status !== 'archived'
                        return (
                          <div
                            className={`ca-step${complete ? ' ca-step--done' : ''}${current ? ' ca-step--current' : ''}`}
                            key={key}
                          >
                            <span className="ca-step-dot">
                              <Icon size={14} aria-hidden="true" />
                            </span>
                            <strong>{label}</strong>
                          </div>
                        )
                      })}
                    </div>
                  </>
                )}

                {/* Chat area */}
                {selectedProject && profile?.role !== 'business' ? (
                  <div className="ca-chat-restricted">
                    <Info size={18} aria-hidden="true" />
                    <p>
                      Client Agent chat is restricted to business project owners. Open the project
                      workspace to inspect project details.
                    </p>
                  </div>
                ) : selectedProject ? (
                  <>
                    {!submissionLoading && !submissionId && !submissionError && (
                      <div className="ca-start-chat">
                        <div className="ca-start-chat-icon">
                          <MessageSquareText size={28} aria-hidden="true" />
                        </div>
                        <h3>Start your Client Agent conversation</h3>
                        <p>
                          We'll use this project's existing brief to start a saved conversation. You
                          can refine the details with the agent as you chat.
                        </p>
                        {initializeChatError && (
                          <p className="ca-inline-error" role="alert">
                            {initializeChatError}
                          </p>
                        )}
                        <div className="ca-start-chat-actions">
                          <Button
                            className="ca-create-btn"
                            type="button"
                            onClick={() => void handleInitializeChat()}
                            disabled={initializingChat}
                          >
                            <Bot size={16} aria-hidden="true" />
                            <span>
                              {initializingChat ? 'Starting chat…' : 'Start Chat with Client Agent'}
                            </span>
                          </Button>
                          <Link
                            className="ca-link-btn"
                            to={`/business/projects/${selectedProject.id}/intake`}
                          >
                            Review project intake
                          </Link>
                        </div>
                      </div>
                    )}
                    {(submissionLoading || submissionError || submissionId) && (
                      <ClientChatSection
                        projectId={selectedProject.id}
                        submissionId={submissionId}
                        submissionLoading={submissionLoading}
                        submissionError={submissionError}
                        onRetrySubmission={() => setSubmissionRetry((c) => c + 1)}
                      />
                    )}
                  </>
                ) : null}
              </div>
            </div>
          )}
        </section>
      </main>
    </BusinessAppShell>
  )
}
