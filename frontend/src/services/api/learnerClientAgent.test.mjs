import assert from 'node:assert/strict'
import test from 'node:test'

import { setCachedSession } from '../authSession.ts'
import {
  createLearnerClientConversation,
  getLearnerClientContext,
  getLearnerClientConversation,
  listLearnerClientConversations,
  sendLearnerClientMessage,
} from './learnerClientAgent.ts'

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

test('learner client agent APIs bind context, conversations, and messages to release and task', async () => {
  const calls = []
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init })
    return { ok: true, json: async () => ({}) }
  }

  await getLearnerClientContext('project-1', 'release-1', 'task-1')
  await listLearnerClientConversations('project-1')
  await createLearnerClientConversation('project-1', 'release-1', 'task-1')
  await getLearnerClientConversation('project-1', 'conversation-1')
  await sendLearnerClientMessage('project-1', 'conversation-1', 'release-1', 'What does the client expect?', 'task-1')

  const base = 'http://localhost:8000/api/learner/projects/project-1/client-agent'
  assert.equal(calls[0].url, `${base}/context?release_id=release-1&task_id=task-1`)
  assert.equal(calls[1].url, `${base}/conversations`)
  assert.equal(calls[2].url, `${base}/conversations`)
  assert.deepEqual(JSON.parse(calls[2].init.body), {
    release_id: 'release-1',
    task_id: 'task-1',
  })
  assert.equal(calls[3].url, `${base}/conversations/conversation-1`)
  assert.equal(calls[4].url, `${base}/conversations/conversation-1/messages`)
  assert.deepEqual(JSON.parse(calls[4].init.body), {
    content: 'What does the client expect?',
    release_id: 'release-1',
    task_id: 'task-1',
  })
})

test('learner client agent API supports project-level context and conversation creation', async () => {
  const calls = []
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init })
    return { ok: true, json: async () => ({}) }
  }

  await getLearnerClientContext('project-1')
  await createLearnerClientConversation('project-1', 'release-1')

  assert.equal(calls[0].url, 'http://localhost:8000/api/learner/projects/project-1/client-agent/context')
  assert.deepEqual(JSON.parse(calls[1].init.body), {
    release_id: 'release-1',
    task_id: null,
  })
})

test('learner client agent API preserves 503 provider details', async () => {
  globalThis.fetch = async () => ({
    ok: false,
    status: 503,
    json: async () => ({ detail: 'AI provider unavailable' }),
  })

  await assert.rejects(
    sendLearnerClientMessage('project-1', 'conversation-1', 'release-1', 'Question', 'task-1'),
    (error) => error.status === 503 && error.detail === 'AI provider unavailable',
  )
})

test('learner client agent API reports network timeouts as network errors', async () => {
  globalThis.fetch = async () => {
    throw new DOMException('The operation was aborted', 'AbortError')
  }

  await assert.rejects(
    sendLearnerClientMessage('project-1', 'conversation-1', 'release-1', 'Question', 'task-1'),
    (error) => error.isNetworkError === true,
  )
})
