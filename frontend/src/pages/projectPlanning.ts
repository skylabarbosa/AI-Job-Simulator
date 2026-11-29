import type {
  ProjectPlanGenerationRun,
  ProjectPlanOutput,
} from '../services/api/clientSubmissions'
import type { RequirementAnalysisRun } from '../services/api/clientSubmissions'

export function eligiblePlanningAnalyses(
  analyses: RequirementAnalysisRun[],
): RequirementAnalysisRun[] {
  const latestCompleted = analyses.find((analysis) => analysis.analysis_status === 'completed')
  return latestCompleted ? [latestCompleted] : []
}

export function planningRunStatus(run: ProjectPlanGenerationRun): string {
  if (run.status === 'failed') return 'failed'
  if (run.status === 'processing') return 'processing'
  return run.plan_status ?? 'completed'
}

export function tasksByModule(plan: ProjectPlanOutput): Map<string, ProjectPlanOutput['tasks']> {
  const grouped = new Map<string, ProjectPlanOutput['tasks']>()
  for (const module of plan.modules) grouped.set(module.id, [])
  for (const task of plan.tasks) {
    if (task.module_id) grouped.get(task.module_id)?.push(task)
  }
  return grouped
}
