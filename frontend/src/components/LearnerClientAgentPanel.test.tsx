import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

const api = vi.hoisted(() => ({
  getLearnerClientContext: vi.fn(),
  listLearnerClientConversations: vi.fn(),
  getLearnerClientConversation: vi.fn(),
  createLearnerClientConversation: vi.fn(),
  sendLearnerClientMessage: vi.fn(),
}))

vi.mock('../services/api/learnerClientAgent', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../services/api/learnerClientAgent')>()
  return { ...actual, ...api }
})

import { ApiError } from '../services/api/client'
import { LearnerClientAgentPanel } from './LearnerClientAgentPanel'

const releaseId = 'release-1'
const taskId = 'task-1'

const activeConversation = {
  id: 'conversation-1',
  learner_id: 'learner-1',
  project_id: 'project-1',
  release_id: releaseId,
  blueprint_id: 'blueprint-1',
  blueprint_version: 1,
  task_id: taskId,
  status: 'active' as const,
  title: 'Scope question',
  created_at: '2026-11-29T10:00:00Z',
  updated_at: '2026-11-29T10:00:00Z',
  archived_at: null,
}

const historicalConversation = {
  ...activeConversation,
  id: 'conversation-old',
  release_id: 'release-old',
  status: 'historical' as const,
  title: 'Old scope',
}

const context = {
  project_id: 'project-1',
  project_name: 'Website Refresh',
  release_id: releaseId,
  blueprint_id: 'blueprint-1',
  blueprint_version: 1,
  content_hash: null,
  approved_summary: 'Approved summary',
  objectives: [],
  included_scope: [],
  excluded_scope: [],
  persona: 'Project client',
  selected_task: {
    task_id: taskId,
    title: 'Build dashboard',
    objective: 'Build it',
    status: 'ready' as const,
  },
  authority_statement: 'Published release is authoritative.',
}

function message(id: string, content: string, senderRole: 'learner' | 'assistant' = 'learner') {
  return {
    id,
    conversation_id: activeConversation.id,
    learner_id: 'learner-1',
    project_id: 'project-1',
    release_id: releaseId,
    task_id: taskId,
    sender_id: 'learner-1',
    sender_role: senderRole,
    content,
    metadata: {},
    created_at: '2026-11-29T10:00:00Z',
  }
}

function renderPanel() {
  return render(
    <LearnerClientAgentPanel
      projectId="project-1"
      taskId={taskId}
      releaseId={releaseId}
      projectName="Website Refresh"
      taskTitle="Build dashboard"
      blueprintVersion={1}
    />,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  api.getLearnerClientContext.mockResolvedValue(context)
  api.listLearnerClientConversations.mockResolvedValue([activeConversation])
  api.getLearnerClientConversation.mockResolvedValue({
    conversation: activeConversation,
    messages: [message('message-1', 'What is approved?', 'learner')],
  })
  api.createLearnerClientConversation.mockResolvedValue(activeConversation)
  api.sendLearnerClientMessage.mockResolvedValue(message('message-2', 'Response', 'assistant'))
})

afterEach(() => cleanup())

describe('LearnerClientAgentPanel', () => {
  it('renders initial context, history, and compose controls', async () => {
    renderPanel()
    expect(await screen.findByRole('heading', { name: 'Client conversation' })).toBeTruthy()
    expect(screen.getByText('Scope question')).toBeTruthy()
    expect(await screen.findByLabelText('Message the project client')).toBeTruthy()
  })

  it('creates a conversation', async () => {
    const user = userEvent.setup()
    api.listLearnerClientConversations.mockResolvedValue([])
    api.createLearnerClientConversation.mockResolvedValue(activeConversation)
    renderPanel()
    await user.click(await screen.findByRole('button', { name: 'New conversation' }))
    await waitFor(() => expect(api.createLearnerClientConversation).toHaveBeenCalledWith('project-1', releaseId, taskId))
  })

  it('selects a conversation and loads its history', async () => {
    const user = userEvent.setup()
    api.listLearnerClientConversations.mockResolvedValue([
      activeConversation,
      { ...activeConversation, id: 'conversation-2', title: 'Second conversation' },
    ])
    renderPanel()
    await user.click(await screen.findByRole('button', { name: /Second conversation/ }))
    await waitFor(() => expect(api.getLearnerClientConversation).toHaveBeenCalledWith('project-1', 'conversation-2'))
  })

  it('submits a message and refreshes history and list', async () => {
    const user = userEvent.setup()
    renderPanel()
    const textarea = await screen.findByLabelText('Message the project client')
    await user.type(textarea, 'What should I deliver?')
    await user.click(screen.getByRole('button', { name: 'Send message' }))
    await waitFor(() => expect(api.sendLearnerClientMessage).toHaveBeenCalledWith(
      'project-1', 'conversation-1', releaseId, 'What should I deliver?', taskId,
    ))
  })

  it('blocks duplicate submissions', async () => {
    const user = userEvent.setup()
    let resolveSend!: (value: unknown) => void
    api.sendLearnerClientMessage.mockImplementation(() => new Promise((resolve) => { resolveSend = resolve }))
    renderPanel()
    const textarea = await screen.findByLabelText('Message the project client')
    await user.type(textarea, 'One submission')
    const form = textarea.closest('form')!
    form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
    form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
    await waitFor(() => expect(api.sendLearnerClientMessage).toHaveBeenCalledTimes(1))
    resolveSend(message('message-2', 'Response', 'assistant'))
  })

  it('shows refreshed history and deduplicates repeated message ids', async () => {
    api.getLearnerClientConversation.mockResolvedValue({
      conversation: activeConversation,
      messages: [
        message('message-1', 'Question'),
        message('message-1', 'Question'),
        message('message-2', 'Answer', 'assistant'),
      ],
    })
    renderPanel()
    expect(await screen.findByText('Question')).toBeTruthy()
    expect(screen.getAllByText('Question')).toHaveLength(1)
  })

  it('shows API errors and 503 provider errors clearly', async () => {
    const user = userEvent.setup()
    api.sendLearnerClientMessage.mockRejectedValueOnce(new ApiError('provider unavailable', { status: 503, detail: 'provider unavailable' }))
    api.getLearnerClientConversation.mockResolvedValue({ conversation: activeConversation, messages: [] })
    renderPanel()
    const textarea = await screen.findByLabelText('Message the project client')
    await user.type(textarea, 'Please answer')
    await user.click(screen.getByRole('button', { name: 'Send message' }))
    expect((await screen.findByRole('alert')).textContent).toContain('The project client could not complete this exchange')
  })

  it('reconciles a network timeout against persisted history', async () => {
    const user = userEvent.setup()
    api.sendLearnerClientMessage.mockRejectedValueOnce(new ApiError('request timed out', { isNetworkError: true }))
    api.getLearnerClientConversation
      .mockResolvedValueOnce({ conversation: activeConversation, messages: [] })
      .mockResolvedValueOnce({
        conversation: activeConversation,
        messages: [message('message-timeout', 'Please answer')],
      })
    renderPanel()
    const textarea = await screen.findByLabelText('Message the project client')
    await user.type(textarea, 'Please answer')
    await user.click(screen.getByRole('button', { name: 'Send message' }))
    expect((await screen.findByRole('alert')).textContent).toContain('saved')
  })

  it('recovers history and conversation-list refreshes independently', async () => {
    const user = userEvent.setup()
    api.sendLearnerClientMessage.mockResolvedValue(message('message-2', 'Answer', 'assistant'))
    api.getLearnerClientConversation
      .mockResolvedValueOnce({ conversation: activeConversation, messages: [message('message-1', 'Question')] })
      .mockRejectedValueOnce(new ApiError('history unavailable', { status: 500 }))
    api.listLearnerClientConversations.mockResolvedValue([activeConversation])
    renderPanel()
    const textarea = await screen.findByLabelText('Message the project client')
    await user.type(textarea, 'Retry refresh')
    await user.click(screen.getByRole('button', { name: 'Send message' }))
    expect(await screen.findByText(/could not refresh its history/i)).toBeTruthy()
  })

  it('keeps refreshed history when the conversation list fails', async () => {
    const user = userEvent.setup()
    api.sendLearnerClientMessage.mockResolvedValue(message('message-2', 'Answer', 'assistant'))
    api.getLearnerClientConversation.mockResolvedValue({
      conversation: activeConversation,
      messages: [message('message-1', 'Question'), message('message-2', 'Answer', 'assistant')],
    })
    api.listLearnerClientConversations
      .mockResolvedValueOnce([activeConversation])
      .mockRejectedValueOnce(new ApiError('list unavailable', { status: 503 }))
    renderPanel()
    const textarea = await screen.findByLabelText('Message the project client')
    await user.type(textarea, 'Check partial failure')
    await user.click(screen.getByRole('button', { name: 'Send message' }))
    expect(await screen.findByText(/could not refresh your conversation list/i)).toBeTruthy()
    expect(screen.getByText('Answer')).toBeTruthy()
  })

  it('shows historical release conversations as read-only', async () => {
    const boundHistorical = { ...historicalConversation, release_id: releaseId }
    api.listLearnerClientConversations.mockResolvedValue([boundHistorical])
    api.getLearnerClientConversation.mockResolvedValue({
      conversation: boundHistorical,
      messages: [message('message-old', 'Old answer', 'assistant')],
    })
    renderPanel()
    expect(await screen.findByText(/older published release and is read-only/i)).toBeTruthy()
    expect(screen.queryByRole('textbox', { name: 'Message the project client' })).toBeNull()
  })

  it('provides keyboard-accessible conversation and compose controls', async () => {
    const user = userEvent.setup()
    renderPanel()
    await user.tab()
    expect(document.activeElement?.textContent).toMatch(/New conversation/)
    await user.tab()
    await user.keyboard('{Enter}')
  })
})
