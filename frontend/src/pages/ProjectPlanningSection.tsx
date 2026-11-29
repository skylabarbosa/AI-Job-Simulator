import { useEffect, useMemo, useState } from 'react'

import { Button } from '../components/ui/button'
import {
  generateProjectPlan,
  getProjectPlan,
  listProjectPlanGenerationRuns,
  type ProjectPlanGenerationRun,
  type ProjectPlanOutput,
  type RequirementAnalysisRun,
} from '../services/api/clientSubmissions'
import { ApiError } from '../services/api/client'
import { eligiblePlanningAnalyses, planningRunStatus, tasksByModule } from './projectPlanning'

interface PlanningSource {
  submissionId: string
  versionId: string
  extractionRunId: string
}

interface ProjectPlanningSectionProps {
  projectId: string
  source: PlanningSource | null
  analyses: RequirementAnalysisRun[]
  analysesLoading: boolean
}

function requestMessage(error: unknown, fallback: string): string {
  return error instanceof ApiError
    ? error.detail ?? error.message
    : fallback
}

export function ProjectPlanningSection({
  projectId,
  source,
  analyses,
  analysesLoading,
}: ProjectPlanningSectionProps) {
  const [runs, setRuns] = useState<ProjectPlanGenerationRun[]>([])
  const [runsReloadCount, setRunsReloadCount] = useState(0)
  const [loadedRunsKey, setLoadedRunsKey] = useState<string | null>(null)
  const [runsError, setRunsError] = useState<{ key: string; message: string } | null>(null)
  const [requestedAnalysisId, setRequestedAnalysisId] = useState('')
  const [selectedPlan, setSelectedPlan] = useState<ProjectPlanOutput | null>(null)
  const [planLoading, setPlanLoading] = useState(false)
  const [planError, setPlanError] = useState<string | null>(null)
  const [generating, setGenerating] = useState(false)
  const [generationError, setGenerationError] = useState<string | null>(null)
  const [generationRequest, setGenerationRequest] = useState<{ analysisId: string; key: string } | null>(null)

  const eligibleAnalyses = useMemo(
    () => eligiblePlanningAnalyses(analyses),
    [analyses],
  )
  const selectedAnalysisId = eligibleAnalyses.some((item) => item.id === requestedAnalysisId)
    ? requestedAnalysisId
    : eligibleAnalyses[0]?.id ?? ''
  const currentRunsKey = `${projectId}:${runsReloadCount}`
  const runsLoading = loadedRunsKey !== currentRunsKey
  const visibleRunsError = runsError?.key === currentRunsKey ? runsError.message : null
  const groupedTasks = useMemo<Map<string, ProjectPlanOutput['tasks']>>(
    () => selectedPlan ? tasksByModule(selectedPlan) : new Map<string, ProjectPlanOutput['tasks']>(),
    [selectedPlan],
  )
  const taskLabels = useMemo(
    () => new Map(selectedPlan?.tasks.map((task) => [task.id, task.title]) ?? []),
    [selectedPlan],
  )
  const requirementLabels = useMemo(
    () => new Map(selectedPlan?.requirements.map((requirement) => [
      requirement.requirement_id,
      requirement.description,
    ]) ?? []),
    [selectedPlan],
  )

  const refreshRuns = () => {
    setRunsReloadCount((count) => count + 1)
  }

  useEffect(() => {
    let active = true
    void listProjectPlanGenerationRuns(projectId)
      .then((loadedRuns) => {
        if (active) setRuns(loadedRuns)
      })
      .catch((error: unknown) => {
        if (active) setRunsError({
          key: currentRunsKey,
          message: requestMessage(error, 'We could not load project planning history.'),
        })
      })
      .finally(() => {
        if (active) setLoadedRunsKey(currentRunsKey)
      })
    return () => { active = false }
  }, [currentRunsKey, projectId])

  const showPlan = async (planId: string) => {
    setPlanError(null)
    setPlanLoading(true)
    try {
      setSelectedPlan(await getProjectPlan(planId))
    } catch (error) {
      setPlanError(requestMessage(error, 'We could not load this project plan.'))
    } finally {
      setPlanLoading(false)
    }
  }

  const selectedAnalysis = eligibleAnalyses.find((item) => item.id === selectedAnalysisId)
  const handleGenerate = async () => {
    if (!source || !selectedAnalysis) return
    setGenerationError(null)
    setGenerating(true)
    const requestKey = generationRequest?.analysisId === selectedAnalysis.id
      ? generationRequest.key
      : window.crypto.randomUUID()
    setGenerationRequest({ analysisId: selectedAnalysis.id, key: requestKey })
    try {
      const generatedPlan = await generateProjectPlan(
        source.submissionId,
        source.versionId,
        source.extractionRunId,
        selectedAnalysis.id,
        requestKey,
      )
      setSelectedPlan(generatedPlan)
      setGenerationRequest(null)
      refreshRuns()
    } catch (error) {
      setGenerationError(requestMessage(error, 'Project plan generation failed. Please retry.'))
      refreshRuns()
    } finally {
      setGenerating(false)
    }
  }

  return (
    <section className="dataset-section" aria-labelledby="project-planning-title">
      <div className="dataset-header">
        <div>
          <div className="auth-eyebrow">AI project planning</div>
          <h2 id="project-planning-title">Project planning</h2>
          <p className="business-muted">Generate an immutable, requirement-linked plan from a completed Phase 4 analysis.</p>
        </div>
        <Button onClick={() => void handleGenerate()} disabled={!source || !selectedAnalysis || generating || analysesLoading}>
          {generating ? 'Generating plan...' : 'Generate project plan'}
        </Button>
      </div>

      <label>
        Completed Phase 4 analysis
        <select
          value={selectedAnalysisId}
          onChange={(event) => {
            setRequestedAnalysisId(event.target.value)
            setSelectedPlan(null)
            setGenerationRequest(null)
            setGenerationError(null)
          }}
          disabled={analysesLoading || eligibleAnalyses.length === 0}
        >
          <option value="">
            {analysesLoading ? 'Loading analyses...' : 'Select a completed analysis'}
          </option>
          {eligibleAnalyses.map((analysis) => (
            <option key={analysis.id} value={analysis.id}>
              {new Date(analysis.created_at).toLocaleString()} · {analysis.analysis_mode} · {analysis.findings.length} findings
            </option>
          ))}
        </select>
      </label>

      {!analysesLoading && eligibleAnalyses.length === 0 && (
        <div className="business-section-empty">
          <h3>No completed Phase 4 analysis</h3>
          <p>Complete requirement analysis before generating a plan. Failed and in-progress analyses cannot be selected.</p>
        </div>
      )}
      {!source && <p className="business-muted">A completed extraction from the current submitted version is required.</p>}
      {generationError && <div className="business-error-state" role="alert"><p>{generationError}</p></div>}
      {visibleRunsError && (
        <div className="business-error-state" role="alert">
          <p>{visibleRunsError}</p>
          <Button variant="outline" onClick={refreshRuns}>Retry history</Button>
        </div>
      )}

      <div className="analysis-history">
        <h3>Previous planning runs</h3>
        {runsLoading && <div className="business-section-skeleton" aria-label="Loading project planning history"><span /><span /></div>}
        {!runsLoading && !runsError && runs.length === 0 && (
          <p className="business-muted">No project plans have been generated for this project.</p>
        )}
        {runs.map((run) => (
          <article className="dataset-card" key={run.id}>
            <div>
              <h4>{new Date(run.created_at).toLocaleString()} · {planningRunStatus(run)}</h4>
              <p className="business-muted">
                Analysis {run.source_analysis_run_id} · prompt {run.prompt_version}
                {run.plan_status ? ` · plan ${run.plan_status}` : ''}
              </p>
              {run.error_code && <p className="auth-error" role="status">Generation failed ({run.error_code.replaceAll('_', ' ')}).</p>}
            </div>
            {run.plan_id && <PlanOpenButton planId={run.plan_id} onOpen={showPlan} />}
          </article>
        ))}
      </div>

      {planError && <div className="business-error-state" role="alert"><p>{planError}</p></div>}
      {planLoading && <div className="business-section-skeleton" aria-label="Loading project plan"><span /><span /></div>}
      {selectedPlan && !planLoading && (
        <div className="requirement-extraction-results">
          <h3>Plan status: {selectedPlan.status}</h3>
          <p className="business-muted">
            Schema {selectedPlan.schema_version} · Analysis {selectedPlan.source.analysis_run_id} ·
            {' '}Evidence manifest {selectedPlan.source.evidence_manifest_id}
            {selectedPlan.source.baseline_id
              ? ` · Confirmed baseline ${selectedPlan.source.baseline_id} (v${selectedPlan.source.baseline_version})`
              : ' · No confirmed baseline'}
          </p>
          {selectedPlan.status === 'stale' && (
            <p className="business-error-state" role="status">This plan is stale and is not eligible for Phase 6.</p>
          )}
          {selectedPlan.status === 'invalid' && (
            <p className="business-error-state" role="status">Validation found blocking issues; this plan is not eligible for Phase 6.</p>
          )}
          <p>
            {selectedPlan.validation_summary.covered_requirement_count} of {selectedPlan.validation_summary.eligible_requirement_count} eligible requirements covered ·
            {' '}{selectedPlan.blocking_findings_count} blocking findings · {selectedPlan.warning_count} warnings
          </p>

          <h3>Modules and tasks</h3>
          {selectedPlan.modules.length === 0 && <p className="business-muted">This plan has no modules.</p>}
          {selectedPlan.modules.map((module) => (
            <details key={module.id}>
              <summary>{module.name}</summary>
              <p>{module.description}</p>
              <p><strong>Objective:</strong> {module.objective}</p>
              <p><strong>Requirements:</strong> {module.requirement_ids.map((id) => `${id}${requirementLabels.get(id) ? ` · ${requirementLabels.get(id)}` : ''}`).join('; ') || 'None'}</p>
              {(groupedTasks.get(module.id) ?? []).map((task) => {
                const prerequisites = selectedPlan.dependencies
                  .filter((dependency) => dependency.source_task_id === task.id)
                  .map((dependency) => taskLabels.get(dependency.prerequisite_task_id) ?? dependency.prerequisite_task_id)
                return (
                  <article className="dataset-card" key={task.id}>
                    <h4>{task.title} · {task.complexity} · {task.status === 'planned' ? 'not started' : task.status}</h4>
                    <p>{task.description}</p>
                    <p><strong>Objective:</strong> {task.objective}</p>
                    <p><strong>Requirements:</strong> {task.requirement_ids.join(', ') || 'Supporting work'}</p>
                    <p><strong>Prerequisites:</strong> {prerequisites.join(', ') || 'None; may run in parallel'}</p>
                    <p><strong>Skills:</strong> {task.required_skills.join(', ') || 'Not specified'}</p>
                    <p><strong>Technologies and resources:</strong> {[...task.technologies, ...task.tools].join(', ') || 'None specified'}</p>
                    <p><strong>Expected output:</strong> {task.expected_output}</p>
                  </article>
                )
              })}
            </details>
          ))}

          <h3>Deliverables and acceptance criteria</h3>
          {selectedPlan.deliverables.map((deliverable) => (
            <article className="dataset-card" key={deliverable.id}>
              <h4>{deliverable.description}</h4>
              <p><strong>Produced by:</strong> {deliverable.task_ids.map((id) => taskLabels.get(id) ?? id).join(', ') || 'No linked tasks'}</p>
              <p><strong>Requirements:</strong> {deliverable.requirement_ids.join(', ') || 'None'}</p>
              <ul>
                {selectedPlan.acceptance_criteria
                  .filter((criterion) => criterion.deliverable_id === deliverable.id)
                  .map((criterion) => (
                    <li key={criterion.id}>
                      {criterion.description}
                      {' · Requirements: '}
                      {criterion.requirement_ids.join(', ') || 'Unlinked'}
                    </li>
                  ))}
              </ul>
            </article>
          ))}

          <h3>Dependencies and validation</h3>
          {selectedPlan.dependencies.length > 0
            ? <ul>{selectedPlan.dependencies.map((dependency) => (
              <li key={`${dependency.source_task_id}-${dependency.prerequisite_task_id}`}>
                {taskLabels.get(dependency.source_task_id) ?? dependency.source_task_id} depends on {taskLabels.get(dependency.prerequisite_task_id) ?? dependency.prerequisite_task_id} ({dependency.dependency_type.replaceAll('_', ' ')})
              </li>
            ))}</ul>
            : <p className="business-muted">No task dependencies; tasks may proceed in parallel.</p>}
          {selectedPlan.findings.length > 0
            ? selectedPlan.findings.map((finding) => (
              <article className="dataset-card" key={finding.id}>
                <h4>{finding.severity} · {finding.category.replaceAll('_', ' ')}</h4>
                <p>{finding.description}</p>
              </article>
            ))
            : <p className="business-muted">No validation findings.</p>}
          <h3>Task acceptance criteria</h3>
          <ul>{selectedPlan.acceptance_criteria
            .map((criterion) => (
              criterion.task_id
                ? <li key={criterion.id}>{taskLabels.get(criterion.task_id) ?? criterion.task_id}: {criterion.description}</li>
                : null
            ))}</ul>
        </div>
      )}
    </section>
  )
}

function PlanOpenButton({
  planId,
  onOpen,
}: {
  planId: string
  onOpen: (planId: string) => Promise<void>
}) {
  return (
    <Button variant="outline" onClick={() => void onOpen(planId)}>
      View plan
    </Button>
  )
}
