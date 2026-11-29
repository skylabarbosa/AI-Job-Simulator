import assert from 'node:assert/strict'
import test from 'node:test'

import { setCachedSession } from '../authSession.ts'
import {
  createProjectManagerConversation,
  getProjectManagerConversation,
  listProjectManagerConversations,
  sendProjectManagerMessage,
} from './projectManagerConversations.ts'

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

test('Project Manager conversation APIs create, list, retrieve history, and persist follow-ups', async () => {
  const calls = []
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init })
    return { ok: true, json: async () => ({}) }
  }

  await listProjectManagerConversations('project-1')
  await createProjectManagerConversation('project-1')
  await getProjectManagerConversation('project-1', 'conversation-1')
  await sendProjectManagerMessage('project-1', 'conversation-1', 'What is blocked?')

  const base = 'http://localhost:8000/api/learner/projects/project-1/manager/conversations'
  assert.equal(calls[0].url, base)
  assert.equal(calls[0].init.method, undefined)
  assert.equal(calls[1].url, base)
  assert.equal(calls[1].init.method, 'POST')
  assert.equal(calls[2].url, `${base}/conversation-1`)
  assert.equal(calls[3].url, `${base}/conversation-1/messages`)
  assert.deepEqual(JSON.parse(calls[3].init.body), { content: 'What is blocked?' })
})
