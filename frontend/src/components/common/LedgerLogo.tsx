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
    size === 'sm' ? 'w-8 h-8' : size === 'lg' ? 'w-11 h-11' : 'w-9 h-9'

  return (
    <div className={cn('inline-flex items-center gap-2.5 min-w-0', className)}>
      <div
        className={cn(
          'relative shrink-0 rounded-xl flex items-center justify-center bg-[#060913]/90 border border-blue-400/30 shadow-[0_0_24px_-6px_rgba(34,211,238,0.45)]',
          dims,
        )}
      >
        <svg
          viewBox="0 0 36 36"
          fill="none"
          aria-hidden="true"
          className="w-5 h-5"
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
              <stop offset="0%" stopColor="#3B82F6" />
              <stop offset="55%" stopColor="#22D3EE" />
              <stop offset="100%" stopColor="#8B5CF6" />
            </linearGradient>
          </defs>
          <path
            d="M8 7.5h11.5L26 14v14.5H8V7.5z"
            fill="rgba(34, 211, 238, 0.1)"
            stroke={`url(#ll-mark-${uid})`}
            strokeWidth="2"
            strokeLinejoin="round"
          />
          <circle
            cx="17.5"
            cy="18.5"
            r="4.5"
            stroke="#22D3EE"
            strokeWidth="2"
          />
          <path
            d="M21 22l4.5 4.5"
            stroke="#8B5CF6"
            strokeWidth="2.2"
            strokeLinecap="round"
          />
          <path
            d="M12 13h4"
            stroke="#93C5FD"
            strokeWidth="1.7"
            strokeLinecap="round"
          />
        </svg>
      </div>

      {showWordmark ? (
        <div className="flex flex-col min-w-0">
          <span
            className={cn(
              'font-headline font-bold tracking-tight leading-tight whitespace-nowrap text-on-surface',
              size === 'lg' ? 'text-lg' : 'text-[15px]',
              wordmarkClassName,
            )}
          >
            Ledger<span className="text-primary">Lens</span>
          </span>
          {subtitle ? (
            <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-primary/80 whitespace-nowrap leading-tight">
              {subtitle}
            </span>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
