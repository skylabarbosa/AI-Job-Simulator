import { useEffect, useState, type FormEvent } from 'react'
import { Link, useLocation, useParams } from 'react-router-dom'

import { Button, ButtonLink } from '../components/ui/button'
import { BusinessAppShell } from '../components/BusinessAppShell'
import { useAuth } from '../auth/useAuth'
import { ApiError } from '../services/api/client'
import { changeRequirementBaseline, confirmRequirementBaseline, getClientSubmissionByProject, getRequirementBaseline, listRequirementAnalyses, listRequirementExtractions, startRequirementAnalysis, startRequirementExtraction, submitClarificationResponse, type ClarificationQuestion, type ExtractedItem, type RequirementAnalysisFinding, type RequirementAnalysisRun, type RequirementBaseline, type RequirementExtractionRun } from '../services/api/clientSubmissions'
import { approveBlueprint, generateBlueprint, getBlueprint, materializeBlueprint, reviseBlueprint, updateBlueprint, type BlueprintRecord, type MaterializationResult, type ProjectBlueprint } from '../services/api/blueprints'
import {
  assessDatasets,
  deleteDataset,
  getDatasetDownloadUrl,
  getDatasetFeasibility,
  listDatasets,
  uploadDataset,
  type Dataset,
  type DatasetFeasibilityAssessment,
} from '../services/api/datasets'
import { archiveProject, getProject, publishProject, updateProject, type Project, type ProjectInput } from '../services/api/projects'
import { canPublishProject } from './projectPublishing'
import { ProjectPlanningSection } from './ProjectPlanningSection'
import { ProjectBlueprintSection } from './ProjectBlueprintSection'
import { ClientChatSection } from './ClientChatSection'

function projectInput(project: Project): ProjectInput {
  return {
    name: project.name,
    business_problem: project.business_problem ?? '',
    work_requirements: project.work_requirements ?? '',
    desired_outcome: project.desired_outcome ?? '',
  }
}

export function ProjectDetailPage() {
  const { profile } = useAuth()
  const { projectId } = useParams<{ projectId: string }>()
  const location = useLocation()
  const [project, setProject] = useState<Project | null>(null)
  const [datasets, setDatasets] = useState<Dataset[]>([])
  const [form, setForm] = useState<ProjectInput | null>(null)
  const [editing, setEditing] = useState(false)
  const [loading, setLoading] = useState(true)
  const [projectRetryCount, setProjectRetryCount] = useState(0)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [datasetError, setDatasetError] = useState<string | null>(null)
  const [datasetsLoading, setDatasetsLoading] = useState(true)
  const [datasetRetryCount, setDatasetRetryCount] = useState(0)
  const [datasetSubmitting, setDatasetSubmitting] = useState(false)
  const [datasetAssessment, setDatasetAssessment] = useState<DatasetFeasibilityAssessment | null>(null)
  const [datasetAssessmentLoading, setDatasetAssessmentLoading] = useState(false)
  const [datasetAssessmentError, setDatasetAssessmentError] = useState<string | null>(null)
  const [blueprint, setBlueprint] = useState<BlueprintRecord | null>(null)
  const [blueprintLoading, setBlueprintLoading] = useState(true)
  const [blueprintSubmitting, setBlueprintSubmitting] = useState(false)
  const [blueprintError, setBlueprintError] = useState<string | null>(null)
  const [blueprintRetryCount, setBlueprintRetryCount] = useState(0)
  const [materialization, setMaterialization] = useState<MaterializationResult | null>(null)
  const [publishing, setPublishing] = useState(false)
  const [editingBlueprint, setEditingBlueprint] = useState(false)
  const [blueprintDraftForm, setBlueprintDraftForm] = useState<ProjectBlueprint | null>(null)
  const [extractionRun, setExtractionRun] = useState<RequirementExtractionRun | null>(null)
  const [extractionTarget, setExtractionTarget] = useState<{ projectId: string; submissionId: string; versionId: string; version: number } | null>(null)
  const [clientChatSubmissionId, setClientChatSubmissionId] = useState<string | null>(null)
  const [extractionLoadedProjectId, setExtractionLoadedProjectId] = useState<string | null>(null)
  const [extractionSubmitting, setExtractionSubmitting] = useState(false)
  const [extractionError, setExtractionError] = useState<string | null>(null)
  const [extractionRetryCount, setExtractionRetryCount] = useState(0)
  const [requirementBaseline, setRequirementBaseline] = useState<RequirementBaseline | null>(null)
  const [baselineLoading, setBaselineLoading] = useState(false)
  const [baselineSubmitting, setBaselineSubmitting] = useState(false)
  const [baselineError, setBaselineError] = useState<string | null>(null)
  const [baselineRetryCount, setBaselineRetryCount] = useState(0)
  const [baselineAddText, setBaselineAddText] = useState('')
  const [analysisHistory, setAnalysisHistory] = useState<RequirementAnalysisRun[]>([])
  const [analysisLoadedExtractionId, setAnalysisLoadedExtractionId] = useState<string | null>(null)
  const [analysisLoading, setAnalysisLoading] = useState(false)
  const [analysisSubmitting, setAnalysisSubmitting] = useState(false)
  const [analysisError, setAnalysisError] = useState<string | null>(null)
  const [analysisRetryCount, setAnalysisRetryCount] = useState(0)
  const [answerSubmittingId, setAnswerSubmittingId] = useState<string | null>(null)
  const [answerError, setAnswerError] = useState<string | null>(null)
  const [answerRequestIds, setAnswerRequestIds] = useState<Record<string, string>>({})
  const extractionLoading = profile?.role === 'business' && extractionLoadedProjectId !== projectId

  useEffect(() => {
    if (!projectId) return
    setLoading(true)
    void getProject(projectId)
      .then((loadedProject) => {
        setProject(loadedProject)
        setForm(projectInput(loadedProject))
      })
      .catch((requestError) => {
        console.error('Unable to load business project.', requestError)
        setError('We could not load this project right now.')
      })
      .finally(() => setLoading(false))
  }, [projectId, projectRetryCount])

  useEffect(() => {
    if (!projectId) return
    setDatasetsLoading(true)
    setDatasetError(null)
    void listDatasets(projectId)
      .then(setDatasets)
      .catch((requestError) => {
        console.error('Unable to load project datasets.', requestError)
        setDatasetError('We could not load datasets right now.')
      })
      .finally(() => setDatasetsLoading(false))
  }, [datasetRetryCount, projectId])

  useEffect(() => {
    if (!projectId) return
    setDatasetAssessmentLoading(true)
    setDatasetAssessmentError(null)
    void getDatasetFeasibility(projectId)
      .then(setDatasetAssessment)
      .catch((requestError) => {
        if (!(requestError instanceof ApiError && requestError.status === 404)) {
          setDatasetAssessmentError('We could not load the dataset assessment right now.')
        }
      })
      .finally(() => setDatasetAssessmentLoading(false))
  }, [projectId, datasetRetryCount])

  useEffect(() => {
    if (!projectId) return
    if (profile?.role === 'business') return
    setBlueprintLoading(true)
    setBlueprintError(null)
    void getBlueprint(projectId)
      .then((loadedBlueprint) => {
        setBlueprint(loadedBlueprint)
        if (loadedBlueprint?.status === 'draft') setBlueprintDraftForm(loadedBlueprint.blueprint_json)
      })
      .catch((requestError) => {
        console.error('Unable to load project blueprint.', requestError)
        setBlueprintError('We could not load the blueprint right now.')
      })
      .finally(() => setBlueprintLoading(false))
  }, [blueprintRetryCount, profile?.role, projectId])

  useEffect(() => {
    if (!projectId || profile?.role !== 'business') return
    let active = true
    setClientChatSubmissionId(null)
    void getClientSubmissionByProject(projectId)
      .then(async (submission) => {
        if (active) setClientChatSubmissionId(submission.submission.id)
        const latestVersion = submission.versions[0]
        if (!latestVersion) {
          if (active) {
            setClientChatSubmissionId(null)
            setExtractionTarget(null)
            setExtractionRun(null)
            setExtractionError(null)
          }
          return
        }
        const target = {
          projectId,
          submissionId: submission.submission.id,
          versionId: latestVersion.id,
          version: latestVersion.version,
        }
        const runs = await listRequirementExtractions(target.submissionId, target.versionId)
        if (active) {
          setExtractionError(null)
          setExtractionTarget(target)
          setExtractionRun(runs[0] ?? null)
        }
      })
      .catch((requestError) => {
        if (requestError instanceof ApiError && requestError.status === 404) {
          if (active) {
            setExtractionError(null)
            setExtractionTarget(null)
            setExtractionRun(null)
          }
          return
        }
        console.error('Unable to load requirement extraction.', requestError)
        if (active) {
          setExtractionError('We could not load extracted requirements right now.')
          setExtractionTarget(null)
          setExtractionRun(null)
        }
      })
      .finally(() => {
        if (active) setExtractionLoadedProjectId(projectId)
      })
    return () => { active = false }
  }, [extractionRetryCount, profile?.role, projectId])

  useEffect(() => {
    if (
      !extractionTarget
      || extractionTarget.projectId !== projectId
      || extractionRun?.extraction_status !== 'processing'
    ) return
    let active = true
    const refreshStatus = () => {
      void listRequirementExtractions(extractionTarget.submissionId, extractionTarget.versionId)
        .then((runs) => {
          if (active) setExtractionRun(runs[0] ?? null)
        })
        .catch((requestError) => {
          console.error('Unable to refresh requirement extraction status.', requestError)
          if (active) setExtractionError('We could not refresh extraction status. Please retry.')
        })
    }
    const intervalId = window.setInterval(refreshStatus, 3000)
    return () => {
      active = false
      window.clearInterval(intervalId)
    }
  }, [extractionRun?.extraction_status, extractionTarget, projectId])

  useEffect(() => {
    if (
      !extractionTarget
      || extractionTarget.projectId !== projectId
      || extractionRun?.extraction_status !== 'completed'
    ) {
      setRequirementBaseline(null)
      return
    }
    let active = true
    setBaselineLoading(true)
    setBaselineError(null)
    void getRequirementBaseline(extractionTarget.submissionId, extractionTarget.versionId)
      .then((baseline) => {
        if (active) setRequirementBaseline(baseline)
      })
      .catch((requestError) => {
        if (active) {
          console.error('Unable to load requirement baseline.', requestError)
          setBaselineError('We could not load the requirement baseline right now.')
        }
      })
      .finally(() => {
        if (active) setBaselineLoading(false)
      })
    return () => { active = false }
  }, [baselineRetryCount, extractionRun?.extraction_status, extractionRun?.id, extractionTarget, projectId])

  useEffect(() => {
    if (
      !extractionTarget
      || extractionTarget.projectId !== projectId
      || extractionRun?.extraction_status !== 'completed'
    ) {
      setAnalysisHistory([])
      setAnalysisLoadedExtractionId(null)
      return
    }
    let active = true
    setAnalysisLoading(true)
    setAnalysisError(null)
    void listRequirementAnalyses(
      extractionTarget.submissionId,
      extractionTarget.versionId,
      extractionRun.id,
    )
      .then((runs) => {
        if (active) {
          setAnalysisHistory(runs)
          setAnalysisLoadedExtractionId(extractionRun.id)
        }
      })
      .catch((requestError) => {
        console.error('Unable to load requirement analysis history.', requestError)
        if (active) setAnalysisError('We could not load requirement analysis right now.')
      })
      .finally(() => {
        if (active) setAnalysisLoading(false)
      })
    return () => { active = false }
  }, [analysisRetryCount, extractionRun?.extraction_status, extractionRun?.id, extractionTarget, projectId])

  useEffect(() => {
    const activeRun = analysisHistory[0]
    if (
      !extractionTarget
      || extractionTarget.projectId !== projectId
      || !activeRun
      || activeRun.analysis_status !== 'processing'
    ) return
    let active = true
    const refreshStatus = () => {
      void listRequirementAnalyses(
        extractionTarget.submissionId,
        extractionTarget.versionId,
        activeRun.extraction_run_id,
      )
        .then((runs) => {
          if (active) setAnalysisHistory(runs)
        })
        .catch((requestError) => {
          console.error('Unable to refresh requirement analysis status.', requestError)
          if (active) setAnalysisError('We could not refresh analysis status. Please retry.')
        })
    }
    const intervalId = window.setInterval(refreshStatus, 3000)
    return () => {
      active = false
      window.clearInterval(intervalId)
    }
  }, [analysisHistory[0]?.analysis_status, analysisHistory[0]?.id, extractionTarget, projectId])

  useEffect(() => {
    if (!location.hash || loading) return
    const target = document.getElementById(location.hash.slice(1))
    if (target) {
      target.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
  }, [loading, location.hash])

  const handleGenerateBlueprint = async () => {
    if (!projectId) return
    setBlueprintError(null)
    setBlueprintSubmitting(true)
    try {
      const generated = await generateBlueprint(projectId, Boolean(blueprint))
      setBlueprint(generated)
      if (generated.status === 'draft') setBlueprintDraftForm(generated.blueprint_json)
    } catch (requestError) {
      console.error('Unable to generate blueprint.', requestError)
      setBlueprintError('Blueprint generation is temporarily unavailable. Please try again.')
    } finally {
      setBlueprintSubmitting(false)
    }
  }

  const handleRequirementExtraction = async (forceNew: boolean) => {
    if (!extractionTarget) return
    setExtractionError(null)
    setExtractionSubmitting(true)
    try {
      setExtractionRun(await startRequirementExtraction(
        extractionTarget.submissionId,
        extractionTarget.versionId,
        forceNew,
      ))
    } catch (requestError) {
      console.error('Unable to extract client requirements.', requestError)
      setExtractionError('Requirement extraction is temporarily unavailable. Please try again.')
    } finally {
      setExtractionSubmitting(false)
    }
  }

  const handleRequirementAnalysis = async () => {
    if (!extractionTarget || !extractionRun) return
    setAnalysisError(null)
    setAnalysisSubmitting(true)
    try {
      const run = await startRequirementAnalysis(
        extractionTarget.submissionId,
        extractionTarget.versionId,
        extractionRun.id,
      )
      setAnalysisHistory((current) => [run, ...current.filter((item) => item.id !== run.id)])
      setAnalysisLoadedExtractionId(extractionRun.id)
    } catch (requestError) {
      console.error('Unable to analyse client requirements.', requestError)
      setAnalysisError('Requirement analysis is temporarily unavailable. Please try again.')
    } finally {
      setAnalysisSubmitting(false)
    }
  }

  const handleClarificationResponse = async (question: ClarificationQuestion, responseText: string) => {
    setAnswerError(null)
    setAnswerSubmittingId(question.id)
    const requestId = answerRequestIds[question.id] ?? window.crypto.randomUUID()
    setAnswerRequestIds((current) => ({ ...current, [question.id]: requestId }))
    try {
      await submitClarificationResponse(question.id, {
        request_id: requestId,
        response_text: responseText,
      })
      if (extractionTarget && extractionRun) {
        try {
          setAnalysisHistory(await listRequirementAnalyses(
            extractionTarget.submissionId,
            extractionTarget.versionId,
            extractionRun.id,
          ))
          setAnswerRequestIds((current) => {
            const next = { ...current }
            delete next[question.id]
            return next
          })
        } catch (requestError) {
          console.error('Unable to refresh analysis after saving clarification.', requestError)
          setAnswerError('Your answer was saved, but we could not refresh the analysis history yet.')
          setAnalysisRetryCount((count) => count + 1)
        }
      }
    } catch (requestError) {
      console.error('Unable to save client clarification.', requestError)
      setAnswerError('We could not save this answer. Please try again.')
    } finally {
      setAnswerSubmittingId(null)
    }
  }

  const handleBaselineChange = async (
    action: 'add' | 'clarify' | 'correct' | 'reject' | 'remove',
    itemId?: string,
  ) => {
    if (!requirementBaseline) return
    let description: string | undefined
    let category: string | undefined
    let text: string | undefined
    if (action === 'add' || action === 'correct') {
      const promptLabel = action === 'add' ? 'New requirement description' : 'Correct requirement description'
      description = action === 'add' ? baselineAddText : (window.prompt(promptLabel) ?? undefined)
      if (!description?.trim()) return
      category = 'functional'
    }
    if (action === 'clarify') {
      text = window.prompt('Add a clarification for this requirement') ?? undefined
      if (!text?.trim()) return
    }
    setBaselineError(null)
    setBaselineSubmitting(true)
    try {
      const updated = await changeRequirementBaseline(requirementBaseline.id, {
        request_id: window.crypto.randomUUID(),
        expected_revision: requirementBaseline.revision,
        action,
        requirement_id: action === 'add' ? `REQ-CLIENT-${window.crypto.randomUUID()}` : itemId,
        description,
        category,
        text,
      })
      setRequirementBaseline(updated)
      if (action === 'add') setBaselineAddText('')
    } catch (requestError) {
      console.error('Unable to change requirement baseline.', requestError)
      setBaselineError(requestError instanceof ApiError && requestError.status === 409
        ? 'The baseline changed concurrently. Reload it and try again.'
        : 'We could not update the requirement baseline. Please try again.')
      setBaselineRetryCount((count) => count + 1)
    } finally {
      setBaselineSubmitting(false)
    }
  }

  const handleBaselineConfirm = async () => {
    if (!requirementBaseline) return
    const ids = requirementBaseline.items
      .filter((item) => item.state === 'ai_proposed')
      .map((item) => item.requirement_id)
    if (ids.length === 0) return
    setBaselineError(null)
    setBaselineSubmitting(true)
    try {
      setRequirementBaseline(await confirmRequirementBaseline(requirementBaseline.id, {
        request_id: window.crypto.randomUUID(),
        expected_revision: requirementBaseline.revision,
        requirement_ids: ids,
      }))
    } catch (requestError) {
      console.error('Unable to confirm requirement baseline.', requestError)
      setBaselineError(requestError instanceof ApiError && requestError.status === 409
        ? 'The baseline changed concurrently. Reload it and try again.'
        : 'We could not confirm the requirement baseline. Please try again.')
      setBaselineRetryCount((count) => count + 1)
    } finally {
      setBaselineSubmitting(false)
    }
  }

  const handleReviseBlueprint = async () => {
    if (!projectId || !blueprint || blueprint.status !== 'approved') return
    setBlueprintError(null)
    setBlueprintSubmitting(true)
    try {
      const revised = await reviseBlueprint(projectId)
      setBlueprint(revised)
      setBlueprintDraftForm(revised.blueprint_json)
      setEditingBlueprint(true)
    } catch (requestError) {
      console.error('Unable to create blueprint revision.', requestError)
      setBlueprintError('We could not create a revision right now. Please try again.')
    } finally {
      setBlueprintSubmitting(false)
    }
  }

  const handleSaveBlueprintDraft = async (e: FormEvent) => {
    e.preventDefault()
    if (!projectId || !blueprint || blueprint.status !== 'draft' || !blueprintDraftForm) return
    setBlueprintError(null)
    setBlueprintSubmitting(true)
    try {
      const updated = await updateBlueprint(projectId, blueprint.id, blueprintDraftForm)
      setBlueprint(updated)
      setEditingBlueprint(false)
    } catch (requestError) {
      console.error('Unable to update blueprint draft.', requestError)
      setBlueprintError('We could not save these blueprint changes. Please try again.')
    } finally {
      setBlueprintSubmitting(false)
    }
  }

  const handleApproveBlueprint = async () => {
    if (!projectId || !blueprint || blueprint.status !== 'draft') return
    setBlueprintError(null)
    setBlueprintSubmitting(true)
    try {
      setBlueprint(await approveBlueprint(projectId, blueprint.id))
      setEditingBlueprint(false)
    } catch (requestError) {
      console.error('Unable to approve blueprint.', requestError)
      setBlueprintError('We could not approve this blueprint right now. Please try again.')
    } finally {
      setBlueprintSubmitting(false)
    }
  }

  const handleMaterializeBlueprint = async () => {
    if (!projectId || !blueprint || blueprint.status !== 'approved') return
    setBlueprintError(null)
    setBlueprintSubmitting(true)
    try {
      const result = await materializeBlueprint(projectId)
      setMaterialization(result)
      setProject(await getProject(projectId))
    } catch (requestError) {
      console.error('Unable to prepare project.', requestError)
      setBlueprintError('We could not prepare this project right now. Please try again.')
    } finally {
      setBlueprintSubmitting(false)
    }
  }

  const handleDatasetUpload = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    if (!file || !projectId) return
    setDatasetError(null)
    setDatasetSubmitting(true)
    try {
      const dataset = await uploadDataset(projectId, file)
      setDatasets((current) => [dataset, ...current])
      event.target.value = ''
    } catch (requestError) {
      console.error('Unable to upload project dataset.', requestError)
      setDatasetError('We could not upload this dataset. Please try again.')
    } finally {
      setDatasetSubmitting(false)
    }
  }

  const handleDatasetDelete = async (datasetId: string) => {
    if (!projectId) return
    setDatasetError(null)
    try {
      await deleteDataset(projectId, datasetId)
      setDatasets((current) => current.filter((dataset) => dataset.id !== datasetId))
    } catch (requestError) {
      console.error('Unable to delete project dataset.', requestError)
      setDatasetError('We could not delete this dataset. Please try again.')
    }
  }

  const handleDatasetDownload = async (datasetId: string) => {
    if (!projectId) return
    setDatasetError(null)
    try {
      const { url } = await getDatasetDownloadUrl(projectId, datasetId)
      window.open(url, '_blank', 'noopener,noreferrer')
    } catch (requestError) {
      console.error('Unable to open project dataset.', requestError)
      setDatasetError('We could not open this dataset. Please try again.')
    }
  }

  const handleDatasetAssessment = async () => {
    if (!projectId) return
    setDatasetAssessmentLoading(true)
    setDatasetAssessmentError(null)
    try {
      setDatasetAssessment(await assessDatasets(projectId))
    } catch (requestError) {
      console.error('Unable to assess project datasets.', requestError)
      setDatasetAssessmentError(
        requestError instanceof ApiError
          ? requestError.detail || 'We could not assess these datasets.'
          : 'We could not assess these datasets.',
      )
    } finally {
      setDatasetAssessmentLoading(false)
    }
  }

  const handlePublish = async () => {
    if (!projectId || !project || !blueprint || !canPublishProject(project.status, blueprint.status, project.materialized, Boolean(materialization))) return
    setError(null)
    setPublishing(true)
    try {
      setProject(await publishProject(projectId))
    } catch (requestError) {
      console.error('Unable to publish project.', requestError)
      setError('We could not publish this project right now. Please try again.')
    } finally {
      setPublishing(false)
    }
  }

  const updateField = (field: keyof ProjectInput, value: string) => {
    setForm((current) => current ? { ...current, [field]: value } : current)
  }

  const handleUpdate = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!projectId || !form) return
    setError(null)
    setSubmitting(true)
    try {
      const updatedProject = await updateProject(projectId, form)
      setProject(updatedProject)
      setForm(projectInput(updatedProject))
      setEditing(false)
    } catch (requestError) {
      console.error('Unable to update project.', requestError)
      setError('We could not save these project changes. Please try again.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleArchive = async () => {
    if (!projectId) return
    setError(null)
    setSubmitting(true)
    try {
      const archivedProject = await archiveProject(projectId)
      setProject(archivedProject)
      setForm(projectInput(archivedProject))
      setEditing(false)
    } catch (requestError) {
      console.error('Unable to archive project.', requestError)
      setError('We could not archive this project right now. Please try again.')
    } finally {
      setSubmitting(false)
    }
  }

  if (loading) return <BusinessAppShell><main className="business-shell"><div className="business-state-skeleton" aria-label="Loading project"><span /><span /><span /><span /></div></main></BusinessAppShell>
  if (error && !project) return <BusinessAppShell><main className="business-shell"><section className="business-content" aria-labelledby="project-load-error-title"><h1 id="project-load-error-title">Project unavailable</h1><p className="business-error-message" role="alert">{error}</p><Button onClick={() => { setLoading(true); setError(null); setProjectRetryCount((count) => count + 1) }}>Retry</Button></section></main></BusinessAppShell>
  if (!project || !form) return <BusinessAppShell><main className="business-shell"><section className="business-content"><h1>Project not found</h1><p className="business-muted">This project may have been removed or is unavailable to your account.</p></section></main></BusinessAppShell>

  const isPublished = project.status === 'active'
  const isMaterialized = project.materialized || Boolean(materialization)
  const canPublish = Boolean(blueprint && canPublishProject(project.status, blueprint.status, project.materialized, Boolean(materialization)))
  const publishingStatus = isPublished ? 'Published' : canPublish ? 'Ready to publish' : 'Action unavailable'
  const requirementLabels = Object.fromEntries([
    ...(extractionRun?.output?.functional_requirements ?? []),
    ...(extractionRun?.output?.non_functional_requirements ?? []),
  ].map((requirement) => [requirement.requirement_id, requirement.description]))

  return (
    <BusinessAppShell>
      <main className={`business-shell${blueprint ? ' business-shell-blueprint-review' : ''}`}>
      <section className="business-content" aria-labelledby="project-title">
        <Link className="business-back-link" to="/business/projects">Back to projects</Link>
        <div className="business-header">
          <div>
            <div className="auth-eyebrow">Project details</div>
            <h1 id="project-title">{project.name}</h1>
            <p className="business-muted">Created {new Date(project.created_at).toLocaleDateString()}</p>
          </div>
          <div className="project-detail-actions">
            <span className={`project-status project-status-${project.status}`}>{project.status === 'active' ? 'Published' : project.status === 'draft' ? 'Draft' : 'Archived'}</span>
            {profile?.role === 'business' && project.status === 'draft' && <ButtonLink variant="outline" to={`/business/projects/${project.id}/intake`}>Edit business intake</ButtonLink>}
            {project.status !== 'archived' && <Button variant="outline" onClick={() => setEditing((current) => !current)}>{editing ? 'Cancel edit' : 'Edit'}</Button>}
            {project.status !== 'archived' && <Button variant="destructive" onClick={() => void handleArchive()} disabled={submitting}>Archive</Button>}
          </div>
        </div>
        {error && <p className="auth-error" role="alert">{error}</p>}
        {profile?.role === 'business' && (
          <nav className="biz-v2-detail-jumpbar" aria-label="Project workflow stages">
            <a href="#brief">1. Brief</a>
            <a href="#extraction">2. Extraction</a>
            <a href="#analysis">3. Analysis</a>
            <a href="#client-chat">4. Client Agent</a>
            <a href="#planning">5. Planning</a>
            <a href="#blueprint">6. Blueprint</a>
            <a href="#datasets">7. Datasets</a>
          </nav>
        )}
        {profile?.role !== 'business' && <section className="business-workflow-section" aria-labelledby="workflow-title">
          <h2 id="workflow-title">Project workflow</h2>
          <ol className="business-workflow">
            <li className="business-workflow-complete"><span>1</span><div><strong>Project information</strong><small>Ready</small></div></li>
            <li className={datasets.some((dataset) => dataset.status === 'ready') ? 'business-workflow-complete' : ''}><span>2</span><div><strong>Dataset</strong><small>{datasetsLoading ? 'Loading' : datasets.some((dataset) => dataset.status === 'ready') ? 'Ready' : 'Add data'}</small></div></li>
            <li className={blueprint ? 'business-workflow-complete' : ''}><span>3</span><div><strong>Blueprint</strong><small>{blueprintLoading ? 'Loading' : blueprint ? blueprint.status === 'approved' ? 'Approved' : 'Draft' : 'Not started'}</small></div></li>
            <li className={blueprint?.status === 'approved' ? 'business-workflow-complete' : ''}><span>4</span><div><strong>Approval</strong><small>{blueprint?.status === 'approved' ? 'Approved' : blueprint ? 'Review needed' : 'Waiting'}</small></div></li>
            <li className={isMaterialized ? 'business-workflow-complete' : ''}><span>5</span><div><strong>Preparation</strong><small>{isMaterialized ? 'Ready' : blueprint?.status === 'approved' ? 'Not ready' : 'Waiting'}</small></div></li>
            <li className={isPublished ? 'business-workflow-complete' : ''}><span>6</span><div><strong>Publishing</strong><small>{publishingStatus}</small></div></li>
          </ol>
        </section>}
        <section id="brief" className="project-information-section" aria-labelledby="project-information-title">
          <div className="business-section-heading">
            <div className="auth-eyebrow">Project brief</div>
            <h2 id="project-information-title">Project information</h2>
          </div>
        {editing ? (
          <form className="project-form" onSubmit={handleUpdate}>
            <label>Project name<input value={form.name} onChange={(event) => updateField('name', event.target.value)} required /></label>
            <label>Business problem<textarea value={form.business_problem} onChange={(event) => updateField('business_problem', event.target.value)} required /></label>
            <label>Work requirements<textarea value={form.work_requirements} onChange={(event) => updateField('work_requirements', event.target.value)} required /></label>
            <label>Desired outcome<textarea value={form.desired_outcome} onChange={(event) => updateField('desired_outcome', event.target.value)} required /></label>
            <Button type="submit" disabled={submitting}>{submitting ? 'Saving...' : 'Save changes'}</Button>
          </form>
        ) : (
          <dl className="project-details">
            <div><dt>Business problem</dt><dd>{project.business_problem}</dd></div>
            <div><dt>Work requirements</dt><dd>{project.work_requirements}</dd></div>
            <div><dt>Desired outcome</dt><dd>{project.desired_outcome}</dd></div>
          </dl>
        )}
        </section>
        {profile?.role === 'business' && (
          <section id="extraction" className="dataset-section" aria-labelledby="requirement-extraction-title">
            <div className="dataset-header">
              <div>
                <div className="auth-eyebrow">AI requirement extraction</div>
                <h2 id="requirement-extraction-title">Extracted requirements</h2>
                <p className="business-muted">Results are linked to an immutable client submission version and do not replace your original submission.</p>
              </div>
              {extractionTarget && !extractionLoading && (
                <Button
                  onClick={() => void handleRequirementExtraction(Boolean(extractionRun))}
                  disabled={extractionSubmitting || extractionRun?.extraction_status === 'processing'}
                >
                  {extractionSubmitting
                    ? 'Extracting...'
                    : extractionRun?.extraction_status === 'completed'
                      ? 'Run new extraction'
                      : extractionRun?.extraction_status === 'failed'
                        ? 'Retry extraction'
                        : extractionRun?.extraction_status === 'processing'
                          ? 'Extraction in progress'
                          : 'Extract requirements'}
                </Button>
              )}
            </div>
            {extractionLoading && <div className="business-section-skeleton" aria-label="Loading requirement extraction"><span /><span /></div>}
            {!extractionLoading && extractionError && (
              <div className="business-error-state" role="alert">
                <p>{extractionError}</p>
                <Button
                  variant="outline"
                  onClick={() => {
                    setExtractionLoadedProjectId(null)
                    setExtractionError(null)
                    setExtractionRetryCount((count) => count + 1)
                  }}
                >
                  Retry
                </Button>
              </div>
            )}
            {!extractionLoading && !extractionError && !extractionTarget && (
              <div className="business-section-empty">
                <h3>No submitted client version</h3>
                <p>Submit the business intake before extracting requirements.</p>
              </div>
            )}
            {!extractionLoading && extractionTarget && extractionRun && (
              <div className="requirement-extraction-results">
                <p className="business-muted">
                  Submission version {extractionTarget.version} · Status: {extractionRun.extraction_status}
                  {extractionRun.provider && extractionRun.model ? ` · ${extractionRun.provider} / ${extractionRun.model}` : ''}
                </p>
                {extractionRun.error_message && <p className="auth-error" role="alert">{extractionRun.error_message}</p>}
                {extractionRun.warnings.length > 0 && (
                  <div className="business-error-state" role="status">
                    <strong>Extraction warnings</strong>
                    <ul>{extractionRun.warnings.map((warning, index) => <li key={`${index}-${warning}`}>{warning}</li>)}</ul>
                  </div>
                )}
                {extractionRun.output && (
                  <>
                    <h3>Business problem</h3>
                    {[
                      extractionRun.output.business_problem.main_problem,
                      extractionRun.output.business_problem.current_situation,
                      ...extractionRun.output.business_problem.challenges,
                      extractionRun.output.business_problem.intended_outcome,
                    ].filter((item): item is ExtractedItem => item !== null).map((item) => (
                      <ExtractionItemCard key={item.item_id} item={item} />
                    ))}
                    <h3>Business objectives</h3>
                    {Object.values(extractionRun.output.business_objectives).flat().map((item) => (
                      <ExtractionItemCard key={item.item_id} item={item} />
                    ))}
                    <h3>Functional requirements</h3>
                    {extractionRun.output.functional_requirements.length > 0
                      ? extractionRun.output.functional_requirements.map((item) => (
                        <ExtractionItemCard key={item.requirement_id} item={item} />
                      ))
                      : <p className="business-muted">No functional requirements were extracted.</p>}
                    <h3>Non-functional requirements</h3>
                    {extractionRun.output.non_functional_requirements.length > 0
                      ? extractionRun.output.non_functional_requirements.map((item) => (
                        <ExtractionItemCard key={item.requirement_id} item={item} />
                      ))
                      : <p className="business-muted">No non-functional requirements were extracted.</p>}
                    {extractionRun.output.constraints.length > 0 && (
                      <>
                        <h3>Constraints</h3>
                        {extractionRun.output.constraints.map((item) => <ExtractionItemCard key={item.item_id} item={item} />)}
                      </>
                    )}
                    {extractionRun.output.stakeholders.length > 0 && (
                      <>
                        <h3>Stakeholders and users</h3>
                        {extractionRun.output.stakeholders.map((item) => <ExtractionItemCard key={item.item_id} item={item} />)}
                      </>
                    )}
                    {extractionRun.output.dependencies.length > 0 && (
                      <>
                        <h3>Dependencies</h3>
                        {extractionRun.output.dependencies.map((item) => (
                          <ExtractionItemCard
                            key={item.item_id}
                            item={item}
                            detail={`${item.source_entity} ${item.relationship} ${item.target_entity}`}
                          />
                        ))}
                      </>
                    )}
                    {extractionRun.output.ambiguous_statements.length > 0 && (
                      <>
                        <h3>Needs analysis</h3>
                        {extractionRun.output.ambiguous_statements.map((item) => <ExtractionItemCard key={item.item_id} item={item} />)}
                      </>
                    )}
                  </>
                )}
              </div>
            )}
          </section>
        )}
        {profile?.role === 'business' && extractionTarget?.projectId === projectId && extractionRun?.extraction_status === 'completed' && (
          <section className="dataset-section" aria-labelledby="requirement-baseline-title">
            <div className="dataset-header">
              <div>
                <div className="auth-eyebrow">Phase A</div>
                <h2 id="requirement-baseline-title">Requirement baseline</h2>
                <p className="business-muted">
                  AI proposals remain separate until you explicitly confirm or change them.
                </p>
              </div>
              {requirementBaseline && (
                <Button
                  onClick={() => void handleBaselineConfirm()}
                  disabled={baselineSubmitting || baselineLoading || requirementBaseline.status === 'confirmed'}
                >
                  {requirementBaseline.status === 'confirmed' ? 'Baseline confirmed' : 'Confirm proposed requirements'}
                </Button>
              )}
            </div>
            {baselineError && <div className="business-error-state" role="alert"><p>{baselineError}</p></div>}
            {baselineLoading && <div className="business-section-skeleton" aria-label="Loading requirement baseline"><span /><span /></div>}
            {requirementBaseline && !baselineLoading && (
              <>
                <p className="business-muted">
                  Version {requirementBaseline.baseline_version} · Revision {requirementBaseline.revision} · Status: {requirementBaseline.status}
                </p>
                <div className="requirement-extraction-results">
                  {requirementBaseline.items.map((item) => (
                    <article className="extraction-item" key={item.id}>
                      <div className="extraction-item-heading">
                        <strong>{item.description}</strong>
                        <span className="business-muted">{item.state.replace('_', ' ')}</span>
                      </div>
                      <p className="business-muted">{item.category} · {item.requirement_id}</p>
                      {item.clarification_notes.length > 0 && (
                        <p className="business-muted">Clarifications: {item.clarification_notes.length}</p>
                      )}
                      {item.state !== 'removed' && item.state !== 'rejected' && (
                        <div className="planning-actions">
                          <Button
                            variant="outline"
                            disabled={baselineSubmitting}
                            onClick={() => void handleBaselineChange('correct', item.requirement_id)}
                          >
                            Correct
                          </Button>
                          <Button
                            variant="outline"
                            disabled={baselineSubmitting}
                            onClick={() => void handleBaselineChange('clarify', item.requirement_id)}
                          >
                            Clarify
                          </Button>
                          <Button
                            variant="outline"
                            disabled={baselineSubmitting}
                            onClick={() => void handleBaselineChange('reject', item.requirement_id)}
                          >
                            Reject
                          </Button>
                          <Button
                            variant="outline"
                            disabled={baselineSubmitting}
                            onClick={() => void handleBaselineChange('remove', item.requirement_id)}
                          >
                            Remove
                          </Button>
                        </div>
                      )}
                    </article>
                  ))}
                </div>
                <div className="planning-actions">
                  <input
                    aria-label="New requirement description"
                    value={baselineAddText}
                    onChange={(event) => setBaselineAddText(event.target.value)}
                    placeholder="Add a client requirement"
                  />
                  <Button
                    variant="outline"
                    disabled={baselineSubmitting || !baselineAddText.trim()}
                    onClick={() => void handleBaselineChange('add')}
                  >
                    Add requirement
                  </Button>
                </div>
              </>
            )}
          </section>
        )}
        {profile?.role === 'business' && extractionTarget?.projectId === projectId && extractionRun?.extraction_status === 'completed' && (
          <section id="analysis" className="dataset-section" aria-labelledby="requirement-analysis-title">
            <div className="dataset-header">
              <div>
                <div className="auth-eyebrow">AI requirement analysis</div>
                <h2 id="requirement-analysis-title">Clarifications and analysis</h2>
                <p className="business-muted">Analysis cites the submitted version and keeps your answers separate from the original requirements.</p>
              </div>
              <Button onClick={() => void handleRequirementAnalysis()} disabled={analysisSubmitting || analysisLoading || analysisHistory[0]?.analysis_status === 'processing'}>
                {analysisSubmitting ? 'Analysing...' : analysisHistory.length ? 'Reanalyse requirements' : 'Analyse requirements'}
              </Button>
            </div>
            {analysisError && <div className="business-error-state" role="alert"><p>{analysisError}</p><Button variant="outline" onClick={() => {
              setAnalysisError(null)
              setAnalysisRetryCount((count) => count + 1)
            }}>Retry</Button></div>}
            {(analysisLoading || analysisHistory[0]?.analysis_status === 'processing') && <div className="business-section-skeleton" aria-label="Loading requirement analysis"><span /><span /></div>}
            {!analysisLoading && !analysisError && analysisHistory.length === 0 && (
              <div className="business-section-empty"><h3>Requirements are ready to analyse</h3><p>Review the identified issues and answer any follow-up questions.</p></div>
            )}
            {analysisHistory[0] && analysisLoadedExtractionId === extractionRun.id && (
              <>
                <p className="business-muted">
                  Latest analysis · {analysisHistory[0].analysis_status} · {analysisHistory[0].analysis_mode}
                  {analysisHistory[0].provider && analysisHistory[0].model ? ` · ${analysisHistory[0].provider} / ${analysisHistory[0].model}` : ''}
                </p>
                {analysisHistory[0].error_message && <p className="auth-error" role="alert">{analysisHistory[0].error_message}</p>}
                {analysisHistory[0].analysis_status === 'completed' && (
                  <>
                    <AnalysisCounts findings={analysisHistory[0].findings} />
                    {analysisHistory[0].findings.length === 0
                      ? <p className="business-muted">No clarification issues were identified in the supplied evidence.</p>
                      : analysisHistory[0].findings.map((finding) => (
                        <AnalysisFindingCard
                          key={finding.id}
                          finding={finding}
                          requirementLabels={requirementLabels}
                          submittingId={answerSubmittingId}
                          answerError={answerError}
                          onSubmit={(question, answer) => void handleClarificationResponse(question, answer)}
                        />
                      ))}
                  </>
                )}
              </>
            )}
            {analysisHistory.length > 1 && (
              <div className="analysis-history">
                <h3>Analysis history</h3>
                {analysisHistory.slice(1).map((run) => (
                  <details key={run.id}>
                    <summary>{new Date(run.created_at).toLocaleString()} · {run.analysis_mode} · {run.analysis_status} · {run.findings.length} findings</summary>
                    {run.findings.map((finding) => (
                      <AnalysisFindingCard
                        key={finding.id}
                        finding={finding}
                        requirementLabels={requirementLabels}
                        submittingId={answerSubmittingId}
                        answerError={answerError}
                        onSubmit={(question, answer) => void handleClarificationResponse(question, answer)}
                      />
                    ))}
                  </details>
                ))}
              </div>
            )}
          </section>
        )}
        {profile?.role === 'business' && projectId && (
          <div id="client-chat">
            <ClientChatSection
              projectId={projectId}
              submissionId={clientChatSubmissionId}
              submissionLoading={extractionLoading}
              submissionError={extractionError}
              onRetrySubmission={() => setExtractionRetryCount((count) => count + 1)}
            />
          </div>
        )}
        {profile?.role === 'business' && projectId && (
          <div id="planning">
            <ProjectPlanningSection
              projectId={projectId}
              source={extractionTarget && extractionRun?.extraction_status === 'completed'
                ? {
                    submissionId: extractionTarget.submissionId,
                    versionId: extractionTarget.versionId,
                    extractionRunId: extractionRun.id,
                  }
                : null}
              analyses={analysisLoadedExtractionId === extractionRun?.id ? analysisHistory : []}
              analysesLoading={
                extractionLoading
                || analysisLoading
                || (extractionRun?.extraction_status === 'completed'
                  && analysisLoadedExtractionId !== extractionRun.id)
              }
            />
          </div>
        )}
        {profile?.role === 'business' && projectId && (
          <div id="blueprint">
            <ProjectBlueprintSection projectId={projectId} />
          </div>
        )}
        <section id="datasets" className="dataset-section" aria-labelledby="datasets-title">
          <div className="dataset-header">
            <div>
              <div className="auth-eyebrow">Project files</div>
              <h2 id="datasets-title">Datasets</h2>
              <p className="business-muted">Upload a CSV to keep the project data available for later analysis.</p>
            </div>
            <label className="dataset-upload-button ui-primary-button">
              {datasetSubmitting ? 'Uploading...' : 'Upload CSV'}
              <input type="file" accept=".csv,text/csv" onChange={(event) => void handleDatasetUpload(event)} disabled={datasetSubmitting} />
            </label>
            {profile?.role === 'business' && (
              <Button
                variant="outline"
                onClick={() => void handleDatasetAssessment()}
                disabled={datasetAssessmentLoading || datasets.length === 0}
              >
                {datasetAssessmentLoading ? 'Assessing...' : datasetAssessment ? 'Refresh assessment' : 'Assess feasibility'}
              </Button>
            )}
          </div>
          {datasetError && <div className="business-error-state" role="alert"><p>{datasetError}</p><Button variant="outline" onClick={() => { setDatasetsLoading(true); setDatasetError(null); setDatasetRetryCount((count) => count + 1) }}>Retry</Button></div>}
          {datasetsLoading && <div className="business-section-skeleton" aria-label="Loading datasets"><span /><span /></div>}
          {!datasetsLoading && !datasetError && datasets.length === 0 && <div className="business-section-empty"><h3>No datasets yet</h3><p>Upload a CSV when you are ready to add project data.</p></div>}
          {!datasetsLoading && !datasetError && <div className="dataset-list">
            {datasets.map((dataset) => (
              <article className="dataset-card" key={dataset.id}>
                <div>
                  <h3>{dataset.file_name}</h3>
                  <p className="business-muted">{dataset.status === 'ready' ? 'Ready' : dataset.status === 'pending' ? 'Preparing' : dataset.status === 'failed' ? 'Needs attention' : 'Archived'} · {dataset.row_count ?? 0} rows · {dataset.column_count ?? 0} columns · {dataset.file_size ? `${Math.ceil(dataset.file_size / 1024)} KB` : 'size unavailable'}</p>
                  {dataset.schema_metadata.columns && <p className="business-muted">Columns: {dataset.schema_metadata.columns.map((column) => `${column.name} (${column.inferred_type})`).join(', ')}</p>}
                </div>
                <div className="project-card-actions">
                  <Button variant="outline" onClick={() => void handleDatasetDownload(dataset.id)}>Open</Button>
                  <Button variant="destructive" onClick={() => void handleDatasetDelete(dataset.id)}>Delete</Button>
                </div>
              </article>
            ))}
          </div>}
          {datasetAssessmentError && (
            <div className="business-error-state" role="alert">
              <p>{datasetAssessmentError}</p>
            </div>
          )}
          {datasetAssessment && (
            <div className="dataset-analysis">
              <article className="dataset-card">
                <div className="auth-eyebrow">Feasibility assessment</div>
                <h3>{datasetAssessment.dataset_suitability}</h3>
                <p className="business-muted">
                  {datasetAssessment.requirement_coverage.Supported ?? 0} supported ·{' '}
                  {datasetAssessment.requirement_coverage['Partially supported'] ?? 0} partially supported ·{' '}
                  {datasetAssessment.requirement_coverage.Unsupported ?? 0} unsupported
                </p>
              </article>
              {datasetAssessment.data_quality_limitations.length > 0 && (
                <article className="dataset-card">
                  <h3>Data quality limitations</h3>
                  <ul>{datasetAssessment.data_quality_limitations.map((item) => <li key={item}>{item}</li>)}</ul>
                </article>
              )}
              {datasetAssessment.mapping.length > 0 && (
                <article className="dataset-card">
                  <h3>Requirement-to-dataset mapping</h3>
                  {datasetAssessment.mapping.map((item) => (
                    <details key={item.requirement_id}>
                      <summary>
                        {item.requirement_id}: {item.suitability_status}
                      </summary>
                      <p><strong>Requirement:</strong> {item.requirement_description}</p>
                      <p><strong>Available evidence:</strong> {item.available_columns.join(', ') || 'No matching columns'}</p>
                      <p>{item.explanation}</p>
                      {item.supporting_evidence.length > 0 && (
                        <p><strong>Supporting evidence:</strong> {item.supporting_evidence.join('; ')}</p>
                      )}
                      {item.missing_information.length > 0 && (
                        <p><strong>Missing:</strong> {item.missing_information.join('; ')}</p>
                      )}
                      {item.data_quality_concerns.length > 0 && (
                        <p><strong>Quality concerns:</strong> {item.data_quality_concerns.join('; ')}</p>
                      )}
                    </details>
                  ))}
                </article>
              )}
              {datasetAssessment.recommendations.length > 0 && (
                <article className="dataset-card">
                  <h3>Recommended client actions</h3>
                  <ul>{datasetAssessment.recommendations.map((item) => <li key={item}>{item}</li>)}</ul>
                </article>
              )}
              {datasetAssessment.unresolved_questions.length > 0 && (
                <article className="dataset-card">
                  <h3>Unresolved questions</h3>
                  <ul>{datasetAssessment.unresolved_questions.map((item) => <li key={item}>{item}</li>)}</ul>
                </article>
              )}
            </div>
          )}
        </section>
        {profile?.role !== 'business' && <section className="blueprint-section" aria-labelledby="blueprint-title">
          <div className="blueprint-header">
            <div>
              <div className="auth-eyebrow">AI project understanding</div>
              <h2 id="blueprint-title">Project blueprint</h2>
              <p className="business-muted">SkillUp proposes a structured draft from your workplace context and dataset metadata.</p>
            </div>
            {!blueprintLoading && (!blueprint || blueprint.status === 'draft') && <Button onClick={() => void handleGenerateBlueprint()} disabled={blueprintSubmitting}>{blueprintSubmitting ? 'Generating...' : blueprint ? 'Regenerate draft' : 'Generate blueprint'}</Button>}
          </div>
          {blueprintError && <div className="business-error-state" role="alert"><p>{blueprintError}</p><Button variant="outline" onClick={() => { setBlueprintLoading(true); setBlueprintError(null); setBlueprintRetryCount((count) => count + 1) }}>Retry</Button></div>}
          {blueprintLoading && <div className="business-section-skeleton" aria-label="Loading blueprint"><span /><span /><span /></div>}
            {!blueprintLoading && !blueprint && !blueprintError && <div className="business-section-empty"><h3>No blueprint yet</h3><p>Upload a ready dataset, then generate a blueprint for review.</p></div>}
          {blueprint && (
            <BlueprintReview
              blueprint={blueprint}
              projectOutcome={project.desired_outcome}
              projectStatus={project.status}
              materialized={project.materialized || Boolean(materialization)}
              onApprove={() => void handleApproveBlueprint()}
              onMaterialize={() => void handleMaterializeBlueprint()}
              onPublish={() => void handlePublish()}
              onRevise={() => void handleReviseBlueprint()}
              editingDraft={editingBlueprint}
              draftForm={blueprintDraftForm}
              onToggleEdit={() => {
                setEditingBlueprint((current) => {
                  const next = !current
                  if (next && blueprint && blueprint.status === 'draft') {
                    setBlueprintDraftForm(blueprint.blueprint_json)
                  }
                  return next
                })
              }}
              onDraftFormChange={setBlueprintDraftForm}
              onSaveDraft={(e) => void handleSaveBlueprintDraft(e)}
              materialization={materialization}
              approving={blueprintSubmitting}
              publishing={publishing}
            />
          )}
        </section>}
      </section>
      </main>
    </BusinessAppShell>
  )
}

function ExtractionItemCard({ item, detail }: { item: ExtractedItem; detail?: string }) {
  return (
    <article className="dataset-card">
      <div>
        <h4>{item.description}</h4>
        {detail && <p className="business-muted">{detail}</p>}
        <p className="business-muted">
          {item.category} · {item.provenance.replaceAll('_', ' ')} · {item.extraction_status.replaceAll('_', ' ')}
          {item.priority ? ` · Priority: ${item.priority}` : ''}
        </p>
        <blockquote>{item.evidence_text}</blockquote>
        <small className="business-muted">Source: {item.source_reference}</small>
      </div>
    </article>
  )
}

function AnalysisCounts({ findings }: { findings: RequirementAnalysisFinding[] }) {
  const severities = ['critical', 'high', 'medium', 'low'] as const
  const categories = [
    'missing_information',
    'ambiguity',
    'conflict',
    'incomplete_acceptance_criteria',
    'unclear_dependency',
  ] as const
  return (
    <div className="analysis-counts" aria-label="Finding counts">
      <p><strong>By severity:</strong> {severities.map((severity) => (
        <span key={severity}> {severity} {findings.filter((item) => item.severity === severity).length} ·</span>
      ))}</p>
      <p><strong>By category:</strong> {categories.map((category) => (
        <span key={category}> {category.replaceAll('_', ' ')} {findings.filter((item) => item.category === category).length} ·</span>
      ))}</p>
    </div>
  )
}

function AnalysisFindingCard({
  finding,
  requirementLabels,
  submittingId,
  answerError,
  onSubmit,
}: {
  finding: RequirementAnalysisFinding
  requirementLabels: Record<string, string>
  submittingId: string | null
  answerError: string | null
  onSubmit: (question: ClarificationQuestion, responseText: string) => void
}) {
  const [answer, setAnswer] = useState('')
  const question = finding.question
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (question && answer.trim()) onSubmit(question, answer.trim())
  }
  return (
    <article className="dataset-card analysis-finding-card">
      <div>
        <h3>{finding.category.replaceAll('_', ' ')} · {finding.severity} · AI-inferred analysis</h3>
        <p>{finding.description}</p>
        <p className="business-muted">Status: {finding.analysis_status.replaceAll('_', ' ')}</p>
        {finding.related_requirement_ids.length > 0 && (
          <div className="business-muted">
            <strong>Related requirements:</strong>
            <ul>{finding.related_requirement_ids.map((id) => (
              <li key={id}>{id}{requirementLabels[id] ? ` · ${requirementLabels[id]}` : ''}</li>
            ))}</ul>
          </div>
        )}
        <p><strong>Why this matters:</strong> {finding.why_clarification_is_necessary}</p>
        <h4>Supporting evidence</h4>
        {finding.supporting_evidence.map((evidence, index) => (
          <blockquote key={`${evidence.source_reference}-${index}`}>
            {evidence.quote}
            <small className="business-muted"> · {evidence.provenance.replaceAll('_', ' ')} · {evidence.source_reference}</small>
          </blockquote>
        ))}
        {question && (
          <div className="clarification-question">
            <h4>Question for you</h4>
            <p>{question.question}</p>
            <p className="business-muted">{question.why_needed}</p>
            {question.status === 'awaiting_answer' && (
              <form className="project-form" onSubmit={submit}>
                {question.suggested_answer_options.length > 0 && (
                  <label>
                    Suggested options (optional)
                    <select value="" onChange={(event) => {
                      if (event.target.value) setAnswer(event.target.value)
                    }}>
                      <option value="">Choose an option or write your own answer</option>
                      {question.suggested_answer_options.map((option) => <option key={option}>{option}</option>)}
                    </select>
                  </label>
                )}
                <label>
                  Your answer
                  <textarea value={answer} onChange={(event) => setAnswer(event.target.value)} required maxLength={12_000} />
                </label>
                <Button type="submit" disabled={submittingId === question.id || !answer.trim()}>
                  {submittingId === question.id ? 'Saving answer...' : 'Submit answer'}
                </Button>
              </form>
            )}
          </div>
        )}
        {finding.responses.length > 0 && (
          <div className="clarification-responses">
            <h4>Previously submitted answers</h4>
            {finding.responses.map((response) => (
              <blockquote key={response.id}>
                {response.response_text}
                <small className="business-muted"> · Submitted {new Date(response.created_at).toLocaleString()}</small>
              </blockquote>
            ))}
          </div>
        )}
        {answerError && question?.status === 'awaiting_answer' && <p className="auth-error" role="alert">{answerError}</p>}
      </div>
    </article>
  )
}

function BlueprintDraftEditor({
  draft,
  onChange,
  onSave,
  onCancel,
  submitting,
}: {
  draft: ProjectBlueprint
  onChange: (updated: ProjectBlueprint) => void
  onSave: (e: FormEvent<HTMLFormElement>) => void
  onCancel: () => void
  submitting: boolean
}) {
  const updateField = <K extends keyof ProjectBlueprint>(key: K, value: ProjectBlueprint[K]) => {
    onChange({ ...draft, [key]: value })
  }

  const updateModule = (index: number, field: string, value: string) => {
    const newModules = [...draft.modules]
    newModules[index] = { ...newModules[index], [field]: value }
    onChange({ ...draft, modules: newModules })
  }

  const updateTask = (index: number, field: string, value: string) => {
    const newTasks = [...draft.tasks]
    newTasks[index] = { ...newTasks[index], [field]: value }
    onChange({ ...draft, tasks: newTasks })
  }

  return (
    <form className="project-form" onSubmit={onSave}>
      <label>
        Project summary
        <textarea
          value={draft.project_summary}
          onChange={(event) => updateField('project_summary', event.target.value)}
          required
        />
      </label>
      <label>
        Workplace goal
        <textarea
          value={draft.workplace_goal}
          onChange={(event) => updateField('workplace_goal', event.target.value)}
          required
        />
      </label>

      <h3>Work areas</h3>
      {draft.modules.map((module, idx) => (
        <fieldset key={idx} style={{ border: '1px solid var(--border, #333)', borderRadius: 8, padding: 12, marginBottom: 12 }}>
          <legend style={{ padding: '0 8px' }}>Work Area #{idx + 1}</legend>
          <label>
            Name
            <input
              value={module.name}
              onChange={(event) => updateModule(idx, 'name', event.target.value)}
              required
            />
          </label>
          <label>
            Description
            <textarea
              value={module.description}
              onChange={(event) => updateModule(idx, 'description', event.target.value)}
              required
            />
          </label>
          <label>
            How it will be done (rationale)
            <textarea
              value={module.rationale}
              onChange={(event) => updateModule(idx, 'rationale', event.target.value)}
              required
            />
          </label>
        </fieldset>
      ))}

      <h3>Assignments</h3>
      {draft.tasks.map((task, idx) => (
        <fieldset key={idx} style={{ border: '1px solid var(--border, #333)', borderRadius: 8, padding: 12, marginBottom: 12 }}>
          <legend style={{ padding: '0 8px' }}>Task #{idx + 1}: {task.title}</legend>
          <label>
            Title
            <input
              value={task.title}
              onChange={(event) => updateTask(idx, 'title', event.target.value)}
              required
            />
          </label>
          <label>
            Related Work Area
            <select
              value={task.related_module}
              onChange={(event) => updateTask(idx, 'related_module', event.target.value)}
              required
            >
              {draft.modules.map((m) => (
                <option key={m.name} value={m.name}>{m.name}</option>
              ))}
            </select>
          </label>
          <label>
            Workplace context
            <textarea
              value={task.workplace_context}
              onChange={(event) => updateTask(idx, 'workplace_context', event.target.value)}
              required
            />
          </label>
          <label>
            Instruction
            <textarea
              value={task.instruction}
              onChange={(event) => updateTask(idx, 'instruction', event.target.value)}
              required
            />
          </label>
          <label>
            Expected outcome
            <textarea
              value={task.expected_outcome}
              onChange={(event) => updateTask(idx, 'expected_outcome', event.target.value)}
              required
            />
          </label>
        </fieldset>
      ))}

      <div className="project-card-actions">
        <Button type="submit" disabled={submitting}>
          {submitting ? 'Saving draft...' : 'Save draft changes'}
        </Button>
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancel edit
        </Button>
      </div>
    </form>
  )
}

function BlueprintReview({
  blueprint,
  projectOutcome,
  projectStatus,
  materialized,
  onApprove,
  onMaterialize,
  onPublish,
  onRevise,
  editingDraft,
  draftForm,
  onToggleEdit,
  onDraftFormChange,
  onSaveDraft,
  materialization,
  approving,
  publishing,
}: {
  blueprint: BlueprintRecord
  projectOutcome: string | null
  projectStatus: Project['status']
  materialized: boolean
  onApprove: () => void
  onMaterialize: () => void
  onPublish: () => void
  onRevise: () => void
  editingDraft: boolean
  draftForm: ProjectBlueprint | null
  onToggleEdit: () => void
  onDraftFormChange: (draft: ProjectBlueprint) => void
  onSaveDraft: (e: FormEvent<HTMLFormElement>) => void
  materialization: MaterializationResult | null
  approving: boolean
  publishing: boolean
}) {
  const content = blueprint.blueprint_json
  const assignmentGroups = content.modules.map((module, index) => ({
    module,
    index,
    tasks: content.tasks.filter((task) => task.related_module.trim().toLocaleLowerCase() === module.name.trim().toLocaleLowerCase()),
  }))
  const assignedTaskKeys = new Set(assignmentGroups.flatMap(({ tasks }) => tasks.map((task) => task.task_key)))
  const unassignedTasks = content.tasks.filter((task) => !assignedTaskKeys.has(task.task_key))
  const ordinal = (index: number) => String(index + 1).padStart(2, '0')
  return (
    <div className="blueprint-review">
      <div className="blueprint-status-row">
        <span className={`project-status project-status-${blueprint.status}`}>{blueprint.status} · version {blueprint.version}</span>
        {blueprint.status === 'draft' && <Button variant="outline" onClick={onToggleEdit} disabled={approving}>{editingDraft ? 'Cancel edit' : 'Edit draft'}</Button>}
        {blueprint.status === 'draft' && !editingDraft && <Button onClick={onApprove} disabled={approving}>{approving ? 'Approving...' : 'Approve blueprint'}</Button>}
        {blueprint.status === 'approved' && <Button variant="outline" onClick={onRevise} disabled={approving}>{approving ? 'Revising...' : 'Revise blueprint'}</Button>}
        {blueprint.status === 'approved' && !materialization && <Button onClick={onMaterialize} disabled={approving}>{approving ? 'Preparing...' : 'Prepare project'}</Button>}
        {projectStatus === 'draft' && blueprint.status === 'approved' && materialized && <Button onClick={onPublish} disabled={publishing}>{publishing ? 'Publishing...' : 'Publish project'}</Button>}
        {projectStatus === 'active' && <span className="business-muted">Published and available to learners</span>}
        {materialization && <span className="business-muted">Materialization ready · version {materialization.blueprint_version}</span>}
      </div>
      {blueprint.status === 'draft' && editingDraft && draftForm ? (
        <BlueprintDraftEditor
          draft={draftForm}
          onChange={onDraftFormChange}
          onSave={onSaveDraft}
          onCancel={onToggleEdit}
          submitting={approving}
        />
      ) : (
        <>
          <article className="blueprint-block"><h3>Project overview</h3><p>{content.project_summary}</p><h3>Business objective</h3><p>{content.workplace_goal}</p></article>
          <section className="blueprint-work-areas" aria-labelledby="proposed-work-areas-title">
            <div className="blueprint-content-heading">
              <div><div className="auth-eyebrow">Blueprint structure</div><h3 id="proposed-work-areas-title">Proposed work areas</h3></div>
              <span className="blueprint-content-count">{content.modules.length} {content.modules.length === 1 ? 'area' : 'areas'}</span>
            </div>
            <div className="work-area-grid">
              {assignmentGroups.map(({ module, tasks }, index) => {
                const resources = tasks.flatMap((task) => task.dataset_fields).filter((field, fieldIndex, fields) => fields.indexOf(field) === fieldIndex)
                const method = /\b(use|using|through|by|with|inspect|review|apply|create|build|analy[sz]e|query|filter|group|aggregate|test|validate)\b/i.test(module.rationale) ? module.rationale : tasks.map((task) => task.instruction).filter(Boolean).join(' ')
                return <article className="work-area-card" key={module.name}>
                  <span className="blueprint-card-number" aria-hidden="true">{ordinal(index)}</span>
                  <h4>{module.name}</h4>
                  <p className="work-area-description">{module.description}</p>
                  <div className="blueprint-card-detail"><h5>How it will be done</h5><p>{method || module.rationale}</p></div>
                  <div className="blueprint-card-detail blueprint-card-outcome"><h5>Expected outcome</h5><p>{module.description}</p></div>
                  {resources.length > 0 && <div className="blueprint-card-detail"><h5>Resources</h5><p className="blueprint-resource-list">{resources.map((resource) => <span key={resource}>{resource}</span>)}</p></div>}
                </article>
              })}
            </div>
          </section>
          <section className="blueprint-assignments" aria-labelledby="proposed-assignments-title">
            <div className="blueprint-content-heading">
              <div><div className="auth-eyebrow">Work to be completed</div><h3 id="proposed-assignments-title">Proposed assignments</h3></div>
              <span className="blueprint-content-count">{content.tasks.length} {content.tasks.length === 1 ? 'assignment' : 'assignments'}</span>
            </div>
            <div className="assignment-groups">
              {assignmentGroups.filter(({ tasks }) => tasks.length > 0).map(({ module, tasks, index }) => <section className="assignment-group" key={module.name} aria-labelledby={`assignment-work-area-${index}`}>
                <h4 id={`assignment-work-area-${index}`}><span>{ordinal(index)}</span>{module.name}</h4>
                <div className="assignment-grid">
                  {tasks.map((task, taskIndex) => <article className="assignment-card" key={task.task_key}>
                    <span className="blueprint-card-number" aria-hidden="true">{ordinal(taskIndex)}</span>
                    <h5>{task.title}</h5>
                    <div className="assignment-metadata"><span>{task.related_module}</span><span className={`assignment-difficulty assignment-difficulty-${task.difficulty}`}>{task.difficulty}</span></div>
                    <p>{task.workplace_context}</p>
                    <div className="blueprint-card-detail blueprint-card-outcome"><h6>Expected output</h6><p>{task.expected_outcome}</p></div>
                  </article>)}
                </div>
              </section>)}
              {unassignedTasks.length > 0 && <section className="assignment-group" aria-labelledby="assignment-work-area-unassigned">
                <h4 id="assignment-work-area-unassigned">Other assignments</h4>
                <div className="assignment-grid">
                  {unassignedTasks.map((task, taskIndex) => <article className="assignment-card" key={task.task_key}>
                    <span className="blueprint-card-number" aria-hidden="true">{ordinal(taskIndex)}</span>
                    <h5>{task.title}</h5>
                    <div className="assignment-metadata"><span>{task.related_module}</span><span className={`assignment-difficulty assignment-difficulty-${task.difficulty}`}>{task.difficulty}</span></div>
                    <p>{task.workplace_context}</p>
                    <div className="blueprint-card-detail blueprint-card-outcome"><h6>Expected output</h6><p>{task.expected_outcome}</p></div>
                  </article>)}
                </div>
              </section>}
            </div>
          </section>
          <article className="blueprint-block"><h3>Overall expected outcome</h3><p>{projectOutcome || content.workplace_goal}</p></article>
        </>
      )}
    </div>
  )
}
