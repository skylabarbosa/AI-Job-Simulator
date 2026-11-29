import {
  Activity,
  ArrowRight,
  CalendarCheck,
  CheckCircle2,
  FileText,
  Layers,
  MessageSquareText,
  RefreshCw,
  Search,
} from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'

import { BusinessAppShell } from '../components/BusinessAppShell'
import { Button } from '../components/ui/button'
import {
  getAgentActivity,
  type AgentActivityItem,
} from '../services/api/businessWorkspace'

function AgentIcon({ type }: { type: AgentActivityItem['agent_type'] }) {
  switch (type) {
    case 'client_agent':
      return <MessageSquareText size={18} aria-hidden="true" />
    case 'requirement_extraction':
      return <FileText size={18} aria-hidden="true" />
    case 'requirement_analysis':
      return <Search size={18} aria-hidden="true" />
    case 'project_planning':
      return <CalendarCheck size={18} aria-hidden="true" />
    case 'blueprint_generation':
      return <Layers size={18} aria-hidden="true" />
    case 'blueprint_review':
      return <CheckCircle2 size={18} aria-hidden="true" />
  }
}

export function BusinessAgentActivityPage() {
  const [items, setItems] = useState<AgentActivityItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [agentFilter, setAgentFilter] = useState<string>('all')
  const [projectFilter, setProjectFilter] = useState<string>('all')
  const [refreshKey, setRefreshKey] = useState(0)

  useEffect(() => {
    let active = true
    void getAgentActivity(100)
      .then((response) => {
        if (active) setItems(response.items)
      })
      .catch((requestError) => {
        console.error('Unable to load agent activity.', requestError)
        if (active) setError('We could not load agent activity right now.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [refreshKey])

  const projectOptions = useMemo(() => {
    const map = new Map<string, string>()
    for (const item of items) {
      map.set(item.project_id, item.project_name)
    }
    return Array.from(map.entries())
  }, [items])

  const filteredItems = useMemo(() => {
    return items.filter((item) => {
      if (agentFilter !== 'all' && item.agent_type !== agentFilter) return false
      if (projectFilter !== 'all' && item.project_id !== projectFilter) return false
      return true
    })
  }, [items, agentFilter, projectFilter])

  return (
    <BusinessAppShell>
      <main className="business-shell">
        <section className="business-content" aria-labelledby="agent-activity-title">
          <header className="biz-v2-header">
            <div className="biz-v2-header-copy">
              <div className="biz-eyebrow">AI pipeline audit</div>
              <h1 id="agent-activity-title">Agent Activity</h1>
              <p className="biz-sub">
                Live chronological log of AI extractions, requirement analyses, planning runs, blueprint generations, and client agent sessions.
              </p>
            </div>
            <Button
              variant="outline"
              onClick={() => {
                setLoading(true)
                setError(null)
                setRefreshKey((k) => k + 1)
              }}
            >
              <RefreshCw size={15} aria-hidden="true" />
              <span>Refresh</span>
            </Button>
          </header>

          <div className="biz-v2-projects-toolbar biz-v2-projects-toolbar-compact">
            <div className="biz-v2-filter-controls">
              <label className="biz-v2-filter-select">
                <span>Agent:</span>
                <select
                  value={agentFilter}
                  onChange={(event) => setAgentFilter(event.target.value)}
                  aria-label="Filter by agent"
                >
                  <option value="all">All Agents</option>
                  <option value="client_agent">Client Agent</option>
                  <option value="requirement_extraction">Requirements Extraction</option>
                  <option value="requirement_analysis">Requirement Analysis</option>
                  <option value="project_planning">Project Planning</option>
                  <option value="blueprint_generation">Blueprint Generation</option>
                  <option value="blueprint_review">Blueprint Governance</option>
                </select>
              </label>
              <label className="biz-v2-filter-select">
                <span>Project:</span>
                <select
                  value={projectFilter}
                  onChange={(event) => setProjectFilter(event.target.value)}
                  aria-label="Filter by project"
                >
                  <option value="all">All Projects</option>
                  {projectOptions.map(([id, name]) => (
                    <option key={id} value={id}>{name}</option>
                  ))}
                </select>
              </label>
            </div>
          </div>

          {error && (
            <div className="biz-error-state" role="alert">
              <p>{error}</p>
              <Button variant="outline" onClick={() => setRefreshKey((k) => k + 1)}>Retry</Button>
            </div>
          )}

          {loading && (
            <div className="biz-skeleton-list" aria-live="polite" aria-label="Loading agent activity">
              {Array.from({ length: 4 }, (_, index) => (
                <div className="biz-skeleton-card" key={index}>
                  <div className="biz-skeleton-line biz-skeleton-title" />
                  <div className="biz-skeleton-line biz-skeleton-body" />
                </div>
              ))}
            </div>
          )}

          {!loading && !error && filteredItems.length === 0 && (
            <div className="biz-empty-state">
              <span className="biz-empty-icon"><Activity size={26} aria-hidden="true" /></span>
              <h2>No agent activity yet</h2>
              <p>Start a project brief or chat with the Client Agent to see AI pipeline runs recorded here.</p>
              <Link className="biz-v2-create-btn" to="/business/client-agent">
                <span>Open Client Agent</span>
                <ArrowRight size={15} aria-hidden="true" />
              </Link>
            </div>
          )}

          {!loading && !error && filteredItems.length > 0 && (
            <div className="biz-v2-activity-feed">
              {filteredItems.map((item) => (
                <article className="biz-v2-activity-card" key={item.id}>
                  <div className="biz-v2-activity-left">
                    <span className="biz-v2-domain-icon">
                      <AgentIcon type={item.agent_type} />
                    </span>
                    <div>
                      <div className="biz-v2-activity-badges">
                        <span className="biz-v2-agent-pill">{item.agent_label}</span>
                        <span className={`biz-v2-status-chip biz-v2-status-${item.status}`}>
                          {item.status.replaceAll('_', ' ')}
                        </span>
                      </div>
                      <h3>{item.title}</h3>
                      <p className="business-muted">
                        <strong>{item.project_name}</strong>
                        {item.detail ? ` · ${item.detail}` : ''}
                      </p>
                    </div>
                  </div>
                  <div className="biz-v2-activity-right">
                    <time dateTime={item.timestamp}>
                      {new Date(item.timestamp).toLocaleString()}
                    </time>
                    <Link className="biz-v2-wf-go-link" to={item.link}>
                      <span>Inspect</span>
                      <ArrowRight size={14} aria-hidden="true" />
                    </Link>
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>
      </main>
    </BusinessAppShell>
  )
}
