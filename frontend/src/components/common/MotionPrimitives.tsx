import * as React from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import { cn } from '@/lib/utils'

/**
 * Detect WebGL capability safely before mounting R3F or Three.js canvases.
 */
export function supportsWebGL(): boolean {
  if (typeof window === 'undefined') return false
  try {
    const canvas = document.createElement('canvas')
    return Boolean(
      window.WebGLRenderingContext &&
        (canvas.getContext('webgl2') ||
          canvas.getContext('webgl') ||
          canvas.getContext('experimental-webgl')),
    )
  } catch {
    return false
  }
}

/**
 * Animated numeric counter that smoothly interpolates on value changes
 * and respects prefers-reduced-motion.
 */
export function AnimatedCounter({
  value,
  durationMs = 700,
  formatter,
  className,
}: {
  value: number
  durationMs?: number
  formatter?: (val: number) => string
  className?: string
}) {
  const prefersReduced = useReducedMotion()
  const [displayValue, setDisplayValue] = React.useState(value)
  const prevRef = React.useRef(value)

  React.useEffect(() => {
    if (prefersReduced) {
      setDisplayValue(value)
      prevRef.current = value
      return
    }
    const startVal = prevRef.current
    const diff = value - startVal
    if (Math.abs(diff) < 0.001) {
      setDisplayValue(value)
      return
    }
    let frameId = 0
    const startTime = performance.now()
    const tick = (now: number) => {
      const elapsed = now - startTime
      const progress = Math.min(1, elapsed / durationMs)
      const eased = 1 - Math.pow(1 - progress, 3)
      setDisplayValue(startVal + diff * eased)
      if (progress < 1) {
        frameId = requestAnimationFrame(tick)
      } else {
        prevRef.current = value
      }
    }
    frameId = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frameId)
  }, [value, durationMs, prefersReduced])

  const formatted = formatter
    ? formatter(displayValue)
    : Math.round(displayValue).toLocaleString('en-IN')

  return <span className={cn('tabular-nums', className)}>{formatted}</span>
}

/**
 * Subtle magnetic pointer-tracking wrapper for primary CTAs.
 */
export function MagneticButton({
  children,
  className,
  strength = 0.22,
}: {
  children: React.ReactNode
  className?: string
  strength?: number
}) {
  const prefersReduced = useReducedMotion()
  const ref = React.useRef<HTMLDivElement>(null)
  const [offset, setOffset] = React.useState({ x: 0, y: 0 })

  const handleMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (prefersReduced || !ref.current) return
    const rect = ref.current.getBoundingClientRect()
    const cx = rect.left + rect.width / 2
    const cy = rect.top + rect.height / 2
    setOffset({
      x: (e.clientX - cx) * strength,
      y: (e.clientY - cy) * strength,
    })
  }

  return (
    <motion.div
      ref={ref}
      onPointerMove={handleMove}
      onPointerLeave={() => setOffset({ x: 0, y: 0 })}
      animate={prefersReduced ? undefined : { x: offset.x, y: offset.y }}
      transition={{ type: 'spring', stiffness: 280, damping: 20, mass: 0.4 }}
      className={cn('inline-block', className)}
    >
      {children}
    </motion.div>
  )
}

/**
 * Interactive 3D tilt card with subtle luminous spotlight following cursor.
 */
export function TiltCard3D({
  children,
  className,
  glowColor = 'rgba(34, 211, 238, 0.16)',
  onClick,
}: {
  children: React.ReactNode
  className?: string
  glowColor?: string
  onClick?: () => void
}) {
  const prefersReduced = useReducedMotion()
  const ref = React.useRef<HTMLDivElement>(null)
  const [tilt, setTilt] = React.useState({ rx: 0, ry: 0, mx: 50, my: 50, hover: false })

  const handleMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (prefersReduced || !ref.current) return
    const rect = ref.current.getBoundingClientRect()
    const px = (e.clientX - rect.left) / rect.width
    const py = (e.clientY - rect.top) / rect.height
    setTilt({
      rx: (0.5 - py) * 7,
      ry: (px - 0.5) * 7,
      mx: px * 100,
      my: py * 100,
      hover: true,
    })
  }

  return (
    <motion.div
      ref={ref}
      onClick={onClick}
      onPointerMove={handleMove}
      onPointerLeave={() =>
        setTilt({ rx: 0, ry: 0, mx: 50, my: 50, hover: false })
      }
      animate={
        prefersReduced
          ? undefined
          : {
              rotateX: tilt.rx,
              rotateY: tilt.ry,
              y: tilt.hover ? -2 : 0,
            }
      }
      transition={{ type: 'spring', stiffness: 260, damping: 22 }}
      style={{ transformStyle: 'preserve-3d', perspective: 900 }}
      className={cn(
        'relative overflow-hidden glass-surface glass-surface-interactive rounded-md',
        className,
      )}
    >
      {!prefersReduced ? (
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 transition-opacity duration-200"
          style={{
            opacity: tilt.hover ? 1 : 0,
            background: `radial-gradient(280px circle at ${tilt.mx}% ${tilt.my}%, ${glowColor}, transparent 75%)`,
          }}
        />
      ) : null}
      <div className="relative z-10 h-full">{children}</div>
    </motion.div>
  )
}

export function Skeleton({ className }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={cn(
        'animate-pulse rounded bg-surface-container-high/80 border border-outline-variant/40',
        className,
      )}
    />
  )
}

export function DashboardSkeleton() {
  return (
    <div className="flex flex-col gap-gutter-lg" aria-label="Loading workspace">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-gutter-md">
        {Array.from({ length: 5 }).map((_, i) => (
          <div key={i} className="glass-surface rounded-md p-gutter-md space-y-3">
            <Skeleton className="h-4 w-28" />
            <Skeleton className="h-8 w-36" />
            <Skeleton className="h-3 w-24" />
          </div>
        ))}
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-gutter-lg">
        <div className="lg:col-span-2 glass-surface rounded-md p-gutter-lg space-y-4">
          <Skeleton className="h-6 w-56" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-48 w-full" />
        </div>
        <div className="glass-surface rounded-md p-gutter-lg space-y-4">
          <Skeleton className="h-6 w-44" />
          <Skeleton className="h-36 w-full" />
          <Skeleton className="h-44 w-full" />
        </div>
      </div>
    </div>
  )
}

export function PageReveal({
  children,
  className,
}: {
  children: React.ReactNode
  className?: string
}) {
  const prefersReduced = useReducedMotion()
  return (
    <motion.div
      initial={prefersReduced ? false : { opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.24, ease: [0.22, 1, 0.36, 1] }}
      className={className}
    >
      {children}
    </motion.div>
  )
}

export interface DocTypeTheme {
  label: string
  accentText: string
  borderClass: string
  bgTint: string
  dotColor: string
  glowRgba: string
}

export function getDocTypeTheme(docType: string): DocTypeTheme {
  switch (docType) {
    case 'invoice':
      return {
        label: 'Invoice',
        accentText: 'text-cyan-400',
        borderClass: 'border-cyan-400/30',
        bgTint: 'bg-cyan-500/10',
        dotColor: 'bg-cyan-400',
        glowRgba: 'rgba(34, 211, 238, 0.18)',
      }
    case 'purchase_order':
      return {
        label: 'Purchase Order',
        accentText: 'text-indigo-400',
        borderClass: 'border-indigo-400/30',
        bgTint: 'bg-indigo-500/10',
        dotColor: 'bg-indigo-400',
        glowRgba: 'rgba(129, 140, 248, 0.18)',
      }
    case 'grn':
      return {
        label: 'GRN',
        accentText: 'text-amber-400',
        borderClass: 'border-amber-400/30',
        bgTint: 'bg-amber-500/10',
        dotColor: 'bg-amber-400',
        glowRgba: 'rgba(251, 191, 36, 0.18)',
      }
    case 'bank_statement':
    case 'payment_receipt':
      return {
        label: docType === 'payment_receipt' ? 'Payment Receipt' : 'Bank Statement',
        accentText: 'text-emerald-400',
        borderClass: 'border-emerald-400/30',
        bgTint: 'bg-emerald-500/10',
        dotColor: 'bg-emerald-400',
        glowRgba: 'rgba(16, 185, 129, 0.18)',
      }
    case 'delivery_note':
      return {
        label: 'Delivery Note',
        accentText: 'text-violet-400',
        borderClass: 'border-violet-400/30',
        bgTint: 'bg-violet-500/10',
        dotColor: 'bg-violet-400',
        glowRgba: 'rgba(167, 139, 250, 0.18)',
      }
    default:
      return {
        label: docType.replace(/_/g, ' '),
        accentText: 'text-slate-300',
        borderClass: 'border-slate-400/30',
        bgTint: 'bg-slate-500/10',
        dotColor: 'bg-slate-400',
        glowRgba: 'rgba(148, 163, 184, 0.14)',
      }
  }
}
