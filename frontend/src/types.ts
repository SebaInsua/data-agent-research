// Shared frontend types, aligned with the frozen API contract in
// odd/tasks/researchflow-redesign.md (backend → frontend shapes).

export type Role = 'user' | 'assistant'

export interface Message {
  id: string
  role: Role
  content: string
}

export interface Conversation {
  id: string
  title: string
  folder_id: string | null
  created_at: string
  updated_at: string
  message_count: number
}

export interface TrashedConversation extends Conversation {
  deleted_at: string
}

export interface ConversationDetail {
  conversation: Conversation
  messages: Array<{ id: string; role: string; content: string }>
}

export interface Folder {
  id: string
  name: string
  created_at: string
  updated_at: string
}

export interface UploadedFile {
  file_id: string
  filename: string
  extension: string
  size: number
}

export interface PlanOperation {
  operation: string
  file_id: string
  target: string
  parameters: Record<string, unknown>
  description: string
}

export interface JobResult {
  job_id: string
  conversation_id: string
  thread_id: string
  status: 'processing' | 'needs_clarification' | 'plan_ready' | 'rejected'
  plan: PlanOperation[]
  expected_validations: string[]
  questions: string[]
  issues: string[]
  intervention_id: string | null
  intervention_type: string | null
  intervention_status: string | null
}

export interface AuthToken {
  access_token: string
  token_type: string
}
