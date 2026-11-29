import { getApi, postApi } from './client.ts'

export interface BlueprintPlanOption {
  id: string
  plan_version: number
  status: 'validated' | 'stale' | 'invalid' | 'draft' | 'consumed' | 'archived'
  eligible: boolean
  reason: string
  created_at: string
}

export interface BlueprintVersionSummary {
  id: string
  project_id: string
  source_submission_id: string
  source_submission_version_id: string
  source_analysis_run_id: string
  source_evidence_manifest_id: string
  source_plan_id: string
  source_plan_version: number
  source_baseline_id: string | null
  source_baseline_version: number | null
  blueprint_version: number
  schema_version: 'project_blueprint_v1'
  lifecycle_status: 'pending' | 'valid' | 'invalid' | 'stale'
  generation_status: 'pending' | 'generated' | 'failed'
  validation_status: 'pending' | 'valid' | 'invalid'
  content_hash: string | null
  error_code: string | null
  created_at: string
  generated_at: string | null
}

export type BlueprintReviewStatus =
  | 'pending'
  | 'generated'
  | 'valid_ready_for_review'
  | 'revision_requested'
  | 'superseded'
  | 'stale'
  | 'invalid'
  | 'approved'
  | 'published'

export interface BlueprintReviewVersion extends BlueprintVersionSummary {
  review_status: BlueprintReviewStatus
  approval_id: string | null
  approved_at: string | null
  published_at: string | null
  revision_requested_at: string | null
}

export const BLUEPRINT_REVISION_SECTIONS = [
  'project_overview',
  'objectives',
  'scope',
  'requirements',
  'modules',
  'tasks',
  'dependencies',
  'deliverables',
  'acceptance_criteria',
  'assumptions',
  'constraints',
] as const

export type BlueprintRevisionSection = (typeof BLUEPRINT_REVISION_SECTIONS)[number]

export interface BlueprintRevisionChanges {
  sections: BlueprintRevisionSection[]
  task_ids: string[]
  details: string
}

export interface BlueprintRevisionRequest {
  id: string
  project_id: string
  blueprint_id: string
  client_id: string
  requested_changes: BlueprintRevisionChanges
  comments: string | null
  proposed_requirement_change: boolean
  request_status: 'submitted' | 'proposed_requirement_change'
  created_at: string
  generated_blueprint_id: string | null
}

export interface BlueprintApproval {
  id: string
  project_id: string
  blueprint_id: string
  content_hash: string
  approved_by: string
  approved_at: string
}

export interface BlueprintPublication {
  id: string
  project_id: string
  blueprint_id: string
  approval_id: string
  content_hash: string
  published_by: string
  published_at: string
}

export interface CurrentBlueprintPublication extends BlueprintPublication {
  approval: BlueprintApproval | null
  blueprint: ProjectBlueprintRecord
  source_is_current: boolean
}

export interface PublishedBlueprintMaterialization {
  status: 'materialized' | 'already_materialized'
  blueprint_id: string
  blueprint_version: number
  release_id: string
  content_hash: string
  modules_created?: number
  tasks_created?: number
}

export interface BlueprintValidationFinding {
  code: string
  severity: 'critical' | 'high' | 'medium' | 'low'
  message: string
  evidence: Record<string, unknown>
}

export interface ProjectBlueprintRecord extends BlueprintVersionSummary {
  source_evidence_hash: string
  source_submission_hash: string
  source_plan_hash: string
  content: Record<string, unknown>
  validation_findings: BlueprintValidationFinding[]
}

export function eligibleBlueprintPlans(plans: BlueprintPlanOption[]): BlueprintPlanOption[] {
  return plans.filter((plan) => plan.eligible && plan.status === 'validated')
}

export function blueprintStatusLabel(blueprint: ProjectBlueprintRecord): string {
  if (blueprint.lifecycle_status === 'stale') return 'Stale'
  if (blueprint.generation_status === 'failed') return 'Generation failed'
  if (blueprint.generation_status === 'pending') return 'Generating'
  if (blueprint.validation_status === 'valid') return 'Valid'
  if (blueprint.validation_status === 'invalid') return 'Invalid'
  return 'Generated'
}

export function canRequestBlueprintRevision(version: BlueprintReviewVersion): boolean {
  return version.review_status === 'valid_ready_for_review'
}

export function canApproveBlueprintVersion(version: BlueprintReviewVersion): boolean {
  return version.review_status === 'valid_ready_for_review' && Boolean(version.content_hash)
}

export function canPublishBlueprintVersion(
  version: BlueprintReviewVersion,
  approval: BlueprintApproval | undefined,
): boolean {
  return version.review_status === 'approved'
    && Boolean(approval)
    && approval?.blueprint_id === version.id
    && approval.content_hash === version.content_hash
}

export function selectBlueprintVersionId(
  versions: BlueprintReviewVersion[],
  selectedId: string,
): string {
  return versions.some((version) => version.id === selectedId)
    ? selectedId
    : versions[0]?.id ?? ''
}

export function blueprintReviewStatusLabel(status: BlueprintReviewStatus): string {
  return status.replaceAll('_', ' ')
}

export function blueprintApprovalConfirmation(
  version: Pick<ProjectBlueprintRecord, 'id' | 'blueprint_version' | 'content_hash'>,
): string {
  return `Approve blueprint v${version.blueprint_version} (${version.id}) only? This approval applies to the exact content hash ${version.content_hash}.`
}

export function blueprintPublicationConfirmation(
  version: Pick<ProjectBlueprintRecord, 'id' | 'blueprint_version'>,
  approval: Pick<BlueprintApproval, 'content_hash'>,
): string {
  return `Publish approved blueprint v${version.blueprint_version} (${version.id}) with content hash ${approval.content_hash}?`
}

export function blueprintUnresolvedInformation(content: Record<string, unknown>): string[] {
  const result: string[] = []
  const overview = content.overview
  if (overview && typeof overview === 'object') {
    const missing = (overview as Record<string, unknown>).missing_information
    if (Array.isArray(missing)) result.push(...missing.filter((item): item is string => typeof item === 'string'))
  }
  const resources = content.resources
  if (resources && typeof resources === 'object'
    && (resources as Record<string, unknown>).optional_datasets_missing === true) {
    result.push('Optional datasets were not supplied.')
  }
  const constraints = content.constraints_and_assumptions
  if (constraints && typeof constraints === 'object'
    && (constraints as Record<string, unknown>).assumptions_missing === true) {
    result.push('Assumptions were not supplied.')
  }
  const unresolved = content.risks_and_unresolved_items
  if (Array.isArray(unresolved)) {
    for (const item of unresolved) {
      if (item && typeof item === 'object') {
        const description = (item as Record<string, unknown>).description
        if (typeof description === 'string' && description.length > 0) result.push(description)
      }
    }
  }
  return result
}

export function listBlueprintPlans(projectId: string): Promise<BlueprintPlanOption[]> {
  return getApi<BlueprintPlanOption[]>(`/projects/${projectId}/blueprint-plans`)
}

export function listProjectBlueprints(projectId: string): Promise<BlueprintVersionSummary[]> {
  return getApi<BlueprintVersionSummary[]>(`/projects/${projectId}/blueprints`)
}

export function getProjectBlueprint(
  projectId: string,
  blueprintId: string,
): Promise<ProjectBlueprintRecord> {
  return getApi<ProjectBlueprintRecord>(`/projects/${projectId}/blueprints/${blueprintId}`)
}

export function getProjectBlueprintFindings(
  projectId: string,
  blueprintId: string,
): Promise<BlueprintValidationFinding[]> {
  return getApi<BlueprintValidationFinding[]>(
    `/projects/${projectId}/blueprints/${blueprintId}/findings`,
  )
}

export function generateProjectBlueprint(
  projectId: string,
  planId: string,
  idempotencyKey: string,
): Promise<ProjectBlueprintRecord> {
  return postApi<ProjectBlueprintRecord>(
    `/projects/${projectId}/plans/${planId}/blueprints`,
    { idempotency_key: idempotencyKey },
    120_000,
  )
}

export function listBlueprintReviewVersions(projectId: string): Promise<BlueprintReviewVersion[]> {
  return getApi<BlueprintReviewVersion[]>(`/projects/${projectId}/blueprint-review/versions`)
}

export function createBlueprintRevisionRequest(
  projectId: string,
  blueprintId: string,
  input: {
    requested_changes: BlueprintRevisionChanges
    comments: string | null
    proposed_requirement_change: boolean
    idempotency_key: string
  },
): Promise<BlueprintRevisionRequest> {
  return postApi<BlueprintRevisionRequest>(
    `/projects/${projectId}/blueprints/${blueprintId}/revision-requests`,
    input,
  )
}

export function listBlueprintRevisionRequests(projectId: string): Promise<BlueprintRevisionRequest[]> {
  return getApi<BlueprintRevisionRequest[]>(`/projects/${projectId}/blueprint-revision-requests`)
}

export function getBlueprintRevisionRequest(
  projectId: string,
  requestId: string,
): Promise<BlueprintRevisionRequest> {
  return getApi<BlueprintRevisionRequest>(
    `/projects/${projectId}/blueprint-revision-requests/${requestId}`,
  )
}

export function generateRevisedBlueprint(
  projectId: string,
  requestId: string,
  planId: string,
): Promise<ProjectBlueprintRecord> {
  return postApi<ProjectBlueprintRecord>(
    `/projects/${projectId}/blueprint-revision-requests/${requestId}/generate`,
    { plan_id: planId },
    120_000,
  )
}

export function listBlueprintApprovals(projectId: string): Promise<BlueprintApproval[]> {
  return getApi<BlueprintApproval[]>(`/projects/${projectId}/blueprint-approvals`)
}

export function approveProjectBlueprint(
  projectId: string,
  blueprintId: string,
  contentHash: string,
): Promise<BlueprintApproval> {
  return postApi<BlueprintApproval>(
    `/projects/${projectId}/blueprints/${blueprintId}/approval`,
    { content_hash: contentHash },
  )
}

export function listBlueprintPublications(projectId: string): Promise<BlueprintPublication[]> {
  return getApi<BlueprintPublication[]>(`/projects/${projectId}/blueprint-publications`)
}

export function getCurrentBlueprintPublication(
  projectId: string,
): Promise<CurrentBlueprintPublication | null> {
  return getApi<CurrentBlueprintPublication | null>(
    `/projects/${projectId}/blueprint-publications/current`,
  )
}

export function publishApprovedBlueprint(
  projectId: string,
  blueprintId: string,
  approvalId: string,
  contentHash: string,
): Promise<BlueprintPublication> {
  return postApi<BlueprintPublication>(
    `/projects/${projectId}/blueprints/${blueprintId}/publication`,
    { approval_id: approvalId, content_hash: contentHash },
  )
}

export function materializePublishedBlueprint(
  projectId: string,
  blueprintId: string,
): Promise<PublishedBlueprintMaterialization> {
  return postApi<PublishedBlueprintMaterialization>(
    `/projects/${projectId}/blueprints/${blueprintId}/materialize`,
  )
}

export function getLearnerPublishedBlueprint(projectId: string): Promise<Record<string, unknown>> {
  return getApi<Record<string, unknown>>(`/learner/projects/${projectId}/blueprint`)
}
