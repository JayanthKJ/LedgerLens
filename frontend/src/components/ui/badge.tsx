import * as React from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '@/lib/utils'

const badgeVariants = cva(
  'inline-flex items-center gap-gutter-xs px-2.5 py-0.5 rounded-full font-label text-label-sm whitespace-nowrap border',
  {
    variants: {
      tone: {
        success:
          'bg-success-container text-on-success-container border-success/25',
        warning:
          'bg-warning-container text-on-warning-container border-warning/25',
        danger:
          'bg-danger-container text-on-danger-container border-danger/25',
        info: 'bg-info-container text-on-info-container border-info/25',
        neutral:
          'bg-surface-container text-on-surface-variant border-outline-variant',
        primary: 'bg-primary/15 text-primary border-primary/30',
        violet:
          'bg-violet-500/15 text-violet-600 dark:text-violet-300 border-violet-400/30',
      },
    },
    defaultVariants: {
      tone: 'neutral',
    },
  },
)

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, tone, ...props }: BadgeProps) {
  return (
    <span className={cn(badgeVariants({ tone, className }))} {...props} />
  )
}
