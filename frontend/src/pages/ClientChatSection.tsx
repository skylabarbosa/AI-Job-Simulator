import { useEffect, useRef, useState, type FormEvent } from 'react'
import { MessageCircle, Send } from 'lucide-react'

import { Button } from '../components/ui/button'
import {
  ensureClientChatConversation,
  getClientChatConversation,
  sendClientChatMessage,
  type ClientChatMessage,
} from '../services/api/clientChat'

const EMPTY_MESSAGES: ClientChatMessage[] = []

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
  const loadKey = `${projectId}:${submissionId ?? ''}:${retryCount}`
  const loadedConversationMatches = loadedConversation.key === loadKey
  const conversationId = loadedConversationMatches ? loadedConversation.conversationId : null
  const messages = loadedConversationMatches ? loadedConversation.messages : EMPTY_MESSAGES
  const loadError = loadedConversationMatches ? loadedConversation.error : null
  const conversationLoading = Boolean(submissionId)
    && !submissionLoading
    && !submissionError
    && !loadedConversationMatches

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

    return () => { active = false }
  }, [loadKey, projectId, submissionError, submissionId, submissionLoading])

  useEffect(() => {
    const transcript = transcriptRef.current
    if (transcript) transcript.scrollTop = transcript.scrollHeight
  }, [messages])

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
      setLoadedConversation((current) => current.key === loadKey
        ? { ...current, messages: result.messages }
        : current)
    } catch (error) {
      console.error('Unable to complete the client agent turn.', error)
      try {
        const result = await getClientChatConversation(conversationId)
        const saved = result.messages.some((message) =>
          !previousMessageIds.has(message.id)
          && message.sender_role === 'client'
          && message.content === content)
        setLoadedConversation((current) => current.key === loadKey
          ? { ...current, messages: result.messages }
          : current)
        if (saved) {
          setDraft('')
          setSendError('Your message was saved, but the AI could not reply. Please try again later.')
        } else {
          setSendError('Your message was not sent. Please retry.')
        }
      } catch (refreshError) {
        console.error('Unable to refresh client chat after a failed agent turn.', refreshError)
        setSendError('We could not confirm whether your message was sent. Refresh the conversation before retrying.')
      }
    } finally {
      setSending(false)
    }
  }

  return (
    <section className="dataset-section client-chat-section" aria-labelledby="client-chat-title">
      <div className="dataset-header">
        <div>
          <div className="auth-eyebrow">Project conversation</div>
          <h2 id="client-chat-title">Client chat</h2>
          <p className="business-muted">Your conversation is saved to this project and its client submission.</p>
        </div>
        <span className="client-chat-status">AI client agent · Evidence-grounded</span>
      </div>

      {submissionLoading ? (
        <div className="client-chat-loading" role="status">Loading your client submission...</div>
      ) : submissionError ? (
        <div className="client-chat-error" role="alert">
          <p>We could not confirm the client submission for this conversation.</p>
          <Button variant="outline" onClick={onRetrySubmission}>Retry</Button>
        </div>
      ) : !submissionId ? (
        <div className="client-chat-empty">
          <MessageCircle size={22} aria-hidden="true" />
          <div>
            <strong>No client submission yet</strong>
            <p>Complete the project intake to start a conversation about this project.</p>
          </div>
        </div>
      ) : conversationLoading ? (
        <div className="client-chat-loading" role="status">Loading conversation...</div>
      ) : loadError ? (
        <div className="client-chat-error" role="alert">
          <p>{loadError}</p>
          <Button variant="outline" onClick={() => setRetryCount((count) => count + 1)}>Retry</Button>
        </div>
      ) : (
        <>
          <div className="client-chat-transcript" ref={transcriptRef} aria-live="polite" aria-label="Conversation history">
            {messages.length === 0 ? (
              <div className="client-chat-empty">
                <MessageCircle size={22} aria-hidden="true" />
                <div>
                  <strong>Start the conversation</strong>
                  <p>Your messages will remain here when you return to this project.</p>
                </div>
              </div>
            ) : messages.map((message) => (
              <article
                className={`client-chat-message${message.sender_role === 'client' ? ' client-chat-message-client' : ''}`}
                key={message.id}
              >
                <div className="client-chat-message-heading">
                  <strong>{message.sender_role === 'client' ? 'You' : 'SkillUp'}</strong>
                  <time dateTime={message.created_at}>{messageTime(message.created_at)}</time>
                </div>
                <p>{message.content}</p>
                {message.sender_role === 'assistant' && message.agent_metadata.workflow && (
                  <div className="client-chat-agent-evidence">
                    {message.agent_metadata.workflow.status === 'blueprint_ready_for_review' ? (
                      <p><strong>Blueprint ready:</strong> v{message.agent_metadata.workflow.blueprint_version} is ready for exact-version review.</p>
                    ) : message.agent_metadata.workflow.status === 'revision_requested' ? (
                      <p><strong>Revision recorded:</strong> an immutable revision workflow was requested for this blueprint.</p>
                    ) : message.agent_metadata.workflow.status === 'requirements_incomplete' ? (
                      <p><strong>Planning status:</strong> more requirement information is needed before planning.</p>
                    ) : message.agent_metadata.workflow.status === 'blocked' || message.agent_metadata.workflow.status === 'revision_blocked' ? (
                      <p><strong>Workflow status:</strong> {message.agent_metadata.workflow.error ?? 'The existing workflow could not complete this step.'}</p>
                    ) : null}
                  </div>
                )}
                {message.sender_role === 'assistant'
                  && ((message.agent_metadata.confirmed_information?.length ?? 0)
                    + (message.agent_metadata.ai_suggestions?.length ?? 0)
                    + (message.agent_metadata.assumptions?.length ?? 0)) > 0 && (
                  <div className="client-chat-agent-evidence">
                    {(message.agent_metadata.confirmed_information ?? []).map((item) => (
                      <p key={`${item.source_reference}:${item.evidence_text}`}>
                        <strong>Client-confirmed:</strong> {item.statement}
                        <small>Evidence: <q>{item.evidence_text}</q></small>
                      </p>
                    ))}
                    {(message.agent_metadata.ai_suggestions ?? []).map((item, index) => (
                      <p key={`suggestion:${index}`}>
                        <strong>AI suggestion:</strong> {item.text}
                      </p>
                    ))}
                    {(message.agent_metadata.assumptions ?? []).map((item, index) => (
                      <p key={`assumption:${index}`}>
                        <strong>Assumption to confirm:</strong> {item.text}
                      </p>
                    ))}
                  </div>
                  )}
              </article>
            ))}
          </div>
          <form className="client-chat-compose" onSubmit={(event) => void handleSend(event)}>
            <label className="client-chat-compose-label" htmlFor="client-chat-message">Message</label>
            <textarea
              id="client-chat-message"
              value={draft}
              onChange={(event) => {
                setDraft(event.target.value)
                setSendError(null)
              }}
              maxLength={4000}
              placeholder="Write a message about this project..."
              rows={3}
              disabled={!conversationId || sending}
            />
            <div className="client-chat-compose-footer">
              <span>{draft.length}/4000</span>
              <Button type="submit" disabled={!conversationId || !draft.trim() || sending}>
                <Send size={15} aria-hidden="true" />
                {sending ? 'Sending...' : 'Send message'}
              </Button>
            </div>
            {sendError && <p className="client-chat-send-error" role="alert">{sendError}</p>}
          </form>
        </>
      )}
    </section>
  )
}
