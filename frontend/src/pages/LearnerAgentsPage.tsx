import { ArrowRight, BotMessageSquare, BriefcaseBusiness, ClipboardCheck, MessageCircleQuestion } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { ProjectIllustration, getProjectIllustrationSource } from '../components/ProjectIllustration'
import { ButtonLink } from '../components/ui/button'
import { listAvailableProjects, type LearnerProject } from '../services/api/projects'

export function LearnerAgentsPage() {
  const [projects, setProjects] = useState<LearnerProject[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    void listAvailableProjects()
      .then((items) => { if (active) setProjects(items) })
      .catch(() => { if (active) setError('We could not load your projects right now.') })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [])

  return (
    <main className="learner-dashboard learner-agents-page">
      <div className="learner-dashboard-inner">
        <header className="learner-agents-hero">
          <div>
            <p className="learner-eyebrow">Your support team</p>
            <h1>AI Guides, in the flow of work</h1>
            <p>Use focused, project-aware guidance when you need to understand the plan, unblock a task, or clarify the approved brief.</p>
          </div>
          <span className="learner-agents-hero-icon" aria-hidden="true"><BotMessageSquare size={32} /></span>
        </header>

        <section className="learner-agent-feature-grid" aria-label="Available AI guides">
          <article className="learner-agent-feature learner-agent-feature-manager">
            <span className="learner-agent-feature-icon"><ClipboardCheck size={20} /></span>
            <h2>Project Manager Agent</h2>
            <p>See project health, task priorities, risks, dependencies, and recommendations based on the approved project plan.</p>
            <span className="learner-agent-location">Available from each project home</span>
          </article>
          <article className="learner-agent-feature learner-agent-feature-client">
            <span className="learner-agent-feature-icon"><BriefcaseBusiness size={20} /></span>
            <h2>Simulated Project Client</h2>
            <p>Ask focused questions about approved scope, deliverables, and stakeholder priorities while you work on a task.</p>
            <span className="learner-agent-location">Available inside every task workspace</span>
          </article>
          <article className="learner-agent-feature learner-agent-feature-tip">
            <span className="learner-agent-feature-icon"><MessageCircleQuestion size={20} /></span>
            <h2>Use the right guide</h2>
            <p>Start with the Project Manager for planning and blockers. Use the Project Client for business context and clarification.</p>
          </article>
        </section>

        <section className="learner-section" aria-labelledby="agent-projects-heading">
          <div className="learner-section-heading">
            <div><p className="learner-eyebrow">Choose a context</p><h2 id="agent-projects-heading">Your project guides</h2></div>
          </div>
          {loading && <p className="learner-loading" role="status">Loading your projects...</p>}
          {error && <p className="learner-alert" role="alert">{error}</p>}
          {!loading && !error && projects.length === 0 && (
            <div className="learner-empty-state"><BotMessageSquare size={22} /><p>Published projects will appear here when they are ready for you.</p><ButtonLink to="/learner/projects" variant="outline">Browse projects</ButtonLink></div>
          )}
          {!loading && !error && projects.length > 0 && (
            <div className="learner-agent-project-grid">
              {projects.map((project) => (
                <Link className="learner-agent-project-card" to={`/learner/projects/${project.id}`} key={project.id}>
                  <ProjectIllustration projectName={project.name} src={getProjectIllustrationSource(project.name)} alt="" />
                  <span><strong>{project.name}</strong><small>Open project guidance</small></span>
                  <ArrowRight size={18} aria-hidden="true" />
                </Link>
              ))}
            </div>
          )}
        </section>
      </div>
    </main>
  )
}
