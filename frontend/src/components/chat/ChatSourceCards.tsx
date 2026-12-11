import * as React from 'react'
import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import {
  ArrowLeftRight,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  FileText,
  Landmark,
  Receipt,
  TrendingUp,
  User,
  X,
} from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import type { ChatSource } from '@/types/chat'

function sourceTypeIcon(type: ChatSource['source_type']) {
  switch (type) {
    case 'invoice':
      return Receipt
    case 'payment':
      return Landmark
    case 'reconciliation':
      return ArrowLeftRight
    case 'customer':
      return User
    case 'forecast':
      return TrendingUp
    default:
      return FileText
  }
}

function resolveExistingRoute(source: ChatSource): string | null {
  if (source.document_id) {
    return `/documents/${source.document_id}/review`
  }
  switch (source.source_type) {
    case 'reconciliation':
      return '/reconciliation'
    case 'payment':
      return '/transactions'
    case 'forecast':
      return '/forecasting'
    case 'document':
      return '/documents'
    default:
      return null
  }
}

export const ChatSourceCards = React.memo(function ChatSourceCards({
  sources,
}: {
  sources: ChatSource[]
}) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [expanded, setExpanded] = React.useState(false)
  const [inspectSource, setInspectSource] = React.useState<ChatSource | null>(null)

  if (!sources || sources.length === 0) return null

  const handleOpenSource = (src: ChatSource) => {
    const route = resolveExistingRoute(src)
    if (route && !src.excerpt) {
      navigate(route)
      return
    }
    setInspectSource(src)
  }

  return (
    <div className="pt-2 border-t border-outline-variant/60">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        aria-expanded={expanded}
        className="inline-flex items-center gap-1.5 text-xs font-label text-on-surface-variant hover:text-primary transition-colors cursor-pointer"
      >
        <FileText className="w-3.5 h-3.5 text-primary" aria-hidden="true" />
        <span>{t('chat.sourcesCount', { count: sources.length })}</span>
        {expanded ? (
          <ChevronUp className="w-3.5 h-3.5" aria-hidden="true" />
        ) : (
          <ChevronDown className="w-3.5 h-3.5" aria-hidden="true" />
        )}
      </button>

      {expanded ? (
        <div className="mt-2 grid grid-cols-1 sm:grid-cols-2 gap-2">
          {sources.map((src) => {
            const Icon = sourceTypeIcon(src.source_type)
            return (
              <button
                key={src.source_id}
                type="button"
                onClick={() => handleOpenSource(src)}
                className="text-left rounded-xl border border-outline-variant bg-surface-container-low/70 hover:border-primary/45 p-2.5 transition-colors cursor-pointer flex flex-col gap-1"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="inline-flex items-center gap-1.5 min-w-0">
                    <Icon className="w-3.5 h-3.5 text-primary shrink-0" aria-hidden="true" />
                    <span className="font-mono text-xs text-on-surface truncate">
                      {src.label}
                    </span>
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    <Badge tone="neutral" className="text-[10px] uppercase">
                      {src.source_type}
                    </Badge>
                    {src.relevance_score !== null ? (
                      <Badge tone="info" className="font-mono text-[10px]">
                        {Math.round(src.relevance_score * 100)}%
                      </Badge>
                    ) : null}
                  </div>
                </div>
                {src.excerpt ? (
                  <p className="font-body text-xs text-on-surface-variant line-clamp-2">
                    {src.excerpt}
                  </p>
                ) : null}
              </button>
            )
          })}
        </div>
      ) : null}

      <Dialog
        open={inspectSource !== null}
        onClose={() => setInspectSource(null)}
        labelledBy="chat-source-dialog-title"
      >
        {inspectSource ? (
          <>
            <div className="px-gutter-lg py-gutter-md bg-surface-container-low/90 border-b border-outline-variant flex items-center justify-between gap-2">
              <div className="min-w-0">
                <span className="font-mono text-[11px] uppercase tracking-wider text-primary">
                  {inspectSource.source_type} source evidence
                </span>
                <h2
                  id="chat-source-dialog-title"
                  className="font-headline text-headline-md text-on-surface truncate"
                >
                  {inspectSource.label}
                </h2>
              </div>
              <Button
                variant="outline"
                size="icon"
                aria-label="Close source dialog"
                onClick={() => setInspectSource(null)}
              >
                <X className="w-4 h-4" aria-hidden="true" />
              </Button>
            </div>

            <div className="p-gutter-lg bg-background/85 space-y-4">
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <Badge tone="info" className="font-mono">
                  ID: {inspectSource.source_id}
                </Badge>
                {inspectSource.chunk_id ? (
                  <Badge tone="neutral" className="font-mono">
                    Chunk: {inspectSource.chunk_id}
                  </Badge>
                ) : null}
                {inspectSource.relevance_score !== null ? (
                  <Badge tone="success" className="font-mono">
                    Relevance {(inspectSource.relevance_score * 100).toFixed(0)}%
                  </Badge>
                ) : null}
              </div>

              <div className="rounded-xl border border-outline-variant bg-surface-container-low/75 p-4">
                <p className="font-body text-sm text-on-surface whitespace-pre-wrap leading-relaxed">
                  {inspectSource.excerpt ??
                    'No text excerpt provided by backend source record.'}
                </p>
              </div>

              <div className="flex justify-end gap-2">
                {(() => {
                  const target = resolveExistingRoute(inspectSource)
                  if (!target) return null
                  return (
                    <Button
                      onClick={() => {
                        setInspectSource(null)
                        navigate(target)
                      }}
                    >
                      <span>Open Related Workspace</span>
                      <ExternalLink className="w-4 h-4" aria-hidden="true" />
                    </Button>
                  )
                })()}
              </div>
            </div>
          </>
        ) : null}
      </Dialog>
    </div>
  )
})
