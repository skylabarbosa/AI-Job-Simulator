import { useEffect, useState } from 'react'

import {
  getProjectManagerContext,
  type ProjectManagerContext,
  type ProjectManagerTaskStatus,
} from '../services/api/projectManager'
import { ApiError } from '../services/api/client.ts'
import { Button } from '../components/ui/button'
import { ProjectManagerConversations } from './ProjectManagerConversations'

const taskStatusLabels: Record<ProjectManagerTaskStatus, string> = {
  pending: 'Pending',
  in_progress: 'In progress',
  blocked: 'Blocked',
  completed: 'Completed',
}

export function ProjectManagerAgentPanel({
  projectId,
  initialPrompt,
}: {
  projectId: string
  initialPrompt?: string
}) {
  const [loadedProject, setLoadedProject] = useState<{
    projectId: string
    context?: ProjectManagerContext
    error?: string
  } | null>(null)
  const [retryCount, setRetryCount] = useState(0)
  useEffect(() => {
    let active = true
    void getProjectManagerContext(projectId)
      .then((result) => {
        if (active) setLoadedProject({ projectId, context: result })
      })
      .catch((error: unknown) => {
        console.error('Unable to load Project Manager Agent context.', error)
        if (active) {
          setLoadedProject({
            projectId,
            error: error instanceof ApiError && error.status === 404
              ? 'A current approved and published blueprint is unavailable for this project.'
              : 'Project progress is temporarily unavailable.',
          })
        }
      })
    return () => {
      active = false
    }
  }, [projectId, retryCount])

  const context = loadedProject?.projectId === projectId ? loadedProject.context ?? null : null
  const loadError = loadedProject?.projectId === projectId ? loadedProject.error : null
  const loading = loadedProject?.projectId !== projectId

  return (
    <section className="project-manager-panel blueprint-block" id="project-manager" aria-labelledby="project-manager-heading">
      <div className="project-section-heading">
        <div>
          <div className="auth-eyebrow">Read-only project guidance</div>
          <h2 id="project-manager-heading">Project Manager Agent</h2>
        </div>
        {context && (
          <span className="business-muted">
            {context.project_status} · Blueprint v{context.blueprint_version}
          </span>
        )}
      </div>

      {loading && <p className="business-muted">Loading persisted project status...</p>}
      {loadError && (
        <div className="project-manager-chat-error" role="alert">
          <p className="auth-error">{loadError}</p>
          <Button variant="outline" onClick={() => setRetryCount((count) => count + 1)}>
            Retry
          </Button>
        </div>
      )}

      {context && (
        <>
          <section aria-labelledby="manager-progress-heading">
            <h3 id="manager-progress-heading">Project progress summary</h3>
            <p>{context.progress_summary}</p>
            <p className="business-muted">{context.progress_source}</p>
            <dl className="project-manager-status-counts">
              {(Object.entries(taskStatusLabels) as [ProjectManagerTaskStatus, string][]).map(([status, label]) => (
                <div key={status}>
                  <dt>{label}</dt>
                  <dd>{context.status_counts[status]}</dd>
                </div>
              ))}
            </dl>
          </section>

          <section aria-labelledby="manager-health-heading">
            <h3 id="manager-health-heading">Project risk overview</h3>
            <p><strong>Overall status:</strong> {context.phase1c.health.overall_status.replace('_', ' ')}</p>
            <p>{context.phase1c.health.summary}</p>
            {context.phase1c.health.critical_blockers.length > 0 && (
              <>
                <h4>Critical blockers</h4>
                <ul>{context.phase1c.health.critical_blockers.map((item, index) => <li key={index}>{item}</li>)}</ul>
              </>
            )}
            {context.phase1c.health.schedule_risks.map((item, index) => <p className="business-muted" key={`schedule-${index}`}>{item}</p>)}
            {context.phase1c.health.dependency_risks.length > 0 && (
              <>
                <h4>Dependency risks</h4>
                <ul>{context.phase1c.health.dependency_risks.map((item, index) => <li key={index}>{item}</li>)}</ul>
              </>
            )}
            {context.phase1c.health.team_coordination_risks.map((item, index) => <p className="business-muted" key={`team-${index}`}>{item}</p>)}
          </section>

          <section aria-labelledby="manager-alerts-heading">
            <h3 id="manager-alerts-heading">Critical alerts and at-risk tasks</h3>
            {context.phase1c.risks.length === 0
              ? <p className="business-muted">No critical alerts are supported by the available persisted evidence.</p>
              : context.phase1c.risks.map((risk) => (
                <article className="project-manager-task" key={`${risk.task_id}-${risk.risk_type}`}>
                  <h4>{risk.title}</h4>
                  <p><strong>{risk.severity} · {risk.risk_type.replace('_', ' ')}</strong></p>
                  <ul>{risk.evidence.map((item, index) => <li key={index}>{item}</li>)}</ul>
                  {risk.downstream_task_ids.length > 0 && <p className="business-muted">Affected downstream tasks: {risk.downstream_task_ids.length}</p>}
                </article>
              ))}
          </section>

          <section aria-labelledby="manager-dependency-impact-heading">
            <h3 id="manager-dependency-impact-heading">Dependency impact</h3>
            {context.phase1c.dependency_impacts.length === 0
              ? <p className="business-muted">No downstream dependency impact is available.</p>
              : context.phase1c.dependency_impacts.map((impact) => (
                <article className="project-manager-task" key={impact.prerequisite_task_id}>
                  <h4>{impact.prerequisite_title}</h4>
                  <p><strong>Unresolved:</strong> {impact.unresolved ? 'Yes' : 'No'}</p>
                  <p><strong>Affected tasks:</strong> {impact.affected_task_titles.join(', ') || 'None recorded'}</p>
                  <ul>{impact.evidence.map((item, index) => <li key={index}>{item}</li>)}</ul>
                </article>
              ))}
          </section>

          <section aria-labelledby="manager-change-heading">
            <h3 id="manager-change-heading">Requirement-change impact</h3>
            <p><strong>Status:</strong> {context.phase1c.requirement_impact.status}</p>
            <p>{context.phase1c.requirement_impact.explanation}</p>
            {context.phase1c.requirement_impact.changes.length === 0
              ? <p className="business-muted">No requirement changes are available to report.</p>
              : context.phase1c.requirement_impact.changes.map((change) => (
                <article className="project-manager-task" key={`${change.change_type}-${change.requirement_id}`}>
                  <h4>{change.change_type} requirement {change.requirement_id}</h4>
                  {change.previous_description && <p><strong>Previous:</strong> {change.previous_description}</p>}
                  <p><strong>Current:</strong> {change.description}</p>
                  <p><strong>Affected tasks:</strong> {change.affected_task_titles.join(', ') || 'Missing traceability'}</p>
                  <p><strong>Affected deliverables:</strong> {change.affected_deliverable_titles.join(', ') || 'Missing traceability'}</p>
                </article>
              ))}
            {context.phase1c.requirement_impact.missing_traceability.map((item, index) => (
              <p className="business-muted" key={index}>{item}</p>
            ))}
          </section>

          <section aria-labelledby="manager-recommendations-heading">
            <h3 id="manager-recommendations-heading">Recommended corrective actions</h3>
            <ul>
              {context.phase1c.recommended_actions.map((action, index) => <li key={index}>{action}</li>)}
            </ul>
          </section>

          <section aria-labelledby="manager-blueprint-heading">
            <h3 id="manager-blueprint-heading">Approved project context</h3>
            <p>{context.project_summary ?? 'Project summary is unavailable in the published blueprint.'}</p>
            <h4>Objectives</h4>
            {context.objectives.length > 0
              ? <ul>{context.objectives.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}</ul>
              : <p className="business-muted">Objectives are unavailable in the published blueprint.</p>}
            <h4>Expected outcomes</h4>
            {context.expected_outcomes.length > 0
              ? <ul>{context.expected_outcomes.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}</ul>
              : <p className="business-muted">Expected outcomes are unavailable in the published blueprint.</p>}
            <h4>Scope</h4>
            <p><strong>Included:</strong> {context.included_scope.length ? context.included_scope.join('; ') : 'Unavailable in the published blueprint.'}</p>
            <p><strong>Excluded:</strong> {context.exclusions_missing
              ? 'Exclusions are unavailable in the published blueprint.'
              : context.excluded_scope.length ? context.excluded_scope.join('; ') : 'No exclusions are recorded in the published blueprint.'}</p>
            {context.modules.length > 0 && (
              <>
                <h4>Modules</h4>
                <ul>
                  {context.modules.map((module) => (
                    <li key={module.module_id}>
                      <strong>{module.name}:</strong> {module.objective || module.description}
                      {module.expected_outputs.length > 0 && ` Outputs: ${module.expected_outputs.join('; ')}`}
                    </li>
                  ))}
                </ul>
              </>
            )}
            {context.modules.length === 0 && <p className="business-muted">Modules are unavailable in the published blueprint.</p>}
            <h4>Project milestones</h4>
            {context.milestones.length > 0
              ? <ul>{context.milestones.map((milestone, index) => <li key={`${index}-${milestone}`}>{milestone}</li>)}</ul>
              : <p className="business-muted">{context.milestones_unavailable_reason ?? 'Milestone data is unavailable.'}</p>}
            <h4>Deliverables</h4>
            {context.deliverables.length > 0
              ? <ul>{context.deliverables.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}</ul>
              : <p className="business-muted">Deliverables are unavailable in the published blueprint.</p>}
            <h4>Acceptance criteria</h4>
            {context.acceptance_criteria.length > 0
              ? <ul>{context.acceptance_criteria.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}</ul>
              : <p className="business-muted">Acceptance criteria are unavailable in the published blueprint.</p>}
          </section>

          <section aria-labelledby="manager-task-status-heading">
            <h3 id="manager-task-status-heading">Task status overview</h3>
            {context.tasks.length === 0 && <p className="business-muted">No active tasks are available in this release.</p>}
            <div className="project-manager-task-list">
              {context.tasks.map((task) => (
                <article className="project-manager-task" key={task.task_id}>
                  <div className="project-section-heading">
                    <h4>{task.title}</h4>
                    <span className={`project-manager-task-status project-manager-task-status-${task.status}`}>
                      {taskStatusLabels[task.status]}
                    </span>
                  </div>
                  {task.module_name && <p className="business-muted">{task.module_name}</p>}
                  <p>{task.description}</p>
                  <p className="business-muted">
                    Learner activity: {task.submission_count} submission(s), {task.evaluation_count} evaluation(s)
                    ({task.passed_evaluation_count} passed, {task.failed_evaluation_count} failed).
                  </p>
                  {task.incomplete_dependencies.length > 0 && (
                    <p className="project-manager-blocked-reason">
                      <strong>Blocked by incomplete dependencies:</strong>{' '}
                      {task.incomplete_dependencies.map((dependency) => dependency.title).join(', ')}
                    </p>
                  )}
                  {task.deliverables.length > 0 && <p><strong>Deliverables:</strong> {task.deliverables.join('; ')}</p>}
                  {task.acceptance_criteria.length > 0 && (
                    <p><strong>Acceptance criteria:</strong> {task.acceptance_criteria.join('; ')}</p>
                  )}
                  {task.required_skills.length > 0 && (
                    <p><strong>Required skills:</strong> {task.required_skills.join('; ')}</p>
                  )}
                  {task.complexity && <p><strong>Complexity:</strong> {task.complexity}</p>}
                </article>
              ))}
            </div>
          </section>

          <section aria-labelledby="manager-workload-heading">
            <h3 id="manager-workload-heading">Team workload overview</h3>
            <p className="business-muted">{context.team_data_limitation}</p>
            {context.team_workload.map((member) => (
              <article className="project-manager-task" key={member.learner_id}>
                <h4>Authenticated learner workload</h4>
                <p>
                  <strong>{member.classification.replace('_', ' ')}</strong>
                  {' · '}Active: {member.active_tasks}
                  {' · '}Completed: {member.completed_tasks}
                  {' · '}Blocked: {member.blocked_tasks}
                  {' · '}Weighted workload: {member.weighted_workload}
                </p>
                <p className="business-muted">Evidence status: {member.evidence_status}</p>
                <ul>{member.reasons.map((reason, index) => <li key={`${index}-${reason}`}>{reason}</li>)}</ul>
              </article>
            ))}
          </section>

          <section aria-labelledby="manager-allocation-heading">
            <h3 id="manager-allocation-heading">Task allocation recommendations</h3>
            {context.allocation_recommendations.length === 0
              ? <p className="business-muted">There are no uncompleted tasks requiring a recommendation.</p>
              : context.allocation_recommendations.map((recommendation) => (
                <article className="project-manager-task" key={recommendation.task_id}>
                  <div className="project-section-heading">
                    <h4>{recommendation.title}</h4>
                    <span>{recommendation.confidence} confidence · {recommendation.match_score}% match</span>
                  </div>
                  <ul>{recommendation.reasons.map((reason, index) => <li key={`${index}-${reason}`}>{reason}</li>)}</ul>
                  {recommendation.skill_matches.length > 0 && (
                    <>
                      <h5>Skill-to-task evidence</h5>
                      <ul>
                        {recommendation.skill_matches.map((match) => (
                          <li key={`${recommendation.task_id}-${match.skill_name}`}>
                            <strong>{match.skill_name}:</strong> {match.reason}
                          </li>
                        ))}
                      </ul>
                    </>
                  )}
                  {recommendation.evidence_limitations.map((limitation, index) => (
                    <p className="business-muted" key={`${index}-${limitation}`}>{limitation}</p>
                  ))}
                </article>
              ))}
          </section>

          <section aria-labelledby="manager-priority-heading">
            <h3 id="manager-priority-heading">Task priority recommendations</h3>
            {context.priority_recommendations.map((recommendation) => (
              <article className="project-manager-task" key={recommendation.task_id}>
                <div className="project-section-heading">
                  <h4>{recommendation.rank}. {recommendation.title}</h4>
                  <span>{recommendation.priority}{recommendation.can_start_now ? ' · can start now' : ''}</span>
                </div>
                <ul>{recommendation.reasons.map((reason, index) => <li key={`${index}-${reason}`}>{reason}</li>)}</ul>
              </article>
            ))}
          </section>

          <section aria-labelledby="manager-coordination-heading">
            <h3 id="manager-coordination-heading">Coordination alerts</h3>
            {context.coordination_alerts.map((alert) => (
              <article className="project-manager-task" key={alert.code}>
                <h4>{alert.title}</h4>
                <p><strong>{alert.severity}:</strong> {alert.description}</p>
                {alert.recommended_actions.length > 0 && (
                  <>
                    <strong>Recommended actions</strong>
                    <ul>{alert.recommended_actions.map((action, index) => <li key={`${index}-${action}`}>{action}</li>)}</ul>
                  </>
                )}
              </article>
            ))}
          </section>

        </>
      )}
      <ProjectManagerConversations projectId={projectId} initialPrompt={initialPrompt} />
    </section>
  )
}
