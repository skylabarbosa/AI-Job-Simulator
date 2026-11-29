import { getApi, postApi } from './client.ts'

// The simulated client invokes a model before the exchange is atomically
// persisted.  Keep the browser request alive through the provider timeout.
const LEARNER_CLIENT_TURN_TIMEOUT_MS = 60_000

export interface LearnerClientTaskContext {
  task_id: string
  title: string
  objective: string
  status: 'planned' | 'ready' | 'blocked' | 'in_progress' | 'completed'
}

export interface LearnerClientContext {
  project_id: string
  project_name: string
  release_id: string
  blueprint_id: string
  blueprint_version: number
  content_hash: string | null
  approved_summary: string
  objectives: string[]
  included_scope: string[]
  excluded_scope: string[]
  persona: string
  selected_task: LearnerClientTaskContext | null
  authority_statement: string
}

export interface LearnerClientConversation {
  id: string
  learner_id: string
  project_id: string
  release_id: string
  blueprint_id: string
  blueprint_version: number
  task_id: string | null
  status: 'active' | 'historical' | 'superseded_by_release'
  title: string
  created_at: string
  updated_at: string
  archived_at: string | null
}

export interface LearnerClientMessage {
  id: string
  conversation_id: string
  learner_id: string
  project_id: string
  release_id: string
  task_id: string | null
  sender_id: string
  sender_role: 'learner' | 'assistant'
  content: string
  metadata: Record<string, unknown>
  created_at: string
}

export interface LearnerClientConversationResult {
  conversation: LearnerClientConversation
  messages: LearnerClientMessage[]
}

const conversationsPath = (projectId: string) =>
  `/learner/projects/${projectId}/client-agent/conversations`

export function getLearnerClientContext(
  projectId: string,
  releaseId?: string,
  taskId?: string,
): Promise<LearnerClientContext> {
  const parameters = new URLSearchParams()
  if (releaseId) parameters.set('release_id', releaseId)
  if (taskId) parameters.set('task_id', taskId)
  const suffix = parameters.size ? `?${parameters.toString()}` : ''
  return getApi<LearnerClientContext>(
    `/learner/projects/${projectId}/client-agent/context${suffix}`,
  )
}

export function listLearnerClientConversations(
  projectId: string,
): Promise<LearnerClientConversation[]> {
  return getApi<LearnerClientConversation[]>(conversationsPath(projectId))
}

export function createLearnerClientConversation(
  projectId: string,
  releaseId: string,
  taskId?: string,
): Promise<LearnerClientConversation> {
  return postApi<LearnerClientConversation>(conversationsPath(projectId), {
    release_id: releaseId,
    task_id: taskId ?? null,
  })
}

export function getLearnerClientConversation(
  projectId: string,
  conversationId: string,
): Promise<LearnerClientConversationResult> {
  return getApi<LearnerClientConversationResult>(
    `${conversationsPath(projectId)}/${conversationId}`,
  )
}

export function sendLearnerClientMessage(
  projectId: string,
  conversationId: string,
  releaseId: string,
  content: string,
  taskId?: string,
): Promise<LearnerClientMessage> {
  return postApi<LearnerClientMessage>(
    `${conversationsPath(projectId)}/${conversationId}/messages`,
    {
      content,
      release_id: releaseId,
      task_id: taskId ?? null,
    },
    LEARNER_CLIENT_TURN_TIMEOUT_MS,
  )
}
