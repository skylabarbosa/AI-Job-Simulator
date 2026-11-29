import {
  Archive,
  ArrowRight,
  BarChart2,
  Calendar,
  Check,
  FileEdit,
  FlaskConical,
  MessageSquareText,
  MoreVertical,
  Tag,
  Trash2,
  TrendingUp,
  Users,
} from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'

import type { BusinessProjectSummary, StageStatus } from '../services/api/businessWorkspace'

interface BusinessProjectCardProps {
  project: BusinessProjectSummary
  canManageDraft: boolean
  deleting?: boolean
  archiving?: boolean
  actionError?: string | null
  onDelete?: (project: BusinessProjectSummary) => void
  onArchive?: (project: BusinessProjectSummary) => void
}

function DomainIcon({ domain, name }: { domain: string; name: string }) {
  const combined = `${domain} ${name}`.toLowerCase()
  if (combined.includes('nlp') || combined.includes('text') || combined.includes('toxic')) {
    return <FlaskConical size={18} aria-hidden="true" />
  }
  if (combined.includes('hr') || combined.includes('employee') || combined.includes('talent')) {
    return <Users size={18} aria-hidden="true" />
  }
  if (combined.includes('financ') || combined.includes('risk') || combined.includes('fraud')) {
    return <TrendingUp size={18} aria-hidden="true" />
  }
  return <BarChart2 size={18} aria-hidden="true" />
}

function StatusPill({ project }: { project: BusinessProjectSummary }) {
  if (project.awaiting_approval) {
    return <span className="biz-card-pill biz-card-pill-approval">Awaiting Approval</span>
  }
  if (project.status === 'active') {
    return <span className="biz-card-pill biz-card-pill-published">Published</span>
  }
  if (project.status === 'archived') {
    return <span className="biz-card-pill biz-card-pill-archived">Archived</span>
  }
  return <span className="biz-card-pill biz-card-pill-draft">Draft</span>
}

function formatCardDate(isoString: string): string {
  const parsed = new Date(isoString)
  if (Number.isNaN(parsed.getTime())) return '—'
  return parsed.toLocaleDateString('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  })
}

export function BusinessProjectCard({
  project,
  canManageDraft,
  deleting = false,
  archiving = false,
  actionError = null,
  onDelete,
  onArchive,
}: BusinessProjectCardProps) {
  const [menuOpen, setMenuOpen] = useState(false)
  const menuRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!menuOpen) return
    const handleOutside = (event: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setMenuOpen(false)
      }
    }
    document.addEventListener('mousedown', handleOutside)
    return () => document.removeEventListener('mousedown', handleOutside)
  }, [menuOpen])

  const steps: Array<{ key: string; label: string; state: StageStatus }> = [
    { key: 'brief', label: 'Brief', state: project.card_stages.brief },
    { key: 'requirements', label: 'Requirements', state: project.card_stages.requirements },
    { key: 'plan', label: 'Plan', state: project.card_stages.plan },
    { key: 'blueprint', label: 'Blueprint', state: project.card_stages.blueprint },
  ]

  const isPublished = project.status === 'active'
  const dateLabel = isPublished ? 'Published' : 'Updated'
  const dateValue = isPublished
    ? (project.published_at ?? project.updated_at)
    : project.updated_at
  const isSolidCta = isPublished || project.awaiting_approval

  return (
    <article className="biz-v2-project-card">
      <div className="biz-v2-card-head">
        <div className="biz-v2-card-title-group">
          <span className="biz-v2-domain-icon">
            <DomainIcon domain={project.domain} name={project.name} />
          </span>
          <h3 className="biz-v2-card-title">{project.name}</h3>
        </div>
        <div className="biz-v2-card-head-right" ref={menuRef}>
          <StatusPill project={project} />
          <button
            type="button"
            className="biz-v2-menu-trigger"
            aria-label={`Actions for ${project.name}`}
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((open) => !open)}
          >
            <MoreVertical size={16} aria-hidden="true" />
          </button>
          {menuOpen && (
            <div className="biz-v2-card-menu" role="menu">
              <Link
                to={`/business/projects/${project.id}`}
                role="menuitem"
                onClick={() => setMenuOpen(false)}
              >
                <ArrowRight size={14} aria-hidden="true" />
                Open Workspace
              </Link>
              {canManageDraft && project.status === 'draft' && (
                <Link
                  to={`/business/projects/${project.id}/intake`}
                  role="menuitem"
                  onClick={() => setMenuOpen(false)}
                >
                  <FileEdit size={14} aria-hidden="true" />
                  Edit Intake Brief
                </Link>
              )}
              {canManageDraft && (
                <Link
                  to={`/business/client-agent?projectId=${project.id}`}
                  role="menuitem"
                  onClick={() => setMenuOpen(false)}
                >
                  <MessageSquareText size={14} aria-hidden="true" />
                  Open Client Agent
                </Link>
              )}
              {project.status !== 'archived' && onArchive && (
                <button
                  type="button"
                  role="menuitem"
                  disabled={archiving}
                  onClick={() => {
                    setMenuOpen(false)
                    onArchive(project)
                  }}
                >
                  <Archive size={14} aria-hidden="true" />
                  {archiving ? 'Archiving…' : 'Archive Project'}
                </button>
              )}
              {canManageDraft && project.status === 'draft' && onDelete && (
                <button
                  type="button"
                  className="biz-v2-menu-danger"
                  role="menuitem"
                  disabled={deleting}
                  onClick={() => {
                    setMenuOpen(false)
                    onDelete(project)
                  }}
                >
                  <Trash2 size={14} aria-hidden="true" />
                  {deleting ? 'Deleting…' : 'Delete Draft'}
                </button>
              )}
            </div>
          )}
        </div>
      </div>

      <p className="biz-v2-card-desc">
        {project.business_problem?.trim()
          || 'Define your business brief, analyze requirements, and generate a workplace blueprint.'}
      </p>

      {/* 4-step mini pipeline */}
      <div className="biz-v2-mini-stepper" aria-label="Project progress">
        {steps.map((step, index) => (
          <div className="biz-v2-mini-step" key={step.key}>
            <div className="biz-v2-mini-track-row">
              <span
                className={`biz-v2-mini-line${index === 0 ? ' biz-v2-mini-line-hidden' : ''}${step.state !== 'pending' ? ' biz-v2-mini-line-active' : ''}`}
                aria-hidden="true"
              />
              <span
                className={`biz-v2-mini-dot biz-v2-mini-dot-${step.state}`}
                aria-label={`${step.label}: ${step.state.replace('_', ' ')}`}
              >
                {step.state === 'completed' ? (
                  <Check size={11} strokeWidth={3} aria-hidden="true" />
                ) : step.state === 'in_progress' ? (
                  <span className="biz-v2-mini-inner-dot" />
                ) : null}
              </span>
              <span
                className={`biz-v2-mini-line${index === steps.length - 1 ? ' biz-v2-mini-line-hidden' : ''}${steps[index + 1]?.state !== 'pending' && step.state === 'completed' ? ' biz-v2-mini-line-active' : ''}`}
                aria-hidden="true"
              />
            </div>
            <span className={`biz-v2-mini-label${step.state !== 'pending' ? ' biz-v2-mini-label-active' : ''}`}>
              {step.label}
            </span>
          </div>
        ))}
      </div>

      <div className="biz-v2-card-meta">
        <span>
          <Calendar size={13} aria-hidden="true" />
          <span>{dateLabel}: {formatCardDate(dateValue)}</span>
        </span>
        <span>
          <Tag size={13} aria-hidden="true" />
          <span>{project.domain}</span>
        </span>
      </div>

      {actionError && (
        <p className="biz-delete-error" role="alert">{actionError}</p>
      )}

      <Link
        className={`biz-v2-card-cta${isSolidCta ? ' biz-v2-card-cta-solid' : ' biz-v2-card-cta-outline'}`}
        to={`/business/projects/${project.id}`}
      >
        <span>Open Project</span>
        <ArrowRight size={15} aria-hidden="true" />
      </Link>
    </article>
  )
}
