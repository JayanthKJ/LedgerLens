import * as React from 'react'
import {
  Check,
  Loader2,
  MessageSquare,
  PanelLeftClose,
  Pencil,
  Plus,
  Search,
  Trash2,
  X,
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import type { ChatConversation } from '@/types/chat'

type BucketLabel = 'Today' | 'Yesterday' | 'Previous 7 days' | 'Older'

function getDateBucket(isoStr: string): BucketLabel {
  const date = new Date(isoStr)
  if (Number.isNaN(date.getTime())) return 'Older'
  const now = new Date()
  const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const startYesterday = new Date(startToday)
  startYesterday.setDate(startToday.getDate() - 1)
  const start7d = new Date(startToday)
  start7d.setDate(startToday.getDate() - 7)

  if (date >= startToday) return 'Today'
  if (date >= startYesterday) return 'Yesterday'
  if (date >= start7d) return 'Previous 7 days'
  return 'Older'
}

export function ChatSidebar({
  conversations,
  activeId,
  loading,
  loadingMore,
  hasMore,
  collapsed,
  mobileOpen,
  onCloseMobile,
  onToggleCollapse,
  onNewChat,
  onSelectConversation,
  onRenameConversation,
  onDeleteConversation,
  onLoadMore,
}: {
  conversations: ChatConversation[]
  activeId: string | null
  loading: boolean
  loadingMore: boolean
  hasMore: boolean
  collapsed: boolean
  mobileOpen: boolean
  onCloseMobile: () => void
  onToggleCollapse: () => void
  onNewChat: () => void
  onSelectConversation: (conversationId: string) => void
  onRenameConversation: (conversationId: string, nextTitle: string) => Promise<void>
  onDeleteConversation: (conversationId: string) => Promise<void>
  onLoadMore: () => void
}) {
  const { t } = useTranslation()
  const [search, setSearch] = React.useState('')
  const [editingId, setEditingId] = React.useState<string | null>(null)
  const [draftTitle, setDraftTitle] = React.useState('')
  const [savingRename, setSavingRename] = React.useState(false)
  const [deleteTarget, setDeleteTarget] = React.useState<ChatConversation | null>(null)
  const [deleting, setDeleting] = React.useState(false)

  const sentinelRef = React.useRef<HTMLDivElement>(null)

  React.useEffect(() => {
    const el = sentinelRef.current
    if (!el || !hasMore || loadingMore) return
    const io = new IntersectionObserver(
      (entries) => {
        if (entries[0]?.isIntersecting) {
          onLoadMore()
        }
      },
      { threshold: 0.2 },
    )
    io.observe(el)
    return () => io.disconnect()
  }, [hasMore, loadingMore, onLoadMore])

  const filtered = React.useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return conversations
    return conversations.filter(
      (c) =>
        c.title.toLowerCase().includes(q) ||
        (c.last_message_preview ?? '').toLowerCase().includes(q),
    )
  }, [conversations, search])

  const grouped = React.useMemo(() => {
    const order: BucketLabel[] = ['Today', 'Yesterday', 'Previous 7 days', 'Older']
    const map = new Map<BucketLabel, ChatConversation[]>(
      order.map((label) => [label, []]),
    )
    for (const conv of filtered) {
      const b = getDateBucket(conv.updated_at || conv.created_at)
      map.get(b)?.push(conv)
    }
    return order
      .map((label) => ({ label, items: map.get(label) ?? [] }))
      .filter((g) => g.items.length > 0)
  }, [filtered])

  const commitRename = async () => {
    if (!editingId) return
    const clean = draftTitle.trim()
    if (!clean) {
      setEditingId(null)
      return
    }
    setSavingRename(true)
    try {
      await onRenameConversation(editingId, clean.slice(0, 120))
      setEditingId(null)
    } finally {
      setSavingRename(false)
    }
  }

  const confirmDelete = async () => {
    if (!deleteTarget) return
    setDeleting(true)
    try {
      await onDeleteConversation(deleteTarget.conversation_id)
      setDeleteTarget(null)
    } finally {
      setDeleting(false)
    }
  }

  const panelBody = (
    <div className="flex flex-col h-full">
      <div className="p-3 border-b border-outline-variant flex items-center justify-between gap-2">
        <Button
          size="sm"
          className="flex-1 justify-start"
          onClick={() => {
            onNewChat()
            onCloseMobile()
          }}
        >
          <Plus className="w-4 h-4" aria-hidden="true" />
          <span>{t('chat.newChat')}</span>
        </Button>
        <button
          type="button"
          onClick={onToggleCollapse}
          aria-label="Collapse conversation history"
          title="Collapse history"
          className="hidden md:inline-flex items-center justify-center w-8 h-8 rounded-lg border border-outline-variant text-on-surface-variant hover:text-on-surface hover:bg-surface-container-low cursor-pointer"
        >
          <PanelLeftClose className="w-4 h-4" aria-hidden="true" />
        </button>
        <button
          type="button"
          onClick={onCloseMobile}
          aria-label="Close conversation drawer"
          className="md:hidden inline-flex items-center justify-center w-8 h-8 rounded-lg border border-outline-variant text-on-surface-variant hover:text-on-surface cursor-pointer"
        >
          <X className="w-4 h-4" aria-hidden="true" />
        </button>
      </div>

      <div className="p-3 border-b border-outline-variant/60">
        <div className="relative">
          <Search
            className="w-3.5 h-3.5 text-on-surface-variant absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
            aria-hidden="true"
          />
          <Input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t('chat.filterChats')}
            aria-label={t('chat.filterChats')}
            className="pl-8 py-1.5 text-xs"
          />
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-2 space-y-4">
        {loading ? (
          <div className="space-y-2 p-1" aria-label={t('common.loading')}>
            {Array.from({ length: 5 }).map((_, idx) => (
              <Skeleton key={idx} className="h-10 w-full rounded-lg" />
            ))}
          </div>
        ) : grouped.length === 0 ? (
          <div className="px-3 py-8 text-center space-y-1">
            <MessageSquare
              className="w-5 h-5 text-on-surface-variant/70 mx-auto"
              aria-hidden="true"
            />
            <p className="font-label text-xs text-on-surface">
              {search.trim() ? t('chat.noMatchingChats') : t('chat.noSavedChats')}
            </p>
            <p className="font-body text-[11px] text-on-surface-variant">
              {search.trim()
                ? t('empty.noActivityDesc')
                : t('chat.startPromptHint')}
            </p>
          </div>
        ) : (
          grouped.map((group) => {
            const bucketKey =
              group.label === 'Today'
                ? 'chat.today'
                : group.label === 'Yesterday'
                  ? 'chat.yesterday'
                  : group.label === 'Previous 7 days'
                    ? 'chat.previous7d'
                    : 'chat.older'
            return (
              <div key={group.label} className="space-y-1">
                <p className="px-2 font-mono text-[10px] uppercase tracking-wider text-on-surface-variant">
                  {t(bucketKey)}
                </p>
              <div className="space-y-1">
                {group.items.map((conv) => {
                  const isActive = conv.conversation_id === activeId
                  const isEditing = editingId === conv.conversation_id

                  return (
                    <div
                      key={conv.conversation_id}
                      className={cn(
                        'group relative rounded-xl border transition-colors',
                        isActive
                          ? 'border-primary/40 bg-primary/12 text-on-surface'
                          : 'border-transparent hover:bg-surface-container-low/75 text-on-surface-variant hover:text-on-surface',
                      )}
                    >
                      {isEditing ? (
                        <div className="p-1.5 flex items-center gap-1">
                          <Input
                            value={draftTitle}
                            maxLength={120}
                            autoFocus
                            disabled={savingRename}
                            aria-label="Edit conversation title"
                            onChange={(e) => setDraftTitle(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === 'Enter') {
                                e.preventDefault()
                                void commitRename()
                              } else if (e.key === 'Escape') {
                                e.preventDefault()
                                setEditingId(null)
                              }
                            }}
                            className="py-1 px-2 text-xs h-7"
                          />
                          <button
                            type="button"
                            disabled={savingRename}
                            onClick={() => void commitRename()}
                            aria-label="Save title"
                            className="p-1 rounded hover:bg-surface-container text-success cursor-pointer"
                          >
                            <Check className="w-3.5 h-3.5" aria-hidden="true" />
                          </button>
                          <button
                            type="button"
                            disabled={savingRename}
                            onClick={() => setEditingId(null)}
                            aria-label="Cancel rename"
                            className="p-1 rounded hover:bg-surface-container text-on-surface-variant cursor-pointer"
                          >
                            <X className="w-3.5 h-3.5" aria-hidden="true" />
                          </button>
                        </div>
                      ) : (
                        <div className="flex items-center gap-1 px-2.5 py-2">
                          <button
                            type="button"
                            onClick={() => {
                              onSelectConversation(conv.conversation_id)
                              onCloseMobile()
                            }}
                            className="flex-1 min-w-0 text-left cursor-pointer focus:outline-none"
                          >
                            <p className="font-label text-xs truncate text-inherit">
                              {conv.title || 'Untitled conversation'}
                            </p>
                            {conv.last_message_preview ? (
                              <p className="font-body text-[11px] text-on-surface-variant truncate">
                                {conv.last_message_preview}
                              </p>
                            ) : null}
                          </button>

                          <div className="flex items-center gap-0.5 opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 transition-opacity shrink-0">
                            <button
                              type="button"
                              onClick={() => {
                                setEditingId(conv.conversation_id)
                                setDraftTitle(conv.title)
                              }}
                              aria-label={`Rename ${conv.title}`}
                              className="p-1 rounded hover:bg-surface-container text-on-surface-variant hover:text-primary cursor-pointer"
                            >
                              <Pencil className="w-3 h-3" aria-hidden="true" />
                            </button>
                            <button
                              type="button"
                              onClick={() => setDeleteTarget(conv)}
                              aria-label={`Delete ${conv.title}`}
                              className="p-1 rounded hover:bg-danger-container/30 text-on-surface-variant hover:text-danger cursor-pointer"
                            >
                              <Trash2 className="w-3 h-3" aria-hidden="true" />
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            </div>
            )
          })
        )}

        {hasMore ? (
          <div ref={sentinelRef} className="pt-2 flex justify-center">
            <Button
              variant="ghost"
              size="sm"
              disabled={loadingMore}
              onClick={onLoadMore}
            >
              {loadingMore ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
                  <span>{t('chat.loadingOlderChats')}</span>
                </>
              ) : (
                <span>{t('chat.loadOlderChats')}</span>
              )}
            </Button>
          </div>
        ) : null}
      </div>

      <Dialog
        open={deleteTarget !== null}
        onClose={() => (!deleting ? setDeleteTarget(null) : undefined)}
        labelledBy="delete-chat-dialog-title"
      >
        {deleteTarget ? (
          <div className="p-gutter-lg bg-background/95 space-y-4">
            <h2
              id="delete-chat-dialog-title"
              className="font-headline text-headline-md text-on-surface"
            >
              {t('chat.deleteDialogTitle')}
            </h2>
            <p className="font-body text-body-sm text-on-surface-variant">
              {t('chat.deleteDialogConfirm', { title: deleteTarget.title })}
            </p>
            <div className="flex justify-end gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={deleting}
                onClick={() => setDeleteTarget(null)}
              >
                {t('common.cancel')}
              </Button>
              <Button
                variant="danger"
                size="sm"
                disabled={deleting}
                onClick={() => void confirmDelete()}
              >
                {deleting ? t('common.loading') : t('common.delete')}
              </Button>
            </div>
          </div>
        ) : null}
      </Dialog>
    </div>
  )

  return (
    <>
      {/* Desktop collapsible panel */}
      {!collapsed ? (
        <aside
          aria-label="Conversation history"
          className="hidden md:flex w-72 shrink-0 flex-col border-r border-outline-variant bg-surface-container-low/50 rounded-l-xl overflow-hidden"
        >
          {panelBody}
        </aside>
      ) : null}

      {/* Mobile slide-over drawer */}
      {mobileOpen ? (
        <div
          className="fixed inset-0 z-50 md:hidden flex"
          role="dialog"
          aria-modal="true"
          aria-label="Conversation history drawer"
        >
          <div
            className="fixed inset-0 bg-scrim/70 backdrop-blur-xs"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside className="relative z-10 w-72 max-w-[85vw] h-full glass-surface border-r border-outline-variant flex flex-col">
            {panelBody}
          </aside>
        </div>
      ) : null}
    </>
  )
}
