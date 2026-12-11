import * as React from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { motion, useReducedMotion } from 'framer-motion'
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Building2,
  Eye,
  EyeOff,
  FileCheck2,
  Loader2,
  Lock,
  ShoppingBag,
  User,
} from 'lucide-react'
import { MagneticButton } from '@/components/common/MotionPrimitives'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useLedgerLens } from '@/hooks/useLedgerLens'
import { useSceneTheme } from '@/hooks/useSceneTheme'
import { cn } from '@/lib/utils'

interface LocationState {
  from?: { pathname?: string }
}

export function LoginPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const prefersReduced = useReducedMotion()
  const { setSceneMode } = useSceneTheme()
  const { provider, settings, updateSettings, signInSeller, sellerSession } =
    useLedgerLens()

  const [role, setRole] = React.useState<'seller' | 'buyer'>('seller')
  const [username, setUsername] = React.useState('')
  const [password, setPassword] = React.useState('')
  const [showPassword, setShowPassword] = React.useState(false)
  const [loading, setLoading] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [shakeKey, setShakeKey] = React.useState(0)

  const targetRoute =
    (location.state as LocationState | null)?.from?.pathname || '/dashboard'

  React.useEffect(() => {
    setSceneMode('login')
  }, [setSceneMode])

  React.useEffect(() => {
    if (sellerSession) {
      navigate(targetRoute, { replace: true })
    }
  }, [sellerSession, navigate, targetRoute])

  const triggerFailure = (message: string) => {
    setError(message)
    setShakeKey((k) => k + 1)
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)

    if (role !== 'seller') {
      triggerFailure('Buyer workspace access is coming soon and not yet enabled.')
      return
    }
    const cleanUser = username.trim()
    if (!cleanUser) {
      triggerFailure('Please enter your Seller username.')
      return
    }
    if (password.length < 4) {
      triggerFailure('Password must be at least 4 characters.')
      return
    }

    setLoading(true)
    try {
      // Verify backend reachability when using backend mode (v1.0-mvp uses open workspace APIs)
      await provider.getHealth()
      signInSeller(cleanUser)
      navigate(targetRoute, { replace: true })
    } catch (err) {
      const msg =
        err instanceof Error
          ? err.message
          : 'Unable to reach workspace service.'
      triggerFailure(
        `Connection check failed: ${msg}. Ensure the backend server is running or switch to Demo Mode below.`,
      )
    } finally {
      setLoading(false)
    }
  }

  const handleFallbackDemoSignIn = () => {
    const cleanUser = username.trim() || 'Ananya Rao'
    updateSettings({ ...settings, dataMode: 'mock' })
    signInSeller(cleanUser)
    navigate(targetRoute, { replace: true })
  }

  return (
    <div className="min-h-screen relative z-10 flex flex-col justify-between p-5 sm:p-8">
      {/* Top Minimal Nav */}
      <div className="max-w-7xl w-full mx-auto flex items-center justify-between">
        <Link
          to="/"
          className="inline-flex items-center gap-2 text-sm font-label text-slate-300 hover:text-cyan-300 transition-colors"
        >
          <ArrowLeft className="w-4 h-4" aria-hidden="true" />
          <span>Back to Home</span>
        </Link>

        <div className="flex items-center gap-2">
          <div className="w-8 h-8 rounded-lg bg-cyan-500/15 border border-cyan-400/40 flex items-center justify-center text-cyan-300">
            <FileCheck2 className="w-4 h-4" aria-hidden="true" />
          </div>
          <span className="font-headline font-bold text-white">LedgerLens</span>
        </div>
      </div>

      {/* Left-Aligned Glassmorphism Login Card (matching Home description block side) */}
      <div className="flex-1 flex items-center py-8">
        <div className="max-w-7xl w-full mx-auto grid grid-cols-1 lg:grid-cols-12 items-center">
          <motion.div
            key={shakeKey}
            initial={
              prefersReduced
                ? false
                : shakeKey > 0
                  ? { x: 0 }
                  : { opacity: 0, y: 18, scale: 0.98 }
            }
            animate={
              prefersReduced
                ? { opacity: 1 }
                : shakeKey > 0
                  ? { x: [0, -9, 9, -6, 6, -3, 3, 0] }
                  : { opacity: 1, y: 0, scale: 1 }
            }
            transition={
              shakeKey > 0
                ? { duration: 0.42 }
                : { duration: 0.45, ease: [0.22, 1, 0.36, 1] }
            }
            className="lg:col-span-5 w-full max-w-md mx-auto lg:mx-0 glass-surface rounded-2xl p-6 sm:p-8 border-cyan-400/25 shadow-2xl space-y-6"
          >
          <div className="space-y-1.5 text-center">
            <span className="font-mono text-[11px] uppercase tracking-widest text-cyan-300">
              Evidence Workspace Access
            </span>
            <h1 className="font-display font-bold text-2xl text-white">
              Sign in to LedgerLens
            </h1>
            <p className="font-body text-xs text-slate-400">
              Select your workspace role and enter your operator credentials.
            </p>
          </div>

          {/* Animated Role Selector Cards */}
          <div
            className="grid grid-cols-2 gap-3"
            role="radiogroup"
            aria-label="Account role"
          >
            <motion.button
              type="button"
              role="radio"
              aria-checked={role === 'seller'}
              whileTap={prefersReduced ? undefined : { scale: 0.98 }}
              onClick={() => {
                setRole('seller')
                setError(null)
              }}
              className={cn(
                'relative text-left rounded-xl p-3.5 border transition-all cursor-pointer flex flex-col gap-2',
                role === 'seller'
                  ? 'border-cyan-400/70 bg-cyan-500/12 shadow-[0_0_24px_-8px_rgba(34,211,238,0.5)]'
                  : 'border-outline-variant bg-surface-container-low/50 hover:border-cyan-400/40',
              )}
            >
              <div className="flex items-center justify-between">
                <div className="w-8 h-8 rounded-lg bg-cyan-500/15 border border-cyan-400/35 flex items-center justify-center text-cyan-300">
                  <Building2 className="w-4 h-4" aria-hidden="true" />
                </div>
                <Badge tone="primary" className="text-[10px]">
                  Active
                </Badge>
              </div>
              <div>
                <p className="font-label font-semibold text-sm text-white">
                  Seller
                </p>
                <p className="font-body text-[11px] text-slate-400">
                  Receivables &amp; Recon
                </p>
              </div>
            </motion.button>

            <button
              type="button"
              role="radio"
              aria-checked={false}
              aria-disabled="true"
              disabled
              title="Buyer portal is not yet supported by the backend API"
              className="relative text-left rounded-xl p-3.5 border border-outline-variant/60 bg-surface-container-lowest/40 opacity-60 cursor-not-allowed flex flex-col gap-2"
            >
              <div className="flex items-center justify-between">
                <div className="w-8 h-8 rounded-lg bg-slate-800/80 border border-slate-700 flex items-center justify-center text-slate-400">
                  <ShoppingBag className="w-4 h-4" aria-hidden="true" />
                </div>
                <Badge tone="warning" className="text-[10px]">
                  Coming soon
                </Badge>
              </div>
              <div>
                <p className="font-label font-semibold text-sm text-slate-300">
                  Buyer
                </p>
                <p className="font-body text-[11px] text-slate-500">
                  Payables Portal
                </p>
              </div>
            </button>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            <label className="flex flex-col gap-1.5">
              <span className="font-label text-xs text-slate-200">
                Username
              </span>
              <div className="relative">
                <User
                  className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                  aria-hidden="true"
                />
                <Input
                  type="text"
                  autoComplete="username"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="Enter seller username (e.g. Ananya Rao)"
                  className="pl-9 py-2.5"
                />
              </div>
            </label>

            <label className="flex flex-col gap-1.5">
              <span className="font-label text-xs text-slate-200">
                Password
              </span>
              <div className="relative">
                <Lock
                  className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                  aria-hidden="true"
                />
                <Input
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter password"
                  className="pl-9 pr-10 py-2.5"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 text-slate-400 hover:text-cyan-300 cursor-pointer"
                >
                  {showPassword ? (
                    <EyeOff className="w-4 h-4" />
                  ) : (
                    <Eye className="w-4 h-4" />
                  )}
                </button>
              </div>
            </label>

            {error ? (
              <div
                role="alert"
                className="rounded-lg border border-danger/45 bg-danger-container/35 p-3 text-xs text-red-200 space-y-2"
              >
                <div className="flex items-start gap-2">
                  <AlertCircle className="w-4 h-4 text-danger shrink-0 mt-0.5" />
                  <span>{error}</span>
                </div>
                {provider.mode === 'api' &&
                error.toLowerCase().includes('connection check failed') ? (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={handleFallbackDemoSignIn}
                    className="w-full"
                  >
                    Switch to Demo Mode &amp; Continue
                  </Button>
                ) : null}
              </div>
            ) : null}

            <MagneticButton className="w-full">
              <Button
                type="submit"
                size="lg"
                disabled={loading}
                className="w-full"
              >
                {loading ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
                    <span>Verifying Workspace...</span>
                  </>
                ) : (
                  <>
                    <span>Sign In as Seller</span>
                    <ArrowRight className="w-4 h-4" aria-hidden="true" />
                  </>
                )}
              </Button>
            </MagneticButton>
          </form>

          <p className="font-mono text-[11px] text-center text-slate-400 pt-2 border-t border-outline-variant">
            Seller Workspace Session · No server-side auth endpoints in v1.0-mvp
          </p>
          </motion.div>
        </div>
      </div>

      <div className="text-center text-xs text-slate-500 font-mono">
        LedgerLens Financial Intelligence Platform
      </div>
    </div>
  )
}
