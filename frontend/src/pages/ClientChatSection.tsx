import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { Bot, CheckCircle2, Lightbulb, MessageCircle, Send, ShieldQuestion } from 'lucide-react'

import { Button } from '../components/ui/button'
import {
  ensureClientChatConversation,
  getClientChatConversation,
  sendClientChatMessage,
  type ClientChatMessage,
} from '../services/api/clientChat'
import { ApiError } from '../services/api/client'

const EMPTY_MESSAGES: ClientChatMessage[] = []

function sendFailureMessage(error: unknown): string {
  if (error instanceof ApiError && error.status === 503) {
    return error.detail
      ? `The AI Client Agent is temporarily unavailable: ${error.detail}`
      : 'The AI Client Agent is temporarily unavailable. Please try again shortly.'
  }
  if (error instanceof ApiError && error.isNetworkError) {
    return 'The request could not reach the Client Agent. Check your connection and retry.'
  }
  return 'Your message was not sent. Please retry.'
}

interface ClientChatSectionProps {
  projectId: string
  submissionId: string | null
  submissionLoading: boolean
  submissionError: string | null
  onRetrySubmission: () => void
}

function messageTime(value: string): string {
  return new Date(value).toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

export function ClientChatSection({
  projectId,
  submissionId,
  submissionLoading,
  submissionError,
  onRetrySubmission,
}: ClientChatSectionProps) {
  const [loadedConversation, setLoadedConversation] = useState<{
    key: string
    conversationId: string | null
    messages: ClientChatMessage[]
    error: string | null
  }>({ key: '', conversationId: null, messages: [], error: null })
  const [draft, setDraft] = useState('')
  const [sending, setSending] = useState(false)
  const [sendError, setSendError] = useState<string | null>(null)
  const [retryCount, setRetryCount] = useState(0)
  const transcriptRef = useRef<HTMLDivElement>(null)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const loadKey = `${projectId}:${submissionId ?? ''}:${retryCount}`
  const loadedConversationMatches = loadedConversation.key === loadKey
  const conversationId = loadedConversationMatches ? loadedConversation.conversationId : null
  const messages = loadedConversationMatches ? loadedConversation.messages : EMPTY_MESSAGES
  const loadError = loadedConversationMatches ? loadedConversation.error : null
  const conversationLoading =
    Boolean(submissionId) && !submissionLoading && !submissionError && !loadedConversationMatches

  useEffect(() => {
    if (submissionLoading || submissionError || !submissionId) return
    let active = true

    void ensureClientChatConversation(projectId, submissionId)
      .then((conversation) => getClientChatConversation(conversation.id))
      .then((result) => {
        if (!active) return
        setLoadedConversation({
          key: loadKey,
          conversationId: result.conversation.id,
          messages: result.messages,
          error: null,
        })
      })
      .catch((error: unknown) => {
        console.error('Unable to load client chat conversation.', error)
        if (active) {
          setLoadedConversation({
            key: loadKey,
            conversationId: null,
            messages: [],
            error: 'We could not load this conversation right now.',
          })
        }
      })

    return () => {
      active = false
    }
  }, [loadKey, projectId, submissionError, submissionId, submissionLoading])

  useEffect(() => {
    const transcript = transcriptRef.current
    if (transcript) transcript.scrollTop = transcript.scrollHeight
  }, [messages])

  /* Auto-resize textarea */
  useEffect(() => {
    const textarea = textareaRef.current
    if (!textarea) return
    textarea.style.height = 'auto'
    textarea.style.height = `${Math.min(textarea.scrollHeight, 160)}px`
  }, [draft])

  const handleSend = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const content = draft.trim()
    if (!conversationId || !content || sending) return

    setSending(true)
    setSendError(null)
    const previousMessageIds = new Set(messages.map((message) => message.id))
    try {
      await sendClientChatMessage(conversationId, content)
      setDraft('')
      const result = await getClientChatConversation(conversationId)
      setLoadedConversation((current) =>
        current.key === loadKey ? { ...current, messages: result.messages } : current,
      )
    } catch (error) {
      console.error('Unable to complete the client agent turn.', error)
      try {
        const result = await getClientChatConversation(conversationId)
        const saved = result.messages.some(
          (message) =>
            !previousMessageIds.has(message.id) &&
            message.sender_role === 'client' &&
            message.content === content,
        )
        setLoadedConversation((current) =>
          current.key === loadKey ? { ...current, messages: result.messages } : current,
        )
        if (saved) {
          setDraft('')
          setSendError('Your message was saved, but the AI could not reply. Please try again later.')
        } else {
          setSendError(sendFailureMessage(error))
        }
      } catch (refreshError) {
        console.error('Unable to refresh client chat after a failed agent turn.', refreshError)
        setSendError(
          'We could not confirm whether your message was sent. Refresh the conversation before retrying.',
        )
      }
    } finally {
      setSending(false)
    }
  }

  const handleComposerKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key !== 'Enter' || (!event.ctrlKey && !event.metaKey)) return
    event.preventDefault()
    event.currentTarget.form?.requestSubmit()
  }

  /* ================================================================ */
  /*  Render                                                           */
  /* ================================================================ */
  return (
    <section className="cc-section" aria-labelledby="client-chat-title">
      {/* ---- Header ---- */}
      <div className="cc-header">
        <div className="cc-header-left">
          <span className="cc-agent-dot" />
          <h2 id="client-chat-title">Client Chat</h2>
          <span className="cc-header-tag">AI · Evidence-grounded</span>
        </div>
      </div>

      {/* ---- States ---- */}
      {submissionLoading ? (
        <div className="cc-state" role="status">
          <div className="cc-typing-dots">
            <span /><span /><span />
          </div>
          <span>Loading your client submission…</span>
        </div>
      ) : submissionError ? (
        <div className="cc-state cc-state--error" role="alert">
          <p>We could not confirm the client submission for this conversation.</p>
          <Button variant="outline" onClick={onRetrySubmission}>
            Retry
          </Button>
        </div>
      ) : !submissionId ? (
        <div className="cc-state cc-state--empty">
          <MessageCircle size={22} aria-hidden="true" />
          <div>
            <strong>No client submission yet</strong>
            <p>Complete the project intake to start a conversation about this project.</p>
          </div>
        </div>
      ) : conversationLoading ? (
        <div className="cc-state" role="status">
          <div className="cc-typing-dots">
            <span /><span /><span />
          </div>
          <span>Loading conversation…</span>
        </div>
      ) : loadError ? (
        <div className="cc-state cc-state--error" role="alert">
          <p>{loadError}</p>
          <Button variant="outline" onClick={() => setRetryCount((count) => count + 1)}>
            Retry
          </Button>
        </div>
      ) : (
        <>
          {/* ---- Transcript ---- */}
          <div
            className="cc-transcript"
            ref={transcriptRef}
            aria-live="polite"
            aria-label="Conversation history"
          >
            {messages.length === 0 ? (
              <div className="cc-welcome">
                <div className="cc-welcome-avatar">
                  <Bot size={28} aria-hidden="true" />
                </div>
                <h3>Start the conversation</h3>
                <p>Your messages will remain here when you return to this project.</p>
              </div>
            ) : (
              messages.map((message) => {
                const isClient = message.sender_role === 'client'
                const hasEvidence =
                  !isClient &&
                  ((message.agent_metadata.confirmed_information?.length ?? 0) +
                    (message.agent_metadata.ai_suggestions?.length ?? 0) +
                    (message.agent_metadata.assumptions?.length ?? 0)) >
                    0

                return (
                  <article
                    className={`cc-bubble${isClient ? ' cc-bubble--user' : ' cc-bubble--agent'}`}
                    key={message.id}
                  >
                    {/* Avatar */}
                    {!isClient && (
                      <span className="cc-bubble-avatar">
                        <Bot size={16} aria-hidden="true" />
                      </span>
                    )}

                    <div className="cc-bubble-body">
                      <div className="cc-bubble-head">
                        <strong>{isClient ? 'You' : 'Client Agent'}</strong>
                        <time dateTime={message.created_at}>
                          {messageTime(message.created_at)}
                        </time>
                      </div>
                      <p>{message.content}</p>

                      {/* Workflow badge */}
                      {!isClient && message.agent_metadata.workflow && (
                        <div className="cc-evidence-block">
                          {message.agent_metadata.workflow.status ===
                            'blueprint_ready_for_review' && (
                            <p className="cc-evidence-item cc-evidence-item--success">
                              <CheckCircle2 size={14} aria-hidden="true" />
                              <strong>Blueprint ready:</strong> v
                              {message.agent_metadata.workflow.blueprint_version} is ready for
                              review.
                            </p>
                          )}
                          {message.agent_metadata.workflow.status === 'revision_requested' && (
                            <p className="cc-evidence-item">
                              <strong>Revision recorded:</strong> an immutable revision workflow was
                              requested.
                            </p>
                          )}
                          {message.agent_metadata.workflow.status === 'requirements_incomplete' && (
                            <p className="cc-evidence-item cc-evidence-item--warn">
                              <strong>Planning status:</strong> more requirement information is
                              needed.
                            </p>
                          )}
                          {(message.agent_metadata.workflow.status === 'blocked' ||
                            message.agent_metadata.workflow.status === 'revision_blocked') && (
                            <p className="cc-evidence-item cc-evidence-item--error">
                              <strong>Workflow status:</strong>{' '}
                              {message.agent_metadata.workflow.error ??
                                'Could not complete this step.'}
                            </p>
                          )}
                        </div>
                      )}

                      {/* Evidence / suggestions */}
                      {hasEvidence && (
                        <div className="cc-evidence-block">
                          {(message.agent_metadata.confirmed_information ?? []).map((item) => (
                            <p
                              className="cc-evidence-item cc-evidence-item--confirmed"
                              key={`${item.source_reference}:${item.evidence_text}`}
                            >
                              <CheckCircle2 size={13} aria-hidden="true" />
                              <strong>Client-confirmed:</strong> {item.statement}
                              <small>
                                Evidence: <q>{item.evidence_text}</q>
                              </small>
                            </p>
                          ))}
                          {(message.agent_metadata.ai_suggestions ?? []).map((item, index) => (
                            <p className="cc-evidence-item cc-evidence-item--suggestion" key={`suggestion:${index}`}>
                              <Lightbulb size={13} aria-hidden="true" />
                              <strong>AI suggestion:</strong> {item.text}
                            </p>
                          ))}
                          {(message.agent_metadata.assumptions ?? []).map((item, index) => (
                            <p className="cc-evidence-item cc-evidence-item--assumption" key={`assumption:${index}`}>
                              <ShieldQuestion size={13} aria-hidden="true" />
                              <strong>Assumption to confirm:</strong> {item.text}
                            </p>
                          ))}
                        </div>
                      )}
                    </div>
                  </article>
                )
              })
            )}

            {/* Typing indicator while sending */}
            {sending && (
              <div className="cc-bubble cc-bubble--agent cc-bubble--typing">
                <span className="cc-bubble-avatar">
                  <Bot size={16} aria-hidden="true" />
                </span>
                <div className="cc-bubble-body">
                  <div className="cc-typing-dots">
                    <span /><span /><span />
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* ---- Suggestions ---- */}
          <div className="cc-suggestions" aria-label="Suggested conversation starters">
            <span className="cc-suggestions-label">Not sure where to begin?</span>
            <div className="cc-suggestions-row">
              {[
                'Help me clarify the project goals',
                'What information do you need from me?',
                'Suggest the next best step',
              ].map((suggestion) => (
                <button
                  key={suggestion}
                  type="button"
                  className="cc-suggestion-pill"
                  disabled={!conversationId || sending}
                  onClick={() => {
                    setDraft(suggestion)
                    setSendError(null)
                  }}
                >
                  {suggestion}
                </button>
              ))}
            </div>
          </div>

          {/* ---- Composer ---- */}
          <form className="cc-compose" onSubmit={(event) => void handleSend(event)}>
            <div className="cc-compose-inner">
              <textarea
                ref={textareaRef}
                id="client-chat-message"
                value={draft}
                onChange={(event) => {
                  setDraft(event.target.value)
                  setSendError(null)
                }}
                maxLength={4000}
                placeholder="Write a message…"
                rows={1}
                disabled={!conversationId || sending}
                onKeyDown={handleComposerKeyDown}
              />
              <button
                type="submit"
                className="cc-send-btn"
                disabled={!conversationId || !draft.trim() || sending}
                aria-label="Send message"
              >
                <Send size={18} aria-hidden="true" />
              </button>
            </div>
            <div className="cc-compose-meta">
              <span>{draft.length}/4,000</span>
              <span>Ctrl+Enter to send</span>
            </div>
            {sendError && (
              <p className="cc-send-error" role="alert">
                {sendError}
              </p>
            )}
          </form>
        </>
      )}
    </section>
  )
}
