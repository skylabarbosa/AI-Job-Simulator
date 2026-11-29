import { BarChart3, CheckCircle2, Database, Download, Folder, Users } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import { BusinessAppShell } from '../components/BusinessAppShell'
import { Button } from '../components/ui/button'
import {
  formatPadCount,
  getBusinessReportsWithFallback,
  type BusinessReportsResponse,
} from '../services/api/businessWorkspace'

const CHART_COLORS = ['#0f8a65', '#0b5da8', '#079a82', '#6366f1', '#f59e0b', '#06294f']

function exportCsv(reports: BusinessReportsResponse) {
  const headers = [
    'Project Name',
    'Status',
    'Domain',
    'Datasets',
    'Blueprint Version',
    'Learner Simulations',
    'Completed Simulations',
    'Learner Submissions',
  ]
  const escape = (val: string | number | null) => `"${String(val ?? '').replaceAll('"', '""')}"`
  const rows = reports.project_metrics.map((metric) => [
    escape(metric.project_name),
    escape(metric.status),
    escape(metric.domain),
    escape(metric.dataset_count),
    escape(metric.blueprint_version ?? 'N/A'),
    escape(metric.learner_simulations),
    escape(metric.completed_simulations),
    escape(metric.submissions_count),
  ].join(','))
  const csv = [headers.join(','), ...rows].join('\n')
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `skillup-business-report-${new Date().toISOString().slice(0, 10)}.csv`
  link.click()
  URL.revokeObjectURL(url)
}

export function BusinessReportsPage() {
  const [reports, setReports] = useState<BusinessReportsResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    let active = true
    void getBusinessReportsWithFallback()
      .then((data) => {
        if (active) setReports(data)
      })
      .catch((err) => {
        console.error('Unable to load business reports.', err)
        if (active) setError('Could not load portfolio reports right now.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [retry])

  const domainChartData = reports
    ? Object.entries(reports.domain_breakdown).map(([name, value]) => ({ name, value }))
    : []

  return (
    <BusinessAppShell>
      <main className="business-shell">
        <section className="business-content" aria-labelledby="reports-page-title">
          <header className="biz-v2-header">
            <div className="biz-v2-header-copy">
              <div className="biz-eyebrow">Analytics &amp; outcomes</div>
              <h1 id="reports-page-title">Reports</h1>
              <p className="biz-sub">
                Track project readiness across your AI workflow pipeline and learner engagement on published simulations.
              </p>
            </div>
            {reports && reports.project_metrics.length > 0 && (
              <Button
                className="biz-v2-create-btn"
                type="button"
                onClick={() => exportCsv(reports)}
              >
                <Download size={16} aria-hidden="true" />
                <span>Export CSV</span>
              </Button>
            )}
          </header>

          {error && (
            <div className="biz-error-state" role="alert">
              <p>{error}</p>
              <Button variant="outline" onClick={() => setRetry((r) => r + 1)}>Retry</Button>
            </div>
          )}

          {loading && (
            <div className="biz-skeleton-list" aria-live="polite">
              <div className="biz-skeleton-card"><div className="biz-skeleton-line biz-skeleton-title" /></div>
              <div className="biz-skeleton-card"><div className="biz-skeleton-line biz-skeleton-body" /></div>
            </div>
          )}

          {!loading && !error && reports && (
            <>
              <section className="biz-v2-kpi-grid" aria-label="Report highlights">
                <div className="biz-v2-kpi-card biz-v2-kpi-total">
                  <span className="biz-v2-kpi-icon biz-v2-kpi-icon-teal"><Folder size={20} /></span>
                  <span className="biz-v2-kpi-copy">
                    <strong>{formatPadCount(reports.totals.published)} / {formatPadCount(reports.totals.total)}</strong>
                    <span>Published Projects</span>
                  </span>
                </div>
                <div className="biz-v2-kpi-card biz-v2-kpi-published">
                  <span className="biz-v2-kpi-icon biz-v2-kpi-icon-green"><Users size={20} /></span>
                  <span className="biz-v2-kpi-copy">
                    <strong>{formatPadCount(reports.total_learner_simulations)}</strong>
                    <span>Learner Simulations</span>
                  </span>
                </div>
                <div className="biz-v2-kpi-card biz-v2-kpi-drafts">
                  <span className="biz-v2-kpi-icon biz-v2-kpi-icon-amber"><CheckCircle2 size={20} /></span>
                  <span className="biz-v2-kpi-copy">
                    <strong>{formatPadCount(reports.total_learner_submissions)}</strong>
                    <span>Learner Submissions</span>
                  </span>
                </div>
                <div className="biz-v2-kpi-card biz-v2-kpi-approval">
                  <span className="biz-v2-kpi-icon biz-v2-kpi-icon-purple"><Database size={20} /></span>
                  <span className="biz-v2-kpi-copy">
                    <strong>{formatPadCount(reports.total_datasets)}</strong>
                    <span>Project Datasets</span>
                  </span>
                </div>
              </section>

              <div className="biz-v2-reports-charts">
                <article className="biz-v2-panel">
                  <div className="biz-v2-panel-head">
                    <span className="biz-v2-domain-icon"><BarChart3 size={18} /></span>
                    <div>
                      <h2>Pipeline Stage Completion</h2>
                      <p>Number of projects completed or in progress per AI workflow stage.</p>
                    </div>
                  </div>
                  <div className="biz-v2-chart-box">
                    <ResponsiveContainer width="100%" height={270}>
                      <BarChart data={reports.pipeline_funnel} margin={{ top: 10, right: 12, left: -16, bottom: 20 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#e2ece9" />
                        <XAxis dataKey="label" tick={{ fontSize: 11, fill: '#475569' }} interval={0} angle={-18} textAnchor="end" height={54} />
                        <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: '#475569' }} />
                        <Tooltip />
                        <Bar dataKey="completed_count" name="Completed" fill="#0f8a65" radius={[6, 6, 0, 0]} />
                        <Bar dataKey="in_progress_count" name="In Progress" fill="#9fe3cb" radius={[6, 6, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </article>

                <article className="biz-v2-panel">
                  <div className="biz-v2-panel-head">
                    <span className="biz-v2-domain-icon"><Folder size={18} /></span>
                    <div>
                      <h2>Projects by Domain</h2>
                      <p>Distribution across industry and analytics domains.</p>
                    </div>
                  </div>
                  {domainChartData.length === 0 ? (
                    <p className="business-muted">Create a project to see domain breakdown.</p>
                  ) : (
                    <div className="biz-v2-chart-box">
                      <ResponsiveContainer width="100%" height={270}>
                        <PieChart>
                          <Pie
                            data={domainChartData}
                            dataKey="value"
                            nameKey="name"
                            cx="50%"
                            cy="50%"
                            innerRadius={52}
                            outerRadius={88}
                            paddingAngle={3}
                          >
                            {domainChartData.map((entry, idx) => (
                              <Cell key={entry.name} fill={CHART_COLORS[idx % CHART_COLORS.length]} />
                            ))}
                          </Pie>
                          <Tooltip />
                        </PieChart>
                      </ResponsiveContainer>
                      <ul className="biz-v2-legend-list">
                        {domainChartData.map((entry, idx) => (
                          <li key={entry.name}>
                            <span style={{ background: CHART_COLORS[idx % CHART_COLORS.length] }} />
                            <span>{entry.name}</span>
                            <strong>{entry.value}</strong>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </article>
              </div>

              <article className="biz-v2-panel">
                <div className="biz-v2-panel-head">
                  <div>
                    <h2>Project Portfolio Metrics</h2>
                    <p>Detailed breakdown of datasets, blueprint versions, and learner participation.</p>
                  </div>
                </div>
                {reports.project_metrics.length === 0 ? (
                  <p className="business-muted">No projects available yet.</p>
                ) : (
                  <div className="biz-v2-table-wrap">
                    <table className="biz-v2-table">
                      <thead>
                        <tr>
                          <th>Project</th>
                          <th>Status</th>
                          <th>Domain</th>
                          <th>Datasets</th>
                          <th>Blueprint</th>
                          <th>Simulations</th>
                          <th>Completed</th>
                          <th>Submissions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {reports.project_metrics.map((row) => (
                          <tr key={row.project_id}>
                            <td>
                              <Link className="biz-v2-table-link" to={`/business/projects/${row.project_id}`}>
                                {row.project_name}
                              </Link>
                            </td>
                            <td>
                              <span className={`biz-card-pill biz-card-pill-${row.status === 'active' ? 'published' : row.status === 'archived' ? 'archived' : 'draft'}`}>
                                {row.status === 'active' ? 'Published' : row.status === 'archived' ? 'Archived' : 'Draft'}
                              </span>
                            </td>
                            <td>{row.domain}</td>
                            <td>{row.dataset_count}</td>
                            <td>{row.blueprint_version ? `v${row.blueprint_version}` : '—'}</td>
                            <td>{row.learner_simulations}</td>
                            <td>{row.completed_simulations}</td>
                            <td>{row.submissions_count}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </article>
            </>
          )}
        </section>
      </main>
    </BusinessAppShell>
  )
}
