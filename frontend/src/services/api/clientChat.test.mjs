import assert from 'node:assert/strict'
import test from 'node:test'

import { setCachedSession } from '../authSession.ts'
import {
  ensureClientChatConversation,
  getClientChatConversation,
  sendClientChatMessage,
} from './clientChat.ts'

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

test('client chat APIs create by project and submission, retrieve history, and send messages', async () => {
  const calls = []
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init })
    return { ok: true, json: async () => ({}) }
  }

  await ensureClientChatConversation('project-1', 'submission-1')
  await getClientChatConversation('conversation-1')
  await sendClientChatMessage('conversation-1', 'Hello')

  assert.equal(calls[0].url, 'http://localhost:8000/api/client-chat/conversations')
  assert.equal(calls[0].init.method, 'POST')
  assert.deepEqual(JSON.parse(calls[0].init.body), {
    project_id: 'project-1',
    submission_id: 'submission-1',
  })
  assert.equal(calls[1].url, 'http://localhost:8000/api/client-chat/conversations/conversation-1')
  assert.equal(calls[2].url, 'http://localhost:8000/api/client-chat/conversations/conversation-1/messages')
  assert.deepEqual(JSON.parse(calls[2].init.body), { content: 'Hello' })
})
