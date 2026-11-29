import { useEffect, useRef, useState, type FormEvent } from 'react'
import { BriefcaseBusiness, Plus, RotateCcw, Send } from 'lucide-react'

import { Button } from './ui/button'
import { ApiError } from '../services/api/client'
import {
  createLearnerClientConversation,
  getLearnerClientContext,
  getLearnerClientConversation,
  listLearnerClientConversations,
  sendLearnerClientMessage,
  type LearnerClientContext,
  type LearnerClientConversation,
  type LearnerClientMessage,
} from '../services/api/learnerClientAgent'

interface LearnerClientAgentPanelProps {
  projectId: string
  taskId: string
  releaseId: string | null
  projectName: string
  taskTitle: string
  blueprintVersion: number | null
}

function messageTime(value: string): string {
  return new Date(value).toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

function sendFailureMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 409) return 'This conversation is no longer active for the published release. Start a new conversation for the current release.'
    if (error.status === 404) return 'The task or published release is no longer available.'
    if (error.status === 503) return `The project client could not complete this exchange${error.detail ? `: ${error.detail}` : ''}. Your message was not saved; please retry.`
  }
  return 'Your message was not sent. Please retry.'
}

function deduplicateMessages(messages: LearnerClientMessage[]): LearnerClientMessage[] {
  const byId = new Map<string, LearnerClientMessage>()
  for (const message of messages) byId.set(message.id, message)
  return Array.from(byId.values())
}

export function LearnerClientAgentPanel({
  projectId,
  taskId,
  releaseId,
  projectName,
  taskTitle,
  blueprintVersion,
}: LearnerClientAgentPanelProps) {
  const [context, setContext] = useState<LearnerClientContext | null>(null)
  const [conversations, setConversations] = useState<LearnerClientConversation[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [messages, setMessages] = useState<LearnerClientMessage[]>([])
  const [loadedConversationId, setLoadedConversationId] = useState<string | null>(null)
  const [loadingContext, setLoadingContext] = useState(true)
  const [loadingHistory, setLoadingHistory] = useState(false)
  const [loadingList, setLoadingList] = useState(true)
  const [contextError, setContextError] = useState<string | null>(null)
  const [listError, setListError] = useState<string | null>(null)
  const [historyError, setHistoryError] = useState<string | null>(null)
  const [sendError, setSendError] = useState<string | null>(null)
  const [draft, setDraft] = useState('')
  const [creating, setCreating] = useState(false)
  const [sending, setSending] = useState(false)
  const [contextRetryCount, setContextRetryCount] = useState(0)
  const [listRetryCount, setListRetryCount] = useState(0)
  const [historyRetryCount, setHistoryRetryCount] = useState(0)
  const sendingRef = useRef(false)
  const transcriptRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let active = true
    setLoadingContext(true)
    setContextError(null)
    void getLearnerClientContext(projectId, releaseId ?? undefined, taskId)
      .then((result) => {
        if (!active) return
        setContext(result)
      })
      .catch((error: unknown) => {
        if (!active) return
        console.error('Unable to load simulated client context.', error)
        setContextError(error instanceof ApiError && (error.status === 404 || error.status === 409)
          ? 'The published release or task is no longer active. Return to the project workspace to use the current published release.'
          : 'We could not load the project client context right now.')
      })
      .finally(() => {
        if (active) setLoadingContext(false)
      })
    return () => { active = false }
  }, [projectId, releaseId, contextRetryCount, taskId])

  useEffect(() => {
    let active = true
    setLoadingList(true)
    setListError(null)
    void listLearnerClientConversations(projectId)
      .then((result) => {
        if (!active) return
        setConversations(result)
      })
      .catch((error: unknown) => {
        if (!active) return
        console.error('Unable to load simulated client conversations.', error)
        setListError(error instanceof ApiError && error.status === 404
          ? 'The published project is no longer available.'
          : 'We could not load your previous conversations right now.')
      })
      .finally(() => {
        if (active) setLoadingList(false)
      })
    return () => { active = false }
  }, [projectId, listRetryCount])

  const boundReleaseId = context?.release_id ?? releaseId
  const boundConversations = boundReleaseId
    ? conversations.filter((conversation) =>
      conversation.release_id === boundReleaseId && conversation.task_id === taskId)
    : []

  useEffect(() => {
    setSelectedId((current) => {
      if (current && boundConversations.some((conversation) => conversation.id === current)) return current
      return boundConversations[0]?.id ?? null
    })
  }, [boundConversations.map((conversation) => conversation.id).join('|')])

  useEffect(() => {
    if (!selectedId || !boundReleaseId) {
      setLoadingHistory(false)
      setMessages([])
      setLoadedConversationId(null)
      setHistoryError(null)
      return
    }
    let active = true
    setLoadingHistory(true)
    setHistoryError(null)
    setMessages([])
    setLoadedConversationId(null)
    void getLearnerClientConversation(projectId, selectedId)
      .then((result) => {
        if (!active) return
        setMessages(deduplicateMessages(result.messages))
        setLoadedConversationId(selectedId)
      })
      .catch((error: unknown) => {
        if (!active) return
        console.error('Unable to load simulated client history.', error)
        setMessages([])
        setLoadedConversationId(selectedId)
        setHistoryError('We could not load this conversation right now.')
      })
      .finally(() => {
        if (active) setLoadingHistory(false)
      })
    return () => { active = false }
  }, [boundReleaseId, projectId, historyRetryCount, selectedId])

  useEffect(() => {
    if (transcriptRef.current) {
      transcriptRef.current.scrollTop = transcriptRef.current.scrollHeight
    }
  }, [messages, sending])

  const createConversation = async (): Promise<LearnerClientConversation | null> => {
    if (!boundReleaseId) return null
    setCreating(true)
    setSendError(null)
    try {
      const conversation = await createLearnerClientConversation(projectId, boundReleaseId, taskId)
      setConversations((current) => [conversation, ...current])
      setSelectedId(conversation.id)
      setMessages([])
      setLoadedConversationId(null)
      setHistoryError(null)
      return conversation
    } catch (error) {
      console.error('Unable to create simulated client conversation.', error)
      setSendError(error instanceof ApiError && (error.status === 404 || error.status === 409)
        ? 'The published release or task is no longer active. A new conversation cannot be created.'
        : 'We could not start a conversation. Please retry.')
      return null
    } finally {
      setCreating(false)
    }
  }

  const refreshAfterSend = async (conversationId: string) => {
    const [historyResult, listResult] = await Promise.allSettled([
      getLearnerClientConversation(projectId, conversationId),
      listLearnerClientConversations(projectId),
    ])
    let historyFailed = false
    let listFailed = false

    if (historyResult.status === 'fulfilled') {
      setMessages(deduplicateMessages(historyResult.value.messages))
      setLoadedConversationId(conversationId)
      setHistoryError(null)
    } else {
      historyFailed = true
      setHistoryError('The exchange may have been saved, but we could not refresh its history.')
    }

    if (listResult.status === 'fulfilled') {
      setConversations(listResult.value)
      setListError(null)
    } else {
      listFailed = true
      setListError('The exchange was sent, but we could not refresh your conversation list.')
    }

    if (historyFailed || listFailed) {
      throw new Error('Partial refresh failure')
    }
  }

  const handleSend = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const content = draft.trim()
    if (!content || sendingRef.current || creating || loadingContext || loadingHistory || !boundReleaseId) return
    sendingRef.current = true
    setSending(true)
    setSendError(null)
    let conversationId = selectedId
    const previousMessageIds = new Set(
      (loadedConversationId === conversationId ? messages : []).map((message) => message.id),
    )
    try {
      if (!conversationId) {
        const conversation = await createConversation()
        if (!conversation) return
        conversationId = conversation.id
      }
      await sendLearnerClientMessage(projectId, conversationId, boundReleaseId, content, taskId)
      try {
        await refreshAfterSend(conversationId)
        setDraft('')
      } catch {
        setSendError('Your message was sent, but the conversation view could not be fully refreshed. Retry refresh.')
      }
    } catch (error) {
      console.error('Unable to send simulated client message.', error)
      if (conversationId) {
        try {
          const result = await getLearnerClientConversation(projectId, conversationId)
          setMessages(deduplicateMessages(result.messages))
          setLoadedConversationId(conversationId)
          setHistoryError(null)
          const wasSaved = result.messages.some((message) =>
            !previousMessageIds.has(message.id)
            && message.sender_role === 'learner'
            && message.content === content)
          if (wasSaved) {
            setDraft('')
            try {
              const updatedConversations = await listLearnerClientConversations(projectId)
              setConversations(updatedConversations)
              setListError(null)
            } catch {
              setListError('Your exchange was saved, but we could not refresh your conversation list.')
            }
            setSendError('Your message was saved, but part of the conversation view could not be refreshed.')
          } else {
            setSendError(sendFailureMessage(error))
          }
        } catch (refreshError) {
          console.error('Unable to confirm simulated client message state.', refreshError)
          setSendError('We could not confirm whether your message was saved. Reload this conversation before retrying.')
        }
      } else {
        setSendError(sendFailureMessage(error))
      }
    } finally {
      sendingRef.current = false
      setSending(false)
    }
  }

  const handleContextRetry = () => setContextRetryCount((count) => count + 1)
  const handleListRetry = () => setListRetryCount((count) => count + 1)
  const handleHistoryRetry = () => setHistoryRetryCount((count) => count + 1)

  const activeMessages = selectedId && loadedConversationId === selectedId ? messages : []
  const selectedConversation = boundConversations.find((conversation) => conversation.id === selectedId)
  const isHistorical = selectedConversation?.status !== 'active'

  return (
    <section className="learner-client-agent" aria-labelledby="learner-client-agent-heading">
      <header className="learner-client-agent-header">
        <div className="learner-client-agent-title">
          <span className="learner-client-agent-icon" aria-hidden="true"><BriefcaseBusiness size={18} /></span>
          <div>
            <p className="auth-eyebrow">Simulated project client</p>
            <h2 id="learner-client-agent-heading">Client conversation</h2>
          </div>
        </div>
        <Button
          variant="outline"
          onClick={() => void createConversation()}
          disabled={creating || sending || loadingContext || !boundReleaseId}
          aria-busy={creating}
        >
          <Plus size={16} aria-hidden="true" />
          New conversation
        </Button>
      </header>

      <div className="learner-client-agent-context" aria-label="Conversation project context">
        <div><span>Project</span><strong>{context?.project_name ?? projectName}</strong></div>
        <div><span>Task</span><strong>{context?.selected_task?.title ?? taskTitle}</strong></div>
        <div><span>Published release</span><strong>v{blueprintVersion ?? context?.blueprint_version ?? 'unavailable'}</strong></div>
      </div>

      {loadingContext ? (
        <p className="learner-client-agent-status" role="status">Loading client context and conversations...</p>
      ) : contextError ? (
        <div className="learner-client-agent-error" role="alert">
          <p>{contextError}</p>
          <Button variant="outline" onClick={handleContextRetry}><RotateCcw size={15} aria-hidden="true" /> Retry</Button>
        </div>
      ) : (
        <div className="learner-client-agent-layout">
          {listError && (
            <div className="learner-client-agent-error" role="alert">
              <p>{listError}</p>
              <Button variant="outline" onClick={handleListRetry}><RotateCcw size={15} aria-hidden="true" /> Retry conversations</Button>
            </div>
          )}
          <nav className="learner-client-agent-history" aria-label="Task conversation history">
            <p className="learner-client-agent-history-label">Conversations</p>
            {loadingList ? (
              <p className="business-muted" role="status">Loading conversations...</p>
            ) : boundConversations.length === 0 ? (
              <p className="business-muted">No previous conversation for this task and release.</p>
            ) : (
              boundConversations.map((conversation) => (
                <button
                  type="button"
                  key={conversation.id}
                  className={conversation.id === selectedId ? 'is-selected' : ''}
                  aria-current={conversation.id === selectedId ? 'page' : undefined}
                  onClick={() => {
                    setSelectedId(conversation.id)
                    setDraft('')
                    setSendError(null)
                    setHistoryError(null)
                  }}
                >
                  <strong>{conversation.title}</strong>
                  <span>{conversation.status === 'active' ? 'Active' : 'Historical'} · {new Date(conversation.updated_at).toLocaleDateString()}</span>
                </button>
              ))
            )}
          </nav>

          <div className="learner-client-agent-conversation">
            {loadingHistory ? (
              <p className="learner-client-agent-status" role="status">Loading conversation history...</p>
            ) : historyError ? (
              <div className="learner-client-agent-error" role="alert">
                <p>{historyError}</p>
                <Button variant="outline" onClick={handleHistoryRetry}>Retry</Button>
              </div>
            ) : (
              <>
                {isHistorical && (
                  <p className="learner-client-agent-historical" role="note">
                    This conversation belongs to an older published release and is read-only.
                  </p>
                )}
                <div
                  className="learner-client-agent-transcript"
                  ref={transcriptRef}
                  aria-live="polite"
                  aria-label="Simulated project client conversation history"
                >
                  {activeMessages.length === 0 ? (
                    <div className="learner-client-agent-empty">
                      <BriefcaseBusiness size={24} aria-hidden="true" />
                      <div>
                        <strong>{selectedId ? 'Ask the project client' : 'Start a client conversation'}</strong>
                        <p>Clarify approved scope and stakeholder priorities for this task. The client responds from the published project release.</p>
                      </div>
                    </div>
                  ) : activeMessages.map((message) => (
                    <article
                      className={`learner-client-agent-message learner-client-agent-message-${message.sender_role}`}
                      key={message.id}
                    >
                      <div className="learner-client-agent-message-heading">
                        <strong>{message.sender_role === 'learner' ? 'You' : 'Project client'}</strong>
                        <time dateTime={message.created_at}>{messageTime(message.created_at)}</time>
                      </div>
                      <p>{message.content}</p>
                    </article>
                  ))}
                  {sending && <p className="learner-client-agent-status" role="status">The project client is responding...</p>}
                </div>

                {!isHistorical && (
                  <form className="learner-client-agent-compose" onSubmit={(event) => void handleSend(event)}>
                    <label htmlFor="learner-client-agent-draft">Message the project client</label>
                    <textarea
                      id="learner-client-agent-draft"
                      maxLength={4000}
                      value={draft}
                      onChange={(event) => setDraft(event.target.value)}
                      placeholder="Ask about approved scope, deliverables, or stakeholder priorities..."
                      disabled={sending || creating || loadingHistory || !boundReleaseId}
                    />
                    <div className="learner-client-agent-compose-footer">
                      <span className="business-muted">{draft.length}/4000</span>
                      <Button type="submit" disabled={sending || creating || loadingHistory || !draft.trim() || !boundReleaseId}>
                        <Send size={16} aria-hidden="true" />
                        {sending ? 'Sending...' : 'Send message'}
                      </Button>
                    </div>
                    {sendError && <p className="auth-error" role="alert">{sendError}</p>}
                  </form>
                )}
              </>
            )}
          </div>
        </div>
      )}
    </section>
  )
}
