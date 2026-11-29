import { getApi, postApi } from './client.ts'

const PROJECT_MANAGER_TURN_TIMEOUT_MS = 60_000

export type ProjectManagerTaskStatus = 'pending' | 'in_progress' | 'blocked' | 'completed'

export interface ProjectManagerDependency {
  task_id: string
  title: string
  dependency_type: 'finish_to_start' | 'start_to_start'
  completed: boolean
}

export interface ProjectManagerTask {
  task_id: string
  title: string
  description: string
  objective: string
  module_name: string | null
  status: ProjectManagerTaskStatus
  submission_count: number
  evaluation_count: number
  passed_evaluation_count: number
  failed_evaluation_count: number
  dependencies: ProjectManagerDependency[]
  incomplete_dependencies: ProjectManagerDependency[]
  deliverables: string[]
  acceptance_criteria: string[]
  required_skills: string[]
  complexity: 'low' | 'medium' | 'high' | null
  source_status: 'planned' | 'blocked' | 'ready' | null
}

export interface ProjectManagerSkillMatch {
  skill_name: string
  evidence_status: 'demonstrated' | 'recorded' | 'missing'
  level: string | null
  score: number | null
  reason: string
}

export interface ProjectManagerAllocationRecommendation {
  task_id: string
  title: string
  status: ProjectManagerTaskStatus
  learner_id: string
  learner_name: string | null
  match_score: number
  confidence: 'high' | 'medium' | 'low' | 'insufficient'
  reasons: string[]
  skill_matches: ProjectManagerSkillMatch[]
  evidence_limitations: string[]
}

export interface ProjectManagerMemberWorkload {
  learner_id: string
  learner_name: string | null
  assigned_tasks: number
  active_tasks: number
  completed_tasks: number
  blocked_tasks: number
  weighted_workload: number
  classification: 'overloaded' | 'balanced' | 'underutilised' | 'insufficient_data'
  evidence_status: 'available' | 'limited' | 'unavailable'
  reasons: string[]
}

export interface ProjectManagerPriorityRecommendation {
  task_id: string
  title: string
  rank: number
  priority: 'immediate' | 'high' | 'normal' | 'blocked' | 'completed'
  can_start_now: boolean
  blocking_task_ids: string[]
  reasons: string[]
}

export interface ProjectManagerCoordinationAlert {
  code: string
  severity: 'info' | 'warning' | 'risk'
  title: string
  description: string
  task_ids: string[]
  recommended_actions: string[]
}

export interface ProjectManagerContext {
  project_id: string
  project_name: string
  project_status: 'active'
  release_id: string
  blueprint_id: string
  blueprint_version: number
  project_summary: string | null
  objectives: string[]
  expected_outcomes: string[]
  included_scope: string[]
  excluded_scope: string[]
  exclusions_missing: boolean
  modules: Array<{
    module_id: string
    name: string
    description: string
    objective: string
    expected_outputs: string[]
  }>
  tasks: ProjectManagerTask[]
  deliverables: string[]
  acceptance_criteria: string[]
  milestones: string[]
  milestones_unavailable_reason: string | null
  total_tasks: number
  completed_tasks: number
  progress_percent: number
  status_counts: Record<ProjectManagerTaskStatus, number>
  progress_summary: string
  progress_source: string
  team_workload: ProjectManagerMemberWorkload[]
  allocation_recommendations: ProjectManagerAllocationRecommendation[]
  priority_recommendations: ProjectManagerPriorityRecommendation[]
  coordination_alerts: ProjectManagerCoordinationAlert[]
  team_data_available: boolean
  team_data_limitation: string
  phase1c: {
    health: {
      overall_status: 'healthy' | 'attention' | 'at_risk' | 'unavailable'
      summary: string
      critical_blockers: string[]
      schedule_risks: string[]
      dependency_risks: string[]
      team_coordination_risks: string[]
      immediate_attention_task_ids: string[]
    }
    monitoring: {
      submission_count: number
      evaluation_count: number
      passed_evaluation_count: number
      failed_evaluation_count: number
      deadline_data_available: boolean
      assignment_data_available: boolean
      submission_activity_available: boolean
      evidence_limitations: string[]
    }
    risks: Array<{
      task_id: string
      title: string
      risk_type: 'overdue' | 'approaching_deadline' | 'blocked_dependency' | 'downstream_impact' | 'workload' | 'repeated_delay' | 'unresolved_issue'
      severity: 'info' | 'warning' | 'risk'
      evidence: string[]
      downstream_task_ids: string[]
      deadline_available: boolean
      deadline: string | null
    }>
    overdue_tasks: string[]
    at_risk_tasks: string[]
    dependency_impacts: Array<{
      prerequisite_task_id: string
      prerequisite_title: string
      affected_task_ids: string[]
      affected_task_titles: string[]
      unresolved: boolean
      evidence: string[]
    }>
    requirement_impact: {
      status: 'changed' | 'unchanged' | 'unavailable'
      previous_version: number | null
      current_version: number
      previous_published_at: string | null
      current_published_at: string | null
      changes: Array<{
        change_type: 'added' | 'changed' | 'removed'
        requirement_id: string
        description: string
        previous_description: string | null
        affected_task_ids: string[]
        affected_task_titles: string[]
        affected_deliverable_ids: string[]
        affected_deliverable_titles: string[]
        traceability_available: boolean
      }>
      missing_traceability: string[]
      explanation: string
    }
    recommended_actions: string[]
  }
}

export interface ProjectManagerChatTurn {
  role: 'user' | 'assistant'
  content: string
}

export interface ProjectManagerAnswer {
  intent:
    | 'project_status_progress'
    | 'task_status_blockers'
    | 'task_dependencies'
    | 'next_action'
    | 'task_priorities'
    | 'project_risks'
    | 'requirement_changes'
    | 'general_project'
  answer: string
  recommendations: string[]
  needs_clarification: boolean
  provider: string
  model: string
}

export function getProjectManagerContext(projectId: string): Promise<ProjectManagerContext> {
  return getApi<ProjectManagerContext>(`/learner/projects/${projectId}/manager`)
}

export function askProjectManager(
  projectId: string,
  question: string,
  history: ProjectManagerChatTurn[],
): Promise<ProjectManagerAnswer> {
  return postApi<ProjectManagerAnswer>(`/learner/projects/${projectId}/manager/questions`, {
    question,
    history,
  }, PROJECT_MANAGER_TURN_TIMEOUT_MS)
}
