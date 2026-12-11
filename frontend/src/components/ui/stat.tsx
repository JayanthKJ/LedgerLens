import * as React from 'react'
import {
  AnimatedCounter,
  TiltCard3D,
} from '@/components/common/MotionPrimitives'
import { cn } from '@/lib/utils'

interface StatProps {
  label: string
  value: number
  formatter?: (val: number) => string
  subtitle?: React.ReactNode
  icon?: React.ReactNode
  tone?: 'default' | 'success' | 'warning' | 'danger' | 'primary'
  glowColor?: string
  className?: string
}

const TONE_VALUE_CLASS: Record<NonNullable<StatProps['tone']>, string> = {
  default: 'text-on-surface',
  primary: 'text-primary',
  success: 'text-success',
  warning: 'text-warning',
  danger: 'text-danger',
}

const TONE_BORDER_CLASS: Record<NonNullable<StatProps['tone']>, string> = {
  default: '',
  primary: 'border-primary/25',
  success: 'border-success/25',
  warning: 'border-warning/25',
  danger: 'border-danger/35',
}

const TONE_GLOW: Record<NonNullable<StatProps['tone']>, string> = {
  default: 'rgba(59, 130, 246, 0.16)',
  primary: 'rgba(34, 211, 238, 0.18)',
  success: 'rgba(16, 185, 129, 0.2)',
  warning: 'rgba(245, 158, 11, 0.18)',
  danger: 'rgba(239, 68, 68, 0.2)',
}

export function Stat({
  label,
  value,
  formatter,
  subtitle,
  icon,
  tone = 'default',
  glowColor,
  className,
}: StatProps) {
  return (
    <TiltCard3D
      glowColor={glowColor ?? TONE_GLOW[tone]}
      className={cn(
        'p-gutter-md flex flex-col justify-between gap-gutter-sm min-h-[116px]',
        TONE_BORDER_CLASS[tone],
        className,
      )}
    >
      <div className="flex items-center justify-between gap-gutter-xs">
        <span className="font-label text-label-sm uppercase tracking-wider text-on-surface-variant">
          {label}
        </span>
        {icon ? <span className="shrink-0">{icon}</span> : null}
      </div>
      <div>
        <p
          className={cn(
            'font-headline font-bold text-headline-lg leading-tight',
            TONE_VALUE_CLASS[tone],
          )}
        >
          <AnimatedCounter value={value} formatter={formatter} />
        </p>
        {subtitle ? (
          <p className="font-body text-body-sm text-on-surface-variant mt-1 truncate">
            {subtitle}
          </p>
        ) : null}
      </div>
    </TiltCard3D>
  )
}
