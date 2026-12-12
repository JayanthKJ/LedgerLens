import * as React from 'react'
import {
  AlertCircle,
  Download,
  Menu,
  PanelLeftOpen,
  Plus,
  RefreshCw,
  Sparkles,
  Upload,
} from 'lucide-react'
import { ChatApiError, chatApi } from '@/api/chatApi'
import {
  ALLOWED_ATTACHMENT_MIME_TYPES,
  CHAT_MAX_CHARS,
  ChatComposer,
  MAX_ATTACHMENT_BYTES,
} from '@/components/chat/ChatComposer'
import { ChatMessageList } from '@/components/chat/ChatMessageList'
import { ChatSidebar } from '@/components/chat/ChatSidebar'
import { useTranslation } from 'react-i18next'
import { AppShell } from '@/components/layout/AppShell'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { useLedgerLens } from '@/hooks/useLedgerLens'
import { useSceneTheme } from '@/hooks/useSceneTheme'
import type {
  ChatAttachmentDraft,
  ChatConversation,
  ChatMessage,
} from '@/types/chat'

const LAST_CHAT_STORAGE_KEY = 'ledgerlens_last_conversation_id_v1'

function makeLocalId(prefix: string): string {
  return typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
    ? `${prefix}-${crypto.randomUUID()}`
    : `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
}

export function AiChatbotPage() {
  const { t } = useTranslation()
  const { showToast, signOutSeller } = useLedgerLens()
  const { setSceneMode } = useSceneTheme()

  React.useEffect(() => {
    setSceneMode('reports')
  }, [setSceneMode])

  const [conversations, setConversations] = React.useState<ChatConversation[]>([])
  const [nextConvCursor, setNextConvCursor] = React.useState<string | null>(null)
  const [loadingConvs, setLoadingConvs] = React.useState(true)
  const [loadingMoreConvs, setLoadingMoreConvs] = React.useState(false)

  const [activeConversationId, setActiveConversationId] = React.useState<string | null>(
    () => {
      try {
        return localStorage.getItem(LAST_CHAT_STORAGE_KEY)
      } catch {
        return null
      }
    },
  )

  const [messages, setMessages] = React.useState<ChatMessage[]>([])
  const [nextMsgCursor, setNextMsgCursor] = React.useState<string | null>(null)
  const [loadingMessages, setLoadingMessages] = React.useState(false)
  const [loadingOlderMessages, setLoadingOlderMessages] = React.useState(false)

  const [draft, setDraft] = React.useState('')
  const [attachments, setAttachments] = React.useState<ChatAttachmentDraft[]>([])
  const [attachmentNotice, setAttachmentNotice] = React.useState<string | null>(null)
  const [dragActive, setDragActive] = React.useState(false)

  const [isStreaming, setIsStreaming] = React.useState(false)
  const [bannerError, setBannerError] = React.useState<string | null>(null)
  const [sidebarCollapsed, setSidebarCollapsed] = React.useState(false)
  const [mobileHistoryOpen, setMobileHistoryOpen] = React.useState(false)
  const [focusTrigger, setFocusTrigger] = React.useState(0)

  const streamAbortRef = React.useRef<AbortController | null>(null)
  const isStreamingRef = React.useRef(false)
  const mountedRef = React.useRef(true)

  React.useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      streamAbortRef.current?.abort()
    }
  }, [])

  React.useEffect(() => {
    try {
      if (activeConversationId) {
        localStorage.setItem(LAST_CHAT_STORAGE_KEY, activeConversationId)
      } else {
        localStorage.removeItem(LAST_CHAT_STORAGE_KEY)
      }
    } catch {
      // ignore storage errors
    }
  }, [activeConversationId])

  const loadInitialConversations = React.useCallback(async () => {
    setLoadingConvs(true)
    try {
      const res = await chatApi.listConversations({ limit: 20 })
      if (!mountedRef.current) return
      setConversations(res.items)
      setNextConvCursor(res.next_cursor)
      setBannerError(null)

      if (
        activeConversationId &&
        !res.items.some((c) => c.conversation_id === activeConversationId)
      ) {
        // Check if last-opened exists beyond page 1; otherwise fall back cleanly
        try {
          const single = await chatApi.getConversation(activeConversationId)
          if (mountedRef.current) {
            setConversations((prev) => [single, ...prev])
          }
        } catch {
          if (mountedRef.current) {
            setActiveConversationId(null)
            setMessages([])
          }
        }
      }
    } catch (err) {
      if (!mountedRef.current) return
      if (err instanceof ChatApiError && err.status === 401) {
        signOutSeller()
        return
      }
      setBannerError(
        err instanceof Error
          ? err.message
          : 'Unable to reach LedgerLens AI Chatbot service.',
      )
    } finally {
      if (mountedRef.current) setLoadingConvs(false)
    }
  }, [activeConversationId, signOutSeller])

  React.useEffect(() => {
    void loadInitialConversations()
  }, [loadInitialConversations])

  const loadMessagesFor = React.useCallback(
    async (convId: string) => {
      setLoadingMessages(true)
      setBannerError(null)
      try {
        const res = await chatApi.listMessages(convId, { limit: 50 })
        if (!mountedRef.current) return
        setMessages(res.items)
        setNextMsgCursor(res.next_cursor)
      } catch (err) {
        if (!mountedRef.current) return
        if (err instanceof ChatApiError && err.status === 401) {
          signOutSeller()
          return
        }
        setBannerError(
          err instanceof Error
            ? err.message
            : 'Unable to load conversation messages.',
        )
      } finally {
        if (mountedRef.current) setLoadingMessages(false)
      }
    },
    [signOutSeller],
  )

  React.useEffect(() => {
    if (!activeConversationId) {
      setMessages([])
      setNextMsgCursor(null)
      return
    }
    void loadMessagesFor(activeConversationId)
  }, [activeConversationId, loadMessagesFor])

  const handleLoadMoreConversations = React.useCallback(async () => {
    if (!nextConvCursor || loadingMoreConvs) return
    setLoadingMoreConvs(true)
    try {
      const res = await chatApi.listConversations({
        limit: 20,
        cursor: nextConvCursor,
      })
      if (!mountedRef.current) return
      setConversations((prev) => {
        const seen = new Set(prev.map((p) => p.conversation_id))
        const next = res.items.filter((i) => !seen.has(i.conversation_id))
        return [...prev, ...next]
      })
      setNextConvCursor(res.next_cursor)
    } catch (err) {
      if (mountedRef.current) {
        showToast(
          err instanceof Error ? err.message : 'Failed to load older chats.',
          'error',
        )
      }
    } finally {
      if (mountedRef.current) setLoadingMoreConvs(false)
    }
  }, [nextConvCursor, loadingMoreConvs, showToast])

  const handleLoadOlderMessages = React.useCallback(async () => {
    if (!activeConversationId || !nextMsgCursor || loadingOlderMessages) return
    setLoadingOlderMessages(true)
    try {
      const res = await chatApi.listMessages(activeConversationId, {
        limit: 50,
        cursor: nextMsgCursor,
      })
      if (!mountedRef.current) return
      setMessages((prev) => {
        const seen = new Set(prev.map((m) => m.message_id))
        const older = res.items.filter((m) => !seen.has(m.message_id))
        return [...older, ...prev]
      })
      setNextMsgCursor(res.next_cursor)
    } catch (err) {
      if (mountedRef.current) {
        showToast(
          err instanceof Error ? err.message : 'Failed to load earlier messages.',
          'error',
        )
      }
    } finally {
      if (mountedRef.current) setLoadingOlderMessages(false)
    }
  }, [activeConversationId, nextMsgCursor, loadingOlderMessages, showToast])

  const handleStopStreaming = React.useCallback(() => {
    streamAbortRef.current?.abort()
    streamAbortRef.current = null
    isStreamingRef.current = false
    setIsStreaming(false)
    setMessages((prev) =>
      prev.map((m) =>
        m.status === 'streaming'
          ? {
              ...m,
              status: m.content ? 'complete' : 'failed',
              metadata: {
                ...m.metadata,
                ...(m.content ? { stopped_by_user: true } : { error_message: 'Generation stopped before reply began.' }),
              },
            }
          : m,
      ),
    )
  }, [])

  const handleNewChat = React.useCallback(() => {
    if (isStreamingRef.current) {
      handleStopStreaming()
    }
    setActiveConversationId(null)
    setMessages([])
    setNextMsgCursor(null)
    setBannerError(null)
    setFocusTrigger((n) => n + 1)
  }, [handleStopStreaming])

  React.useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && isStreamingRef.current) {
        e.preventDefault()
        handleStopStreaming()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [handleStopStreaming])

  const handleRenameConversation = async (convId: string, nextTitle: string) => {
    const prevList = conversations
    setConversations((list) =>
      list.map((c) =>
        c.conversation_id === convId ? { ...c, title: nextTitle } : c,
      ),
    )
    try {
      const updated = await chatApi.renameConversation(convId, nextTitle)
      setConversations((list) =>
        list.map((c) => (c.conversation_id === convId ? updated : c)),
      )
      showToast('Conversation renamed.')
    } catch (err) {
      setConversations(prevList)
      showToast(
        err instanceof Error ? err.message : 'Failed to rename conversation.',
        'error',
      )
    }
  }

  const handleDeleteConversation = async (convId: string) => {
    const prevList = conversations
    const prevActive = activeConversationId
    setConversations((list) => list.filter((c) => c.conversation_id !== convId))
    if (activeConversationId === convId) {
      if (isStreamingRef.current) handleStopStreaming()
      setActiveConversationId(null)
      setMessages([])
    }
    try {
      await chatApi.deleteConversation(convId)
      showToast('Conversation deleted.')
    } catch (err) {
      setConversations(prevList)
      setActiveConversationId(prevActive)
      showToast(
        err instanceof Error ? err.message : 'Failed to delete conversation.',
        'error',
      )
    }
  }

  const handleAddFiles = React.useCallback(async (fileList: FileList | File[]) => {
    const incoming = Array.from(fileList)
    if (incoming.length === 0) return

    const validDrafts: ChatAttachmentDraft[] = []
    for (const file of incoming) {
      if (!ALLOWED_ATTACHMENT_MIME_TYPES.has(file.type)) {
        setAttachmentNotice(
          `Unsupported file type "${file.name}". Allowed: png, jpg, webp, pdf.`,
        )
        continue
      }
      if (file.size > MAX_ATTACHMENT_BYTES) {
        setAttachmentNotice(
          `File "${file.name}" exceeds the 10 MB limit.`,
        )
        continue
      }
      const previewUrl = file.type.startsWith('image/')
        ? URL.createObjectURL(file)
        : null
      validDrafts.push({
        id: makeLocalId('att'),
        file,
        name: file.name,
        mimeType: file.type,
        sizeBytes: file.size,
        previewUrl,
        progress: 0,
        status: 'ready',
      })
    }

    if (validDrafts.length === 0) return
    setAttachments((prev) => [...prev, ...validDrafts].slice(0, 4))

    // Call centralized adapter without fabricating analysis or endpoints
    const probe = await chatApi.uploadChatAttachment(validDrafts[0].file)
    if (!probe.supported) {
      setAttachmentNotice(probe.message)
    } else {
      setAttachmentNotice(null)
    }
  }, [])

  const handleRemoveAttachment = (id: string) => {
    setAttachments((prev) => {
      const target = prev.find((a) => a.id === id)
      if (target?.previewUrl) URL.revokeObjectURL(target.previewUrl)
      const next = prev.filter((a) => a.id !== id)
      if (next.length === 0) setAttachmentNotice(null)
      return next
    })
  }

  const sendPrompt = async (promptText: string) => {
    const clean = promptText.trim()
    if (!clean || clean.length > CHAT_MAX_CHARS || isStreamingRef.current) {
      return
    }

    isStreamingRef.current = true
    setIsStreaming(true)
    setBannerError(null)

    const currentAttachments = attachments
    if (promptText === draft) {
      setDraft('')
      setAttachments([])
      setAttachmentNotice(null)
    }

    let convId = activeConversationId
    let isFirstTurn = messages.length === 0

    try {
      if (!convId) {
        const created = await chatApi.createConversation(clean.slice(0, 60))
        convId = created.conversation_id
        isFirstTurn = true
        setConversations((prev) => [created, ...prev])
        setActiveConversationId(convId)
      }
    } catch (err) {
      isStreamingRef.current = false
      setIsStreaming(false)
      if (err instanceof ChatApiError && err.status === 401) {
        signOutSeller()
        return
      }
      const msg =
        err instanceof Error
          ? err.message
          : 'Unable to start conversation with backend.'
      setBannerError(msg)
      showToast(msg, 'error')
      return
    }

    const tempUserId = makeLocalId('usr')
    const tempAssistantId = makeLocalId('ast')
    const nowIso = new Date().toISOString()

    const optimisticUser: ChatMessage = {
      message_id: tempUserId,
      conversation_id: convId,
      role: 'user',
      content: clean,
      created_at: nowIso,
      status: 'complete',
      sources: [],
      metadata:
        currentAttachments.length > 0
          ? {
              local_attachments: currentAttachments.map((a) => ({
                name: a.name,
                mimeType: a.mimeType,
                previewUrl: a.previewUrl,
              })),
            }
          : {},
    }

    const optimisticAssistant: ChatMessage = {
      message_id: tempAssistantId,
      conversation_id: convId,
      role: 'assistant',
      content: '',
      created_at: nowIso,
      status: 'streaming',
      sources: [],
      metadata: {},
    }

    setMessages((prev) => [...prev, optimisticUser, optimisticAssistant])

    const controller = new AbortController()
    streamAbortRef.current = controller

    let currentUserId = tempUserId
    let currentAssistantId = tempAssistantId
    let finalAssistantText = ''

    try {
      await chatApi.streamMessage(
        convId,
        clean,
        (ev) => {
          if (!mountedRef.current) return
          switch (ev.event) {
            case 'message_start': {
              const uId = ev.data.user_message_id || currentUserId
              const aId = ev.data.assistant_message_id || currentAssistantId
              setMessages((prev) =>
                prev.map((m) => {
                  if (m.message_id === currentUserId) {
                    return { ...m, message_id: uId }
                  }
                  if (m.message_id === currentAssistantId) {
                    return { ...m, message_id: aId }
                  }
                  return m
                }),
              )
              currentUserId = uId
              currentAssistantId = aId
              break
            }
            case 'text_delta': {
              finalAssistantText += ev.data.text
              setMessages((prev) =>
                prev.map((m) =>
                  m.message_id === currentAssistantId
                    ? { ...m, content: m.content + ev.data.text }
                    : m,
                ),
              )
              break
            }
            case 'sources': {
              setMessages((prev) =>
                prev.map((m) =>
                  m.message_id === currentAssistantId
                    ? { ...m, sources: ev.data.sources }
                    : m,
                ),
              )
              break
            }
            case 'message_complete': {
              const targetId = ev.data.assistant_message_id || currentAssistantId
              setMessages((prev) =>
                prev.map((m) =>
                  m.message_id === currentAssistantId || m.message_id === targetId
                    ? {
                        ...m,
                        message_id: targetId,
                        status: 'complete',
                        metadata: { ...m.metadata, ...ev.data.metadata },
                      }
                    : m,
                ),
              )
              currentAssistantId = targetId
              break
            }
            case 'error': {
              setMessages((prev) =>
                prev.map((m) =>
                  m.message_id === currentAssistantId
                    ? {
                        ...m,
                        status: 'failed',
                        metadata: {
                          ...m.metadata,
                          error_code: ev.data.code,
                          error_message: ev.data.message,
                        },
                      }
                    : m,
                ),
              )
              break
            }
          }
        },
        controller.signal,
      )

      if (!controller.signal.aborted && mountedRef.current) {
        // Ensure status transitions off streaming if backend omitted explicit message_complete
        setMessages((prev) =>
          prev.map((m) =>
            m.message_id === currentAssistantId && m.status === 'streaming'
              ? { ...m, status: 'complete' }
              : m,
          ),
        )

        // Update sidebar preview & auto-title first response cleanly
        const preview = finalAssistantText.slice(0, 80)
        setConversations((prev) =>
          prev.map((c) =>
            c.conversation_id === convId
              ? {
                  ...c,
                  updated_at: new Date().toISOString(),
                  last_message_preview: preview || c.last_message_preview,
                }
              : c,
          ),
        )

        if (isFirstTurn) {
          const autoTitle = clean.length > 60 ? `${clean.slice(0, 57)}...` : clean
          void chatApi
            .renameConversation(convId, autoTitle)
            .then((updated) => {
              if (mountedRef.current) {
                setConversations((prev) =>
                  prev.map((c) =>
                    c.conversation_id === convId ? updated : c,
                  ),
                )
              }
            })
            .catch(() => {
              // ignore non-critical auto-title failure
            })
        }
      }
    } catch (err) {
      if (controller.signal.aborted) return
      if (!mountedRef.current) return
      if (err instanceof ChatApiError && err.status === 401) {
        signOutSeller()
        return
      }
      const errMsg =
        err instanceof Error
          ? err.message
          : 'Failed to receive response from LedgerLens AI.'
      setBannerError(errMsg)
      setMessages((prev) =>
        prev.map((m) =>
          m.message_id === currentAssistantId
            ? {
                ...m,
                status: 'failed',
                metadata: {
                  ...m.metadata,
                  retry_prompt: clean,
                  error_message: errMsg,
                },
              }
            : m,
        ),
      )
    } finally {
      if (streamAbortRef.current === controller) {
        streamAbortRef.current = null
      }
      isStreamingRef.current = false
      if (mountedRef.current) {
        setIsStreaming(false)
      }
    }
  }

  const handleRegenerate = () => {
    for (let i = messages.length - 1; i >= 0; i -= 1) {
      if (messages[i].role === 'user') {
        void sendPrompt(messages[i].content)
        break
      }
    }
  }

  const handleRetryMessage = (failedMsg: ChatMessage) => {
    const idx = messages.findIndex((m) => m.message_id === failedMsg.message_id)
    const fallbackPrompt =
      (failedMsg.metadata?.retry_prompt as string | undefined) ??
      messages
        .slice(0, Math.max(0, idx))
        .reverse()
        .find((m) => m.role === 'user')?.content
    if (!fallbackPrompt) return
    setMessages((prev) =>
      prev.filter((m) => m.message_id !== failedMsg.message_id),
    )
    void sendPrompt(fallbackPrompt)
  }

  const handleFeedback = async (
    messageId: string,
    rating: 'positive' | 'negative',
    comment?: string,
  ) => {
    try {
      await chatApi.submitFeedback(messageId, { rating, comment })
      showToast('Feedback recorded.')
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : 'Unable to save feedback.',
        'error',
      )
      throw err
    }
  }

  const handleExportMarkdown = () => {
    if (messages.length === 0) return
    const activeConv = conversations.find(
      (c) => c.conversation_id === activeConversationId,
    )
    const lines = [
      `# ${activeConv?.title ?? 'LedgerLens AI Conversation'}`,
      '',
      ...messages.map(
        (m) =>
          `## ${m.role === 'user' ? 'User' : 'LedgerLens AI'} (${m.created_at})\n\n${m.content}\n`,
      ),
    ]
    const blob = new Blob([lines.join('\n')], { type: 'text/markdown' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `LedgerLens-Chat-${activeConversationId ?? 'export'}.md`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
    showToast('Exported conversation as Markdown.')
  }

  const activeConversation = React.useMemo(
    () =>
      conversations.find((c) => c.conversation_id === activeConversationId) ??
      null,
    [conversations, activeConversationId],
  )

  return (
    <AppShell title={t('chat.title')} breadcrumb={t('chat.breadcrumb')}>
      <div
        className="glass-surface hairline-gradient rounded-xl flex h-[calc(100vh-11.5rem)] lg:h-[calc(100vh-7.75rem)] min-h-[520px] overflow-hidden relative"
        onDragOver={(e) => {
          e.preventDefault()
          if (!dragActive) setDragActive(true)
        }}
        onDragLeave={(e) => {
          if (e.currentTarget.contains(e.relatedTarget as Node)) return
          setDragActive(false)
        }}
        onDrop={(e) => {
          e.preventDefault()
          setDragActive(false)
          if (e.dataTransfer?.files?.length) {
            void handleAddFiles(e.dataTransfer.files)
          }
        }}
      >
        {dragActive ? (
          <div className="absolute inset-0 z-40 bg-primary/12 backdrop-blur-xs border-2 border-dashed border-primary rounded-xl flex flex-col items-center justify-center gap-2 pointer-events-none">
            <Upload className="w-8 h-8 text-primary" aria-hidden="true" />
            <p className="font-headline text-headline-md text-on-surface">
              {t('chat.dropFilesHint')}
            </p>
          </div>
        ) : null}

        <ChatSidebar
          conversations={conversations}
          activeId={activeConversationId}
          loading={loadingConvs}
          loadingMore={loadingMoreConvs}
          hasMore={Boolean(nextConvCursor)}
          collapsed={sidebarCollapsed}
          mobileOpen={mobileHistoryOpen}
          onCloseMobile={() => setMobileHistoryOpen(false)}
          onToggleCollapse={() => setSidebarCollapsed((c) => !c)}
          onNewChat={handleNewChat}
          onSelectConversation={(id) => {
            if (isStreamingRef.current) handleStopStreaming()
            setActiveConversationId(id)
          }}
          onRenameConversation={handleRenameConversation}
          onDeleteConversation={handleDeleteConversation}
          onLoadMore={() => void handleLoadMoreConversations()}
        />

        <div className="flex-1 min-w-0 flex flex-col">
          {/* Chat Top Strip */}
          <div className="px-4 py-2.5 border-b border-outline-variant bg-surface-container-low/65 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 min-w-0">
              <button
                type="button"
                onClick={() => setMobileHistoryOpen(true)}
                aria-label="Open conversation history"
                className="md:hidden p-1.5 rounded-lg border border-outline-variant text-on-surface-variant hover:text-on-surface cursor-pointer"
              >
                <Menu className="w-4 h-4" aria-hidden="true" />
              </button>
              {sidebarCollapsed ? (
                <button
                  type="button"
                  onClick={() => setSidebarCollapsed(false)}
                  aria-label="Expand conversation history"
                  title="Expand history"
                  className="hidden md:inline-flex p-1.5 rounded-lg border border-outline-variant text-on-surface-variant hover:text-primary cursor-pointer"
                >
                  <PanelLeftOpen className="w-4 h-4" aria-hidden="true" />
                </button>
              ) : null}
              <Sparkles className="w-4 h-4 text-primary shrink-0" aria-hidden="true" />
              <span className="font-label text-sm text-on-surface truncate">
                {activeConversation?.title ?? t('chat.newThreadTitle')}
              </span>
              <Badge tone="info" className="hidden sm:inline-flex font-mono text-[10px]">
                {t('chat.contractBadge')}
              </Badge>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              <Button
                variant="outline"
                size="sm"
                onClick={handleNewChat}
                className="hidden sm:inline-flex"
              >
                <Plus className="w-3.5 h-3.5" aria-hidden="true" />
                <span>{t('chat.newChat')}</span>
              </Button>
              <Button
                variant="ghost"
                size="sm"
                disabled={messages.length === 0}
                onClick={handleExportMarkdown}
                aria-label={t('chat.exportMd')}
                title={t('chat.exportMd')}
              >
                <Download className="w-4 h-4" aria-hidden="true" />
              </Button>
            </div>
          </div>

          {bannerError ? (
            <div
              role="alert"
              className="mx-4 mt-3 rounded-xl border border-danger/40 bg-danger-container/25 px-4 py-2.5 text-xs text-on-surface flex flex-wrap items-center justify-between gap-2"
            >
              <div className="flex items-center gap-2">
                <AlertCircle className="w-4 h-4 text-danger shrink-0" aria-hidden="true" />
                <span>{bannerError}</span>
              </div>
              <Button
                size="sm"
                variant="outline"
                onClick={() => void loadInitialConversations()}
              >
                <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
                <span>{t('common.retry')}</span>
              </Button>
            </div>
          ) : null}

          {messages.length === 0 && !loadingMessages ? (
            <div className="flex-1 overflow-y-auto px-4 sm:px-6 py-8 flex flex-col items-center justify-center">
              <div className="max-w-2xl w-full space-y-6 text-center">
                <div className="flex justify-center">
                  <div className="w-12 h-12 rounded-2xl border border-primary/30 bg-primary/12 text-primary flex items-center justify-center shadow-[0_0_24px_-8px_rgba(37,99,235,0.45)]">
                    <Sparkles className="w-6 h-6" aria-hidden="true" />
                  </div>
                </div>
                <div className="space-y-2">
                  <h2 className="type-page-heading text-2xl text-on-surface">
                    {t('chat.welcomeHeading')}
                  </h2>
                  <p className="font-body text-sm text-on-surface-variant max-w-lg mx-auto">
                    {t('chat.welcomeSub')}
                  </p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-left">
                  {[
                    {
                      category: t('chat.prompts.invoicesCat'),
                      prompt: t('chat.prompts.invoicesText'),
                    },
                    {
                      category: t('chat.prompts.paymentsCat'),
                      prompt: t('chat.prompts.paymentsText'),
                    },
                    {
                      category: t('chat.prompts.reconCat'),
                      prompt: t('chat.prompts.reconText'),
                    },
                    {
                      category: t('chat.prompts.cashflowCat'),
                      prompt: t('chat.prompts.cashflowText'),
                    },
                  ].map((item) => (
                    <button
                      key={item.category}
                      type="button"
                      onClick={() => void sendPrompt(item.prompt)}
                      className="rounded-xl border border-outline-variant bg-surface-container-low/75 hover:border-primary/45 hover:bg-surface-container p-4 transition-all cursor-pointer flex flex-col gap-1.5"
                    >
                      <Badge tone="primary" className="self-start text-[10px]">
                        {item.category}
                      </Badge>
                      <p className="font-body text-xs text-on-surface leading-relaxed">
                        {item.prompt}
                      </p>
                    </button>
                  ))}
                </div>
              </div>
            </div>
          ) : (
            <ChatMessageList
              messages={messages}
              loadingMessages={loadingMessages}
              hasOlderMessages={Boolean(nextMsgCursor)}
              loadingOlder={loadingOlderMessages}
              isStreaming={isStreaming}
              onLoadOlder={() => void handleLoadOlderMessages()}
              onCopy={(text) => {
                void navigator.clipboard.writeText(text).catch(() => {})
                showToast(t('toasts.copied'))
              }}
              onRetry={handleRetryMessage}
              onRegenerate={handleRegenerate}
              onFeedback={handleFeedback}
              onEditResend={(_msg, nextText) => void sendPrompt(nextText)}
            />
          )}

          <ChatComposer
            value={draft}
            onChange={setDraft}
            onSend={() => void sendPrompt(draft)}
            onStop={handleStopStreaming}
            isStreaming={isStreaming}
            attachments={attachments}
            onAddFiles={(files) => void handleAddFiles(files)}
            onRemoveAttachment={handleRemoveAttachment}
            attachmentNotice={attachmentNotice}
            focusTrigger={focusTrigger}
          />
        </div>
      </div>
    </AppShell>
  )
}
