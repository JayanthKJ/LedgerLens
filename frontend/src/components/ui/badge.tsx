import * as React from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '@/lib/utils'

const badgeVariants = cva(
  'inline-flex items-center gap-gutter-xs px-gutter-sm py-0.5 rounded-sm font-label text-label-sm whitespace-nowrap',
  {
    variants: {
      tone: {
        success: 'bg-success-container text-on-success-container',
        warning: 'bg-warning-container text-on-warning-container',
        danger: 'bg-danger-container text-on-danger-container',
        info: 'bg-info-container text-on-info-container',
        neutral: 'bg-surface-container text-on-surface-variant',
        primary: 'bg-primary text-on-primary',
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
