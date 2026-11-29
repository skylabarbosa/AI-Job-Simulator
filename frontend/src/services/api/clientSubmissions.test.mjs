import assert from 'node:assert/strict'
import test from 'node:test'

import { setCachedSession } from '../authSession.ts'
import { ApiError } from './client.ts'
import { projectInputFromClientSubmission } from './clientSubmissions.ts'
import {
  changeRequirementBaseline,
  confirmRequirementBaseline,
  generateProjectPlan,
  getRequirementBaseline,
  getProjectPlan,
  listProjectPlanGenerationRuns,
  listRequirementAnalyses,
  startRequirementAnalysis,
  submitClarificationResponse,
} from './clientSubmissions.ts'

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

test('project context maps the intake and keeps optional constraints with work requirements', () => {
  const project = projectInputFromClientSubmission({
    project_title: 'Inventory forecasting',
    business_problem: 'Forecasting is unreliable.',
    industry: 'Retail',
    current_situation: 'Planners use weekly spreadsheets.',
    expected_outcome: 'Reduce forecast error.',
    requirements: 'Use historical sales data.',
    constraints: 'Do not expose customer data.',
  })

  assert.deepEqual(project, {
    name: 'Inventory forecasting',
    business_problem: 'Forecasting is unreliable.',
    work_requirements: 'Use historical sales data.\n\nConstraints:\nDo not expose customer data.',
    desired_outcome: 'Reduce forecast error.',
  })
})

test('project context does not append an empty constraint section', () => {
  const project = projectInputFromClientSubmission({
    project_title: 'Inventory forecasting',
    business_problem: 'Forecasting is unreliable.',
    industry: 'Retail',
    current_situation: 'Planners use weekly spreadsheets.',
    expected_outcome: 'Reduce forecast error.',
    requirements: 'Use historical sales data.',
    constraints: '  ',
  })

  assert.equal(project.work_requirements, 'Use historical sales data.')
})

test('requirement analysis APIs use the extraction-scoped analysis history path', async () => {
  const calls = []
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init })
    return { ok: true, json: async () => [] }
  }

  await listRequirementAnalyses('submission-1', 'version-1', 'extraction-1')
  await startRequirementAnalysis('submission-1', 'version-1', 'extraction-1')

  assert.equal(calls[0].url, 'http://localhost:8000/api/client-submissions/submission-1/versions/version-1/extractions/extraction-1/analyses')
  assert.equal(calls[0].init.method, undefined)
  assert.equal(calls[1].init.method, 'POST')
  assert.equal(calls[1].init.body, undefined)
})

test('clarification response API sends the caller idempotency key and answer', async () => {
  let call
  globalThis.fetch = async (url, init) => {
    call = { url, init }
    return {
      ok: true,
      json: async () => ({ id: 'response-1', response_text: 'Use weekly forecasts.' }),
    }
  }

  await submitClarificationResponse('question-1', {
    request_id: 'request-1',
    response_text: 'Use weekly forecasts.',
  })

  assert.equal(call.url, 'http://localhost:8000/api/client-submissions/clarification-questions/question-1/responses')
  assert.deepEqual(JSON.parse(call.init.body), {
    request_id: 'request-1',
    response_text: 'Use weekly forecasts.',
  })
})

test('requirement baseline APIs use baseline-scoped paths and optimistic revision', async () => {
  const calls = []
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init })
    return { ok: true, json: async () => ({ id: 'baseline-1', items: [] }) }
  }

  await getRequirementBaseline('submission-1', 'version-1')
  await changeRequirementBaseline('baseline-1', {
    request_id: 'change-1',
    expected_revision: 2,
    action: 'correct',
    requirement_id: 'REQ-1',
    description: 'Use weekly forecasts.',
  })
  await confirmRequirementBaseline('baseline-1', {
    request_id: 'confirm-1',
    expected_revision: 2,
    requirement_ids: ['REQ-1'],
  })

  assert.equal(calls[0].url, 'http://localhost:8000/api/client-submissions/submission-1/versions/version-1/baseline')
  assert.equal(calls[1].url, 'http://localhost:8000/api/client-submissions/baselines/baseline-1/changes')
  assert.equal(calls[2].url, 'http://localhost:8000/api/client-submissions/baselines/baseline-1/confirm')
  assert.equal(JSON.parse(calls[1].init.body).expected_revision, 2)
  assert.deepEqual(JSON.parse(calls[2].init.body).requirement_ids, ['REQ-1'])
})

test('project planning APIs bind generation to the selected analysis and retrieve history/output', async () => {
  const calls = []
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init })
    return { ok: true, json: async () => ({}) }
  }

  await generateProjectPlan('submission-1', 'version-1', 'extraction-1', 'analysis-1', 'request-key')
  await listProjectPlanGenerationRuns('project-1')
  await getProjectPlan('plan-1')

  assert.equal(
    calls[0].url,
    'http://localhost:8000/api/client-submissions/submission-1/versions/version-1/extractions/extraction-1/analyses/analysis-1/plans/generate',
  )
  assert.deepEqual(JSON.parse(calls[0].init.body), { idempotency_key: 'request-key' })
  assert.equal(calls[1].url, 'http://localhost:8000/api/projects/project-1/plans/runs')
  assert.equal(calls[2].url, 'http://localhost:8000/api/client-submissions/plans/plan-1/output')
})

test('planning API errors expose server status and detail for UI error states', async () => {
  globalThis.fetch = async () => ({
    ok: false,
    status: 409,
    json: async () => ({ detail: 'The selected Phase 4 analysis has been superseded' }),
  })

  await assert.rejects(
    generateProjectPlan('submission-1', 'version-1', 'extraction-1', 'analysis-1', 'request-key'),
    (error) => error instanceof ApiError
      && error.status === 409
      && error.detail === 'The selected Phase 4 analysis has been superseded',
  )
})
