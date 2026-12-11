export type MessageRole = 'user' | 'assistant'

export type MessageStatus = 'complete' | 'streaming' | 'failed'

export interface ChatSource {
  source_id: string
  source_type:
    | 'invoice'
    | 'payment'
    | 'reconciliation'
    | 'customer'
    | 'forecast'
    | 'document'
  label: string
  document_id: string | null
  chunk_id: string | null
  excerpt: string | null
  relevance_score: number | null
}

export interface ChatMessage {
  message_id: string
  conversation_id: string
  role: MessageRole
  content: string
  created_at: string
  status: MessageStatus
  sources: ChatSource[]
  metadata: Record<string, unknown>
}

export interface ChatConversation {
  conversation_id: string
  title: string
  created_at: string
  updated_at: string
  last_message_preview?: string | null
}

export interface ChatConversationListResponse {
  items: ChatConversation[]
  next_cursor: string | null
}

export interface ChatMessageListResponse {
  items: ChatMessage[]
  next_cursor: string | null
}

export interface ChatConversationDeleteResponse {
  conversation_id: string
  deleted: boolean
}

export interface ChatFeedbackRequest {
  rating: 'positive' | 'negative'
  comment?: string
}

export interface ChatFeedbackResponse {
  message_id: string
  rating: 'positive' | 'negative'
  comment?: string | null
  recorded_at?: string
}

export interface SseMessageStartPayload {
  user_message_id: string
  assistant_message_id: string
}

export interface SseTextDeltaPayload {
  text: string
}

export interface SseSourcesPayload {
  sources: ChatSource[]
}

export interface SseMessageCompletePayload {
  assistant_message_id: string
  status: 'complete'
  metadata: Record<string, unknown>
}

export interface SseErrorPayload {
  code: string
  message: string
}

export type ChatSseEvent =
  | { event: 'message_start'; data: SseMessageStartPayload }
  | { event: 'text_delta'; data: SseTextDeltaPayload }
  | { event: 'sources'; data: SseSourcesPayload }
  | { event: 'message_complete'; data: SseMessageCompletePayload }
  | { event: 'error'; data: SseErrorPayload }

export interface ChatAttachmentDraft {
  id: string
  file: File
  name: string
  mimeType: string
  sizeBytes: number
  previewUrl: string | null
  progress: number
  status: 'ready' | 'uploading' | 'uploaded' | 'error'
  errorMessage?: string
}

export interface ChatAttachmentUploadResult {
  supported: boolean
  attachmentId?: string
  url?: string
  message: string
}
