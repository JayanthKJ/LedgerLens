import * as React from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { motion, useReducedMotion } from 'framer-motion'
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Building2,
  CheckCircle2,
  Eye,
  EyeOff,
  GitFork,
  Loader2,
  Lock,
  ShieldCheck,
  ShoppingBag,
  User,
} from 'lucide-react'
import { z } from 'zod'
import { LedgerLogo } from '@/components/common/LedgerLogo'
import { MagneticButton } from '@/components/common/MotionPrimitives'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useLedgerLens } from '@/hooks/useLedgerLens'
import { useSceneTheme } from '@/hooks/useSceneTheme'
import { cn } from '@/lib/utils'

interface LocationState {
  from?: { pathname?: string }
}

const signInSchema = z.object({
  username: z.string().trim().min(1, 'Please enter your Seller username.'),
  password: z.string().min(4, 'Password must be at least 4 characters.'),
})

const registerSchema = z
  .object({
    organisationName: z
      .string()
      .trim()
      .min(2, 'Organisation name must be at least 2 characters.'),
    username: z.string().trim().min(2, 'Operator name must be at least 2 characters.'),
    password: z.string().min(4, 'Password must be at least 4 characters.'),
    confirmPassword: z.string().min(4, 'Please confirm your password.'),
  })
  .refine((vals) => vals.password === vals.confirmPassword, {
    message: 'Passwords do not match.',
    path: ['confirmPassword'],
  })

type SignInFormValues = z.infer<typeof signInSchema>
type RegisterFormValues = z.infer<typeof registerSchema>

export function LoginPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const prefersReduced = useReducedMotion()
  const { setSceneMode } = useSceneTheme()
  const { provider, settings, updateSettings, signInSeller, sellerSession } =
    useLedgerLens()

  const [authTab, setAuthTab] = React.useState<'signin' | 'register'>('signin')
  const [role, setRole] = React.useState<'seller' | 'buyer'>('seller')
  const [showPassword, setShowPassword] = React.useState(false)
  const [showRegPassword, setShowRegPassword] = React.useState(false)
  const [loading, setLoading] = React.useState(false)
  const [serverError, setServerError] = React.useState<string | null>(null)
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

  const signInForm = useForm<SignInFormValues>({
    resolver: zodResolver(signInSchema),
    mode: 'onBlur',
    defaultValues: { username: '', password: '' },
  })

  const registerForm = useForm<RegisterFormValues>({
    resolver: zodResolver(registerSchema),
    mode: 'onBlur',
    defaultValues: {
      organisationName: settings.organisationName || '',
      username: '',
      password: '',
      confirmPassword: '',
    },
  })

  const triggerFailure = (message: string) => {
    setServerError(message)
    setShakeKey((k) => k + 1)
  }

  const completeSellerAuth = async (cleanUser: string, orgName?: string) => {
    if (role !== 'seller') {
      triggerFailure('Buyer workspace access is coming soon and not yet enabled.')
      return
    }
    setLoading(true)
    setServerError(null)
    try {
      // Preserve exact backend health check when running in Live API mode
      await provider.getHealth()
      if (orgName && orgName.trim()) {
        updateSettings({
          ...settings,
          organisationName: orgName.trim(),
          reviewerLabel: `${cleanUser} (Seller Ops)`,
        })
      }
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

  const onSignInSubmit = signInForm.handleSubmit(
    async (values) => {
      await completeSellerAuth(values.username.trim())
    },
    () => {
      setShakeKey((k) => k + 1)
    },
  )

  const onRegisterSubmit = registerForm.handleSubmit(
    async (values) => {
      await completeSellerAuth(values.username.trim(), values.organisationName.trim())
    },
    () => {
      setShakeKey((k) => k + 1)
    },
  )

  const handleFallbackDemoSignIn = () => {
    const cleanUser =
      (authTab === 'signin'
        ? signInForm.getValues('username')
        : registerForm.getValues('username')
      ).trim() || 'Ananya Rao'
    const orgName =
      authTab === 'register'
        ? registerForm.getValues('organisationName').trim() || settings.organisationName
        : settings.organisationName
    updateSettings({
      ...settings,
      organisationName: orgName,
      dataMode: 'mock',
    })
    signInSeller(cleanUser)
    navigate(targetRoute, { replace: true })
  }

  return (
    <div className="min-h-screen relative z-10 flex flex-col justify-between p-4 sm:p-8 ambient-radial">
      {/* Top Minimal Nav */}
      <header className="max-w-7xl w-full mx-auto flex items-center justify-between gap-4">
        <Link
          to="/"
          className="inline-flex items-center gap-2 text-sm font-label text-slate-300 hover:text-cyan-300 transition-colors"
        >
          <ArrowLeft className="w-4 h-4" aria-hidden="true" />
          <span>Back to Home</span>
        </Link>

        <Link to="/">
          <LedgerLogo size="sm" wordmarkClassName="text-white" />
        </Link>
      </header>

      {/* Split-Screen Auth Shell */}
      <main className="flex-1 flex items-center py-8">
        <div className="max-w-7xl w-full mx-auto grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-12 items-center">
          {/* Left Editorial Security & Trust Panel */}
          <motion.section
            aria-label="LedgerLens workspace security overview"
            initial={prefersReduced ? false : { opacity: 0, x: -20 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
            className="hidden lg:flex lg:col-span-6 flex-col gap-6 pr-6"
          >
            <div className="inline-flex items-center gap-2 self-start px-3 py-1.5 rounded-full border border-blue-400/30 bg-blue-500/10 text-cyan-300 font-mono text-xs">
              <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
              <span>Evidence-Grounded Receivables Workspace</span>
            </div>

            <div className="space-y-3">
              <h1 className="font-display font-extrabold text-4xl xl:text-[2.75rem] leading-[1.1] tracking-tight text-white">
                Every INR balance backed by{' '}
                <span className="bg-gradient-to-r from-blue-400 via-cyan-300 to-violet-400 bg-clip-text text-transparent">
                  verifiable source proof.
                </span>
              </h1>
              <p className="font-body text-base text-slate-300 max-w-xl leading-relaxed">
                Sign in to inspect OCR-anchored Purchase Orders, Goods Receipts,
                Invoices, and Bank Statement reconciliations with deterministic
                human verification gates.
              </p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5 pt-2">
              {[
                {
                  icon: ShieldCheck,
                  title: 'Human-Gated Approvals',
                  desc: 'Pending payment allocations never alter confirmed balances until approved.',
                  accent: 'text-emerald-300 border-emerald-400/25 bg-emerald-500/10',
                },
                {
                  icon: GitFork,
                  title: 'Strict Lineage Graph',
                  desc: 'Deterministic PO → GRN & PO → Invoice edges with page/row citations.',
                  accent: 'text-cyan-300 border-cyan-400/25 bg-cyan-500/10',
                },
              ].map((feat) => {
                const Icon = feat.icon
                return (
                  <div
                    key={feat.title}
                    className="glass-surface hairline-gradient rounded-xl p-4 space-y-2"
                  >
                    <div
                      className={cn(
                        'w-8 h-8 rounded-lg border flex items-center justify-center',
                        feat.accent,
                      )}
                    >
                      <Icon className="w-4 h-4" aria-hidden="true" />
                    </div>
                    <h2 className="font-headline font-semibold text-sm text-white">
                      {feat.title}
                    </h2>
                    <p className="font-body text-xs text-slate-400 leading-relaxed">
                      {feat.desc}
                    </p>
                  </div>
                )
              })}
            </div>

            <div className="flex flex-wrap items-center gap-4 text-xs font-mono text-slate-400 pt-2">
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                SHA-256 Deduplication
              </span>
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-cyan-400" />
                Null-Currency Guard
              </span>
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-violet-400" />
                Provider: {provider.mode.toUpperCase()}
              </span>
            </div>
          </motion.section>

          {/* Right Glassmorphic Auth Card */}
          <div className="lg:col-span-6 flex justify-center lg:justify-end">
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
              className="w-full max-w-md glass-surface hairline-gradient rounded-2xl p-6 sm:p-8 shadow-2xl space-y-5"
            >
              <div className="space-y-1.5 text-center">
                <span className="font-mono text-[11px] uppercase tracking-widest text-cyan-300">
                  Evidence Workspace Access
                </span>
                <h2 className="font-display font-bold text-2xl text-white">
                  {authTab === 'signin'
                    ? 'Sign in to LedgerLens'
                    : 'Create Operator Session'}
                </h2>
                <p className="font-body text-xs text-slate-400">
                  {authTab === 'signin'
                    ? 'Select your role and enter operator credentials.'
                    : 'Initialize your organisation profile and workspace session.'}
                </p>
              </div>

              {/* Role Selector Cards */}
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
                    setServerError(null)
                  }}
                  className={cn(
                    'relative text-left rounded-xl p-3 border transition-all cursor-pointer flex flex-col gap-1.5',
                    role === 'seller'
                      ? 'border-cyan-400/70 bg-gradient-to-br from-blue-500/15 to-cyan-500/10 shadow-[0_0_24px_-8px_rgba(34,211,238,0.5)]'
                      : 'border-outline-variant bg-surface-container-low/50 hover:border-cyan-400/40',
                  )}
                >
                  <div className="flex items-center justify-between">
                    <div className="w-7 h-7 rounded-lg bg-cyan-500/15 border border-cyan-400/35 flex items-center justify-center text-cyan-300">
                      <Building2 className="w-3.5 h-3.5" aria-hidden="true" />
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
                  className="relative text-left rounded-xl p-3 border border-outline-variant/60 bg-surface-container-lowest/40 opacity-60 cursor-not-allowed flex flex-col gap-1.5"
                >
                  <div className="flex items-center justify-between">
                    <div className="w-7 h-7 rounded-lg bg-slate-800/80 border border-slate-700 flex items-center justify-center text-slate-400">
                      <ShoppingBag className="w-3.5 h-3.5" aria-hidden="true" />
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

              <Tabs
                value={authTab}
                onValueChange={(v) => {
                  setAuthTab(v as 'signin' | 'register')
                  setServerError(null)
                }}
                className="space-y-4"
              >
                <TabsList className="grid grid-cols-2 w-full">
                  <TabsTrigger value="signin">Sign In</TabsTrigger>
                  <TabsTrigger value="register">Register Operator</TabsTrigger>
                </TabsList>

                {/* Sign In Tab */}
                <TabsContent value="signin">
                  <form onSubmit={onSignInSubmit} className="space-y-4" noValidate>
                    <div className="flex flex-col gap-1.5">
                      <label
                        htmlFor="signin-username"
                        className="font-label text-xs text-slate-200"
                      >
                        Username
                      </label>
                      <div className="relative">
                        <User
                          className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                          aria-hidden="true"
                        />
                        <Input
                          id="signin-username"
                          type="text"
                          autoComplete="username"
                          aria-invalid={Boolean(signInForm.formState.errors.username)}
                          placeholder="Enter seller username (e.g. Ananya Rao)"
                          className="pl-9 py-2.5"
                          {...signInForm.register('username')}
                        />
                      </div>
                      {signInForm.formState.errors.username ? (
                        <p className="text-xs text-danger font-body" role="alert">
                          {signInForm.formState.errors.username.message}
                        </p>
                      ) : null}
                    </div>

                    <div className="flex flex-col gap-1.5">
                      <label
                        htmlFor="signin-password"
                        className="font-label text-xs text-slate-200"
                      >
                        Password
                      </label>
                      <div className="relative">
                        <Lock
                          className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                          aria-hidden="true"
                        />
                        <Input
                          id="signin-password"
                          type={showPassword ? 'text' : 'password'}
                          autoComplete="current-password"
                          aria-invalid={Boolean(signInForm.formState.errors.password)}
                          placeholder="Enter password (min 4 chars)"
                          className="pl-9 pr-10 py-2.5"
                          {...signInForm.register('password')}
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
                      {signInForm.formState.errors.password ? (
                        <p className="text-xs text-danger font-body" role="alert">
                          {signInForm.formState.errors.password.message}
                        </p>
                      ) : null}
                    </div>

                    {serverError ? (
                      <div
                        role="alert"
                        className="rounded-lg border border-danger/45 bg-danger-container/35 p-3 text-xs text-red-200 space-y-2"
                      >
                        <div className="flex items-start gap-2">
                          <AlertCircle className="w-4 h-4 text-danger shrink-0 mt-0.5" />
                          <span>{serverError}</span>
                        </div>
                        {provider.mode === 'api' &&
                        serverError.toLowerCase().includes('connection check failed') ? (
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
                </TabsContent>

                {/* Register Operator Tab */}
                <TabsContent value="register">
                  <form onSubmit={onRegisterSubmit} className="space-y-3.5" noValidate>
                    <div className="flex flex-col gap-1">
                      <label
                        htmlFor="reg-org"
                        className="font-label text-xs text-slate-200"
                      >
                        Organisation Name
                      </label>
                      <Input
                        id="reg-org"
                        type="text"
                        aria-invalid={Boolean(
                          registerForm.formState.errors.organisationName,
                        )}
                        placeholder="e.g. ABC Manufacturing Pvt Ltd"
                        {...registerForm.register('organisationName')}
                      />
                      {registerForm.formState.errors.organisationName ? (
                        <p className="text-xs text-danger font-body" role="alert">
                          {registerForm.formState.errors.organisationName.message}
                        </p>
                      ) : null}
                    </div>

                    <div className="flex flex-col gap-1">
                      <label
                        htmlFor="reg-username"
                        className="font-label text-xs text-slate-200"
                      >
                        Operator Name
                      </label>
                      <Input
                        id="reg-username"
                        type="text"
                        autoComplete="name"
                        aria-invalid={Boolean(registerForm.formState.errors.username)}
                        placeholder="e.g. Ananya Rao"
                        {...registerForm.register('username')}
                      />
                      {registerForm.formState.errors.username ? (
                        <p className="text-xs text-danger font-body" role="alert">
                          {registerForm.formState.errors.username.message}
                        </p>
                      ) : null}
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <div className="flex flex-col gap-1">
                        <label
                          htmlFor="reg-password"
                          className="font-label text-xs text-slate-200"
                        >
                          Password
                        </label>
                        <div className="relative">
                          <Input
                            id="reg-password"
                            type={showRegPassword ? 'text' : 'password'}
                            autoComplete="new-password"
                            aria-invalid={Boolean(registerForm.formState.errors.password)}
                            placeholder="Min 4 chars"
                            className="pr-9"
                            {...registerForm.register('password')}
                          />
                          <button
                            type="button"
                            onClick={() => setShowRegPassword((v) => !v)}
                            aria-label={
                              showRegPassword ? 'Hide password' : 'Show password'
                            }
                            className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 text-slate-400 hover:text-cyan-300 cursor-pointer"
                          >
                            {showRegPassword ? (
                              <EyeOff className="w-3.5 h-3.5" />
                            ) : (
                              <Eye className="w-3.5 h-3.5" />
                            )}
                          </button>
                        </div>
                        {registerForm.formState.errors.password ? (
                          <p className="text-xs text-danger font-body" role="alert">
                            {registerForm.formState.errors.password.message}
                          </p>
                        ) : null}
                      </div>

                      <div className="flex flex-col gap-1">
                        <label
                          htmlFor="reg-confirm"
                          className="font-label text-xs text-slate-200"
                        >
                          Confirm
                        </label>
                        <Input
                          id="reg-confirm"
                          type={showRegPassword ? 'text' : 'password'}
                          autoComplete="new-password"
                          aria-invalid={Boolean(
                            registerForm.formState.errors.confirmPassword,
                          )}
                          placeholder="Repeat password"
                          {...registerForm.register('confirmPassword')}
                        />
                        {registerForm.formState.errors.confirmPassword ? (
                          <p className="text-xs text-danger font-body" role="alert">
                            {registerForm.formState.errors.confirmPassword.message}
                          </p>
                        ) : null}
                      </div>
                    </div>

                    {serverError ? (
                      <div
                        role="alert"
                        className="rounded-lg border border-danger/45 bg-danger-container/35 p-3 text-xs text-red-200 space-y-2"
                      >
                        <div className="flex items-start gap-2">
                          <AlertCircle className="w-4 h-4 text-danger shrink-0 mt-0.5" />
                          <span>{serverError}</span>
                        </div>
                        {provider.mode === 'api' &&
                        serverError.toLowerCase().includes('connection check failed') ? (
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
                            <span>Creating Session...</span>
                          </>
                        ) : (
                          <>
                            <span>Create Seller Session</span>
                            <ArrowRight className="w-4 h-4" aria-hidden="true" />
                          </>
                        )}
                      </Button>
                    </MagneticButton>
                  </form>
                </TabsContent>
              </Tabs>

              <p className="font-mono text-[11px] text-center text-slate-400 pt-2 border-t border-outline-variant">
                Seller Workspace Session · No server-side auth endpoints in v1.0-mvp
              </p>
            </motion.div>
          </div>
        </div>
      </main>

      <footer className="text-center text-xs text-slate-500 font-mono">
        LedgerLens Financial Intelligence Platform
      </footer>
    </div>
  )
}
