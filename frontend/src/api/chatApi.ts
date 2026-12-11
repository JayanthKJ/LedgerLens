import type {
  ChatAttachmentUploadResult,
  ChatConversation,
  ChatConversationDeleteResponse,
  ChatConversationListResponse,
  ChatFeedbackRequest,
  ChatFeedbackResponse,
  ChatMessage,
  ChatMessageListResponse,
  ChatSource,
  ChatSseEvent,
} from '@/types/chat'
import { consumeChatSseStream } from './sseParser'

const DEFAULT_BASE_URL = 'http://localhost:8000/api/v1'
const LOOPBACK_HOSTS = new Set(['localhost', '127.0.0.1', '::1', '[::1]'])

export class ChatApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(message: string, status = 500, code = 'CHAT_API_ERROR') {
    super(message)
    this.name = 'ChatApiError'
    this.status = status
    this.code = code
  }
}

function getBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL as string | undefined
  const raw = (configured && configured.trim() ? configured : DEFAULT_BASE_URL).replace(
    /\/+$/,
    '',
  )

  if (typeof window === 'undefined') {
    return raw
  }

  const pageHost = window.location.hostname
  if (!pageHost || LOOPBACK_HOSTS.has(pageHost.toLowerCase())) {
    return raw
  }

  try {
    const parsed = new URL(raw)
    if (LOOPBACK_HOSTS.has(parsed.hostname.toLowerCase())) {
      return parsed.pathname.replace(/\/+$/, '') || '/api/v1'
    }
  } catch {
    // Keep relative URLs untouched
  }

  return raw
}

function getAuthHeaders(): Record<string, string> {
  if (typeof window === 'undefined') return {}
  try {
    const token =
      localStorage.getItem('ledgerlens_auth_token') ??
      sessionStorage.getItem('ledgerlens_auth_token')
    if (token && token.trim()) {
      return { Authorization: `Bearer ${token.trim()}` }
    }
  } catch {
    // ignore storage access issues
  }
  return {}
}

function toSafeErrorMessage(status: number, serverMessage?: string): string {
  if (status === 401) {
    return 'Session expired or unauthorized. Please sign in again.'
  }
  if (status === 404) {
    return 'Chat endpoint or conversation was not found on the backend server.'
  }
  if (status === 429) {
    return 'Too many chat requests right now. Please wait a moment and retry.'
  }
  if (status >= 500) {
    return 'The AI assistant service is temporarily unavailable. Please try again.'
  }
  return serverMessage?.trim() || `Chat request failed (${status}).`
}

async function parseErrorResponse(res: Response): Promise<ChatApiError> {
  let code = `HTTP_${res.status}`
  let serverMessage: string | undefined

  try {
    const body = (await res.json()) as {
      error?: { code?: string; message?: string }
      detail?: string
      message?: string
    }
    if (body?.error?.code) code = body.error.code
    serverMessage = body?.error?.message ?? body?.detail ?? body?.message
  } catch {
    // non-JSON response
  }

  if (res.status === 401 && typeof window !== 'undefined') {
    try {
      sessionStorage.removeItem('ledgerlens_seller_session_v1')
    } catch {
      // ignore
    }
  }

  return new ChatApiError(
    toSafeErrorMessage(res.status, serverMessage),
    res.status,
    code,
  )
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${getBaseUrl()}${path}`, {
    ...init,
    headers: {
      ...getAuthHeaders(),
      ...(init?.headers ?? {}),
    },
  })

  if (!res.ok) {
    throw await parseErrorResponse(res)
  }

  return (await res.json()) as T
}

export const chatApi = {
  async createConversation(title?: string): Promise<ChatConversation> {
    return requestJson<ChatConversation>('/chat/conversations', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(title?.trim() ? { title: title.trim().slice(0, 120) } : {}),
    })
  },

  async listConversations(params?: {
    limit?: number
    cursor?: string | null
  }): Promise<ChatConversationListResponse> {
    const sp = new URLSearchParams()
    sp.set('limit', String(params?.limit ?? 20))
    if (params?.cursor) sp.set('cursor', params.cursor)
    return requestJson<ChatConversationListResponse>(
      `/chat/conversations?${sp.toString()}`,
    )
  },

  async getConversation(conversationId: string): Promise<ChatConversation> {
    return requestJson<ChatConversation>(`/chat/conversations/${conversationId}`)
  },

  async renameConversation(
    conversationId: string,
    title: string,
  ): Promise<ChatConversation> {
    const clean = title.trim().slice(0, 120)
    if (!clean) {
      throw new ChatApiError('Conversation title must be 1 to 120 characters.', 400, 'INVALID_TITLE')
    }
    return requestJson<ChatConversation>(`/chat/conversations/${conversationId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: clean }),
    })
  },

  async deleteConversation(
    conversationId: string,
  ): Promise<ChatConversationDeleteResponse> {
    return requestJson<ChatConversationDeleteResponse>(
      `/chat/conversations/${conversationId}`,
      { method: 'DELETE' },
    )
  },

  async listMessages(
    conversationId: string,
    params?: { limit?: number; cursor?: string | null },
  ): Promise<ChatMessageListResponse> {
    const sp = new URLSearchParams()
    sp.set('limit', String(params?.limit ?? 50))
    if (params?.cursor) sp.set('cursor', params.cursor)
    return requestJson<ChatMessageListResponse>(
      `/chat/conversations/${conversationId}/messages?${sp.toString()}`,
    )
  },

  async sendMessage(
    conversationId: string,
    message: string,
    signal?: AbortSignal,
  ): Promise<ChatMessage> {
    return requestJson<ChatMessage>(
      `/chat/conversations/${conversationId}/messages`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message, include_sources: true }),
        signal,
      },
    )
  },

  async streamMessage(
    conversationId: string,
    message: string,
    onEvent: (event: ChatSseEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> {
    const res = await fetch(
      `${getBaseUrl()}/chat/conversations/${conversationId}/messages/stream`,
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Accept: 'text/event-stream',
          ...getAuthHeaders(),
        },
        body: JSON.stringify({ message, include_sources: true }),
        signal,
      },
    )

    if (!res.ok) {
      throw await parseErrorResponse(res)
    }

    if (!res.body) {
      throw new ChatApiError(
        'Streaming response body is unavailable.',
        502,
        'EMPTY_STREAM',
      )
    }

    await consumeChatSseStream(res.body, onEvent, signal)
  },

  async getMessageSources(messageId: string): Promise<ChatSource[]> {
    const res = await requestJson<ChatSource[] | { sources?: ChatSource[] }>(
      `/chat/messages/${messageId}/sources`,
    )
    return Array.isArray(res) ? res : res.sources ?? []
  },

  async submitFeedback(
    messageId: string,
    payload: ChatFeedbackRequest,
  ): Promise<ChatFeedbackResponse> {
    return requestJson<ChatFeedbackResponse>(
      `/chat/messages/${messageId}/feedback`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    )
  },

  /**
   * Single adapter for chat image/file attachments.
   * Phase 0 audit confirmed no `/api/v1/chat/attachments` or multimodal endpoint
   * exists in backend/app/api/router.py yet, so this returns a clear explicit
   * unsupported status without fabricating an upload or analysis.
   */
  async uploadChatAttachment(
    _file: File,
    _onProgress?: (pct: number) => void,
  ): Promise<ChatAttachmentUploadResult> {
    return {
      supported: false,
      message:
        'Attachments not yet enabled on server (requires backend POST /api/v1/chat/attachments).',
    }
  },
}
