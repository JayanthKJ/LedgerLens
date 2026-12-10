import { AlertCircle, Inbox, Loader2, RefreshCw } from 'lucide-react'
import { Button } from '@/components/ui/button'

export function LoadingState({
  label = 'Loading financial records...',
}: {
  label?: string
}) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="bg-surface border border-outline-variant rounded-md p-gutter-xl flex flex-col items-center justify-center gap-gutter-sm text-center"
    >
      <Loader2
        className="w-6 h-6 text-primary animate-spin"
        aria-hidden="true"
      />
      <p className="font-body text-body-md text-on-surface-variant">{label}</p>
    </div>
  )
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string
  onRetry?: () => void
}) {
  return (
    <div
      role="alert"
      className="bg-surface border border-danger/40 rounded-md p-gutter-lg flex flex-col sm:flex-row sm:items-center justify-between gap-gutter-md"
    >
      <div className="flex items-start gap-gutter-sm">
        <AlertCircle
          className="w-5 h-5 text-danger shrink-0 mt-0.5"
          aria-hidden="true"
        />
        <div>
          <p className="font-label text-label-lg text-danger">
            Unable to load workspace data
          </p>
          <p className="font-body text-body-sm text-on-surface-variant mt-0.5">
            {message}
          </p>
        </div>
      </div>
      {onRetry ? (
        <Button variant="outline" size="sm" onClick={onRetry}>
          <RefreshCw className="w-4 h-4" aria-hidden="true" />
          <span>Retry</span>
        </Button>
      ) : null}
    </div>
  )
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string
  description: string
  action?: React.ReactNode
}) {
  return (
    <div className="bg-surface border border-outline-variant rounded-md p-gutter-xl flex flex-col items-center justify-center gap-gutter-sm text-center">
      <div className="w-10 h-10 rounded-full bg-surface-container flex items-center justify-center text-on-surface-variant">
        <Inbox className="w-5 h-5" aria-hidden="true" />
      </div>
      <p className="font-title text-title-md text-on-surface">{title}</p>
      <p className="font-body text-body-sm text-on-surface-variant max-w-md">
        {description}
      </p>
      {action ? <div className="pt-gutter-xs">{action}</div> : null}
    </div>
  )
}
