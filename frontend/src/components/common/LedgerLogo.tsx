import * as React from 'react'
import { cn } from '@/lib/utils'

interface LedgerLogoProps {
  size?: 'sm' | 'md' | 'lg'
  showWordmark?: boolean
  subtitle?: string
  className?: string
  wordmarkClassName?: string
}

export function LedgerLogo({
  size = 'md',
  showWordmark = true,
  subtitle,
  className,
  wordmarkClassName,
}: LedgerLogoProps) {
  const uid = React.useId().replace(/:/g, '')
  const dims =
    size === 'sm' ? 'w-9 h-9' : size === 'lg' ? 'w-12 h-12' : 'w-10 h-10'

  return (
    <div className={cn('inline-flex items-center gap-2.5 min-w-0', className)}>
      <div
        className={cn(
          'relative shrink-0 rounded-xl flex items-center justify-center bg-surface-elevated dark:bg-[#060913]/95 border border-primary/30 shadow-[0_6px_18px_-8px_rgba(37,99,235,0.4)] dark:shadow-[0_0_24px_-6px_rgba(34,211,238,0.45)]',
          dims,
        )}
      >
        <svg
          viewBox="0 0 36 36"
          fill="none"
          aria-hidden="true"
          className={size === 'lg' ? 'w-6 h-6' : 'w-5 h-5'}
        >
          <defs>
            <linearGradient
              id={`ll-mark-${uid}`}
              x1="4"
              y1="4"
              x2="32"
              y2="32"
              gradientUnits="userSpaceOnUse"
            >
              <stop offset="0%" stopColor="#2563EB" />
              <stop offset="55%" stopColor="#0891B2" />
              <stop offset="100%" stopColor="#7C3AED" />
            </linearGradient>
          </defs>
          <path
            d="M8 7.5h11.5L26 14v14.5H8V7.5z"
            fill="rgba(34, 211, 238, 0.14)"
            stroke={`url(#ll-mark-${uid})`}
            strokeWidth="2.1"
            strokeLinejoin="round"
          />
          <circle
            cx="17.5"
            cy="18.5"
            r="4.5"
            stroke="#0284C7"
            strokeWidth="2.1"
          />
          <path
            d="M21 22l4.5 4.5"
            stroke="#7C3AED"
            strokeWidth="2.3"
            strokeLinecap="round"
          />
          <path
            d="M12 13h4"
            stroke="#3B82F6"
            strokeWidth="1.8"
            strokeLinecap="round"
          />
        </svg>
      </div>

      {showWordmark ? (
        <div className="flex flex-col min-w-0">
          <span
            className={cn(
              'font-display font-extrabold tracking-tight leading-tight whitespace-nowrap text-on-surface',
              size === 'lg'
                ? 'text-2xl'
                : size === 'sm'
                  ? 'text-[17px]'
                  : 'text-[19px]',
              wordmarkClassName,
            )}
          >
            Ledger<span className="text-primary">Lens</span>
          </span>
          {subtitle ? (
            <span className="font-mono text-[10px] font-semibold uppercase tracking-[0.14em] text-primary whitespace-nowrap leading-tight">
              {subtitle}
            </span>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
