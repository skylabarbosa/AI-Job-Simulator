import {
  ArrowRight,
  CalendarCheck,
  Check,
  Database,
  FileText,
  Layers,
  MessageSquareText,
  Plus,
  Rocket,
  Search,
  Users,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { BusinessAppShell } from '../components/BusinessAppShell'
import { Button } from '../components/ui/button'
import {
  getWorkspaceSummaryWithFallback,
  type BusinessProjectSummary,
  type StageStatus,
} from '../services/api/businessWorkspace'

const STAGES: Array<{
  key: keyof BusinessProjectSummary['workflow_stages']
  label: string
  anchor: string
  icon: typeof MessageSquareText
}> = [
  { key: 'client_agent', label: 'Client Agent', anchor: '#client-chat', icon: MessageSquareText },
  { key: 'extraction', label: 'Extraction', anchor: '#extraction', icon: FileText },
  { key: 'analysis', label: 'Analysis', anchor: '#analysis', icon: Search },
  { key: 'dataset', label: 'Datasets', anchor: '#datasets', icon: Database },
  { key: 'planning', label: 'Planning', anchor: '#planning', icon: CalendarCheck },
  { key: 'blueprint', label: 'Blueprint', anchor: '#blueprint', icon: Layers },
  { key: 'publication', label: 'Publish', anchor: '#blueprint', icon: Rocket },
]

function nextRecommendedAction(project: BusinessProjectSummary): { label: string; to: string } {
  if (project.status === 'active') {
    return { label: 'Inspect Published Workspace', to: `/business/projects/${project.id}` }
  }
  if (project.awaiting_approval) {
    return { label: 'Review & Approve Blueprint', to: `/business/projects/${project.id}#blueprint` }
  }
  const stepMap: Record<string, { label: string; to: string }> = {
    client_agent: { label: 'Continue Intake & Client Agent', to: `/business/projects/${project.id}/intake` },
    extraction: { label: 'Extract Requirements', to: `/business/projects/${project.id}#extraction` },
    analysis: { label: 'Run Requirement Analysis', to: `/business/projects/${project.id}#analysis` },
    dataset: { label: 'Upload & Assess Datasets', to: `/business/projects/${project.id}#datasets` },
    planning: { label: 'Generate Project Plan', to: `/business/projects/${project.id}#planning` },
    blueprint: { label: 'Generate Blueprint', to: `/business/projects/${project.id}#blueprint` },
    publication: { label: 'Approve & Publish', to: `/business/projects/${project.id}#blueprint` },
  }
  return stepMap[project.current_workflow_step] ?? {
    label: 'Open Workspace',
    to: `/business/projects/${project.id}`,
  }
}

export function BusinessWorkspaceHubPage() {
  const [projects, setProjects] = useState<BusinessProjectSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    let active = true
    void getWorkspaceSummaryWithFallback()
      .then((data) => {
        if (active) setProjects(data.projects)
      })
      .catch((err) => {
        console.error('Unable to load workspace hub.', err)
        if (active) setError('Could not load your project workspaces right now.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [retry])

  return (
    <BusinessAppShell>
      <main className="business-shell">
        <section className="business-content" aria-labelledby="workspace-hub-title">
          <header className="biz-v2-header">
            <div className="biz-v2-header-copy">
              <div className="biz-eyebrow">Interactive workbench</div>
              <h1 id="workspace-hub-title">Workspace</h1>
              <p className="biz-sub">
                Jump directly into any stage of your project pipeline — from requirements and datasets to planning and blueprint publication.
              </p>
            </div>
            <Link className="biz-v2-create-btn" to="/business/projects/new">
              <Plus size={16} aria-hidden="true" />
              <span>Create Project</span>
            </Link>
          </header>

          {error && (
            <div className="biz-error-state" role="alert">
              <p>{error}</p>
              <Button variant="outline" onClick={() => setRetry((r) => r + 1)}>Retry</Button>
            </div>
          )}

          {loading && (
            <div className="biz-skeleton-list" aria-live="polite">
              {Array.from({ length: 3 }, (_, idx) => (
                <div className="biz-skeleton-card" key={idx}>
                  <div className="biz-skeleton-line biz-skeleton-title" />
                  <div className="biz-skeleton-line biz-skeleton-body" />
                </div>
              ))}
            </div>
          )}

          {!loading && !error && projects.length === 0 && (
            <div className="biz-empty-state">
              <span className="biz-empty-icon"><Users size={26} aria-hidden="true" /></span>
              <h2>No active workspaces</h2>
              <p>Create your first project to open its staged AI workspace.</p>
              <Link className="biz-v2-create-btn" to="/business/projects/new">
                <Plus size={16} aria-hidden="true" />
                <span>Create Project</span>
              </Link>
            </div>
          )}

          {!loading && !error && projects.length > 0 && (
            <div className="biz-v2-workspace-list">
              {projects.map((project) => {
                const recommendation = nextRecommendedAction(project)
                return (
                  <article className="biz-v2-panel biz-v2-workspace-row" key={project.id}>
                    <div className="biz-v2-workspace-row-head">
                      <div>
                        <div className="biz-v2-activity-badges">
                          <span className="biz-v2-agent-pill">{project.domain}</span>
                          <span className={`biz-card-pill biz-card-pill-${project.awaiting_approval ? 'approval' : project.status === 'active' ? 'published' : project.status === 'archived' ? 'archived' : 'draft'}`}>
                            {project.awaiting_approval
                              ? 'Awaiting Approval'
                              : project.status === 'active'
                                ? 'Published'
                                : project.status === 'archived'
                                  ? 'Archived'
                                  : 'Draft'}
                          </span>
                        </div>
                        <h2>{project.name}</h2>
                        {project.business_problem && (
                          <p className="business-muted">{project.business_problem}</p>
                        )}
                      </div>
                      <div className="biz-v2-workspace-row-cta">
                        <Link className="biz-v2-create-btn" to={recommendation.to}>
                          <span>{recommendation.label}</span>
                          <ArrowRight size={15} aria-hidden="true" />
                        </Link>
                        <Link className="biz-v2-secondary-btn" to={`/business/projects/${project.id}`}>
                          Full Overview
                        </Link>
                      </div>
                    </div>

                    <div className="biz-v2-stage-pills" aria-label={`Workflow stages for ${project.name}`}>
                      {STAGES.map((stage) => {
                        const Icon = stage.icon
                        const state: StageStatus = project.workflow_stages[stage.key]
                        return (
                          <Link
                            key={stage.key}
                            to={`/business/projects/${project.id}${stage.anchor}`}
                            className={`biz-v2-stage-pill biz-v2-stage-pill-${state}`}
                          >
                            {state === 'completed' ? (
                              <Check size={14} aria-hidden="true" />
                            ) : (
                              <Icon size={14} aria-hidden="true" />
                            )}
                            <span>{stage.label}</span>
                          </Link>
                        )
                      })}
                    </div>
                  </article>
                )
              })}
            </div>
          )}
        </section>
      </main>
    </BusinessAppShell>
  )
}
