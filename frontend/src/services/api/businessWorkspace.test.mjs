import assert from 'node:assert/strict'
import test from 'node:test'

import {
  filterBusinessProjects,
  formatPadCount,
  getAgentActivity,
  getBusinessReports,
  getBusinessReportsWithFallback,
  getGreetingByTime,
  getWorkspaceSummary,
  getWorkspaceSummaryWithFallback,
  updateBusinessProfile,
} from './businessWorkspace.ts'
import { setCachedSession } from '../authSession.ts'

function sampleProjects() {
  const baseStages = {
    client_agent: 'completed',
    extraction: 'in_progress',
    analysis: 'pending',
    dataset: 'pending',
    planning: 'pending',
    blueprint: 'pending',
    publication: 'pending',
  }
  return [
    {
      id: 'proj-1',
      name: 'Market Analysis',
      slug: 'market-analysis',
      business_problem: 'Analyze market trends and customer behaviour',
      work_requirements: 'Analyze trends',
      desired_outcome: 'Market report',
      created_by: 'user-1',
      status: 'draft',
      materialized: false,
      domain: 'Data Analytics',
      awaiting_approval: false,
      latest_blueprint_status: null,
      latest_blueprint_version: null,
      submission_id: 'sub-1',
      latest_submission_version: 1,
      dataset_count: 1,
      ready_dataset_count: 1,
      card_stages: { brief: 'completed', requirements: 'in_progress', plan: 'pending', blueprint: 'pending' },
      workflow_stages: baseStages,
      current_workflow_step: 'extraction',
      published_at: null,
      created_at: '2026-09-30T10:00:00Z',
      updated_at: '2026-09-30T10:00:00Z',
    },
    {
      id: 'proj-2',
      name: 'Toxic Analysis',
      slug: 'toxic-analysis',
      business_problem: 'Identify harmful language patterns in text data',
      work_requirements: 'Text moderation',
      desired_outcome: 'Safety model',
      created_by: 'user-1',
      status: 'active',
      materialized: true,
      domain: 'NLP / Text Analytics',
      awaiting_approval: false,
      latest_blueprint_status: 'published',
      latest_blueprint_version: 1,
      submission_id: 'sub-2',
      latest_submission_version: 1,
      dataset_count: 1,
      ready_dataset_count: 1,
      card_stages: { brief: 'completed', requirements: 'completed', plan: 'completed', blueprint: 'completed' },
      workflow_stages: {
        client_agent: 'completed',
        extraction: 'completed',
        analysis: 'completed',
        dataset: 'completed',
        planning: 'completed',
        blueprint: 'completed',
        publication: 'completed',
      },
      current_workflow_step: 'publication',
      published_at: '2026-09-27T10:00:00Z',
      created_at: '2026-09-27T10:00:00Z',
      updated_at: '2026-09-27T10:00:00Z',
    },
    {
      id: 'proj-3',
      name: 'Churn Forecast',
      slug: 'churn-forecast',
      business_problem: 'Predict customer churn across cohorts',
      work_requirements: 'Churn model',
      desired_outcome: 'Retention plan',
      created_by: 'user-1',
      status: 'draft',
      materialized: false,
      domain: 'Data Analytics',
      awaiting_approval: true,
      latest_blueprint_status: 'valid_ready_for_review',
      latest_blueprint_version: 1,
      submission_id: 'sub-3',
      latest_submission_version: 1,
      dataset_count: 1,
      ready_dataset_count: 1,
      card_stages: { brief: 'completed', requirements: 'completed', plan: 'completed', blueprint: 'completed' },
      workflow_stages: {
        client_agent: 'completed',
        extraction: 'completed',
        analysis: 'completed',
        dataset: 'completed',
        planning: 'completed',
        blueprint: 'completed',
        publication: 'in_progress',
      },
      current_workflow_step: 'publication',
      published_at: null,
      created_at: '2026-09-28T10:00:00Z',
      updated_at: '2026-09-28T10:00:00Z',
    },
  ]
}

test('filterBusinessProjects filters by status, awaiting approval, and search query', () => {
  const projects = sampleProjects()
  assert.equal(filterBusinessProjects(projects, '', 'all').length, 3)
  assert.deepEqual(
    filterBusinessProjects(projects, '', 'active').map((p) => p.name),
    ['Toxic Analysis'],
  )
  assert.deepEqual(
    filterBusinessProjects(projects, '', 'awaiting_approval').map((p) => p.name),
    ['Churn Forecast'],
  )
  assert.deepEqual(
    filterBusinessProjects(projects, 'nlp', 'all').map((p) => p.name),
    ['Toxic Analysis'],
  )
  assert.deepEqual(
    filterBusinessProjects(projects, 'market', 'draft').map((p) => p.name),
    ['Market Analysis'],
  )
})

test('formatPadCount and getGreetingByTime format values accurately', () => {
  assert.equal(formatPadCount(0), '00')
  assert.equal(formatPadCount(3), '03')
  assert.equal(formatPadCount(12), '12')
  assert.equal(getGreetingByTime(new Date('2026-09-30T09:00:00')), 'Good morning')
  assert.equal(getGreetingByTime(new Date('2026-09-30T14:00:00')), 'Good afternoon')
  assert.equal(getGreetingByTime(new Date('2026-09-30T19:00:00')), 'Good evening')
})

test('business workspace API functions call the expected endpoints', async () => {
  const calls = []
  const originalFetch = globalThis.fetch
  // Provide a minimal window stub so requestApi can call window.setTimeout
  const hadWindow = 'window' in globalThis
  if (!hadWindow) {
    globalThis.window = {
      setTimeout: (fn, ms) => setTimeout(fn, ms),
      clearTimeout: (id) => clearTimeout(id),
      location: { origin: 'http://localhost' },
    }
  }
  setCachedSession({ access_token: 'test-token' })
  globalThis.fetch = async (url, options = {}) => {
    calls.push({ url: String(url), method: options.method ?? 'GET', body: options.body })
    return new Response(JSON.stringify({ ok: true }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    })
  }

  try {
    await getWorkspaceSummary()
    await getAgentActivity(25)
    await getBusinessReports()
    await updateBusinessProfile('Acme Lead')

    assert.equal(calls.length, 4)
    assert.ok(calls[0].url.endsWith('/business/workspace-summary'))
    assert.ok(calls[1].url.endsWith('/business/agent-activity?limit=25'))
    assert.ok(calls[2].url.endsWith('/business/reports'))
    assert.ok(calls[3].url.endsWith('/business/profile'))
    assert.equal(calls[3].method, 'PATCH')
    assert.equal(calls[3].body, JSON.stringify({ display_name: 'Acme Lead' }))
  } finally {
    setCachedSession(null)
    globalThis.fetch = originalFetch
    if (!hadWindow) delete globalThis.window
  }
})

test('workspace summary falls back to the established projects endpoint', async () => {
  const calls = []
  const originalFetch = globalThis.fetch
  const hadWindow = 'window' in globalThis
  if (!hadWindow) {
    globalThis.window = {
      setTimeout: (fn, ms) => setTimeout(fn, ms),
      clearTimeout: (id) => clearTimeout(id),
    }
  }
  setCachedSession({ access_token: 'test-token' })
  globalThis.fetch = async (url) => {
    calls.push(String(url))
    if (calls.length === 1) {
      return new Response(JSON.stringify({ detail: 'Not Found' }), { status: 404 })
    }
    return new Response(JSON.stringify([{
      id: 'project-1',
      name: 'Customer churn',
      slug: 'customer-churn',
      business_problem: 'Predict customer churn',
      work_requirements: 'Build a model',
      desired_outcome: 'Retention plan',
      created_by: 'user-1',
      status: 'draft',
      materialized: false,
      created_at: '2026-09-30T10:00:00Z',
      updated_at: '2026-09-30T10:00:00Z',
    }]), { status: 200, headers: { 'Content-Type': 'application/json' } })
  }

  try {
    const summary = await getWorkspaceSummaryWithFallback()
    assert.deepEqual(calls.map((url) => new URL(url).pathname), [
      '/api/business/workspace-summary',
      '/api/projects',
    ])
    assert.equal(summary.totals.total, 1)
    assert.equal(summary.projects[0].domain, 'Data Analytics')
    assert.equal(summary.projects[0].card_stages.brief, 'completed')
    assert.equal(summary.projects[0].card_stages.requirements, 'in_progress')
  } finally {
    setCachedSession(null)
    globalThis.fetch = originalFetch
    if (!hadWindow) delete globalThis.window
  }
})

test('reports fall back to workspace-derived metrics when the reports endpoint is unavailable', async () => {
  const calls = []
  const originalFetch = globalThis.fetch
  const hadWindow = 'window' in globalThis
  if (!hadWindow) {
    globalThis.window = {
      setTimeout: (fn, ms) => setTimeout(fn, ms),
      clearTimeout: (id) => clearTimeout(id),
    }
  }
  setCachedSession({ access_token: 'test-token' })
  globalThis.fetch = async (url) => {
    calls.push(String(url))
    if (calls.length === 1) {
      return new Response(JSON.stringify({ detail: 'Not Found' }), { status: 404 })
    }
    if (calls.length === 2) {
      return new Response(JSON.stringify({ detail: 'Not Found' }), { status: 404 })
    }
    return new Response(JSON.stringify([{
      id: 'project-1', name: 'Customer churn', slug: 'customer-churn',
      business_problem: 'Predict customer churn', work_requirements: 'Build a model',
      desired_outcome: 'Retention plan', created_by: 'user-1', status: 'draft',
      materialized: false, created_at: '2026-09-30T10:00:00Z', updated_at: '2026-09-30T10:00:00Z',
    }]), { status: 200, headers: { 'Content-Type': 'application/json' } })
  }

  try {
    const reports = await getBusinessReportsWithFallback()
    assert.deepEqual(calls.map((url) => new URL(url).pathname), [
      '/api/business/reports',
      '/api/business/workspace-summary',
      '/api/projects',
    ])
    assert.equal(reports.totals.total, 1)
    assert.equal(reports.total_datasets, 0)
    assert.equal(reports.project_metrics[0].project_name, 'Customer churn')
  } finally {
    setCachedSession(null)
    globalThis.fetch = originalFetch
    if (!hadWindow) delete globalThis.window
  }
})
