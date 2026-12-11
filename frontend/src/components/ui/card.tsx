import * as React from 'react'
import { cn } from '@/lib/utils'

export interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
  interactive?: boolean
  hairline?: boolean
}

export function Card({
  className,
  interactive = false,
  hairline = false,
  ...props
}: CardProps) {
  return (
    <div
      className={cn(
        'glass-surface rounded-md text-on-surface transition-all duration-state-change',
        interactive && 'glass-surface-interactive hover:-translate-y-0.5',
        hairline && 'hairline-gradient',
        className,
      )}
      {...props}
    />
  )
}

export function CardHeader({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        'px-gutter-lg py-gutter-md border-b border-outline-variant',
        className,
      )}
      {...props}
    />
  )
}

export function CardTitle({
  className,
  ...props
}: React.HTMLAttributes<HTMLHeadingElement>) {
  return (
    <h2
      className={cn('font-headline text-headline-md text-on-surface', className)}
      {...props}
    />
  )
}

export function CardContent({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn('p-gutter-lg', className)} {...props} />
}
