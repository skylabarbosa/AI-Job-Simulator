import { getApi, patchApi } from './client.ts'
import type { UserProfile } from '../../auth/context'
import { listProjects, type Project } from './projects.ts'

export type StageStatus = 'pending' | 'in_progress' | 'completed'

export interface CardStageProgress {
  brief: StageStatus
  requirements: StageStatus
  plan: StageStatus
  blueprint: StageStatus
}

export interface WorkflowStageProgress {
  client_agent: StageStatus
  extraction: StageStatus
  analysis: StageStatus
  dataset: StageStatus
  planning: StageStatus
  blueprint: StageStatus
  publication: StageStatus
}

export interface BusinessProjectSummary {
  id: string
  name: string
  slug: string
  business_problem: string | null
  work_requirements: string | null
  desired_outcome: string | null
  created_by: string | null
  status: 'draft' | 'active' | 'archived'
  materialized: boolean
  domain: string
  awaiting_approval: boolean
  latest_blueprint_status: string | null
  latest_blueprint_version: number | null
  submission_id: string | null
  latest_submission_version: number | null
  dataset_count: number
  ready_dataset_count: number
  card_stages: CardStageProgress
  workflow_stages: WorkflowStageProgress
  current_workflow_step: string
  published_at: string | null
  created_at: string
  updated_at: string
}

export interface WorkspaceTotals {
  total: number
  published: number
  drafts: number
  awaiting_approval: number
  archived: number
}

export interface BusinessWorkspaceSummary {
  totals: WorkspaceTotals
  projects: BusinessProjectSummary[]
}

export interface AgentActivityItem {
  id: string
  project_id: string
  project_name: string
  agent_type:
    | 'client_agent'
    | 'requirement_extraction'
    | 'requirement_analysis'
    | 'project_planning'
    | 'blueprint_generation'
    | 'blueprint_review'
  agent_label: string
  title: string
  status: string
  detail: string | null
  timestamp: string
  link: string
}

export interface BusinessAgentActivityResponse {
  items: AgentActivityItem[]
}

export interface PipelineFunnelItem {
  stage: string
  label: string
  completed_count: number
  in_progress_count: number
}

export interface ProjectEngagementMetric {
  project_id: string
  project_name: string
  status: string
  domain: string
  learner_simulations: number
  completed_simulations: number
  submissions_count: number
  dataset_count: number
  blueprint_version: number | null
}

export interface BusinessReportsResponse {
  totals: WorkspaceTotals
  pipeline_funnel: PipelineFunnelItem[]
  domain_breakdown: Record<string, number>
  total_learner_simulations: number
  completed_learner_simulations: number
  total_learner_submissions: number
  total_datasets: number
  project_metrics: ProjectEngagementMetric[]
}

export type ProjectFilterOption = 'all' | 'active' | 'draft' | 'awaiting_approval' | 'archived'

export function filterBusinessProjects(
  projects: BusinessProjectSummary[],
  search: string,
  filter: ProjectFilterOption,
): BusinessProjectSummary[] {
  const query = search.trim().toLowerCase()
  return projects.filter((project) => {
    if (filter === 'active' && project.status !== 'active') return false
    if (filter === 'draft' && project.status !== 'draft') return false
    if (filter === 'awaiting_approval' && !project.awaiting_approval) return false
    if (filter === 'archived' && project.status !== 'archived') return false
    if (!query) return true
    return (
      project.name.toLowerCase().includes(query)
      || (project.business_problem ?? '').toLowerCase().includes(query)
      || project.domain.toLowerCase().includes(query)
    )
  })
}

export function formatPadCount(value: number): string {
  return String(Math.max(0, value)).padStart(2, '0')
}

export function getGreetingByTime(date: Date = new Date()): string {
  const hour = date.getHours()
  if (hour < 12) return 'Good morning'
  if (hour < 17) return 'Good afternoon'
  return 'Good evening'
}

export function getWorkspaceSummary(): Promise<BusinessWorkspaceSummary> {
  return getApi<BusinessWorkspaceSummary>('/business/workspace-summary')
}

function inferFallbackDomain(project: Project): string {
  const text = [project.name, project.business_problem, project.work_requirements]
    .filter(Boolean)
    .join(' ')
    .toLowerCase()

  if (/(toxic|nlp|sentiment|text|language|harmful)/.test(text)) return 'NLP / Text Analytics'
  if (/(employee|hr|attrition|talent|workforce|department)/.test(text)) return 'HR Analytics'
  if (/(finance|fraud|credit|risk|bank)/.test(text)) return 'Financial Analytics'
  return 'Data Analytics'
}

function toFallbackProjectSummary(project: Project): BusinessProjectSummary {
  const hasBrief = Boolean(
    project.business_problem?.trim() && project.work_requirements?.trim(),
  )
  const completed: StageStatus = project.status === 'active' ? 'completed' : 'pending'
  const brief: StageStatus = project.status === 'active' || hasBrief ? 'completed' : 'pending'
  const requirements: StageStatus = project.status === 'active'
    ? 'completed'
    : hasBrief ? 'in_progress' : 'pending'

  return {
    ...project,
    domain: inferFallbackDomain(project),
    awaiting_approval: false,
    latest_blueprint_status: null,
    latest_blueprint_version: null,
    submission_id: null,
    latest_submission_version: null,
    dataset_count: 0,
    ready_dataset_count: 0,
    card_stages: { brief, requirements, plan: completed, blueprint: completed },
    workflow_stages: {
      client_agent: brief,
      extraction: completed,
      analysis: completed,
      dataset: completed,
      planning: completed,
      blueprint: completed,
      publication: completed,
    },
    current_workflow_step: project.status === 'active'
      ? 'publication'
      : hasBrief ? 'extraction' : 'client_agent',
    published_at: project.status === 'active' ? project.updated_at : null,
  }
}

/**
 * Lightweight project list for project pickers. Unlike the workspace summary,
 * this makes one request and does not calculate every workflow stage.
 */
export async function getClientAgentProjects(): Promise<BusinessProjectSummary[]> {
  return (await listProjects()).map(toFallbackProjectSummary)
}

/**
 * Keeps the Projects page usable while an older API deployment does not yet
 * expose the optional workspace-summary endpoint.
 */
export async function getWorkspaceSummaryWithFallback(): Promise<BusinessWorkspaceSummary> {
  try {
    return await getWorkspaceSummary()
  } catch {
    const projects = (await listProjects()).map(toFallbackProjectSummary)
    return {
      totals: {
        total: projects.length,
        published: projects.filter((project) => project.status === 'active').length,
        drafts: projects.filter((project) => project.status === 'draft').length,
        awaiting_approval: 0,
        archived: projects.filter((project) => project.status === 'archived').length,
      },
      projects,
    }
  }
}

export function getAgentActivity(limit = 50): Promise<BusinessAgentActivityResponse> {
  return getApi<BusinessAgentActivityResponse>(`/business/agent-activity?limit=${limit}`)
}

export function getBusinessReports(): Promise<BusinessReportsResponse> {
  return getApi<BusinessReportsResponse>('/business/reports')
}

/**
 * The reports endpoint was introduced after the core projects API.  Build a
 * useful, zero-engagement report from the workspace data when an older or
 * partially deployed backend does not yet provide it.
 */
export async function getBusinessReportsWithFallback(): Promise<BusinessReportsResponse> {
  try {
    return await getBusinessReports()
  } catch {
    const summary = await getWorkspaceSummaryWithFallback()
    const stageDefinitions: Array<{ key: keyof WorkflowStageProgress; label: string }> = [
      { key: 'client_agent', label: 'Client Agent & Brief' },
      { key: 'extraction', label: 'Requirements Extraction' },
      { key: 'analysis', label: 'Requirement Analysis' },
      { key: 'dataset', label: 'Dataset Intelligence' },
      { key: 'planning', label: 'Project Planning' },
      { key: 'blueprint', label: 'Blueprint Generation' },
      { key: 'publication', label: 'Publication' },
    ]
    const domain_breakdown: Record<string, number> = {}
    for (const project of summary.projects) {
      domain_breakdown[project.domain] = (domain_breakdown[project.domain] ?? 0) + 1
    }

    return {
      totals: summary.totals,
      pipeline_funnel: stageDefinitions.map(({ key, label }) => ({
        stage: key,
        label,
        completed_count: summary.projects.filter((project) => project.workflow_stages[key] === 'completed').length,
        in_progress_count: summary.projects.filter((project) => project.workflow_stages[key] === 'in_progress').length,
      })),
      domain_breakdown,
      total_learner_simulations: 0,
      completed_learner_simulations: 0,
      total_learner_submissions: 0,
      total_datasets: summary.projects.reduce((total, project) => total + project.dataset_count, 0),
      project_metrics: summary.projects.map((project) => ({
        project_id: project.id,
        project_name: project.name,
        status: project.status,
        domain: project.domain,
        learner_simulations: 0,
        completed_simulations: 0,
        submissions_count: 0,
        dataset_count: project.dataset_count,
        blueprint_version: project.latest_blueprint_version,
      })),
    }
  }
}

export function updateBusinessProfile(displayName: string): Promise<UserProfile> {
  return patchApi<UserProfile>('/business/profile', { display_name: displayName })
}
