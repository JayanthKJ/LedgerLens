import { cn } from '@/lib/utils'

const LOGO_SRC = '/brand/ledgerlens-logo.jpg'
const SOURCE_RATIO = 1024 / 682 // ~1.5015

// Measured pixel-exact normalized windows within the untouched 1024x682 JPG:
const EMBLEM_CROP = {
  x: 0.264,
  y: 0.056,
  w: 0.498,
  h: 0.464,
} as const

const WORDMARK_CROP = {
  x: 0.215,
  y: 0.522,
  w: 0.57,
  h: 0.15,
} as const

export type LogoVariant = 'hero' | 'navbar' | 'sidebar' | 'footer' | 'emblem'

export interface LogoProps {
  variant?: LogoVariant
  collapsed?: boolean
  size?: 'sm' | 'md' | 'lg'
  decorative?: boolean
  priority?: boolean
  className?: string
}

interface CropSpec {
  x: number
  y: number
  w: number
  h: number
}

function CroppedLogoWindow({
  crop,
  width,
  height,
  alt,
  decorative,
  eager,
  className,
}: {
  crop: CropSpec
  width: number
  height: number
  alt: string
  decorative: boolean
  eager: boolean
  className?: string
}) {
  return (
    <span
      className={cn(
        'relative block overflow-hidden shrink-0 select-none',
        className,
      )}
      style={{ width: `${width}px`, height: `${height}px` }}
    >
      <img
        src={LOGO_SRC}
        alt={decorative ? '' : alt}
        aria-hidden={decorative ? true : undefined}
        width={1024}
        height={682}
        loading={eager ? 'eager' : 'lazy'}
        decoding="async"
        fetchPriority={eager ? 'high' : 'auto'}
        draggable={false}
        style={{
          position: 'absolute',
          maxWidth: 'none',
          width: `${(100 / crop.w).toFixed(4)}%`,
          height: `${(100 / crop.h).toFixed(4)}%`,
          left: `-${((crop.x / crop.w) * 100).toFixed(4)}%`,
          top: `-${((crop.y / crop.h) * 100).toFixed(4)}%`,
        }}
      />
    </span>
  )
}

export function Logo({
  variant = 'navbar',
  collapsed = false,
  size = 'md',
  decorative = false,
  priority,
  className,
}: LogoProps) {
  const eager = priority ?? variant !== 'footer'

  if (variant === 'hero') {
    const maxWClass =
      size === 'sm'
        ? 'max-w-[290px]'
        : size === 'lg'
          ? 'max-w-[380px]'
          : 'max-w-[336px]'
    return (
      <div
        className={cn(
          'w-full overflow-hidden rounded-xl border border-blue-500/35 dark:border-cyan-400/35 bg-[#040717] shadow-[0_12px_36px_-12px_rgba(37,99,235,0.42)] dark:shadow-[0_14px_40px_-12px_rgba(34,211,238,0.34)]',
          maxWClass,
          className,
        )}
        style={{ aspectRatio: `${SOURCE_RATIO}` }}
      >
        <img
          src={LOGO_SRC}
          alt={decorative ? '' : 'LedgerLens'}
          aria-hidden={decorative ? true : undefined}
          width={1024}
          height={682}
          loading={eager ? 'eager' : 'lazy'}
          decoding="async"
          fetchPriority={eager ? 'high' : 'auto'}
          draggable={false}
          className="h-full w-full object-contain block select-none"
        />
      </div>
    )
  }

  if (variant === 'footer') {
    return (
      <div
        className={cn(
          'h-[72px] sm:h-[84px] overflow-hidden rounded-xl border border-blue-500/30 dark:border-cyan-400/30 bg-[#040717] shadow-[0_8px_24px_-10px_rgba(37,99,235,0.35)] shrink-0',
          className,
        )}
        style={{ aspectRatio: `${SOURCE_RATIO}` }}
      >
        <img
          src={LOGO_SRC}
          alt={decorative ? '' : 'LedgerLens'}
          aria-hidden={decorative ? true : undefined}
          width={1024}
          height={682}
          loading={eager ? 'eager' : 'lazy'}
          decoding="async"
          fetchPriority={eager ? 'high' : 'auto'}
          draggable={false}
          className="h-full w-full object-contain block select-none"
        />
      </div>
    )
  }

  if (variant === 'emblem' || (variant === 'sidebar' && collapsed)) {
    return (
      <div
        className={cn(
          'inline-flex h-11 w-11 items-center justify-center rounded-xl border border-blue-500/35 dark:border-cyan-400/35 bg-[#040717] shadow-[0_6px_18px_-8px_rgba(37,99,235,0.45)] overflow-hidden shrink-0',
          className,
        )}
      >
        <CroppedLogoWindow
          crop={EMBLEM_CROP}
          width={40}
          height={25}
          alt="LedgerLens"
          decorative={decorative}
          eager={eager}
        />
      </div>
    )
  }

  if (variant === 'sidebar') {
    return (
      <div
        className={cn(
          'inline-flex h-11 max-w-full items-center gap-1.5 rounded-xl border border-blue-500/35 dark:border-cyan-400/35 bg-[#040717] px-2 shadow-[0_8px_20px_-10px_rgba(37,99,235,0.45)] overflow-hidden',
          className,
        )}
      >
        <CroppedLogoWindow
          crop={EMBLEM_CROP}
          width={42}
          height={26}
          alt={decorative ? '' : 'LedgerLens'}
          decorative={decorative}
          eager={eager}
        />
        <CroppedLogoWindow
          crop={WORDMARK_CROP}
          width={114}
          height={20}
          alt=""
          decorative
          eager={eager}
        />
      </div>
    )
  }

  // Default: 'navbar' (height 44px, crisp EMBLEM + WORDMARK windows)
  return (
    <div
      className={cn(
        'inline-flex h-11 items-center gap-2 rounded-xl border border-blue-500/35 dark:border-cyan-400/35 bg-[#040717] px-2.5 shadow-[0_8px_22px_-10px_rgba(37,99,235,0.42)] overflow-hidden shrink-0',
        className,
      )}
    >
      <CroppedLogoWindow
        crop={EMBLEM_CROP}
        width={48}
        height={30}
        alt={decorative ? '' : 'LedgerLens'}
        decorative={decorative}
        eager={eager}
      />
      <CroppedLogoWindow
        crop={WORDMARK_CROP}
        width={137}
        height={24}
        alt=""
        decorative
        eager={eager}
      />
    </div>
  )
}
