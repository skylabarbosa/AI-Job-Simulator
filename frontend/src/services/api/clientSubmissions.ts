import { getApi, postApi, postFileApi, putApi } from './client.ts'
import type { ProjectInput } from './projects'

export interface ClientSubmissionDraftInput {
  project_title: string
  business_problem: string
  industry: string
  current_situation: string
  expected_outcome: string
  requirements: string
  constraints: string
}

export interface ClientSubmissionAttachment {
  id: string
  file_name: string
  file_type: string
  file_size: number
  created_at: string
}

export interface ClientSubmissionVersion {
  id: string
  submission_id: string
  version: number
  raw_submission: string
  structured_payload: ClientSubmissionDraftInput & { attachments?: ClientSubmissionAttachment[] }
  domain_key: string | null
  content_hash: string
  content_hash_format: string
  created_at: string
  submitted_at: string
}

export interface ClientSubmission {
  submission: {
    id: string
    project_id: string
    status: string
    created_by: string
    created_at: string
    updated_at: string
    submitted_at: string | null
    draft_raw_submission: string | null
    draft_structured_payload: ClientSubmissionDraftInput & { attachments?: ClientSubmissionAttachment[] }
    draft_domain_key: string | null
  }
  versions: ClientSubmissionVersion[]
}

export interface ExtractedItem {
  item_id: string
  description: string
  category: string
  source_type: 'field' | 'attachment'
  source_reference: string
  evidence_text: string
  provenance: 'client_stated' | 'document_extracted' | 'ai_inferred'
  priority: string | null
  extraction_status: 'extracted' | 'needs_analysis'
}

export interface ExtractedRequirement extends ExtractedItem {
  requirement_id: string
}

export interface RequirementExtractionOutput {
  schema_version: 'requirement_extraction_v1'
  business_problem: {
    main_problem: ExtractedItem | null
    current_situation: ExtractedItem | null
    challenges: ExtractedItem[]
    intended_outcome: ExtractedItem | null
  }
  business_objectives: {
    primary_objectives: ExtractedItem[]
    secondary_objectives: ExtractedItem[]
    expected_outcomes: ExtractedItem[]
    success_criteria: ExtractedItem[]
  }
  functional_requirements: ExtractedRequirement[]
  non_functional_requirements: ExtractedRequirement[]
  constraints: ExtractedItem[]
  stakeholders: ExtractedItem[]
  dependencies: Array<ExtractedItem & {
    source_entity: string
    target_entity: string
    relationship: string
  }>
  ambiguous_statements: ExtractedItem[]
}

export interface RequirementExtractionRun {
  id: string
  submission_id: string
  submission_version_id: string
  project_id: string
  extraction_status: 'processing' | 'completed' | 'failed'
  output: RequirementExtractionOutput | null
  warnings: string[]
  error_message: string | null
  provider: string | null
  model: string | null
  prompt_version: string
  processing_actor: string
  requested_by: string
  started_at: string
  completed_at: string | null
  created_at: string
  source_baseline_id: string | null
  source_baseline_version: number | null
}

export interface RequirementBaselineItem {
  id: string
  baseline_id: string
  requirement_id: string
  state: 'ai_proposed' | 'client_confirmed' | 'rejected' | 'removed'
  category: string
  description: string
  priority: string | null
  source_type: string
  source_reference: string
  evidence_text: string | null
  provenance: string
  source_requirement_ids: string[]
  clarification_notes: Array<Record<string, unknown>>
  confirmed_by: string | null
  confirmed_at: string | null
  created_at: string
  updated_at: string
}

export interface RequirementBaselineChange {
  id: string
  baseline_id: string
  previous_baseline_id: string | null
  requirement_id: string | null
  action: 'sync' | 'add' | 'clarify' | 'correct' | 'reject' | 'remove' | 'confirm'
  actor_id: string
  actor_role: string
  request_id: string
  before_json: unknown
  after_json: unknown
  provenance: string
  created_at: string
}

export interface RequirementBaselineConfirmation {
  id: string
  baseline_id: string
  confirmed_by: string
  requirement_ids: string[]
  request_id: string
  confirmed_at: string
}

export interface RequirementBaseline {
  id: string
  project_id: string
  submission_id: string
  submission_version_id: string
  baseline_version: number
  revision: number
  status: 'draft' | 'confirmed'
  is_current: boolean
  source_extraction_run_id: string | null
  created_by: string
  confirmed_by: string | null
  confirmed_at: string | null
  created_at: string
  updated_at: string
  items: RequirementBaselineItem[]
  history: RequirementBaselineChange[]
  confirmations: RequirementBaselineConfirmation[]
}

export interface RequirementBaselineChangeInput {
  request_id: string
  expected_revision: number
  action: 'add' | 'clarify' | 'correct' | 'reject' | 'remove'
  requirement_id?: string
  description?: string
  category?: string
  priority?: string
  text?: string
}

export interface RequirementBaselineConfirmInput {
  request_id: string
  expected_revision: number
  requirement_ids: string[]
}

export type RequirementFindingCategory =
  | 'missing_information'
  | 'ambiguity'
  | 'conflict'
  | 'incomplete_acceptance_criteria'
  | 'unclear_dependency'

export type RequirementSeverity = 'critical' | 'high' | 'medium' | 'low'

export interface RequirementAnalysisEvidence {
  source_reference: string
  quote: string
  provenance: 'client_stated' | 'document_extracted' | 'ai_inferred' | 'client_clarification'
  requirement_id: string | null
}

export interface ClarificationResponse {
  id: string
  question_id: string
  finding_id: string
  analysis_run_id: string
  answered_by: string
  request_id: string
  response_text: string
  created_at: string
}

export interface ClarificationQuestion {
  id: string
  analysis_run_id: string
  finding_id: string
  question: string
  why_needed: string
  related_requirement_ids: string[]
  suggested_answer_options: string[]
  allows_free_text: true
  priority: RequirementSeverity
  status: 'awaiting_answer' | 'answered'
  created_at: string
}

export interface RequirementAnalysisFinding {
  id: string
  finding_index: number
  category: RequirementFindingCategory
  description: string
  related_requirement_ids: string[]
  supporting_evidence: RequirementAnalysisEvidence[]
  why_clarification_is_necessary: string
  severity: RequirementSeverity
  provenance: 'ai_inferred'
  clarification_required: boolean
  analysis_status: 'open' | 'clarification_pending' | 'answered' | 'resolved'
  suggested_question: string | null
  question: ClarificationQuestion | null
  responses: ClarificationResponse[]
}

export interface RequirementAnalysisRun {
  id: string
  extraction_run_id: string
  submission_id: string
  submission_version_id: string
  project_id: string
  requested_by: string
  analysis_mode: 'initial' | 'reanalysis'
  evidence_hash: string
  analysis_status: 'processing' | 'completed' | 'failed'
  findings: RequirementAnalysisFinding[]
  provider: string | null
  model: string | null
  prompt_version: string
  error_message: string | null
  started_at: string
  completed_at: string | null
  created_at: string
  source_baseline_id: string | null
  source_baseline_version: number | null
}

export interface ClarificationResponseInput {
  request_id: string
  response_text: string
}

export interface ProjectPlanGenerationRun {
  id: string
  project_id: string
  source_analysis_run_id: string
  submission_id: string
  submission_version_id: string
  evidence_manifest_id: string
  source_baseline_id: string | null
  source_baseline_version: number | null
  prompt_version: string
  planner_schema_version: 'project_plan_v1'
  status: 'processing' | 'completed' | 'failed'
  plan_id: string | null
  plan_status: 'draft' | 'validated' | 'invalid' | 'consumed' | 'archived' | 'stale' | null
  error_code: string | null
  created_at: string
  updated_at: string
}

export interface ProjectPlanOutput {
  schema_version: 'project_plan_v1'
  id: string
  project_id: string
  source: {
    analysis_run_id: string
    evidence_manifest_id: string
    evidence_hash: string
    submission_id: string
    submission_version_id: string
    submission_version: number
    submission_content_hash: string
    baseline_id: string | null
    baseline_version: number | null
  }
  plan_version: number
  status: 'draft' | 'validated' | 'invalid' | 'consumed' | 'archived' | 'stale'
  validation_summary: {
    valid: boolean
    topological_levels: Record<string, string[]>
    eligible_requirement_count: number
    covered_requirement_count: number
    uncovered_requirement_count: number
    supporting_task_limit: number
  }
  blocking_findings_count: number
  warning_count: number
  created_at: string
  updated_at: string
  modules: Array<{
    id: string
    name: string
    description: string
    objective: string
    requirement_ids: string[]
    expected_outputs: string[]
    position: number
  }>
  tasks: Array<{
    id: string
    module_id: string | null
    title: string
    description: string
    objective: string
    task_type: 'functional' | 'technical' | 'supporting'
    requirement_ids: string[]
    required_skills: string[]
    technologies: string[]
    tools: string[]
    expected_output: string
    complexity: 'low' | 'medium' | 'high'
    status: 'planned' | 'blocked' | 'ready'
    supporting_justification: string | null
    position: number
  }>
  dependencies: Array<{
    source_task_id: string
    prerequisite_task_id: string
    dependency_type: 'finish_to_start' | 'start_to_start'
  }>
  deliverables: Array<{
    id: string
    description: string
    format_type: string | null
    requirement_ids: string[]
    task_ids: string[]
  }>
  acceptance_criteria: Array<{
    id: string
    description: string
    task_id: string | null
    deliverable_id: string | null
    requirement_ids: string[]
    validation_metadata: Record<string, unknown>
  }>
  requirements: Array<{
    requirement_id: string
    description: string
    category: string
    provenance: 'client_stated' | 'document_extracted' | 'ai_inferred' | 'client_clarification'
    extraction_status: 'extracted' | 'needs_analysis'
    source_references: string[]
    eligible: boolean
    eligibility_reason: string
    coverage_status: 'covered' | 'uncovered' | 'excluded'
    module_ids: string[]
    task_ids: string[]
  }>
  findings: Array<{
    id: string
    category: string
    severity: 'critical' | 'high' | 'medium' | 'low'
    description: string
    related_requirement_ids: string[]
    related_module_ids: string[]
    related_task_ids: string[]
    blocks_phase6: boolean
    created_at: string
  }>
}

export function listClientSubmissions(): Promise<ClientSubmission[]> {
  return getApi<ClientSubmission[]>('/client-submissions')
}

export function getClientSubmissionByProject(projectId: string): Promise<ClientSubmission> {
  return getApi<ClientSubmission>(`/client-submissions/by-project/${projectId}`)
}

export function listRequirementExtractions(
  submissionId: string,
  versionId: string,
): Promise<RequirementExtractionRun[]> {
  return getApi<RequirementExtractionRun[]>(
    `/client-submissions/${submissionId}/versions/${versionId}/extractions`,
  )
}

export function startRequirementExtraction(
  submissionId: string,
  versionId: string,
  forceNew = false,
): Promise<RequirementExtractionRun> {
  return postApi<RequirementExtractionRun>(
    `/client-submissions/${submissionId}/versions/${versionId}/extractions`,
    { force_new: forceNew },
    45_000,
  )
}

export function getRequirementBaseline(
  submissionId: string,
  versionId: string,
): Promise<RequirementBaseline> {
  return getApi<RequirementBaseline>(
    `/client-submissions/${submissionId}/versions/${versionId}/baseline`,
  )
}

export function changeRequirementBaseline(
  baselineId: string,
  input: RequirementBaselineChangeInput,
): Promise<RequirementBaseline> {
  return postApi<RequirementBaseline>(
    `/client-submissions/baselines/${baselineId}/changes`,
    input,
  )
}

export function confirmRequirementBaseline(
  baselineId: string,
  input: RequirementBaselineConfirmInput,
): Promise<RequirementBaseline> {
  return postApi<RequirementBaseline>(
    `/client-submissions/baselines/${baselineId}/confirm`,
    input,
  )
}

function analysisPath(submissionId: string, versionId: string, extractionRunId: string): string {
  return `/client-submissions/${submissionId}/versions/${versionId}/extractions/${extractionRunId}/analyses`
}

export function listRequirementAnalyses(
  submissionId: string,
  versionId: string,
  extractionRunId: string,
): Promise<RequirementAnalysisRun[]> {
  return getApi<RequirementAnalysisRun[]>(analysisPath(submissionId, versionId, extractionRunId))
}

export function startRequirementAnalysis(
  submissionId: string,
  versionId: string,
  extractionRunId: string,
): Promise<RequirementAnalysisRun> {
  return postApi<RequirementAnalysisRun>(
    analysisPath(submissionId, versionId, extractionRunId),
    undefined,
    45_000,
  )
}

export function submitClarificationResponse(
  questionId: string,
  input: ClarificationResponseInput,
): Promise<ClarificationResponse> {
  return postApi<ClarificationResponse>(
    `/client-submissions/clarification-questions/${questionId}/responses`,
    input,
  )
}

function planningPath(
  submissionId: string,
  versionId: string,
  extractionRunId: string,
  analysisRunId: string,
): string {
  return `${analysisPath(submissionId, versionId, extractionRunId)}/${analysisRunId}/plans`
}

export function generateProjectPlan(
  submissionId: string,
  versionId: string,
  extractionRunId: string,
  analysisRunId: string,
  idempotencyKey: string,
): Promise<ProjectPlanOutput> {
  return postApi<ProjectPlanOutput>(
    `${planningPath(submissionId, versionId, extractionRunId, analysisRunId)}/generate`,
    { idempotency_key: idempotencyKey },
    120_000,
  )
}

export function listProjectPlanGenerationRuns(projectId: string): Promise<ProjectPlanGenerationRun[]> {
  return getApi<ProjectPlanGenerationRun[]>(`/projects/${projectId}/plans/runs`)
}

export function getProjectPlan(planId: string): Promise<ProjectPlanOutput> {
  return getApi<ProjectPlanOutput>(`/client-submissions/plans/${planId}/output`)
}

export function createClientSubmission(
  projectId: string,
  draft: ClientSubmissionDraftInput,
): Promise<ClientSubmission> {
  return postApi<ClientSubmission>('/client-submissions', { project_id: projectId, ...draft })
}

export function saveClientSubmissionDraft(
  submissionId: string,
  draft: ClientSubmissionDraftInput,
): Promise<ClientSubmission> {
  return putApi<ClientSubmission>(`/client-submissions/${submissionId}/draft`, draft)
}

export function restoreClientSubmissionDraft(submissionId: string): Promise<ClientSubmission> {
  return postApi<ClientSubmission>(`/client-submissions/${submissionId}/draft`)
}

export function submitClientSubmissionVersion(submissionId: string): Promise<{ version: ClientSubmissionVersion }> {
  return postApi<{ version: ClientSubmissionVersion }>(`/client-submissions/${submissionId}/versions`)
}

export function uploadClientSubmissionAttachment(
  submissionId: string,
  file: File,
): Promise<{ attachment: ClientSubmissionAttachment }> {
  return postFileApi<{ attachment: ClientSubmissionAttachment }>(
    `/client-submissions/${submissionId}/attachments`,
    file,
  )
}

export function getClientSubmissionAttachmentUrl(
  submissionId: string,
  attachmentId: string,
): Promise<{ url: string }> {
  return getApi<{ url: string }>(
    `/client-submissions/${submissionId}/attachments/${attachmentId}/download`,
  )
}

export function projectInputFromClientSubmission(draft: ClientSubmissionDraftInput): ProjectInput {
  const requirements = draft.constraints.trim()
    ? `${draft.requirements}\n\nConstraints:\n${draft.constraints}`
    : draft.requirements
  return {
    name: draft.project_title,
    business_problem: draft.business_problem,
    work_requirements: requirements,
    desired_outcome: draft.expected_outcome,
  }
}
