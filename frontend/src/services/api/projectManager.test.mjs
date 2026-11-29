import assert from 'node:assert/strict'
import test from 'node:test'

import { setCachedSession } from '../authSession.ts'
import { askProjectManager, getProjectManagerContext } from './projectManager.ts'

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

test('project manager APIs fetch learner context and send questions with recent conversation history', async () => {
  const calls = []
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init })
    return { ok: true, json: async () => ({}) }
  }
  const history = [
    { role: 'user', content: 'What is blocked?' },
    { role: 'assistant', content: 'Task 3 is blocked by Task 2.' },
  ]

  await getProjectManagerContext('project-1')
  await askProjectManager('project-1', 'What should I work on?', history)

  assert.equal(calls[0].url, 'http://localhost:8000/api/learner/projects/project-1/manager')
  assert.equal(calls[0].init.method, undefined)
  assert.equal(calls[1].url, 'http://localhost:8000/api/learner/projects/project-1/manager/questions')
  assert.equal(calls[1].init.method, 'POST')
  assert.deepEqual(JSON.parse(calls[1].init.body), {
    question: 'What should I work on?',
    history,
  })
})
