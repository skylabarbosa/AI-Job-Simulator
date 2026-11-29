import { useEffect, useMemo, useState, type FormEvent } from 'react'

import { Button } from '../components/ui/button'
import { ApiError } from '../services/api/client'
import {
  BLUEPRINT_REVISION_SECTIONS,
  approveProjectBlueprint,
  blueprintApprovalConfirmation,
  blueprintPublicationConfirmation,
  blueprintReviewStatusLabel,
  canApproveBlueprintVersion,
  canPublishBlueprintVersion,
  canRequestBlueprintRevision,
  createBlueprintRevisionRequest,
  generateProjectBlueprint,
  generateRevisedBlueprint,
  getCurrentBlueprintPublication,
  getProjectBlueprint,
  getProjectBlueprintFindings,
  listBlueprintApprovals,
  listBlueprintPlans,
  listBlueprintPublications,
  listBlueprintRevisionRequests,
  listBlueprintReviewVersions,
  materializePublishedBlueprint,
  publishApprovedBlueprint,
  selectBlueprintVersionId,
  blueprintStatusLabel,
  blueprintUnresolvedInformation,
  eligibleBlueprintPlans,
  type BlueprintApproval,
  type BlueprintPlanOption,
  type BlueprintPublication,
  type BlueprintRevisionRequest,
  type BlueprintRevisionSection,
  type BlueprintValidationFinding,
  type BlueprintReviewVersion,
  type CurrentBlueprintPublication,
  type ProjectBlueprintRecord,
} from '../services/api/projectBlueprints'

function requestMessage(error: unknown, fallback: string): string {
  return error instanceof ApiError
    ? error.detail ?? error.message
    : fallback
}

export function ProjectBlueprintSection({ projectId }: { projectId: string }) {
  const [plans, setPlans] = useState<BlueprintPlanOption[]>([])
  const [versions, setVersions] = useState<BlueprintReviewVersion[]>([])
  const [revisionRequests, setRevisionRequests] = useState<BlueprintRevisionRequest[]>([])
  const [approvals, setApprovals] = useState<BlueprintApproval[]>([])
  const [publications, setPublications] = useState<BlueprintPublication[]>([])
  const [currentPublication, setCurrentPublication] = useState<CurrentBlueprintPublication | null>(null)
  const [selectedPlanId, setSelectedPlanId] = useState('')
  const [selectedBlueprintId, setSelectedBlueprintId] = useState('')
  const [selectedRevisionSections, setSelectedRevisionSections] = useState<BlueprintRevisionSection[]>([])
  const [selectedTaskIds, setSelectedTaskIds] = useState<string[]>([])
  const [revisionDetails, setRevisionDetails] = useState('')
  const [revisionComments, setRevisionComments] = useState('')
  const [proposedRequirementChange, setProposedRequirementChange] = useState(false)
  const [blueprint, setBlueprint] = useState<ProjectBlueprintRecord | null>(null)
  const [findings, setFindings] = useState<BlueprintValidationFinding[]>([])
  const [loadedKey, setLoadedKey] = useState<string | null>(null)
  const [loadedBlueprintId, setLoadedBlueprintId] = useState('')
  const [generating, setGenerating] = useState(false)
  const [reloadCount, setReloadCount] = useState(0)
  const [detailRetryCount, setDetailRetryCount] = useState(0)
  const [loadError, setLoadError] = useState<{ key: string; message: string } | null>(null)
  const [detailError, setDetailError] = useState<{ id: string; message: string } | null>(null)
  const [generationError, setGenerationError] = useState<string | null>(null)
  const [reviewError, setReviewError] = useState<string | null>(null)
  const [reviewSuccess, setReviewSuccess] = useState<string | null>(null)
  const [reviewSubmitting, setReviewSubmitting] = useState(false)
  const [approvalSubmitting, setApprovalSubmitting] = useState(false)
  const [publicationSubmitting, setPublicationSubmitting] = useState(false)
  const [materializationSubmitting, setMaterializationSubmitting] = useState(false)
  const [requestKey, setRequestKey] = useState<{ planId: string; key: string } | null>(null)
  const currentKey = `${projectId}:${reloadCount}`
  const loading = loadedKey !== currentKey
  const detailLoading = Boolean(selectedBlueprintId) && loadedBlueprintId !== selectedBlueprintId
  const visibleLoadError = loadError?.key === currentKey ? loadError.message : null
  const visibleDetailError = detailError?.id === selectedBlueprintId ? detailError.message : null
  const visibleBlueprint = blueprint?.id === selectedBlueprintId ? blueprint : null

  const eligiblePlans = useMemo(() => eligibleBlueprintPlans(plans), [plans])

  useEffect(() => {
    let active = true
    void Promise.all([
      listBlueprintPlans(projectId),
      listBlueprintReviewVersions(projectId),
      listBlueprintRevisionRequests(projectId),
      listBlueprintApprovals(projectId),
      listBlueprintPublications(projectId),
      getCurrentBlueprintPublication(projectId),
    ])
      .then(([loadedPlans, loadedVersions, loadedRequests, loadedApprovals, loadedPublications, loadedCurrentPublication]) => {
        if (!active) return
        setPlans(loadedPlans)
        setVersions(loadedVersions)
        setRevisionRequests(loadedRequests)
        setApprovals(loadedApprovals)
        setPublications(loadedPublications)
        setCurrentPublication(loadedCurrentPublication)
        setSelectedPlanId((current) => (
          loadedPlans.some((item) => item.id === current && item.eligible)
            ? current
            : loadedPlans.find((item) => item.eligible)?.id ?? ''
        ))
        setSelectedBlueprintId((current) => (
          selectBlueprintVersionId(loadedVersions, current)
        ))
      })
      .catch((error: unknown) => {
        if (active) setLoadError({
          key: currentKey,
          message: requestMessage(error, 'We could not load blueprint history.'),
        })
      })
      .finally(() => {
        if (active) setLoadedKey(currentKey)
      })
    return () => { active = false }
  }, [currentKey, projectId])

  useEffect(() => {
    if (!selectedBlueprintId) return
    let active = true
    void Promise.all([
      getProjectBlueprint(projectId, selectedBlueprintId),
      getProjectBlueprintFindings(projectId, selectedBlueprintId),
    ])
      .then(([loadedBlueprint, loadedFindings]) => {
        if (!active) return
        setBlueprint(loadedBlueprint)
        setFindings(loadedFindings)
      })
      .catch((error: unknown) => {
        if (active) setDetailError({
          id: selectedBlueprintId,
          message: requestMessage(error, 'We could not load this blueprint.'),
        })
      })
      .finally(() => {
        if (active) setLoadedBlueprintId(selectedBlueprintId)
      })
    return () => { active = false }
  }, [detailRetryCount, projectId, selectedBlueprintId])

  const handleGenerate = async () => {
    if (!selectedPlanId || !eligiblePlans.some((plan) => plan.id === selectedPlanId)) return
    setGenerationError(null)
    setGenerating(true)
    const key = requestKey?.planId === selectedPlanId
      ? requestKey.key
      : window.crypto.randomUUID()
    setRequestKey({ planId: selectedPlanId, key })
    try {
      const generated = await generateProjectBlueprint(projectId, selectedPlanId, key)
      setSelectedBlueprintId(generated.id)
      setRequestKey(null)
      setReloadCount((count) => count + 1)
    } catch (error) {
      setGenerationError(requestMessage(error, 'Blueprint generation failed. Please retry.'))
      setReloadCount((count) => count + 1)
    } finally {
      setGenerating(false)
    }
  }

  const handleRevisionRequest = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!selectedBlueprintId || !revisionDetails.trim() || selectedRevisionSections.length === 0) return
    setReviewError(null)
    setReviewSuccess(null)
    setReviewSubmitting(true)
    try {
      await createBlueprintRevisionRequest(projectId, selectedBlueprintId, {
        requested_changes: {
          sections: selectedRevisionSections,
          task_ids: selectedTaskIds,
          details: revisionDetails.trim(),
        },
        comments: revisionComments.trim() || null,
        proposed_requirement_change: proposedRequirementChange,
        idempotency_key: window.crypto.randomUUID(),
      })
      setRevisionDetails('')
      setRevisionComments('')
      setSelectedRevisionSections([])
      setSelectedTaskIds([])
      setProposedRequirementChange(false)
      setReviewSuccess('Revision request saved. The selected immutable blueprint version was not changed.')
      setReloadCount((count) => count + 1)
    } catch (error) {
      setReviewError(requestMessage(error, 'We could not submit the revision request.'))
    } finally {
      setReviewSubmitting(false)
    }
  }

  const handleGenerateRevision = async (revision: BlueprintRevisionRequest) => {
    if (!selectedPlanId) return
    setReviewError(null)
    setReviewSuccess(null)
    setGenerating(true)
    try {
      const generated = await generateRevisedBlueprint(
        projectId,
        revision.id,
        selectedPlanId,
      )
      setSelectedBlueprintId(generated.id)
      setReviewSuccess(`Blueprint v${generated.blueprint_version} was generated as a separate version.`)
      setReloadCount((count) => count + 1)
    } catch (error) {
      setReviewError(requestMessage(error, 'We could not generate a revised blueprint.'))
    } finally {
      setGenerating(false)
    }
  }

  const handleApprove = async () => {
    if (!visibleBlueprint?.content_hash) return
    const confirmed = window.confirm(blueprintApprovalConfirmation(visibleBlueprint))
    if (!confirmed) return
    setReviewError(null)
    setReviewSuccess(null)
    setApprovalSubmitting(true)
    try {
      await approveProjectBlueprint(projectId, visibleBlueprint.id, visibleBlueprint.content_hash)
      setReviewSuccess(`Blueprint v${visibleBlueprint.blueprint_version} was explicitly approved.`)
      setReloadCount((count) => count + 1)
    } catch (error) {
      setReviewError(requestMessage(error, 'We could not approve this blueprint version.'))
    } finally {
      setApprovalSubmitting(false)
    }
  }

  const handlePublish = async () => {
    if (!visibleBlueprint?.content_hash) return
    const approval = approvals.find((item) => item.blueprint_id === visibleBlueprint.id)
    if (!approval) return
    const confirmed = window.confirm(blueprintPublicationConfirmation(visibleBlueprint, approval))
    if (!confirmed) return
    setReviewError(null)
    setReviewSuccess(null)
    setPublicationSubmitting(true)
    try {
      await publishApprovedBlueprint(
        projectId,
        visibleBlueprint.id,
        approval.id,
        approval.content_hash,
      )
      setReviewSuccess(`Blueprint v${visibleBlueprint.blueprint_version} was published.`)
      setReloadCount((count) => count + 1)
    } catch (error) {
      setReviewError(requestMessage(error, 'We could not publish this blueprint version.'))
    } finally {
      setPublicationSubmitting(false)
    }
  }

  const handleMaterialize = async () => {
    if (!currentPublication?.source_is_current) return
    setReviewError(null)
    setReviewSuccess(null)
    setMaterializationSubmitting(true)
    try {
      const result = await materializePublishedBlueprint(
        projectId,
        currentPublication.blueprint_id,
      )
      setReviewSuccess(
        `Blueprint v${result.blueprint_version} is available as runtime release ${result.release_id}.`,
      )
      setReloadCount((count) => count + 1)
    } catch (error) {
      setReviewError(requestMessage(error, 'We could not materialize the published blueprint.'))
    } finally {
      setMaterializationSubmitting(false)
    }
  }

  const content = visibleBlueprint?.content ?? {}
  const unresolvedInformation = blueprintUnresolvedInformation(content)
  const selectedReviewVersion = versions.find((version) => version.id === selectedBlueprintId)
  const selectedApproval = approvals.find((item) => item.blueprint_id === selectedBlueprintId)
  const canReview = selectedReviewVersion
    ? canRequestBlueprintRevision(selectedReviewVersion)
    : false
  const requiresPhase4 = selectedRevisionSections.some((section) => (
    section === 'scope' || section === 'requirements' || section === 'objectives'
  ))

  return (
    <section className="dataset-section" aria-labelledby="project-blueprint-title">
      <div className="dataset-header">
        <div>
          <div className="auth-eyebrow">Phase 6 · blueprint generation</div>
          <h2 id="project-blueprint-title">Project blueprint</h2>
          <p className="business-muted">
            Generate a traceable, versioned blueprint from an exact, current, validated Phase 5B plan.
          </p>
        </div>
        <Button
          onClick={() => void handleGenerate()}
          disabled={!selectedPlanId || generating || loading}
        >
          {generating ? 'Generating blueprint...' : 'Generate blueprint'}
        </Button>
      </div>

      <label>
        Validated project plan
        <select
          value={selectedPlanId}
          onChange={(event) => {
            setSelectedPlanId(event.target.value)
            setGenerationError(null)
          }}
          disabled={loading || eligiblePlans.length === 0 || generating}
        >
          <option value="">
            {loading ? 'Loading plans...' : 'Select a current validated plan'}
          </option>
          {plans.map((plan) => (
            <option key={plan.id} value={plan.id} disabled={!plan.eligible}>
              Plan v{plan.plan_version} · {plan.status} · {plan.reason}
            </option>
          ))}
        </select>
      </label>

      {loading && <div className="business-section-skeleton" aria-label="Loading blueprints"><span /><span /></div>}
      {visibleLoadError && (
        <div className="business-error-state" role="alert">
          <p>{visibleLoadError}</p>
          <Button variant="outline" onClick={() => setReloadCount((count) => count + 1)}>Retry</Button>
        </div>
      )}
      {!loading && !loadError && eligiblePlans.length === 0 && (
        <div className="business-section-empty">
          <h3>No eligible project plan</h3>
          <p>A current, validated Phase 5B plan is required. Invalid, stale, failed, and superseded plans cannot be used.</p>
        </div>
      )}
      {generationError && <div className="business-error-state" role="alert"><p>{generationError}</p></div>}

      <div className="analysis-history">
        <h3>Blueprint version history</h3>
        {!loading && versions.length === 0 && (
          <p className="business-muted">No blueprint versions have been generated for this project.</p>
        )}
        {versions.length > 0 && (
          <label>
            Blueprint version
            <select
              value={selectedBlueprintId}
              onChange={(event) => setSelectedBlueprintId(event.target.value)}
              disabled={detailLoading}
            >
              {versions.map((version) => (
                <option key={version.id} value={version.id}>
                  v{version.blueprint_version} · {blueprintReviewStatusLabel(version.review_status)}
                  {version.generation_status === 'failed' ? ' · generation failed' : ''}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>

      {detailLoading && <div className="business-section-skeleton" aria-label="Loading blueprint detail"><span /><span /></div>}
      {visibleDetailError && (
        <div className="business-error-state" role="alert">
          <p>{visibleDetailError}</p>
          <Button variant="outline" onClick={() => setDetailRetryCount((count) => count + 1)}>
            Retry blueprint detail
          </Button>
        </div>
      )}
      {detailLoading && <div className="business-section-skeleton" aria-label="Loading blueprint detail"><span /><span /></div>}
      {visibleBlueprint && !detailLoading && (
        <div className="requirement-extraction-results">
          <h3>Blueprint v{visibleBlueprint.blueprint_version} · {blueprintStatusLabel(visibleBlueprint)}</h3>
          <p className="business-muted">
            Generation: {visibleBlueprint.generation_status} · Validation: {visibleBlueprint.validation_status}
            {' '}· Source plan {visibleBlueprint.source_plan_id} (v{visibleBlueprint.source_plan_version})
            {visibleBlueprint.source_baseline_id
              ? ` · Confirmed baseline ${visibleBlueprint.source_baseline_id} (v${visibleBlueprint.source_baseline_version})`
              : ' · Confirmed baseline unavailable'}
          </p>
          <p className="business-muted">
            Blueprint version ID: {visibleBlueprint.id} · Content hash: {visibleBlueprint.content_hash ?? 'not generated'}
            {' '}· Source submission hash: {visibleBlueprint.source_submission_hash}
            {' '}· Evidence hash: {visibleBlueprint.source_evidence_hash}
          </p>
          <p className="business-muted" role="status">
            Review state: {selectedReviewVersion
              ? blueprintReviewStatusLabel(selectedReviewVersion.review_status)
              : blueprintStatusLabel(visibleBlueprint)}
          </p>
          {visibleBlueprint.error_code && (
            <p className="auth-error" role="status">
              Generation failed ({visibleBlueprint.error_code.replaceAll('_', ' ')}). Retry using the same request key.
            </p>
          )}
          {visibleBlueprint.lifecycle_status === 'stale' && (
            <p className="business-error-state" role="status">
              This blueprint is stale because its source plan is no longer current. It cannot be used for Phase 7.
            </p>
          )}
          {visibleBlueprint.lifecycle_status === 'invalid' && (
            <p className="business-error-state" role="status">
              Deterministic validation found issues. This blueprint is unavailable for Phase 7 review.
            </p>
          )}
          {visibleBlueprint.lifecycle_status === 'valid' && (
            <p className="business-muted" role="status">Validation passed. This version is ready for Phase 7 review.</p>
          )}

          <h4>Unresolved information</h4>
          {unresolvedInformation.length > 0
            ? <ul>{unresolvedInformation.map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}</ul>
            : <p className="business-muted">No unresolved source findings were recorded.</p>}

          <h4>Validation findings</h4>
          {findings.length > 0
            ? findings.map((finding, index) => (
              <article className="dataset-card" key={`${finding.code}-${index}`}>
                <h5>{finding.severity.toUpperCase()} · {finding.code.replaceAll('_', ' ')}</h5>
                <p>{finding.message}</p>
                <pre>{JSON.stringify(finding.evidence, null, 2)}</pre>
              </article>
            ))
            : <p className="business-muted">No validation findings.</p>}

          {visibleBlueprint.generation_status === 'generated' && (
            <>
              <h4>Complete blueprint</h4>
              {[
                ['Project overview', 'overview'],
                ['Objectives', 'overview.objectives'],
                ['Scope', 'scope'],
                ['Functional requirements', 'functional_requirements'],
                ['Non-functional requirements', 'non_functional_requirements'],
                ['Modules', 'modules'],
                ['Tasks', 'tasks'],
                ['Dependencies and execution order', 'dependencies'],
                ['Deliverables', 'deliverables'],
                ['Acceptance criteria', 'acceptance_criteria'],
                ['Assumptions and constraints', 'constraints_and_assumptions'],
                ['Risks and unresolved items', 'risks_and_unresolved_items'],
                ['Traceability', 'traceability'],
              ].map(([label, path]) => {
                const value = path.split('.').reduce<unknown>((current, key) => (
                  current && typeof current === 'object'
                    ? (current as Record<string, unknown>)[key]
                    : undefined
                ), content)
                return (
                  <details className="dataset-card" key={path} open>
                    <summary>{label}</summary>
                    <pre className="project-blueprint-json">{JSON.stringify(value ?? null, null, 2)}</pre>
                  </details>
                )
              })}
            </>
          )}

          {reviewError && <div className="business-error-state" role="alert">{reviewError}</div>}
          {reviewSuccess && <p className="business-muted" role="status">{reviewSuccess}</p>}

          {canReview && (
            <form className="analysis-history" onSubmit={(event) => void handleRevisionRequest(event)}>
              <h4>Request blueprint changes</h4>
              <p className="business-muted">
                Requests are attached to this exact version and never edit it. A new version requires a newer,
                validated Phase 5B plan with the same Phase 4 source evidence.
              </p>
              <label>
                Sections needing changes
                <select
                  multiple
                  value={selectedRevisionSections}
                  onChange={(event) => setSelectedRevisionSections(
                    Array.from(event.currentTarget.selectedOptions, (option) => (
                      option.value as BlueprintRevisionSection
                    )),
                  )}
                  size={Math.min(6, BLUEPRINT_REVISION_SECTIONS.length)}
                  disabled={reviewSubmitting}
                >
                  {BLUEPRINT_REVISION_SECTIONS.map((section) => (
                    <option key={section} value={section}>{section.replaceAll('_', ' ')}</option>
                  ))}
                </select>
              </label>
              {selectedRevisionSections.includes('tasks') && (
                <label>
                  Specific tasks (optional)
                  <select
                    multiple
                    value={selectedTaskIds}
                    onChange={(event) => setSelectedTaskIds(
                      Array.from(event.currentTarget.selectedOptions, (option) => option.value),
                    )}
                    disabled={reviewSubmitting}
                  >
                    {Array.isArray(content.tasks) && content.tasks.map((task) => (
                      task && typeof task === 'object' && typeof task.id === 'string'
                        ? <option key={task.id} value={task.id}>{String(task.title ?? task.id)}</option>
                        : null
                    ))}
                  </select>
                </label>
              )}
              <label>
                Requested changes
                <textarea
                  required
                  maxLength={5000}
                  value={revisionDetails}
                  onChange={(event) => setRevisionDetails(event.target.value)}
                  disabled={reviewSubmitting}
                />
              </label>
              <label>
                Additional comments (optional)
                <textarea
                  maxLength={5000}
                  value={revisionComments}
                  onChange={(event) => setRevisionComments(event.target.value)}
                  disabled={reviewSubmitting}
                />
              </label>
              {requiresPhase4 && (
                <label className="business-muted">
                  <input
                    type="checkbox"
                    checked={proposedRequirementChange}
                    onChange={(event) => setProposedRequirementChange(event.target.checked)}
                    disabled={reviewSubmitting}
                  />
                  This proposes a change to the original requirements and must return through
                  client confirmation and Phase 4 analysis. It cannot be generated directly.
                </label>
              )}
              <Button
                type="submit"
                disabled={
                  reviewSubmitting
                  || !revisionDetails.trim()
                  || selectedRevisionSections.length === 0
                  || (requiresPhase4 && !proposedRequirementChange)
                }
              >
                {reviewSubmitting ? 'Submitting request...' : 'Submit revision request'}
              </Button>
            </form>
          )}

          {selectedReviewVersion && canApproveBlueprintVersion(selectedReviewVersion) && (
            <div className="analysis-history">
              <h4>Approve this exact version</h4>
              <p>
                Approval is immutable and applies only to blueprint v{visibleBlueprint.blueprint_version}
                {' '}with hash {visibleBlueprint.content_hash}.
              </p>
              <Button
                onClick={() => void handleApprove()}
                disabled={approvalSubmitting || !visibleBlueprint.content_hash}
              >
                {approvalSubmitting ? 'Approving...' : 'Approve blueprint version'}
              </Button>
            </div>
          )}

          {selectedReviewVersion && canPublishBlueprintVersion(selectedReviewVersion, selectedApproval) && selectedApproval && (
            <div className="analysis-history">
              <h4>Approved</h4>
              <p>Approved {new Date(selectedApproval.approved_at).toLocaleString()} by {selectedApproval.approved_by}.</p>
              <p>Approval hash: {selectedApproval.content_hash}</p>
              <Button
                onClick={() => void handlePublish()}
                disabled={publicationSubmitting}
              >
                {publicationSubmitting ? 'Publishing...' : 'Publish approved version'}
              </Button>
            </div>
          )}

          {selectedReviewVersion?.review_status === 'published' && selectedReviewVersion.published_at && (
            <p className="business-muted" role="status">
              Published {new Date(selectedReviewVersion.published_at).toLocaleString()}.
            </p>
          )}

          {['stale', 'invalid', 'superseded'].includes(selectedReviewVersion?.review_status ?? '') && (
            <p className="business-error-state" role="status">
              This version is {selectedReviewVersion?.review_status}. Revision, approval, and publication
              actions are unavailable.
            </p>
          )}
        </div>
      )}

      <div className="analysis-history">
        <h3>Revision request history</h3>
        {revisionRequests.length === 0
          ? <p className="business-muted">No revision requests have been submitted.</p>
          : revisionRequests.map((revision) => {
            const sourceVersion = versions.find((version) => version.id === revision.blueprint_id)
            const targetPlan = plans.find((plan) => plan.id === selectedPlanId)
            const canGenerateRevision = revision.request_status === 'submitted'
              && !revision.generated_blueprint_id
              && Boolean(targetPlan?.eligible && sourceVersion
                && targetPlan.plan_version > sourceVersion.source_plan_version)
            return (
              <article className="dataset-card" key={revision.id}>
                <h4>Request for blueprint v{sourceVersion?.blueprint_version ?? '—'}</h4>
                <p>{revision.request_status.replaceAll('_', ' ')} · {new Date(revision.created_at).toLocaleString()}</p>
                <p>{revision.requested_changes.details}</p>
                <p>Sections: {revision.requested_changes.sections.join(', ')}</p>
                {revision.requested_changes.task_ids.length > 0 && (
                  <p>Task IDs: {revision.requested_changes.task_ids.join(', ')}</p>
                )}
                {revision.comments && <p>Comments: {revision.comments}</p>}
                {revision.proposed_requirement_change && (
                  <p className="business-error-state">
                    Proposed requirement change: confirm through the business intake and Phase 4 analysis
                    before generating a blueprint.
                  </p>
                )}
                {revision.generated_blueprint_id && (
                  <Button
                    variant="outline"
                    onClick={() => setSelectedBlueprintId(revision.generated_blueprint_id ?? '')}
                  >
                    Review generated version
                  </Button>
                )}
                {canGenerateRevision && (
                  <Button
                    onClick={() => void handleGenerateRevision(revision)}
                    disabled={generating}
                  >
                    {generating ? 'Generating revised version...' : 'Generate from newer validated plan'}
                  </Button>
                )}
              </article>
            )
          })}
      </div>

      <div className="analysis-history">
        <h3>Approval and publication history</h3>
        {approvals.length === 0 && publications.length === 0
          ? <p className="business-muted">No blueprint version has been approved or published.</p>
          : (
            <>
              {approvals.map((approval) => (
                <article className="dataset-card" key={approval.id}>
                  <h4>Approved blueprint {versions.find((item) => item.id === approval.blueprint_id)?.blueprint_version
                    ? `v${versions.find((item) => item.id === approval.blueprint_id)?.blueprint_version}`
                    : approval.blueprint_id}</h4>
                  <p>{new Date(approval.approved_at).toLocaleString()} · {approval.approved_by}</p>
                  <p>Content hash: {approval.content_hash}</p>
                </article>
              ))}
              {publications.map((publication) => (
                <article className="dataset-card" key={publication.id}>
                  <h4>Published blueprint {versions.find((item) => item.id === publication.blueprint_id)?.blueprint_version
                    ? `v${versions.find((item) => item.id === publication.blueprint_id)?.blueprint_version}`
                    : publication.blueprint_id}</h4>
                  <p>{new Date(publication.published_at).toLocaleString()} · {publication.published_by}</p>
                  <p>Content hash: {publication.content_hash}</p>
                </article>
              ))}
            </>
          )}
        {currentPublication && (
          <div className="analysis-history">
            <p className="business-muted" role="status">
              Current published version: v{currentPublication.blueprint.blueprint_version}
              {' '}· {new Date(currentPublication.published_at).toLocaleString()}
              {!currentPublication.source_is_current && ' · Source is now stale; learner retrieval is blocked.'}
            </p>
            {currentPublication.source_is_current && (
              <>
                <p>Learners see this version after its immutable runtime release has been materialized.</p>
                <Button
                  onClick={() => void handleMaterialize()}
                  disabled={materializationSubmitting}
                >
                  {materializationSubmitting ? 'Materializing learner release...' : 'Materialize learner release'}
                </Button>
              </>
            )}
          </div>
        )}
      </div>
    </section>
  )
}
