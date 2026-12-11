import { cn } from '@/lib/utils'

/**
 * Lightweight animated CSS/SVG ledger core & network fallback used when
 * WebGL is unavailable, GPU is low-power/software-rendered, or reduced motion is preferred.
 */
export function LandingHeroFallback({
  className,
  reducedMotion = false,
}: {
  className?: string
  reducedMotion?: boolean
}) {
  return (
    <div
      aria-hidden="true"
      className={cn(
        'absolute inset-0 overflow-hidden pointer-events-none select-none',
        className,
      )}
    >
      <div className="absolute inset-0 fintech-grid-bg opacity-70" />
      <svg
        viewBox="0 0 1200 720"
        fill="none"
        className="w-full h-full opacity-75"
        preserveAspectRatio="xMidYMid slice"
      >
        <defs>
          <radialGradient id="ll-fallback-glow" cx="72%" cy="46%" r="42%">
            <stop offset="0%" stopColor="#22D3EE" stopOpacity="0.28" />
            <stop offset="45%" stopColor="#3B82F6" stopOpacity="0.14" />
            <stop offset="100%" stopColor="#05070D" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="ll-line-grad" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#3B82F6" stopOpacity="0.2" />
            <stop offset="50%" stopColor="#22D3EE" stopOpacity="0.85" />
            <stop offset="100%" stopColor="#8B5CF6" stopOpacity="0.3" />
          </linearGradient>
        </defs>

        <rect width="1200" height="720" fill="url(#ll-fallback-glow)" />

        {/* Ledger Flow Curves */}
        <path
          d="M 640 190 Q 770 260 880 330"
          stroke="url(#ll-line-grad)"
          strokeWidth="2"
          strokeDasharray={reducedMotion ? undefined : '8 6'}
        />
        <path
          d="M 880 330 Q 980 250 1070 185"
          stroke="url(#ll-line-grad)"
          strokeWidth="2"
          strokeDasharray={reducedMotion ? undefined : '8 6'}
        />
        <path
          d="M 660 470 Q 770 400 880 330"
          stroke="#10B981"
          strokeOpacity="0.55"
          strokeWidth="2"
          strokeDasharray={reducedMotion ? undefined : '8 6'}
        />
        <path
          d="M 880 330 Q 980 410 1060 490"
          stroke="#8B5CF6"
          strokeOpacity="0.55"
          strokeWidth="2"
          strokeDasharray={reducedMotion ? undefined : '8 6'}
        />

        {/* Central Orbital Ledger Core */}
        <g transform="translate(880, 330)">
          <circle
            r="125"
            stroke="#3B82F6"
            strokeOpacity="0.25"
            strokeWidth="1.5"
            strokeDasharray="6 8"
          />
          <circle r="86" stroke="#22D3EE" strokeOpacity="0.45" strokeWidth="1.5" />
          <circle r="44" fill="rgba(34,211,238,0.12)" stroke="#22D3EE" strokeWidth="2" />
          <polygon
            points="0,-24 22,-8 14,20 -14,20 -22,-8"
            fill="rgba(59,130,246,0.28)"
            stroke="#38BDF8"
            strokeWidth="1.8"
          />
        </g>

        {/* Orbiting Document Nodes */}
        <g transform="translate(590, 145)">
          <rect width="128" height="62" rx="10" fill="var(--ll-surface)" fillOpacity="0.92" stroke="#8B5CF6" strokeOpacity="0.6" />
          <text x="14" y="24" fill="#8B5CF6" fontSize="10" fontFamily="monospace">PURCHASE ORDER</text>
          <text x="14" y="45" fill="var(--ll-on-surface)" fontSize="13" fontFamily="monospace">PO-2026-041</text>
        </g>
        <g transform="translate(995, 130)">
          <rect width="128" height="62" rx="10" fill="var(--ll-surface)" fillOpacity="0.92" stroke="#0891B2" strokeOpacity="0.6" />
          <text x="14" y="24" fill="#0891B2" fontSize="10" fontFamily="monospace">INVOICE</text>
          <text x="14" y="45" fill="var(--ll-on-surface)" fontSize="13" fontFamily="monospace">INV-1042</text>
        </g>
        <g transform="translate(590, 445)">
          <rect width="128" height="62" rx="10" fill="var(--ll-surface)" fillOpacity="0.92" stroke="#D97706" strokeOpacity="0.6" />
          <text x="14" y="24" fill="#D97706" fontSize="10" fontFamily="monospace">GOODS RECEIPT</text>
          <text x="14" y="45" fill="var(--ll-on-surface)" fontSize="13" fontFamily="monospace">GRN-2026-088</text>
        </g>
        <g transform="translate(990, 460)">
          <rect width="136" height="62" rx="10" fill="var(--ll-surface)" fillOpacity="0.92" stroke="#059669" strokeOpacity="0.6" />
          <text x="14" y="24" fill="#059669" fontSize="10" fontFamily="monospace">BANK STATEMENT</text>
          <text x="14" y="45" fill="var(--ll-on-surface)" fontSize="13" fontFamily="monospace">UTR-AXIS-9048</text>
        </g>
      </svg>
    </div>
  )
}
