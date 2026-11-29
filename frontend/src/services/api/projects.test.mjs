import test from 'node:test'
import assert from 'node:assert/strict'

import { setCachedSession } from '../authSession.ts'
import { deleteProject, withLearnerProgress } from './projects.ts'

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

test('withLearnerProgress derives available, in-progress, and completed project states', () => {
  const projects = [
    { id: 'p-1', name: 'Not started', work_areas: [] },
    { id: 'p-2', name: 'In progress', work_areas: [] },
    { id: 'p-3', name: 'Completed', work_areas: [] },
  ]
  const progress = {
    projects: [
      { project_id: 'p-2', completed: false, completed_tasks: 0, total_tasks: 4, progress: 0 },
      { project_id: 'p-3', completed: true, completed_tasks: 4, total_tasks: 4, progress: 100 },
    ],
  }

  const result = withLearnerProgress(projects, progress)

  assert.deepEqual(result.map((project) => project.learner_status), ['not_started', 'not_started', 'completed'])
  assert.deepEqual(result[1], {
    ...projects[1],
    learner_status: 'not_started',
    progress: 0,
    completed_tasks: 0,
    total_tasks: 4,
  })
})

test('deleteProject sends the draft deletion request and accepts a 204 response', async () => {
  const calls = []
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init })
    return { ok: true, status: 204 }
  }

  await deleteProject('project-1')

  assert.equal(calls[0].url, 'http://localhost:8000/api/projects/project-1')
  assert.equal(calls[0].init.method, 'DELETE')
  assert.equal(calls[0].init.headers.get('Authorization'), 'Bearer test-access-token')
})