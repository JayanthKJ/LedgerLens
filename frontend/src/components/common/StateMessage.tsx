import { AlertCircle, Inbox, RefreshCw } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Button } from '@/components/ui/button'
import { DashboardSkeleton } from '@/components/ui/skeleton'

export function LoadingState({
  label,
  compact = false,
}: {
  label?: string
  compact?: boolean
}) {
  const { t } = useTranslation()
  const text = label ?? t('common.loading')
  if (!compact) {
    return (
      <div role="status" aria-live="polite" className="space-y-4">
        <div className="flex items-center gap-2 text-primary font-mono text-mono-sm">
          <span className="w-2 h-2 rounded-full bg-primary animate-ping" />
          <span>{text}</span>
        </div>
        <DashboardSkeleton />
      </div>
    )
  }

  return (
    <div
      role="status"
      aria-live="polite"
      className="glass-surface rounded-md p-gutter-xl flex flex-col items-center justify-center gap-gutter-sm text-center"
    >
      <div className="w-8 h-8 rounded-full border-2 border-primary/30 border-t-primary animate-spin" />
      <p className="font-body text-body-md text-on-surface-variant">{text}</p>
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
  const { t } = useTranslation()
  return (
    <div
      role="alert"
      className="glass-surface border border-danger/40 rounded-md p-gutter-lg flex flex-col sm:flex-row sm:items-center justify-between gap-gutter-md glow-danger"
    >
      <div className="flex items-start gap-gutter-sm">
        <AlertCircle
          className="w-5 h-5 text-danger shrink-0 mt-0.5"
          aria-hidden="true"
        />
        <div>
          <p className="font-label text-label-lg text-danger">
            {t('errors.generic')}
          </p>
          <p className="font-body text-body-sm text-on-surface-variant mt-0.5">
            {message}
          </p>
        </div>
      </div>
      {onRetry ? (
        <Button variant="outline" size="sm" onClick={onRetry}>
          <RefreshCw className="w-4 h-4" aria-hidden="true" />
          <span>{t('common.retry')}</span>
        </Button>
      ) : null}
    </div>
  )
}

export function EmptyState({
  title,
  description,
  action,
  icon,
}: {
  title: string
  description: string
  action?: React.ReactNode
  icon?: React.ReactNode
}) {
  return (
    <div className="glass-surface rounded-md p-gutter-xl flex flex-col items-center justify-center gap-gutter-sm text-center">
      <div className="w-11 h-11 rounded-full bg-gradient-to-br from-blue-500/15 to-cyan-500/15 border border-cyan-400/30 flex items-center justify-center text-primary">
        {icon ?? <Inbox className="w-5 h-5" aria-hidden="true" />}
      </div>
      <p className="font-title text-title-md text-on-surface">{title}</p>
      <p className="font-body text-body-sm text-on-surface-variant max-w-md">
        {description}
      </p>
      {action ? <div className="pt-gutter-xs">{action}</div> : null}
    </div>
  )
}
