import * as React from 'react'
import { useTranslation } from 'react-i18next'
import {
  AlertCircle,
  ArrowDown,
  Bot,
  Check,
  Copy,
  FileText,
  Pencil,
  RotateCcw,
  RefreshCw,
  ThumbsDown,
  ThumbsUp,
  User,
  X,
} from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import type { ChatMessage } from '@/types/chat'
import { ChatMarkdown } from './ChatMarkdown'
import { ChatSourceCards } from './ChatSourceCards'

interface LocalAttachmentMeta {
  name: string
  mimeType: string
  previewUrl: string | null
}

function readAttachmentsFromMeta(msg: ChatMessage): LocalAttachmentMeta[] {
  const raw = msg.metadata?.local_attachments
  if (!Array.isArray(raw)) return []
  return raw.filter(
    (item): item is LocalAttachmentMeta =>
      Boolean(item && typeof item === 'object' && typeof (item as LocalAttachmentMeta).name === 'string'),
  )
}

interface MessageRowProps {
  message: ChatMessage
  isLastAssistant: boolean
  isLastUser: boolean
  isStreaming: boolean
  onCopy: (text: string) => void
  onRetry: (message: ChatMessage) => void
  onRegenerate: () => void
  onFeedback: (
    messageId: string,
    rating: 'positive' | 'negative',
    comment?: string,
  ) => Promise<void>
  onEditResend: (message: ChatMessage, nextText: string) => void
  onZoomImage: (url: string, label: string) => void
}

const ChatMessageRow = React.memo(function ChatMessageRow({
  message,
  isLastAssistant,
  isLastUser,
  isStreaming,
  onCopy,
  onRetry,
  onRegenerate,
  onFeedback,
  onEditResend,
  onZoomImage,
}: MessageRowProps) {
  const { t } = useTranslation()
  const [copied, setCopied] = React.useState(false)
  const [rating, setRating] = React.useState<'positive' | 'negative' | null>(
    () =>
      (message.metadata?.feedback_rating as 'positive' | 'negative' | undefined) ??
      null,
  )
  const [showCommentBox, setShowCommentBox] = React.useState(false)
  const [comment, setComment] = React.useState('')
  const [sendingFeedback, setSendingFeedback] = React.useState(false)

  const [editing, setEditing] = React.useState(false)
  const [editDraft, setEditDraft] = React.useState(message.content)

  const attachments = React.useMemo(
    () => readAttachmentsFromMeta(message),
    [message],
  )

  const handleCopy = () => {
    onCopy(message.content)
    setCopied(true)
    window.setTimeout(() => setCopied(false), 1800)
  }

  const handleRate = async (next: 'positive' | 'negative') => {
    setSendingFeedback(true)
    try {
      await onFeedback(message.message_id, next)
      setRating(next)
      if (next === 'negative') {
        setShowCommentBox(true)
      } else {
        setShowCommentBox(false)
      }
    } finally {
      setSendingFeedback(false)
    }
  }

  const submitNegativeComment = async (e: React.FormEvent) => {
    e.preventDefault()
    setSendingFeedback(true)
    try {
      await onFeedback(
        message.message_id,
        'negative',
        comment.trim() || undefined,
      )
      setShowCommentBox(false)
    } finally {
      setSendingFeedback(false)
    }
  }

  const isUser = message.role === 'user'

  return (
    <article
      className={cn(
        'flex gap-3 sm:gap-4',
        isUser ? 'justify-end' : 'justify-start',
      )}
    >
      {!isUser ? (
        <div
          className="w-8 h-8 rounded-lg bg-gradient-to-br from-blue-500/20 to-cyan-500/20 border border-cyan-400/35 text-primary flex items-center justify-center shrink-0 mt-0.5"
          aria-hidden="true"
        >
          <Bot className="w-4 h-4" />
        </div>
      ) : null}

      <div
        className={cn(
          'flex flex-col gap-1.5 min-w-0',
          isUser ? 'max-w-[85%] sm:max-w-[75%] items-end' : 'flex-1 max-w-3xl',
        )}
      >
        <div className="flex items-center gap-2 text-[11px] font-mono text-on-surface-variant">
          <span>{isUser ? 'You' : 'LedgerLens AI'}</span>
          {message.status === 'streaming' ? (
            <Badge tone="info" className="text-[10px]">
              Streaming
            </Badge>
          ) : message.status === 'failed' ? (
            <Badge tone="danger" className="text-[10px]">
              Failed
            </Badge>
          ) : null}
        </div>

        <div
          className={cn(
            'rounded-2xl px-4 py-3 border text-sm leading-relaxed w-full',
            isUser
              ? 'bg-primary/14 border-primary/35 text-on-surface'
              : message.status === 'failed'
                ? 'bg-danger-container/20 border-danger/40 text-on-surface'
                : 'glass-surface border-outline-variant text-on-surface',
          )}
        >
          {attachments.length > 0 ? (
            <div className="mb-2.5 flex flex-wrap gap-2">
              {attachments.map((att, idx) =>
                att.previewUrl && att.mimeType.startsWith('image/') ? (
                  <button
                    key={`${att.name}-${idx}`}
                    type="button"
                    onClick={() => onZoomImage(att.previewUrl!, att.name)}
                    className="group relative rounded-lg overflow-hidden border border-outline-variant bg-surface-container-low cursor-pointer"
                    title={`Inspect ${att.name}`}
                  >
                    <img
                      src={att.previewUrl}
                      alt={att.name}
                      className="h-24 w-24 object-cover group-hover:scale-105 transition-transform"
                    />
                  </button>
                ) : (
                  <span
                    key={`${att.name}-${idx}`}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-outline-variant bg-surface-container-low text-xs font-mono text-on-surface"
                  >
                    <FileText className="w-3.5 h-3.5 text-primary" aria-hidden="true" />
                    <span className="truncate max-w-[160px]">{att.name}</span>
                  </span>
                ),
              )}
            </div>
          ) : null}

          {editing ? (
            <div className="space-y-2 w-full">
              <textarea
                value={editDraft}
                onChange={(e) => setEditDraft(e.target.value)}
                rows={3}
                aria-label="Edit message before resending"
                className="w-full rounded-lg border border-outline-variant bg-surface-container-low px-3 py-2 text-sm text-on-surface focus:outline-none focus:border-primary"
              />
              <div className="flex justify-end gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    setEditDraft(message.content)
                    setEditing(false)
                  }}
                >
                  {t('common.cancel')}
                </Button>
                <Button
                  size="sm"
                  disabled={!editDraft.trim() || isStreaming}
                  onClick={() => {
                    setEditing(false)
                    onEditResend(message, editDraft.trim())
                  }}
                >
                  {t('common.save')} &amp; {t('chat.send')}
                </Button>
              </div>
            </div>
          ) : isUser ? (
            <p className="whitespace-pre-wrap break-words text-body-md">
              {message.content}
            </p>
          ) : message.status === 'streaming' && !message.content ? (
            <div
              className="flex items-center gap-1.5 py-1"
              aria-label={t('chat.typing')}
            >
              <span className="w-2 h-2 rounded-full bg-primary animate-bounce" />
              <span
                className="w-2 h-2 rounded-full bg-primary animate-bounce"
                style={{ animationDelay: '120ms' }}
              />
              <span
                className="w-2 h-2 rounded-full bg-primary animate-bounce"
                style={{ animationDelay: '240ms' }}
              />
            </div>
          ) : message.status === 'failed' && !message.content ? (
            <div className="flex items-center gap-2 text-danger text-xs">
              <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>
                {String(
                  message.metadata?.error_message ??
                    'Unable to complete this response. Check backend connectivity and retry.',
                )}
              </span>
            </div>
          ) : (
            <div aria-live={message.status === 'streaming' ? 'polite' : undefined}>
              <ChatMarkdown content={message.content} />
              {message.status === 'failed' && message.metadata?.error_message ? (
                <p className="mt-2 text-xs text-danger flex items-center gap-1.5">
                  <AlertCircle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                  <span>{String(message.metadata.error_message)}</span>
                </p>
              ) : null}
            </div>
          )}

          {!isUser && message.sources.length > 0 ? (
            <div className="mt-2.5">
              <ChatSourceCards sources={message.sources} />
            </div>
          ) : null}
        </div>

        {/* Action Toolbar */}
        {!editing && message.status !== 'streaming' ? (
          <div className="flex flex-wrap items-center gap-1 px-1">
            {isUser ? (
              isLastUser && !isStreaming ? (
                <button
                  type="button"
                  onClick={() => {
                    setEditDraft(message.content)
                    setEditing(true)
                  }}
                  aria-label={t('common.edit')}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-[11px] font-label text-on-surface-variant hover:text-primary hover:bg-surface-container-low cursor-pointer"
                >
                  <Pencil className="w-3 h-3" aria-hidden="true" />
                  <span>{t('common.edit')}</span>
                </button>
              ) : null
            ) : (
              <>
                <button
                  type="button"
                  onClick={handleCopy}
                  aria-label={t('chat.copy')}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-[11px] font-label text-on-surface-variant hover:text-primary hover:bg-surface-container-low cursor-pointer"
                >
                  {copied ? (
                    <>
                      <Check className="w-3 h-3 text-success" aria-hidden="true" />
                      <span>{t('chat.copied')}</span>
                    </>
                  ) : (
                    <>
                      <Copy className="w-3 h-3" aria-hidden="true" />
                      <span>{t('chat.copy')}</span>
                    </>
                  )}
                </button>

                {isLastAssistant && !isStreaming ? (
                  <button
                    type="button"
                    onClick={onRegenerate}
                    aria-label={t('chat.regenerate')}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-[11px] font-label text-on-surface-variant hover:text-primary hover:bg-surface-container-low cursor-pointer"
                  >
                    <RotateCcw className="w-3 h-3" aria-hidden="true" />
                    <span>{t('chat.regenerate')}</span>
                  </button>
                ) : null}

                {message.status === 'failed' ? (
                  <button
                    type="button"
                    disabled={isStreaming}
                    onClick={() => onRetry(message)}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-[11px] font-label text-danger hover:bg-danger-container/25 cursor-pointer"
                  >
                    <RefreshCw className="w-3 h-3" aria-hidden="true" />
                    <span>{t('common.retry')}</span>
                  </button>
                ) : (
                  <>
                    <button
                      type="button"
                      disabled={sendingFeedback}
                      onClick={() => void handleRate('positive')}
                      aria-label={t('chat.thumbsUp')}
                      aria-pressed={rating === 'positive'}
                      className={cn(
                        'p-1.5 rounded-md transition-colors cursor-pointer',
                        rating === 'positive'
                          ? 'text-success bg-success-container/30'
                          : 'text-on-surface-variant hover:text-success hover:bg-surface-container-low',
                      )}
                    >
                      <ThumbsUp className="w-3.5 h-3.5" aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      disabled={sendingFeedback}
                      onClick={() => void handleRate('negative')}
                      aria-label={t('chat.thumbsDown')}
                      aria-pressed={rating === 'negative'}
                      className={cn(
                        'p-1.5 rounded-md transition-colors cursor-pointer',
                        rating === 'negative'
                          ? 'text-danger bg-danger-container/30'
                          : 'text-on-surface-variant hover:text-danger hover:bg-surface-container-low',
                      )}
                    >
                      <ThumbsDown className="w-3.5 h-3.5" aria-hidden="true" />
                    </button>
                  </>
                )}
              </>
            )}
          </div>
        ) : null}

        {showCommentBox ? (
          <form
            onSubmit={(e) => void submitNegativeComment(e)}
            className="mt-1 flex items-center gap-2 max-w-md"
          >
            <Input
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              placeholder={t('chat.feedbackPlaceholder')}
              aria-label={t('chat.feedbackPlaceholder')}
              className="py-1 text-xs"
            />
            <Button size="sm" type="submit" disabled={sendingFeedback}>
              {t('chat.send')}
            </Button>
            <Button
              size="sm"
              variant="ghost"
              type="button"
              onClick={() => setShowCommentBox(false)}
            >
              {t('common.cancel')}
            </Button>
          </form>
        ) : null}
      </div>

      {isUser ? (
        <div
          className="w-8 h-8 rounded-lg bg-primary/15 border border-primary/35 text-primary flex items-center justify-center shrink-0 mt-0.5"
          aria-hidden="true"
        >
          <User className="w-4 h-4" />
        </div>
      ) : null}
    </article>
  )
})

const WINDOW_STEP = 60

export function ChatMessageList({
  messages,
  loadingMessages,
  hasOlderMessages,
  loadingOlder,
  isStreaming,
  onLoadOlder,
  onCopy,
  onRetry,
  onRegenerate,
  onFeedback,
  onEditResend,
}: {
  messages: ChatMessage[]
  loadingMessages: boolean
  hasOlderMessages: boolean
  loadingOlder: boolean
  isStreaming: boolean
  onLoadOlder: () => void
  onCopy: (text: string) => void
  onRetry: (msg: ChatMessage) => void
  onRegenerate: () => void
  onFeedback: (
    messageId: string,
    rating: 'positive' | 'negative',
    comment?: string,
  ) => Promise<void>
  onEditResend: (msg: ChatMessage, nextText: string) => void
}) {
  const { t } = useTranslation()
  const scrollRef = React.useRef<HTMLDivElement>(null)
  const [autoFollow, setAutoFollow] = React.useState(true)
  const [visibleLimit, setVisibleLimit] = React.useState(WINDOW_STEP)
  const [lightbox, setLightbox] = React.useState<{
    url: string
    label: string
  } | null>(null)

  const handleScroll = React.useCallback(() => {
    const el = scrollRef.current
    if (!el) return
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight
    setAutoFollow(distanceFromBottom < 80)

    if (el.scrollTop < 60 && hasOlderMessages && !loadingOlder) {
      onLoadOlder()
    }
  }, [hasOlderMessages, loadingOlder, onLoadOlder])

  React.useEffect(() => {
    if (!autoFollow || !scrollRef.current) return
    scrollRef.current.scrollTop = scrollRef.current.scrollHeight
  }, [messages, autoFollow])

  const jumpToLatest = () => {
    if (!scrollRef.current) return
    scrollRef.current.scrollTo({
      top: scrollRef.current.scrollHeight,
      behavior: 'smooth',
    })
    setAutoFollow(true)
  }

  const hiddenCount = Math.max(0, messages.length - visibleLimit)
  const windowedMessages =
    hiddenCount > 0 ? messages.slice(hiddenCount) : messages

  let lastAssistantId: string | null = null
  let lastUserId: string | null = null
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    if (!lastAssistantId && messages[i].role === 'assistant') {
      lastAssistantId = messages[i].message_id
    }
    if (!lastUserId && messages[i].role === 'user') {
      lastUserId = messages[i].message_id
    }
    if (lastAssistantId && lastUserId) break
  }

  return (
    <div className="relative flex-1 min-h-0 flex flex-col">
      <div
        ref={scrollRef}
        onScroll={handleScroll}
        className="flex-1 overflow-y-auto px-4 sm:px-6 py-5 space-y-5"
      >
        {hasOlderMessages ? (
          <div className="flex justify-center">
            <Button
              variant="outline"
              size="sm"
              disabled={loadingOlder}
              onClick={onLoadOlder}
            >
              {loadingOlder ? 'Loading older messages...' : 'Load older messages'}
            </Button>
          </div>
        ) : null}

        {hiddenCount > 0 ? (
          <div className="flex justify-center">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setVisibleLimit((n) => n + WINDOW_STEP)}
            >
              Show {Math.min(WINDOW_STEP, hiddenCount)} earlier messages ({hiddenCount} hidden)
            </Button>
          </div>
        ) : null}

        {loadingMessages ? (
          <div className="space-y-4 max-w-3xl mx-auto" aria-label="Loading messages">
            <Skeleton className="h-14 w-2/3 ml-auto rounded-2xl" />
            <Skeleton className="h-28 w-4/5 rounded-2xl" />
            <Skeleton className="h-14 w-1/2 ml-auto rounded-2xl" />
          </div>
        ) : (
          windowedMessages.map((msg) => (
            <ChatMessageRow
              key={msg.message_id}
              message={msg}
              isLastAssistant={msg.message_id === lastAssistantId}
              isLastUser={msg.message_id === lastUserId}
              isStreaming={isStreaming}
              onCopy={onCopy}
              onRetry={onRetry}
              onRegenerate={onRegenerate}
              onFeedback={onFeedback}
              onEditResend={onEditResend}
              onZoomImage={(url, label) => setLightbox({ url, label })}
            />
          ))
        )}
      </div>

      {!autoFollow && messages.length > 0 ? (
        <div className="absolute bottom-3 left-1/2 -translate-x-1/2 z-10">
          <Button
            size="sm"
            variant="outline"
            onClick={jumpToLatest}
            className="rounded-full shadow-lg glass-surface border-primary/40"
          >
            <ArrowDown className="w-3.5 h-3.5" aria-hidden="true" />
            <span>{t('chat.jumpToLatest')}</span>
          </Button>
        </div>
      ) : null}

      <Dialog
        open={lightbox !== null}
        onClose={() => setLightbox(null)}
        labelledBy="attachment-lightbox-title"
      >
        {lightbox ? (
          <div className="bg-background/95">
            <div className="px-4 py-3 border-b border-outline-variant flex items-center justify-between gap-2">
              <span
                id="attachment-lightbox-title"
                className="font-mono text-xs text-on-surface truncate"
              >
                {lightbox.label}
              </span>
              <Button
                variant="outline"
                size="icon"
                aria-label="Close image preview"
                onClick={() => setLightbox(null)}
              >
                <X className="w-4 h-4" aria-hidden="true" />
              </Button>
            </div>
            <div className="p-4 flex justify-center max-h-[75vh] overflow-auto">
              <img
                src={lightbox.url}
                alt={lightbox.label}
                className="max-w-full max-h-[68vh] object-contain rounded-lg"
              />
            </div>
          </div>
        ) : null}
      </Dialog>
    </div>
  )
}
