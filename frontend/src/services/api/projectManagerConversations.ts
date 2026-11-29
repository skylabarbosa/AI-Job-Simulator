import { getApi, postApi } from './client.ts'

export interface ProjectManagerConversation {
  id: string
  project_id: string
  learner_id: string
  title: string
  created_at: string
  updated_at: string
}

export interface ProjectManagerMessage {
  id: string
  conversation_id: string
  sender_id: string
  sender_role: 'learner' | 'assistant'
  content: string
  metadata: {
    provider?: string
    model?: string
    intent?:
      | 'project_status_progress'
      | 'task_status_blockers'
      | 'task_dependencies'
      | 'next_action'
      | 'task_priorities'
      | 'project_risks'
      | 'requirement_changes'
      | 'general_project'
    needs_clarification?: boolean
    recommendations?: Array<{
      recommendation: string
      reasoning: string[]
      evidence: string[]
    }>
    references?: Array<{
      type: 'project' | 'task' | 'requirement' | 'deliverable'
      id: string
      label: string
    }>
    suggested_questions?: string[]
  }
  created_at: string
}

export interface ProjectManagerConversationResult {
  conversation: ProjectManagerConversation
  messages: ProjectManagerMessage[]
}

const conversationsPath = (projectId: string) =>
  `/learner/projects/${projectId}/manager/conversations`

export function listProjectManagerConversations(projectId: string): Promise<ProjectManagerConversation[]> {
  return getApi<ProjectManagerConversation[]>(conversationsPath(projectId))
}

export function createProjectManagerConversation(projectId: string): Promise<ProjectManagerConversation> {
  return postApi<ProjectManagerConversation>(conversationsPath(projectId))
}

export function getProjectManagerConversation(
  projectId: string,
  conversationId: string,
): Promise<ProjectManagerConversationResult> {
  return getApi<ProjectManagerConversationResult>(
    `${conversationsPath(projectId)}/${conversationId}`,
  )
}

export function sendProjectManagerMessage(
  projectId: string,
  conversationId: string,
  content: string,
): Promise<ProjectManagerMessage> {
  return postApi<ProjectManagerMessage>(
    `${conversationsPath(projectId)}/${conversationId}/messages`,
    { content },
  )
}
