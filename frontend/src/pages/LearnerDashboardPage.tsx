import {
  ArrowRight,
  Award,
  BarChart3,
  BookOpen,
  CheckSquare,
  ChevronRight,
  Clock3,
  Code2,
  Lightbulb,
  Star,
} from 'lucide-react'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'

import { useAuth } from '../auth/useAuth'
import { Button } from '../components/ui/button'
import { getGreetingByTime } from '../services/api/businessWorkspace'
import {
  getLearnerProgress,
  getLearnerSkills,
  type LearnerProgressResponse,
  type LearnerRecentActivity,
} from '../services/api/learner'
import {
  getProjectPerformance,
  type ProjectPerformance,
  type SkillProgress,
} from '../services/api/performance'
import { listAvailableProjects, type LearnerProject } from '../services/api/projects'

interface ProjectSnapshot {
  project: LearnerProject
  performance: ProjectPerformance | null
}

interface QuickPromptItem {
  label: string
  prompt: string
  icon: typeof BookOpen
}

const PM_QUICK_PROMPTS: QuickPromptItem[] = [
  {
    label: 'Explain a task',
    prompt: 'Explain my current task, its objectives, and expected deliverables.',
    icon: BookOpen,
  },
  {
    label: 'Give me a hint',
    prompt: 'What should I focus on next and are there any hints or prerequisites?',
    icon: Lightbulb,
  },
  {
    label: 'Suggest tools or approach',
    prompt: 'Suggest tools, steps, or an approach for my current task.',
    icon: Code2,
  },
  {
    label: 'Check my progress',
    prompt: 'Summarize my current project progress, completed tasks, and blockers.',
    icon: BarChart3,
  },
]

function HeroLaptopIllustration() {
  return (
    <svg
      className="lrn-v2-hero-svg"
      viewBox="0 0 260 170"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <circle cx="154" cy="76" r="64" fill="rgba(255, 255, 255, 0.06)" />
      {/* Laptop screen frame */}
      <rect x="44" y="20" width="166" height="114" rx="10" fill="#E6F4F7" />
      <rect x="52" y="28" width="150" height="98" rx="6" fill="#0B3B59" />
      {/* Left code/text lines */}
      <rect x="64" y="42" width="38" height="7" rx="3.5" fill="#7CE4C8" />
      <rect x="64" y="56" width="52" height="5" rx="2.5" fill="rgba(255, 255, 255, 0.34)" />
      <rect x="64" y="66" width="44" height="5" rx="2.5" fill="rgba(255, 255, 255, 0.28)" />
      <rect x="64" y="76" width="54" height="5" rx="2.5" fill="rgba(255, 255, 255, 0.24)" />
      <rect x="64" y="92" width="40" height="16" rx="4" fill="#179F82" />
      {/* Right bar chart */}
      <rect x="134" y="88" width="12" height="22" rx="3" fill="#4DD4AC" />
      <rect x="152" y="74" width="12" height="36" rx="3" fill="#7CE4C8" />
      <rect x="170" y="58" width="12" height="52" rx="3" fill="#B5F5E3" />
      {/* Laptop base */}
      <path d="M24 134H230C230 140 225 144 218 144H36C29 144 24 140 24 134Z" fill="#D4EAF0" />
      <rect x="108" y="134" width="38" height="4" rx="2" fill="#9CC0CE" />
      {/* Magnifying glass */}
      <circle cx="190" cy="116" r="24" fill="#0A435C" stroke="#E8F7F4" strokeWidth="5.5" />
      <circle cx="190" cy="116" r="15" stroke="#5CE0B8" strokeWidth="2.5" strokeDasharray="4 3" />
      <path d="M208 134L225 151" stroke="#E8F7F4" strokeWidth="7" strokeLinecap="round" />
    </svg>
  )
}

function ProjectManagerBotIllustration() {
  return (
    <svg
      className="lrn-v2-pm-bot"
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <rect x="4" y="4" width="56" height="56" rx="16" fill="#E6F8F0" />
      <path d="M32 14V20" stroke="#10B981" strokeWidth="3" strokeLinecap="round" />
      <circle cx="32" cy="12" r="3.5" fill="#10B981" />
      <rect x="16" y="21" width="32" height="24" rx="11" fill="#34D399" />
      <rect x="11" y="29" width="5" height="9" rx="2.5" fill="#10B981" />
      <rect x="48" y="29" width="5" height="9" rx="2.5" fill="#10B981" />
      <circle cx="25.5" cy="32" r="3" fill="#FFFFFF" />
      <circle cx="38.5" cy="32" r="3" fill="#FFFFFF" />
      <path d="M27 38.5C28.8 40.3 35.2 40.3 37 38.5" stroke="#FFFFFF" strokeWidth="2.4" strokeLinecap="round" />
      <path d="M22 47C22 44.5 26 43 32 43C38 43 42 44.5 42 47V51H22V47Z" fill="#10B981" />
    </svg>
  )
}

function ProgressDonutChart({
  overallPercent,
  completed,
  inProgress,
  notStarted,
}: {
  overallPercent: number
  completed: number
  inProgress: number
  notStarted: number
}) {
  const total = completed + inProgress + notStarted
  const radius = 42
  const circumference = 2 * Math.PI * radius
  const clampedPercent = Math.min(100, Math.max(0, Math.round(overallPercent)))

  const completedLen = total > 0 ? (completed / total) * circumference : 0
  const inProgressLen = total > 0 ? (inProgress / total) * circumference : 0
  const notStartedLen = total > 0 ? Math.max(0, circumference - completedLen - inProgressLen) : circumference

  return (
    <div className="lrn-v2-donut-col">
      <div className="lrn-v2-donut-wrap">
        <svg viewBox="0 0 110 110" className="lrn-v2-donut-svg" aria-hidden="true">
          {/* Base track */}
          <circle
            cx="55"
            cy="55"
            r={radius}
            fill="none"
            stroke="#DCE5EC"
            strokeWidth="12"
          />
          {total > 0 && notStartedLen > 0 && (
            <circle
              cx="55"
              cy="55"
              r={radius}
              fill="none"
              stroke="#D0DBE3"
              strokeWidth="12"
              strokeDasharray={`${notStartedLen} ${circumference}`}
              strokeDashoffset={-(completedLen + inProgressLen)}
              transform="rotate(-90 55 55)"
            />
          )}
          {total > 0 && inProgressLen > 0 && (
            <circle
              cx="55"
              cy="55"
              r={radius}
              fill="none"
              stroke="#A7E9D3"
              strokeWidth="12"
              strokeDasharray={`${inProgressLen} ${circumference}`}
              strokeDashoffset={-completedLen}
              transform="rotate(-90 55 55)"
            />
          )}
          {total > 0 && completedLen > 0 && (
            <circle
              cx="55"
              cy="55"
              r={radius}
              fill="none"
              stroke="#12B886"
              strokeWidth="12"
              strokeDasharray={`${completedLen} ${circumference}`}
              strokeDashoffset={0}
              strokeLinecap="round"
              transform="rotate(-90 55 55)"
            />
          )}
        </svg>
        <div className="lrn-v2-donut-center">
          <strong>{clampedPercent}%</strong>
        </div>
      </div>
      <span className="lrn-v2-donut-caption">Overall Progress</span>
    </div>
  )
}

export function LearnerDashboardPage() {
  const { profile } = useAuth()
  const [projects, setProjects] = useState<ProjectSnapshot[]>([])
  const [progressResponse, setProgressResponse] = useState<LearnerProgressResponse | null>(null)
  const [skills, setSkills] = useState<SkillProgress[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [retryCount, setRetryCount] = useState(0)

  useEffect(() => {
    let cancelled = false

    async function loadDashboard() {
      const [projectsResult, progressResult, skillsResult] = await Promise.allSettled([
        listAvailableProjects(),
        getLearnerProgress(),
        getLearnerSkills(),
      ])

      if (cancelled) return

      const availableProjects = projectsResult.status === 'fulfilled' ? projectsResult.value : []
      const learnerProgress = progressResult.status === 'fulfilled' ? progressResult.value : null
      const learnerSkills = skillsResult.status === 'fulfilled' ? skillsResult.value : null

      if (
        projectsResult.status === 'rejected'
        && progressResult.status === 'rejected'
        && skillsResult.status === 'rejected'
      ) {
        const requestError = projectsResult.reason
        setError(requestError instanceof Error ? requestError.message : 'Unable to load your dashboard.')
        setLoading(false)
        return
      }

      const progressByProject = new Map(
        (learnerProgress?.projects ?? []).map((item) => [item.project_id, item]),
      )

      const startedProjectIds = availableProjects
        .filter((project) => progressByProject.has(project.id))
        .map((project) => project.id)

      const detailedPerformanceMap = new Map<string, ProjectPerformance>()
      if (startedProjectIds.length > 0) {
        const detailsResults = await Promise.allSettled(
          startedProjectIds.map((projectId) => getProjectPerformance(projectId)),
        )
        if (cancelled) return
        detailsResults.forEach((result, idx) => {
          if (result.status === 'fulfilled') {
            detailedPerformanceMap.set(startedProjectIds[idx], result.value)
          }
        })
      }

      setProjects(
        availableProjects.map((project) => ({
          project,
          performance:
            detailedPerformanceMap.get(project.id)
            ?? performanceFromProgress(project.id, progressByProject.get(project.id)),
        })),
      )
      if (learnerProgress) setProgressResponse(learnerProgress)
      if (learnerSkills) setSkills(learnerSkills.skills)
      setLoading(false)
    }

    void loadDashboard()

    return () => {
      cancelled = true
    }
  }, [retryCount])

  const activeProjects = useMemo(
    () => projects.filter(({ performance }) => performance && !performance.completed),
    [projects],
  )
  const currentProject = useMemo(
    () => activeProjects[0] ?? projects[0],
    [activeProjects, projects],
  )
  const currentTask = useMemo(
    () =>
      currentProject?.performance?.tasks.find((task) => !task.completed)
      ?? currentProject?.performance?.tasks[0],
    [currentProject],
  )

  const recommendedProjects = useMemo(() => {
    const others = projects.filter(({ project }) => project.id !== currentProject?.project.id)
    if (others.length > 0) return others.slice(0, 2)
    return projects.slice(0, 1)
  }, [projects, currentProject])

  const completedTasks = progressResponse?.totals.completed_tasks
    ?? projects.reduce((total, item) => total + (item.performance?.completed_tasks ?? 0), 0)
  const totalTasks = progressResponse?.totals.total_tasks
    ?? projects.reduce((total, item) => total + (item.performance?.total_tasks ?? 0), 0)
  const averageProgressValue = Math.round(
    progressResponse?.totals.average_progress ?? averageProgress(projects),
  )

  const taskStatusCounts = useMemo(() => {
    let completed = 0
    let inProgress = 0
    let notStarted = 0

    for (const item of projects) {
      const perf = item.performance
      if (!perf) continue
      if (perf.tasks.length > 0) {
        for (const task of perf.tasks) {
          if (task.completed) {
            completed += 1
          } else if (task.attempts > 0 || task.latest_evaluation_status !== null) {
            inProgress += 1
          } else {
            notStarted += 1
          }
        }
      } else {
        completed += perf.completed_tasks
        notStarted += Math.max(0, perf.total_tasks - perf.completed_tasks)
      }
    }

    if (completed + inProgress + notStarted === 0 && totalTasks > 0) {
      completed = completedTasks
      notStarted = Math.max(0, totalTasks - completedTasks)
    }

    return { completed, inProgress, notStarted }
  }, [projects, totalTasks, completedTasks])

  const greeting = getGreetingByTime()
  const firstName = profile?.display_name?.trim().split(/\s+/)[0] || 'there'
  const heroProgress = Math.min(100, Math.max(0, Math.round(currentProject?.performance?.progress ?? 0)))
  const continueHref = currentProject
    ? (currentTask
        ? `/learner/projects/${currentProject.project.id}/tasks/${currentTask.task_id}/workspace`
        : `/learner/projects/${currentProject.project.id}`)
    : '/learner/projects'

  const pmTargetProjectId = currentProject?.project.id
  const recentActivity = (progressResponse?.recent_activity ?? []).slice(0, 3)

  return (
    <main className="learner-dashboard lrn-v2-dashboard">
      <div className="lrn-v2-bg-accent" aria-hidden="true" />
      <div className="learner-dashboard-inner lrn-v2-inner">
        {/* ── Greeting Header ── */}
        <header className="lrn-v2-header" aria-labelledby="learner-dashboard-title">
          <div className="lrn-v2-eyebrow">LEARNER DASHBOARD</div>
          <h1 id="learner-dashboard-title">{greeting}, {firstName}!</h1>
          <p className="lrn-v2-subtitle">
            Continue your project, track your progress, and build your skills.
          </p>
        </header>

        {error && (
          <div className="learner-alert" role="alert">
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

        {/* ── Row 1: 4 KPI Summary Cards ── */}
        <section className="lrn-v2-kpi-grid" aria-label="Learning summary metrics">
          <KpiCard
            icon={<BookOpen size={20} aria-hidden="true" />}
            value={loading ? '—' : `${activeProjects.length}`}
            label="Active Projects"
          />
          <KpiCard
            icon={<CheckSquare size={20} aria-hidden="true" />}
            value={loading ? '—' : `${completedTasks}${totalTasks ? ` / ${totalTasks}` : ''}`}
            label="Tasks Completed"
          />
          <KpiCard
            icon={<BarChart3 size={20} aria-hidden="true" />}
            value={loading ? '—' : `${averageProgressValue}%`}
            label="Overall Progress"
          />
          <KpiCard
            icon={<Award size={20} aria-hidden="true" />}
            value={loading ? '—' : `${skills.length}`}
            label="Skills Practised"
          />
        </section>

        {loading && (
          <p className="learner-loading learner-loading-dashboard" aria-live="polite">
            Loading your learning space...
          </p>
        )}

        {!loading && !error && (
          <>
            {/* ── Row 2: Continue Learning Hero + Project Manager Agent ── */}
            <section className="lrn-v2-feature-row" aria-label="Active project and AI learning partner">
              <article className="lrn-v2-hero">
                <div className="lrn-v2-hero-copy">
                  <span className="lrn-v2-hero-eyebrow">
                    {currentProject ? 'CONTINUE LEARNING' : 'START LEARNING'}
                  </span>
                  <h2>{currentProject ? currentProject.project.name : 'Explore Workplace Projects'}</h2>
                  <p className="lrn-v2-hero-desc">
                    {currentProject
                      ? (currentProject.project.project_summary || currentTask?.title || 'Pick up where you left off and complete your next task.')
                      : 'Choose a published workplace simulation to build practical skills.'}
                  </p>
                  {currentProject && (
                    <div className="lrn-v2-hero-progress-row">
                      <div
                        className="lrn-v2-hero-track"
                        role="progressbar"
                        aria-label={`${heroProgress}% Complete`}
                        aria-valuemin={0}
                        aria-valuemax={100}
                        aria-valuenow={heroProgress}
                      >
                        <span style={{ width: `${heroProgress}%` }} />
                      </div>
                      <span className="lrn-v2-hero-percent">{heroProgress}% Complete</span>
                    </div>
                  )}
                  <Link className="lrn-v2-hero-cta" to={continueHref}>
                    <span>
                      {!currentProject
                        ? 'Browse Projects'
                        : currentProject.performance?.completed
                          ? 'Review Project'
                          : 'Continue Task'}
                    </span>
                    <ArrowRight size={16} aria-hidden="true" />
                  </Link>
                </div>
                <div className="lrn-v2-hero-art">
                  <HeroLaptopIllustration />
                </div>
              </article>

              <aside className="lrn-v2-pm-card" aria-labelledby="pm-agent-card-title">
                <div className="lrn-v2-pm-head">
                  <ProjectManagerBotIllustration />
                  <div>
                    <div className="lrn-v2-pm-title-row">
                      <h2 id="pm-agent-card-title">Project Manager Agent</h2>
                      <span className="lrn-v2-ai-badge">AI</span>
                    </div>
                    <p>Your learning partner for this project.</p>
                  </div>
                </div>

                <div className="lrn-v2-pm-actions">
                  {PM_QUICK_PROMPTS.map(({ label, prompt, icon: Icon }) => (
                    <Link
                      key={label}
                      className="lrn-v2-pm-action-btn"
                      to={pmTargetProjectId ? `/learner/projects/${pmTargetProjectId}#project-manager` : '/learner/projects'}
                      state={pmTargetProjectId ? { pmPrompt: prompt } : undefined}
                    >
                      <span className="lrn-v2-pm-action-left">
                        <Icon size={16} aria-hidden="true" />
                        <span>{label}</span>
                      </span>
                      <ChevronRight size={16} className="lrn-v2-pm-chevron" aria-hidden="true" />
                    </Link>
                  ))}
                </div>
              </aside>
            </section>

            {/* ── Row 3: Project Progress + Recent Activity + Recommended Projects ── */}
            <section className="lrn-v2-bottom-grid" aria-label="Progress breakdown, recent activity, and recommendations">
              {/* Project Progress Card */}
              <article className="lrn-v2-card" aria-labelledby="project-progress-heading">
                <div className="lrn-v2-card-head">
                  <div className="lrn-v2-card-title">
                    <BarChart3 size={17} aria-hidden="true" />
                    <h2 id="project-progress-heading">Project Progress</h2>
                  </div>
                  <Link className="lrn-v2-card-link" to="/learner/progress">
                    <span>View Details</span>
                    <ArrowRight size={14} aria-hidden="true" />
                  </Link>
                </div>
                <div className="lrn-v2-progress-body">
                  <ProgressDonutChart
                    overallPercent={averageProgressValue}
                    completed={taskStatusCounts.completed}
                    inProgress={taskStatusCounts.inProgress}
                    notStarted={taskStatusCounts.notStarted}
                  />
                  <ul className="lrn-v2-progress-legend">
                    <li>
                      <span className="lrn-v2-legend-left">
                        <span className="lrn-v2-legend-dot lrn-v2-dot-completed" aria-hidden="true" />
                        <span>Completed</span>
                      </span>
                      <strong>{taskStatusCounts.completed}</strong>
                    </li>
                    <li>
                      <span className="lrn-v2-legend-left">
                        <span className="lrn-v2-legend-dot lrn-v2-dot-progress" aria-hidden="true" />
                        <span>In Progress</span>
                      </span>
                      <strong>{taskStatusCounts.inProgress}</strong>
                    </li>
                    <li>
                      <span className="lrn-v2-legend-left">
                        <span className="lrn-v2-legend-dot lrn-v2-dot-pending" aria-hidden="true" />
                        <span>Not Started</span>
                      </span>
                      <strong>{taskStatusCounts.notStarted}</strong>
                    </li>
                  </ul>
                </div>
              </article>

              {/* Recent Activity Card */}
              <article className="lrn-v2-card" aria-labelledby="recent-activity-heading">
                <div className="lrn-v2-card-head">
                  <div className="lrn-v2-card-title">
                    <Clock3 size={17} aria-hidden="true" />
                    <h2 id="recent-activity-heading">Recent Activity</h2>
                  </div>
                </div>
                {recentActivity.length > 0 ? (
                  <ol className="lrn-v2-timeline">
                    {recentActivity.map((activity, index) => {
                      const presentation = formatActivityEntry(activity, index)
                      const targetUrl = activity.project_id
                        ? (activity.task_id
                            ? `/learner/projects/${activity.project_id}/tasks/${activity.task_id}/workspace`
                            : `/learner/projects/${activity.project_id}`)
                        : '/learner/progress'
                      return (
                        <li
                          key={`${activity.task_id ?? activity.project_id ?? 'activity'}-${activity.submitted_at ?? index}`}
                          className={`lrn-v2-timeline-item lrn-v2-timeline-${presentation.tone}`}
                        >
                          <span className="lrn-v2-timeline-dot" aria-hidden="true" />
                          <div className="lrn-v2-timeline-copy">
                            <Link to={targetUrl}>
                              <strong>{presentation.prefix}:</strong> {presentation.title}
                            </Link>
                            <small>{presentation.timeLabel}</small>
                          </div>
                        </li>
                      )
                    })}
                  </ol>
                ) : (
                  <p className="lrn-v2-empty-copy">
                    Your recent work will appear here once you start a task.
                  </p>
                )}
              </article>

              {/* Recommended Projects Card */}
              <article className="lrn-v2-card" aria-labelledby="recommended-projects-heading">
                <div className="lrn-v2-card-head">
                  <div className="lrn-v2-card-title">
                    <Star size={17} aria-hidden="true" />
                    <h2 id="recommended-projects-heading">Recommended Projects</h2>
                  </div>
                  <Link className="lrn-v2-card-link" to="/learner/projects">
                    <span>View All</span>
                    <ArrowRight size={14} aria-hidden="true" />
                  </Link>
                </div>

                {recommendedProjects.length > 0 ? (
                  <div className="lrn-v2-rec-list">
                    {recommendedProjects.map(({ project }) => (
                      <Link
                        key={project.id}
                        className="lrn-v2-rec-card"
                        to={`/learner/projects/${project.id}`}
                      >
                        <span className="lrn-v2-rec-icon" aria-hidden="true">
                          <BarChart3 size={19} />
                        </span>
                        <div className="lrn-v2-rec-copy">
                          <h3>{project.name}</h3>
                          <p>{project.project_summary}</p>
                          {project.work_areas.length > 0 && (
                            <div className="lrn-v2-rec-tags">
                              {project.work_areas.slice(0, 2).map((area) => (
                                <span key={`${project.id}-${area.name}`}>{area.name}</span>
                              ))}
                            </div>
                          )}
                        </div>
                        <ChevronRight size={17} className="lrn-v2-rec-chevron" aria-hidden="true" />
                      </Link>
                    ))}
                  </div>
                ) : (
                  <p className="lrn-v2-empty-copy">
                    No published projects are available yet.
                  </p>
                )}
              </article>
            </section>
          </>
        )}
      </div>
    </main>
  )
}

function KpiCard({ icon, value, label }: { icon: ReactNode; value: string; label: string }) {
  return (
    <article className="lrn-v2-kpi-card">
      <span className="lrn-v2-kpi-icon">{icon}</span>
      <div className="lrn-v2-kpi-copy">
        <strong>{value}</strong>
        <span>{label}</span>
      </div>
    </article>
  )
}

function formatActivityEntry(activity: LearnerRecentActivity, index: number) {
  const status = (activity.evaluation_status || activity.status || '').toLowerCase()
  let prefix = 'Started'
  let tone: 'completed' | 'updated' | 'started' = 'started'

  if (status === 'passed' || status === 'completed') {
    prefix = 'Completed'
    tone = 'completed'
  } else if (status === 'submitted' || status === 'evaluated' || status === 'updated' || (activity.attempt_number ?? 0) > 1) {
    prefix = 'Updated'
    tone = 'updated'
  } else if (index === 0 && status) {
    prefix = 'Updated'
    tone = 'updated'
  }

  return {
    prefix,
    tone,
    title: activity.task_title || activity.project_name || 'Task activity',
    timeLabel: formatRelativeTime(activity.submitted_at),
  }
}

function formatRelativeTime(value: string | null | undefined): string {
  if (!value) return 'Recently'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return 'Recently'

  const diffMs = Date.now() - date.getTime()
  const diffMins = Math.floor(diffMs / 60000)
  if (diffMins < 1) return 'Just now'
  if (diffMins < 60) return `${diffMins} ${diffMins === 1 ? 'minute' : 'minutes'} ago`
  const diffHours = Math.floor(diffMins / 60)
  if (diffHours < 24) return `${diffHours} ${diffHours === 1 ? 'hour' : 'hours'} ago`
  const diffDays = Math.floor(diffHours / 24)
  if (diffDays === 1) return 'Yesterday'
  if (diffDays < 7) return `${diffDays} days ago`
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

function performanceFromProgress(
  projectId: string,
  progress: LearnerProgressResponse['projects'][number] | undefined,
): ProjectPerformance | null {
  if (!progress) return null

  return {
    project_id: projectId,
    total_tasks: progress.total_tasks,
    completed_tasks: progress.completed_tasks,
    progress: progress.progress,
    completed: progress.completed,
    tasks: [],
    competencies: [],
    concepts: [],
  }
}

function averageProgress(projects: ProjectSnapshot[]) {
  const progressValues = projects.flatMap(({ performance }) => (performance ? [performance.progress] : []))
  if (!progressValues.length) {
    return 0
  }

  return Math.round(progressValues.reduce((total, value) => total + value, 0) / progressValues.length)
}
