import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  HelpCircle,
  Loader2,
  ShieldCheck,
  Sparkles,
  XCircle,
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Badge } from '@/components/ui/badge'

export type SemanticStatus =
  | 'confirmed'
  | 'matched'
  | 'verified'
  | 'processed'
  | 'ready'
  | 'paid'
  | 'partially_paid'
  | 'overpaid'
  | 'written_off'
  | 'partially_recovered'
  | 'issued'
  | 'disputed'
  | 'reversed'
  | 'bank_settlement'
  | 'receipt_evidence'
  | 'extracted'
  | 'pending_review'
  | 'needs_review'
  | 'processing'
  | 'queued'
  | 'uploaded'
  | 'suggested'
  | 'rejected'
  | 'failed'
  | 'discrepancy'
  | 'unmatched'
  | 'missing'
  | 'open'
  | 'resolved'
  | 'dismissed'

const STATUS_MAP: Record<
  SemanticStatus,
  {
    label: string
    tone: 'success' | 'warning' | 'danger' | 'info' | 'neutral'
    icon: typeof CheckCircle2
    spin?: boolean
  }
> = {
  confirmed: { label: 'Confirmed', tone: 'success', icon: CheckCircle2 },
  matched: { label: 'Matched', tone: 'success', icon: CheckCircle2 },
  verified: { label: 'Verified', tone: 'success', icon: ShieldCheck },
  processed: { label: 'Processed', tone: 'success', icon: CheckCircle2 },
  ready: { label: 'Ready', tone: 'success', icon: CheckCircle2 },
  resolved: { label: 'Resolved', tone: 'success', icon: CheckCircle2 },
  paid: { label: 'Paid', tone: 'success', icon: CheckCircle2 },
  partially_paid: { label: 'Partially Paid', tone: 'warning', icon: Clock },
  overpaid: { label: 'Overpaid', tone: 'info', icon: Sparkles },
  written_off: { label: 'Written Off', tone: 'danger', icon: XCircle },
  partially_recovered: { label: 'Partial Recovery', tone: 'warning', icon: Clock },
  issued: { label: 'Issued', tone: 'info', icon: Clock },
  disputed: { label: 'Disputed', tone: 'danger', icon: AlertTriangle },
  reversed: { label: 'Reversed', tone: 'danger', icon: XCircle },
  bank_settlement: { label: 'Bank Settlement', tone: 'success', icon: ShieldCheck },
  receipt_evidence: { label: 'Receipt Evidence', tone: 'warning', icon: Clock },
  extracted: { label: 'Extracted', tone: 'info', icon: Sparkles },
  uploaded: { label: 'Uploaded', tone: 'info', icon: Clock },
  queued: { label: 'Queued', tone: 'info', icon: Clock },
  processing: {
    label: 'Processing',
    tone: 'info',
    icon: Loader2,
    spin: true,
  },
  suggested: { label: 'Suggested', tone: 'info', icon: Sparkles },
  pending_review: { label: 'Pending Review', tone: 'warning', icon: Clock },
  needs_review: { label: 'Needs Review', tone: 'warning', icon: Clock },
  rejected: { label: 'Rejected', tone: 'danger', icon: XCircle },
  failed: { label: 'Failed', tone: 'danger', icon: XCircle },
  discrepancy: { label: 'Discrepancy', tone: 'danger', icon: AlertTriangle },
  missing: { label: 'Missing', tone: 'danger', icon: AlertTriangle },
  open: { label: 'Open', tone: 'warning', icon: AlertTriangle },
  unmatched: { label: 'Unmatched', tone: 'neutral', icon: HelpCircle },
  dismissed: { label: 'Dismissed', tone: 'neutral', icon: HelpCircle },
}

export function StatusBadge({
  status,
  labelOverride,
  className,
}: {
  status: string
  labelOverride?: string
  className?: string
}) {
  const { t } = useTranslation()
  const key = status.toLowerCase() as SemanticStatus
  const cfg = STATUS_MAP[key] ?? {
    label: status.replace(/_/g, ' '),
    tone: 'neutral' as const,
    icon: HelpCircle,
  }
  const Icon = cfg.icon
  const localizedLabel =
    labelOverride ?? t(`status.${key}`, { defaultValue: cfg.label })
  return (
    <Badge tone={cfg.tone} className={className}>
      <Icon
        className={`w-3.5 h-3.5 shrink-0 ${cfg.spin ? 'animate-spin' : ''}`}
        aria-hidden="true"
      />
      <span>{localizedLabel}</span>
    </Badge>
  )
}
