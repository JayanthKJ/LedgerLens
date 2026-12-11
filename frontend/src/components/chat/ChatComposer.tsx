import * as React from 'react'
import {
  AlertTriangle,
  FileText,
  Mic,
  MicOff,
  Paperclip,
  Send,
  Square,
  X,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { cn } from '@/lib/utils'
import type { ChatAttachmentDraft } from '@/types/chat'

export const CHAT_MAX_CHARS = 4000
export const MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
export const ALLOWED_ATTACHMENT_MIME_TYPES = new Set([
  'image/png',
  'image/jpeg',
  'image/webp',
  'application/pdf',
])

interface SpeechRecognitionAlternativeLike {
  transcript: string
}
interface SpeechRecognitionResultLike {
  0: SpeechRecognitionAlternativeLike
  isFinal: boolean
}
interface SpeechRecognitionEventLike {
  results: ArrayLike<SpeechRecognitionResultLike>
}
interface SpeechRecognitionLike {
  continuous: boolean
  interimResults: boolean
  lang: string
  start: () => void
  stop: () => void
  onresult: ((ev: SpeechRecognitionEventLike) => void) | null
  onerror: (() => void) | null
  onend: (() => void) | null
}

function getSpeechRecognitionCtor():
  | (new () => SpeechRecognitionLike)
  | undefined {
  if (typeof window === 'undefined') return undefined
  const win = window as unknown as {
    SpeechRecognition?: new () => SpeechRecognitionLike
    webkitSpeechRecognition?: new () => SpeechRecognitionLike
  }
  return win.SpeechRecognition ?? win.webkitSpeechRecognition
}

export function ChatComposer({
  value,
  onChange,
  onSend,
  onStop,
  isStreaming,
  disabled,
  attachments,
  onAddFiles,
  onRemoveAttachment,
  attachmentNotice,
  focusTrigger,
}: {
  value: string
  onChange: (next: string) => void
  onSend: () => void
  onStop: () => void
  isStreaming: boolean
  disabled?: boolean
  attachments: ChatAttachmentDraft[]
  onAddFiles: (files: FileList | File[]) => void
  onRemoveAttachment: (id: string) => void
  attachmentNotice: string | null
  focusTrigger?: number
}) {
  const textareaRef = React.useRef<HTMLTextAreaElement>(null)
  const fileInputRef = React.useRef<HTMLInputElement>(null)
  const recognitionRef = React.useRef<SpeechRecognitionLike | null>(null)
  const [listening, setListening] = React.useState(false)
  const [zoomAttachment, setZoomAttachment] =
    React.useState<ChatAttachmentDraft | null>(null)

  const speechSupported = React.useMemo(
    () => Boolean(getSpeechRecognitionCtor()),
    [],
  )

  React.useEffect(() => {
    if (focusTrigger !== undefined) {
      textareaRef.current?.focus()
    }
  }, [focusTrigger])

  React.useEffect(() => {
    const el = textareaRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`
  }, [value])

  React.useEffect(() => {
    return () => {
      recognitionRef.current?.stop()
    }
  }, [])

  const toggleVoice = () => {
    if (listening) {
      recognitionRef.current?.stop()
      setListening(false)
      return
    }
    const Ctor = getSpeechRecognitionCtor()
    if (!Ctor) return
    const rec = new Ctor()
    rec.continuous = false
    rec.interimResults = false
    rec.lang = 'en-US'
    rec.onresult = (ev) => {
      const parts: string[] = []
      for (let i = 0; i < ev.results.length; i += 1) {
        const res = ev.results[i]
        if (res?.[0]?.transcript) parts.push(res[0].transcript)
      }
      const spoken = parts.join(' ').trim()
      if (spoken) {
        onChange((value ? `${value.trimEnd()} ` : '') + spoken)
      }
    }
    rec.onerror = () => setListening(false)
    rec.onend = () => setListening(false)
    recognitionRef.current = rec
    setListening(true)
    rec.start()
  }

  const handlePaste = (e: React.ClipboardEvent<HTMLTextAreaElement>) => {
    const items = e.clipboardData?.items
    if (!items) return
    const pastedFiles: File[] = []
    for (let i = 0; i < items.length; i += 1) {
      const item = items[i]
      if (item.kind === 'file') {
        const file = item.getAsFile()
        if (file) pastedFiles.push(file)
      }
    }
    if (pastedFiles.length > 0) {
      onAddFiles(pastedFiles)
    }
  }

  const canSend =
    !isStreaming &&
    !disabled &&
    value.trim().length > 0 &&
    value.length <= CHAT_MAX_CHARS

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      if (canSend) onSend()
    }
  }

  const remaining = CHAT_MAX_CHARS - value.length

  return (
    <div className="border-t border-outline-variant bg-surface-container-low/80 backdrop-blur-md px-3 sm:px-6 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
      <div className="max-w-3xl mx-auto space-y-2">
        {attachmentNotice ? (
          <div
            role="status"
            className="rounded-lg border border-warning/35 bg-warning-container/25 px-3 py-2 text-xs text-on-warning-container flex items-center gap-2"
          >
            <AlertTriangle className="w-3.5 h-3.5 text-warning shrink-0" aria-hidden="true" />
            <span>{attachmentNotice}</span>
          </div>
        ) : null}

        {attachments.length > 0 ? (
          <div className="flex flex-wrap gap-2">
            {attachments.map((att) => (
              <div
                key={att.id}
                className="relative flex items-center gap-2 rounded-xl border border-outline-variant bg-surface-container px-2.5 py-1.5 text-xs"
              >
                {att.previewUrl && att.mimeType.startsWith('image/') ? (
                  <button
                    type="button"
                    onClick={() => setZoomAttachment(att)}
                    className="h-9 w-9 rounded overflow-hidden border border-outline-variant shrink-0 cursor-pointer"
                    title={`Zoom ${att.name}`}
                  >
                    <img
                      src={att.previewUrl}
                      alt={att.name}
                      className="h-full w-full object-cover"
                    />
                  </button>
                ) : (
                  <FileText className="w-4 h-4 text-primary shrink-0" aria-hidden="true" />
                )}
                <div className="min-w-0 max-w-[140px]">
                  <p className="font-mono text-[11px] text-on-surface truncate">
                    {att.name}
                  </p>
                  <p className="font-mono text-[10px] text-on-surface-variant">
                    {Math.max(1, Math.round(att.sizeBytes / 1024))} KB
                    {att.status === 'uploading' ? ` · ${att.progress}%` : ''}
                  </p>
                  {att.status === 'uploading' ? (
                    <div className="mt-1 h-1 w-full rounded-full bg-surface-container-high overflow-hidden">
                      <div
                        className="h-full bg-primary transition-all"
                        style={{ width: `${att.progress}%` }}
                      />
                    </div>
                  ) : null}
                </div>
                <button
                  type="button"
                  onClick={() => onRemoveAttachment(att.id)}
                  aria-label={`Remove ${att.name}`}
                  className="p-0.5 rounded hover:bg-surface-container-high text-on-surface-variant hover:text-danger cursor-pointer"
                >
                  <X className="w-3.5 h-3.5" aria-hidden="true" />
                </button>
              </div>
            ))}
          </div>
        ) : null}

        <div className="rounded-2xl border border-outline-variant bg-surface-container-lowest/90 focus-within:border-primary focus-within:ring-2 focus-within:ring-primary/20 transition-all p-2 flex items-end gap-2">
          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept=".png,.jpg,.jpeg,.webp,.pdf"
            className="hidden"
            onChange={(e) => {
              if (e.target.files?.length) {
                onAddFiles(e.target.files)
              }
              e.target.value = ''
            }}
          />

          <button
            type="button"
            disabled={isStreaming}
            onClick={() => fileInputRef.current?.click()}
            aria-label="Attach image or PDF"
            title="Attach png, jpg, webp, or pdf (max 10 MB)"
            className="p-2 rounded-xl text-on-surface-variant hover:text-primary hover:bg-surface-container-low disabled:opacity-40 cursor-pointer shrink-0"
          >
            <Paperclip className="w-4 h-4" aria-hidden="true" />
          </button>

          <textarea
            ref={textareaRef}
            rows={1}
            value={value}
            disabled={isStreaming || disabled}
            maxLength={CHAT_MAX_CHARS + 200}
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={handleKeyDown}
            onPaste={handlePaste}
            placeholder="Ask LedgerLens AI about invoices, payments, discrepancies, or cash-inflow projections..."
            aria-label="Chat message prompt"
            className="flex-1 bg-transparent resize-none py-2 px-1 text-sm text-on-surface placeholder:text-on-surface-variant/75 focus:outline-none max-h-40 disabled:opacity-60"
          />

          {speechSupported ? (
            <button
              type="button"
              disabled={isStreaming}
              onClick={toggleVoice}
              aria-label={listening ? 'Stop voice input' : 'Start voice input'}
              title={listening ? 'Stop voice dictation' : 'Voice dictation'}
              className={cn(
                'p-2 rounded-xl transition-colors cursor-pointer shrink-0',
                listening
                  ? 'bg-danger-container text-danger animate-pulse'
                  : 'text-on-surface-variant hover:text-primary hover:bg-surface-container-low disabled:opacity-40',
              )}
            >
              {listening ? (
                <MicOff className="w-4 h-4" aria-hidden="true" />
              ) : (
                <Mic className="w-4 h-4" aria-hidden="true" />
              )}
            </button>
          ) : null}

          {isStreaming ? (
            <Button
              type="button"
              variant="danger"
              size="sm"
              onClick={onStop}
              aria-label="Stop response stream"
              className="rounded-xl shrink-0"
            >
              <Square className="w-3.5 h-3.5 fill-current" aria-hidden="true" />
              <span>Stop</span>
            </Button>
          ) : (
            <Button
              type="button"
              size="sm"
              disabled={!canSend}
              onClick={onSend}
              aria-label="Send message"
              className="rounded-xl shrink-0"
            >
              <Send className="w-3.5 h-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">Send</span>
            </Button>
          )}
        </div>

        <div className="flex items-center justify-between text-[11px] font-mono text-on-surface-variant px-1">
          <span>Enter to send · Shift+Enter for newline · Esc stops stream</span>
          <span className={cn(remaining < 200 && 'text-warning', remaining < 0 && 'text-danger')}>
            {value.length} / {CHAT_MAX_CHARS}
          </span>
        </div>
      </div>

      <Dialog
        open={zoomAttachment !== null}
        onClose={() => setZoomAttachment(null)}
        labelledBy="draft-zoom-title"
      >
        {zoomAttachment?.previewUrl ? (
          <div className="bg-background/95">
            <div className="px-4 py-3 border-b border-outline-variant flex items-center justify-between gap-2">
              <span id="draft-zoom-title" className="font-mono text-xs truncate">
                {zoomAttachment.name}
              </span>
              <Button
                variant="outline"
                size="icon"
                aria-label="Close zoom preview"
                onClick={() => setZoomAttachment(null)}
              >
                <X className="w-4 h-4" aria-hidden="true" />
              </Button>
            </div>
            <div className="p-4 flex justify-center">
              <img
                src={zoomAttachment.previewUrl}
                alt={zoomAttachment.name}
                className="max-w-full max-h-[68vh] object-contain rounded-lg"
              />
            </div>
          </div>
        ) : null}
      </Dialog>
    </div>
  )
}
