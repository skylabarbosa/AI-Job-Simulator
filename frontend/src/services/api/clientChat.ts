import { getApi, postApi } from './client.ts'

export interface ClientChatConversation {
  id: string
  project_id: string
  submission_id: string
  client_id: string
  created_at: string
  updated_at: string
}

export interface ClientChatMessage {
  id: string
  conversation_id: string
  sender_id: string
  sender_role: 'client' | 'assistant'
  content: string
  agent_metadata: {
    confirmed_information?: {
      statement: string
      evidence_text: string
      source_reference: string
      provenance: 'client_stated'
    }[]
    ai_suggestions?: { text: string; provenance: 'ai_inferred' }[]
    assumptions?: { text: string; provenance: 'ai_inferred' }[]
    workflow?: {
      status: string
      plan_id: string | null
      plan_status: string | null
      blueprint_id: string | null
      blueprint_version: number | null
      content_hash: string | null
      revision_request_id: string | null
      error?: string
    }
  }
  created_at: string
}

export interface ClientChatConversationResult {
  conversation: ClientChatConversation
  messages: ClientChatMessage[]
}

export function ensureClientChatConversation(projectId: string, submissionId: string): Promise<ClientChatConversation> {
  return postApi<ClientChatConversation>('/client-chat/conversations', {
    project_id: projectId,
    submission_id: submissionId,
  })
}

export function getClientChatConversation(conversationId: string): Promise<ClientChatConversationResult> {
  return getApi<ClientChatConversationResult>(`/client-chat/conversations/${conversationId}`)
}

export function sendClientChatMessage(conversationId: string, content: string): Promise<ClientChatMessage> {
  return postApi<ClientChatMessage>(`/client-chat/conversations/${conversationId}/messages`, { content })
}
