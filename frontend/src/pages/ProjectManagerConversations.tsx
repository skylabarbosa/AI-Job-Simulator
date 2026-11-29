import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ExternalLink, MessageCircle, Plus, Send } from 'lucide-react'

import { Button } from '../components/ui/button'
import { ApiError } from '../services/api/client'
import {
  createProjectManagerConversation,
  getProjectManagerConversation,
  listProjectManagerConversations,
  sendProjectManagerMessage,
  type ProjectManagerConversation,
  type ProjectManagerMessage,
} from '../services/api/projectManagerConversations'

const STARTER_QUESTIONS = [
  'Why is my project at risk?',
  'Which tasks are blocked and what do they depend on?',
  'What should I work on first?',
]

const INTENT_LABELS: Record<NonNullable<ProjectManagerMessage['metadata']['intent']>, string> = {
  project_status_progress: 'Project status and progress',
  task_status_blockers: 'Task status and blockers',
  task_dependencies: 'Task dependencies',
  next_action: 'Next action',
  task_priorities: 'Task priorities',
  project_risks: 'Project risks',
  requirement_changes: 'Requirement changes',
  general_project: 'Project question',
}

function messageTime(value: string): string {
  return new Date(value).toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

function conversationLabel(conversation: ProjectManagerConversation): string {
  const date = new Date(conversation.created_at)
  return `${conversation.title} · ${date.toLocaleDateString()}`
}

function sendFailureMessage(error: unknown): string {
  if (error instanceof ApiError && error.status === 503) {
    return `The Project Manager could not complete this exchange${error.detail ? `: ${error.detail}` : ''}. Your message was not saved; please retry.`
  }
  return 'Your message was not sent. Please retry.'
}

export function ProjectManagerConversations({
  projectId,
  initialPrompt,
}: {
  projectId: string
  initialPrompt?: string
}) {
  const [conversations, setConversations] = useState<ProjectManagerConversation[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [messages, setMessages] = useState<ProjectManagerMessage[]>([])
  const [loadedConversationId, setLoadedConversationId] = useState<string | null>(null)
  const [listLoading, setListLoading] = useState(true)
  const [listError, setListError] = useState<string | null>(null)
  const [historyError, setHistoryError] = useState<string | null>(null)
  const [draft, setDraft] = useState(initialPrompt ?? '')
  const [sending, setSending] = useState(false)
  const [sendError, setSendError] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [retryCount, setRetryCount] = useState(0)
  const transcriptRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let active = true
    void listProjectManagerConversations(projectId)
      .then((result) => {
        if (!active) return
        setConversations(result)
        setSelectedId((current) =>
          current && result.some((conversation) => conversation.id === current)
            ? current
            : result[0]?.id ?? null,
        )
      })
      .catch((error: unknown) => {
        console.error('Unable to load Project Manager conversations.', error)
        if (active) {
          setListError(error instanceof ApiError && error.status === 404
            ? 'This project is no longer available for conversation.'
            : 'We could not load your conversations right now.')
        }
      })
      .finally(() => {
        if (active) setListLoading(false)
      })
    return () => { active = false }
  }, [projectId, retryCount])

  useEffect(() => {
    if (!selectedId) return
    if (sending || creating) return

    let active = true
    void getProjectManagerConversation(projectId, selectedId)
      .then((result) => {
        if (!active) return
        setMessages(result.messages)
        setLoadedConversationId(selectedId)
      })
      .catch((error: unknown) => {
        console.error('Unable to load Project Manager conversation history.', error)
        if (active) {
          setHistoryError('We could not load this conversation right now.')
          setMessages([])
          setLoadedConversationId(selectedId)
        }
      })
      .finally(() => {
        if (active) setLoadedConversationId(selectedId)
      })
    return () => { active = false }
  }, [creating, projectId, retryCount, selectedId, sending])

  useEffect(() => {
    if (transcriptRef.current) {
      transcriptRef.current.scrollTop = transcriptRef.current.scrollHeight
    }
  }, [messages])

  const createConversation = async (): Promise<ProjectManagerConversation | null> => {
    setCreating(true)
    setSendError(null)
    try {
      const conversation = await createProjectManagerConversation(projectId)
      setConversations((current) => [conversation, ...current])
      setSelectedId(conversation.id)
      setMessages([])
      setLoadedConversationId(null)
      setHistoryError(null)
      return conversation
    } catch (error) {
      console.error('Unable to create Project Manager conversation.', error)
      setSendError('We could not start a conversation. Please try again.')
      return null
    } finally {
      setCreating(false)
    }
  }

  const refreshAfterSend = async (conversationId: string) => {
    const [result, updatedConversations] = await Promise.all([
      getProjectManagerConversation(projectId, conversationId),
      listProjectManagerConversations(projectId),
    ])
    setMessages(result.messages)
    setLoadedConversationId(conversationId)
    setConversations(updatedConversations)
  }

  const handleSend = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const content = draft.trim()
    if (!content || sending || creating || listLoading || historyIsLoading) return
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

      await sendProjectManagerMessage(projectId, conversationId, content)
      await refreshAfterSend(conversationId)
      setDraft('')
    } catch (error) {
      console.error('Unable to save Project Manager message.', error)
      if (conversationId) {
        try {
          const result = await getProjectManagerConversation(projectId, conversationId)
          setMessages(result.messages)
          setLoadedConversationId(conversationId)
          const wasSaved = result.messages.some((message) =>
            !previousMessageIds.has(message.id)
            && message.sender_role === 'learner'
            && message.content === content)
          if (wasSaved) setDraft('')
          setSendError(wasSaved
            ? 'Your message was saved, but the conversation could not be fully refreshed.'
            : sendFailureMessage(error))
        } catch (refreshError) {
          console.error('Unable to refresh Project Manager history after send failure.', refreshError)
          setSendError('We could not confirm whether your message was saved. Reload the conversation before retrying.')
        }
      } else {
        setSendError('Your message was not sent. Please retry.')
      }
    } finally {
      setSending(false)
    }
  }

  const handleRetry = () => {
    setListLoading(true)
    setListError(null)
    setHistoryError(null)
    setLoadedConversationId(null)
    setRetryCount((count) => count + 1)
  }
  const activeMessages = selectedId && loadedConversationId === selectedId ? messages : []
  const latestAssistant = [...activeMessages].reverse().find((message) => message.sender_role === 'assistant')
  const historyIsLoading = Boolean(selectedId) && loadedConversationId !== selectedId
  const followUpQuestions = latestAssistant?.metadata.suggested_questions ?? []

  const referenceHref = (reference: NonNullable<ProjectManagerMessage['metadata']['references']>[number]) => {
    if (reference.type === 'task') {
      return `/learner/projects/${projectId}/tasks/${reference.id}/workspace`
    }
    return `/learner/projects/${projectId}`
  }

  return (
    <section className="project-manager-chat" aria-labelledby="project-manager-chat-heading">
      <div className="project-manager-chat-header">
        <div>
          <div className="auth-eyebrow">Saved to this learner project</div>
          <h3 id="project-manager-chat-heading">Project conversations</h3>
          <p className="business-muted">
            Ask about project progress, tasks, risks, workload evidence, or requirement impacts.
          </p>
        </div>
        <Button
          variant="outline"
          onClick={() => void createConversation()}
          disabled={creating || sending || listLoading}
        >
          <Plus size={16} aria-hidden="true" />
          New conversation
        </Button>
      </div>

      {listLoading ? (
        <p className="business-muted" role="status">Loading your conversations...</p>
      ) : listError ? (
        <div className="project-manager-chat-error" role="alert">
          <p>{listError}</p>
          <Button variant="outline" onClick={handleRetry}>Retry</Button>
        </div>
      ) : (
        <>
          {conversations.length > 0 && (
            <nav className="project-manager-conversation-list" aria-label="Your conversations">
              {conversations.map((conversation) => (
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
                  {conversationLabel(conversation)}
                </button>
              ))}
            </nav>
          )}

          {historyIsLoading ? (
            <p className="business-muted" role="status">Loading conversation history...</p>
          ) : historyError ? (
            <div className="project-manager-chat-error" role="alert">
              <p>{historyError}</p>
              <Button variant="outline" onClick={handleRetry}>Retry</Button>
            </div>
          ) : (
            <div
              className="project-manager-chat-transcript"
              ref={transcriptRef}
              aria-live="polite"
              aria-label="Project Manager conversation history"
            >
              {activeMessages.length === 0 && (
                <div className="project-manager-chat-empty">
                  <MessageCircle size={22} aria-hidden="true" />
                  <div>
                    <strong>{selectedId ? 'Start with a project question' : 'Start a project conversation'}</strong>
                    <p>Your questions and follow-ups will be saved here.</p>
                    <div className="project-manager-starter-questions">
                      {STARTER_QUESTIONS.map((question) => (
                        <button
                          type="button"
                          key={question}
                          onClick={() => setDraft(question)}
                          disabled={sending || creating}
                        >
                          {question}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              )}
              {activeMessages.map((message) => (
                <article className={`project-manager-message project-manager-message-${message.sender_role}`} key={message.id}>
                  <div className="project-manager-chat-message-heading">
                    <strong>{message.sender_role === 'learner' ? 'You' : 'Project Manager Agent'}</strong>
                    <time dateTime={message.created_at}>{messageTime(message.created_at)}</time>
                  </div>
                  {message.sender_role === 'assistant' && message.metadata.intent && (
                    <p className="business-muted">
                      Topic: {INTENT_LABELS[message.metadata.intent]}
                    </p>
                  )}
                  {message.sender_role === 'assistant' && (
                    <p className="business-muted">Answer based on available project records</p>
                  )}
                  <p>{message.content}</p>
                  {message.sender_role === 'assistant' && message.metadata.needs_clarification && (
                    <p className="business-muted" role="note">
                      Clarification needed to give project-specific guidance.
                    </p>
                  )}
                  {message.sender_role === 'assistant' && message.metadata.recommendations?.length ? (
                    <section className="project-manager-chat-recommendations" aria-label="Recommendations">
                      <h4>Recommendations · advisory only</h4>
                      {message.metadata.recommendations.map((item, index) => (
                        <article className="project-manager-chat-recommendation" key={`${index}-${item.recommendation}`}>
                          <strong>{item.recommendation}</strong>
                          {item.reasoning.length > 0 && (
                            <>
                              <h5>Why</h5>
                              <ul>{item.reasoning.map((reason, reasonIndex) => <li key={reasonIndex}>{reason}</li>)}</ul>
                            </>
                          )}
                          {item.evidence.length > 0 && (
                            <>
                              <h5>Supporting project evidence</h5>
                              <ul>{item.evidence.map((evidence, evidenceIndex) => <li key={evidenceIndex}>{evidence}</li>)}</ul>
                            </>
                          )}
                        </article>
                      ))}
                    </section>
                  ) : null}
                  {message.sender_role === 'assistant' && message.metadata.references && (
                    <nav className="project-manager-chat-references" aria-label="Referenced project records">
                      <strong>Project records</strong>
                      {message.metadata.references.map((reference) => (
                        <a
                          href={referenceHref(reference)}
                          key={`${reference.type}-${reference.id}`}
                        >
                          <ExternalLink size={14} aria-hidden="true" />
                          {reference.label}
                        </a>
                      ))}
                    </nav>
                  )}
                </article>
              ))}
              {latestAssistant && followUpQuestions.length > 0 && (
                <div className="project-manager-starter-questions" aria-label="Suggested follow-up questions">
                  {followUpQuestions.map((question) => (
                    <button
                      type="button"
                      key={question}
                      onClick={() => setDraft(question)}
                      disabled={sending || creating}
                    >
                      {question}
                    </button>
                  ))}
                </div>
              )}
              {sending && <p className="business-muted" role="status">Reviewing current project evidence...</p>}
            </div>
          )}

          {!historyError && (
            <form className="project-manager-chat-compose" onSubmit={(event) => void handleSend(event)}>
              <label htmlFor="project-manager-chat-draft">Your message</label>
              <textarea
                id="project-manager-chat-draft"
                maxLength={4_000}
                onChange={(event) => setDraft(event.target.value)}
                placeholder="Ask about your tasks, blockers, priorities, or deliverables..."
                value={draft}
                disabled={sending || creating || historyIsLoading}
              />
              <div className="project-manager-chat-compose-footer">
                <span className="business-muted">{draft.length}/4000</span>
                <Button type="submit" disabled={sending || creating || historyIsLoading || !draft.trim()}>
                  <Send size={16} aria-hidden="true" />
                  {sending ? 'Thinking...' : 'Ask Project Manager'}
                </Button>
              </div>
              {sendError && <p className="auth-error" role="alert">{sendError}</p>}
            </form>
          )}
        </>
      )}
    </section>
  )
}
