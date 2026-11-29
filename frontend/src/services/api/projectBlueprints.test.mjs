import assert from 'node:assert/strict'
import test from 'node:test'

import { setCachedSession } from '../authSession.ts'
import { ApiError } from './client.ts'
import {
  approveProjectBlueprint,
  blueprintApprovalConfirmation,
  blueprintPublicationConfirmation,
  blueprintReviewStatusLabel,
  blueprintStatusLabel,
  blueprintUnresolvedInformation,
  canApproveBlueprintVersion,
  canPublishBlueprintVersion,
  canRequestBlueprintRevision,
  createBlueprintRevisionRequest,
  eligibleBlueprintPlans,
  generateRevisedBlueprint,
  generateProjectBlueprint,
  getCurrentBlueprintPublication,
  getLearnerPublishedBlueprint,
  getProjectBlueprint,
  getProjectBlueprintFindings,
  listBlueprintApprovals,
  listBlueprintPlans,
  listBlueprintPublications,
  listBlueprintRevisionRequests,
  listBlueprintReviewVersions,
  listProjectBlueprints,
  publishApprovedBlueprint,
  selectBlueprintVersionId,
} from './projectBlueprints.ts'

const originalFetch = globalThis.fetch
const originalWindow = globalThis.window

test.beforeEach(() => {
  setCachedSession({ access_token: 'test-access-token' })
  globalThis.window = { setTimeout: globalThis.setTimeout, clearTimeout: globalThis.clearTimeout }
})

test.afterEach(() => {
  setCachedSession(null)
  globalThis.fetch = originalFetch
  if (originalWindow === undefined) delete globalThis.window
  else globalThis.window = originalWindow
})

test('blueprint API binds generation, history, detail, and findings to the requested project', async () => {
  const calls = []
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init })
    return { ok: true, json: async () => [] }
  }

  await listBlueprintPlans('project-1')
  await generateProjectBlueprint('project-1', 'plan-1', 'request-key')
  await listProjectBlueprints('project-1')
  await getProjectBlueprint('project-1', 'blueprint-1')
  await getProjectBlueprintFindings('project-1', 'blueprint-1')

  assert.equal(calls[0].url, 'http://localhost:8000/api/projects/project-1/blueprint-plans')
  assert.equal(calls[1].url, 'http://localhost:8000/api/projects/project-1/plans/plan-1/blueprints')
  assert.deepEqual(JSON.parse(calls[1].init.body), { idempotency_key: 'request-key' })
  assert.equal(calls[2].url, 'http://localhost:8000/api/projects/project-1/blueprints')
  assert.equal(calls[3].url, 'http://localhost:8000/api/projects/project-1/blueprints/blueprint-1')
  assert.equal(calls[4].url, 'http://localhost:8000/api/projects/project-1/blueprints/blueprint-1/findings')
})

test('only validated and fresh plans are selectable', () => {
  const options = eligibleBlueprintPlans([
    { id: 'ready', status: 'validated', eligible: true },
    { id: 'stale', status: 'stale', eligible: false },
    { id: 'outdated-check', status: 'validated', eligible: false },
  ])
  assert.deepEqual(options.map((item) => item.id), ['ready'])
})

test('blueprint detail status differentiates generated, valid, invalid, and stale records', () => {
  const base = {
    generation_status: 'generated',
    validation_status: 'valid',
    lifecycle_status: 'valid',
  }
  assert.equal(blueprintStatusLabel(base), 'Valid')
  assert.equal(blueprintStatusLabel({ ...base, lifecycle_status: 'invalid', validation_status: 'invalid' }), 'Invalid')
  assert.equal(blueprintStatusLabel({ ...base, lifecycle_status: 'stale' }), 'Stale')
  assert.equal(blueprintStatusLabel({ ...base, generation_status: 'pending', lifecycle_status: 'pending' }), 'Generating')
  assert.equal(blueprintStatusLabel({ ...base, generation_status: 'failed', lifecycle_status: 'pending' }), 'Generation failed')
})

test('blueprint unresolved summary does not hide absent source information', () => {
  assert.deepEqual(blueprintUnresolvedInformation({
    overview: { missing_information: ['background'] },
    resources: { optional_datasets_missing: true },
    constraints_and_assumptions: { assumptions_missing: true },
    risks_and_unresolved_items: [{ description: 'Unresolved dependency' }],
  }), [
    'background',
    'Optional datasets were not supplied.',
    'Assumptions were not supplied.',
    'Unresolved dependency',
  ])
})

test('blueprint API errors retain backend authorization and validation details', async () => {
  globalThis.fetch = async () => ({
    ok: false,
    status: 409,
    json: async () => ({ detail: 'The selected Phase 5B plan is stale or no longer eligible' }),
  })

  await assert.rejects(
    generateProjectBlueprint('project-1', 'plan-1', 'request-key'),
    (error) => error instanceof ApiError
      && error.status === 409
      && error.detail === 'The selected Phase 5B plan is stale or no longer eligible',
  )
})

test('review API methods use exact project, version, revision, approval, and publication IDs', async () => {
  const calls = []
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init })
    return { ok: true, json: async () => ({}) }
  }
  const changes = {
    sections: ['tasks'],
    task_ids: ['task-1'],
    details: 'Clarify the expected output for this task.',
  }

  await listBlueprintReviewVersions('project-1')
  await createBlueprintRevisionRequest('project-1', 'blueprint-1', {
    requested_changes: changes,
    comments: null,
    proposed_requirement_change: false,
    idempotency_key: 'revision-key',
  })
  await listBlueprintRevisionRequests('project-1')
  await generateRevisedBlueprint('project-1', 'revision-1', 'plan-2')
  await listBlueprintApprovals('project-1')
  await approveProjectBlueprint('project-1', 'blueprint-2', 'a'.repeat(64))
  await listBlueprintPublications('project-1')
  await getCurrentBlueprintPublication('project-1')
  await publishApprovedBlueprint('project-1', 'blueprint-2', 'approval-1', 'a'.repeat(64))
  await getLearnerPublishedBlueprint('project-1')

  assert.equal(calls[0].url, 'http://localhost:8000/api/projects/project-1/blueprint-review/versions')
  assert.equal(calls[1].url, 'http://localhost:8000/api/projects/project-1/blueprints/blueprint-1/revision-requests')
  assert.deepEqual(JSON.parse(calls[1].init.body), {
    requested_changes: changes,
    comments: null,
    proposed_requirement_change: false,
    idempotency_key: 'revision-key',
  })
  assert.equal(calls[3].url, 'http://localhost:8000/api/projects/project-1/blueprint-revision-requests/revision-1/generate')
  assert.deepEqual(JSON.parse(calls[3].init.body), { plan_id: 'plan-2' })
  assert.equal(calls[5].url, 'http://localhost:8000/api/projects/project-1/blueprints/blueprint-2/approval')
  assert.equal(calls[8].url, 'http://localhost:8000/api/projects/project-1/blueprints/blueprint-2/publication')
  assert.equal(calls[9].url, 'http://localhost:8000/api/learner/projects/project-1/blueprint')
})

test('only fresh reviewable versions can request revision or approval, and publication must match its approval hash', () => {
  const version = {
    id: 'blueprint-2',
    content_hash: 'a'.repeat(64),
    review_status: 'valid_ready_for_review',
  }
  assert.equal(canRequestBlueprintRevision(version), true)
  assert.equal(canApproveBlueprintVersion(version), true)
  assert.equal(canRequestBlueprintRevision({ ...version, review_status: 'stale' }), false)
  assert.equal(canApproveBlueprintVersion({ ...version, review_status: 'superseded' }), false)

  const approvedVersion = { ...version, review_status: 'approved' }
  assert.equal(canPublishBlueprintVersion(approvedVersion, {
    id: 'approval-1',
    blueprint_id: 'blueprint-2',
    content_hash: 'a'.repeat(64),
  }), true)
  assert.equal(canPublishBlueprintVersion(approvedVersion, {
    id: 'approval-1',
    blueprint_id: 'other-blueprint',
    content_hash: 'a'.repeat(64),
  }), false)
  assert.equal(canPublishBlueprintVersion(approvedVersion, {
    id: 'approval-1',
    blueprint_id: 'blueprint-2',
    content_hash: 'b'.repeat(64),
  }), false)
})

test('version selection preserves an explicit version and defaults to the latest history item', () => {
  const versions = [{ id: 'newest' }, { id: 'older' }]
  assert.equal(selectBlueprintVersionId(versions, 'older'), 'older')
  assert.equal(selectBlueprintVersionId(versions, 'removed'), 'newest')
  assert.equal(selectBlueprintVersionId([], ''), '')
})

test('approval and publication confirmations identify the exact version and hash', () => {
  const version = {
    id: 'blueprint-7',
    blueprint_version: 7,
    content_hash: 'd'.repeat(64),
  }
  const approval = {
    content_hash: 'd'.repeat(64),
  }
  assert.match(blueprintApprovalConfirmation(version), /blueprint v7 \(blueprint-7\).*exact content hash/)
  assert.ok(blueprintApprovalConfirmation(version).includes('d'.repeat(64)))
  assert.ok(blueprintPublicationConfirmation(version, approval).includes('blueprint v7 (blueprint-7)'))
  assert.ok(blueprintPublicationConfirmation(version, approval).includes('d'.repeat(64)))
  assert.equal(blueprintReviewStatusLabel('valid_ready_for_review'), 'valid ready for review')
})
