import * as React from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { useTranslation } from 'react-i18next'
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Building2,
  Eye,
  EyeOff,
  Loader2,
  Lock,
  ShoppingBag,
  User,
} from 'lucide-react'
import { z } from 'zod'
import { LanguageSelector } from '@/components/common/LanguageSelector'
import { ThemeToggle } from '@/components/common/ThemeToggle'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useLedgerLens } from '@/hooks/useLedgerLens'
import { useSceneTheme } from '@/hooks/useSceneTheme'
import { clearAuthToken, loginWorkspaceAuth } from '@/services/authToken'
import { cn } from '@/lib/utils'

interface LocationState {
  from?: { pathname?: string }
}

const signInSchema = z.object({
  username: z.string().trim().min(1, 'auth.validation.usernameRequired'),
  password: z.string().min(4, 'auth.validation.passwordMin'),
})

const registerSchema = z
  .object({
    organisationName: z
      .string()
      .trim()
      .min(2, 'auth.validation.orgMin'),
    username: z.string().trim().min(2, 'auth.validation.operatorMin'),
    password: z.string().min(4, 'auth.validation.passwordMin'),
    confirmPassword: z.string().min(4, 'auth.validation.confirmMin'),
  })
  .refine((vals) => vals.password === vals.confirmPassword, {
    message: 'auth.validation.passwordMismatch',
    path: ['confirmPassword'],
  })

type SignInFormValues = z.infer<typeof signInSchema>
type RegisterFormValues = z.infer<typeof registerSchema>

type ServerErrorState =
  | null
  | { type: 'buyer_unsupported' }
  | { type: 'connection_failed'; message: string }

export function LoginPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const location = useLocation()
  const { setSceneMode } = useSceneTheme()
  const { provider, settings, updateSettings, signInSeller, sellerSession } =
    useLedgerLens()

  const [authTab, setAuthTab] = React.useState<'signin' | 'register'>('signin')
  const [role, setRole] = React.useState<'seller' | 'buyer'>('seller')
  const [showPassword, setShowPassword] = React.useState(false)
  const [showRegPassword, setShowRegPassword] = React.useState(false)
  const [loading, setLoading] = React.useState(false)
  const [serverError, setServerError] = React.useState<ServerErrorState>(null)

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

  const completeSellerAuth = async (
    cleanUser: string,
    password: string,
    orgName?: string,
  ) => {
    if (role !== 'seller') {
      setServerError({ type: 'buyer_unsupported' })
      return
    }
    if (loading) return
    setLoading(true)
    setServerError(null)
    try {
      const resolvedOrgName = orgName?.trim() || settings.organisationName
      if (provider.mode === 'api') {
        await loginWorkspaceAuth({
          username: cleanUser,
          password,
          organization_name: resolvedOrgName,
          role: 'seller',
        })
      } else {
        await provider.getHealth()
      }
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
        err instanceof Error ? err.message : t('errors.network')
      setServerError({ type: 'connection_failed', message: msg })
    } finally {
      setLoading(false)
    }
  }

  const onSignInSubmit = signInForm.handleSubmit(async (values) => {
    await completeSellerAuth(values.username.trim(), values.password)
  })

  const onRegisterSubmit = registerForm.handleSubmit(async (values) => {
    await completeSellerAuth(
      values.username.trim(),
      values.password,
      values.organisationName.trim(),
    )
  })

  const handleFallbackDemoSignIn = () => {
    clearAuthToken()
    const cleanUser =
      (authTab === 'signin'
        ? signInForm.getValues('username')
        : registerForm.getValues('username')
      ).trim() || 'Ananya Rao'
    const orgName =
      authTab === 'register'
        ? registerForm.getValues('organisationName').trim() ||
          settings.organisationName
        : settings.organisationName
    updateSettings({
      ...settings,
      organisationName: orgName,
      dataMode: 'mock',
    })
    signInSeller(cleanUser)
    navigate(targetRoute, { replace: true })
  }

  const translateErr = (msg?: string) => (msg ? t(msg, { defaultValue: msg }) : '')

  const renderServerErrorSlot = () => (
    <div className="min-h-[44px] flex items-center">
      {serverError ? (
        <div
          role="alert"
          className="w-full rounded-lg border border-danger/45 bg-danger-container/35 px-3 py-1.5 text-xs text-danger dark:text-red-200 space-y-1"
        >
          <div className="flex items-start gap-2">
            <AlertCircle className="w-3.5 h-3.5 text-danger shrink-0 mt-0.5" />
            <span className="line-clamp-2">
              {serverError.type === 'buyer_unsupported'
                ? t('auth.buyerUnsupported')
                : t('auth.connectionFailed', { message: serverError.message })}
            </span>
          </div>
          {provider.mode === 'api' && serverError.type === 'connection_failed' ? (
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={handleFallbackDemoSignIn}
              className="w-full h-7 text-xs"
            >
              {t('auth.switchToDemo')}
            </Button>
          ) : null}
        </div>
      ) : null}
    </div>
  )

  return (
    <div className="min-h-screen relative z-10 flex flex-col justify-between px-4 py-2.5 sm:px-6 sm:py-3.5 lg:px-8 lg:py-4 ambient-radial">
      {/* Top Bar: Home link left + Language & Theme controls right */}
      <header className="max-w-7xl w-full mx-auto flex items-center justify-between gap-4">
        <Link
          to="/"
          className="inline-flex items-center gap-2 min-h-[44px] sm:min-h-[36px] px-2.5 rounded-lg text-sm font-label text-on-surface-muted hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/40 transition-colors"
        >
          <ArrowLeft className="w-4 h-4 shrink-0" aria-hidden="true" />
          <span>{t('auth.backToHome')}</span>
        </Link>

        <div className="flex items-center gap-2">
          <LanguageSelector compact />
          <ThemeToggle compact />
        </div>
      </header>

      {/* Desktop: Login left half (centered horizontally & vertically) + 3D open right half */}
      <main className="flex-1 flex items-center py-2">
        <div className="max-w-7xl w-full mx-auto grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
          {/* Left Half: Static Centered Auth Panel (Zero Movement) */}
          <div className="lg:col-span-6 flex items-center justify-center">
            <div
              className={cn(
                'w-full max-w-[460px] glass-surface hairline-gradient rounded-2xl p-4 sm:p-5 shadow-2xl',
                'flex flex-col gap-2.5',
                'bg-surface/95 dark:bg-surface-elevated/88 backdrop-blur-xl',
              )}
            >
              {/* Auth Heading */}
              <div className="flex flex-col items-center text-center gap-1 pt-0.5">
                <span className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-primary">
                  {t('common.brandTagline')}
                </span>
                <div className="min-h-[40px] flex flex-col justify-center">
                  <h1 className="font-display font-bold text-xl text-on-surface leading-tight">
                    {authTab === 'signin'
                      ? t('auth.signInTitle')
                      : t('auth.registerTitle')}
                  </h1>
                  <p className="font-body text-xs text-on-surface-muted line-clamp-1">
                    {authTab === 'signin'
                      ? t('auth.subtitleSignIn')
                      : t('auth.subtitleRegister')}
                  </p>
                </div>
              </div>

              {/* Fixed-Height Role Selector Cards */}
              <div
                className="grid grid-cols-2 gap-3"
                role="radiogroup"
                aria-label={t('auth.roleGroupLabel')}
              >
                <button
                  type="button"
                  role="radio"
                  aria-checked={role === 'seller'}
                  onClick={() => {
                    setRole('seller')
                    setServerError(null)
                  }}
                  className={cn(
                    'h-[68px] text-left rounded-xl px-3 py-1.5 border transition-colors cursor-pointer flex flex-col justify-between focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/45',
                    role === 'seller'
                      ? 'border-blue-600/70 bg-blue-500/10 dark:border-cyan-400/70 dark:bg-gradient-to-br dark:from-blue-500/15 dark:to-cyan-500/10'
                      : 'border-outline-variant bg-surface-container-low/60 hover:border-blue-500/40',
                  )}
                >
                  <div className="flex items-center justify-between gap-1">
                    <div className="w-6 h-6 rounded-md bg-blue-500/12 dark:bg-cyan-500/15 border border-blue-500/30 dark:border-cyan-400/35 flex items-center justify-center text-blue-600 dark:text-cyan-300 shrink-0">
                      <Building2 className="w-3.5 h-3.5" aria-hidden="true" />
                    </div>
                    <Badge tone="primary" className="text-[10px] shrink-0">
                      {t('common.active')}
                    </Badge>
                  </div>
                  <div className="min-w-0">
                    <p className="font-label font-semibold text-sm text-on-surface leading-tight truncate">
                      {t('auth.sellerRole')}
                    </p>
                    <p className="font-body text-[11px] text-on-surface-muted leading-tight truncate">
                      {t('auth.sellerHint')}
                    </p>
                  </div>
                </button>

                <button
                  type="button"
                  role="radio"
                  aria-checked={false}
                  aria-disabled="true"
                  disabled
                  title={t('auth.buyerUnsupported')}
                  className="h-[68px] text-left rounded-xl px-3 py-1.5 border border-outline-variant/70 bg-surface-container-low/40 opacity-65 cursor-not-allowed flex flex-col justify-between"
                >
                  <div className="flex items-center justify-between gap-1">
                    <div className="w-6 h-6 rounded-md bg-slate-200/80 dark:bg-slate-800/80 border border-slate-300 dark:border-slate-700 flex items-center justify-center text-on-surface-muted shrink-0">
                      <ShoppingBag className="w-3.5 h-3.5" aria-hidden="true" />
                    </div>
                    <Badge tone="warning" className="text-[10px] shrink-0">
                      {t('common.comingSoon')}
                    </Badge>
                  </div>
                  <div className="min-w-0">
                    <p className="font-label font-semibold text-sm text-on-surface-variant leading-tight truncate">
                      {t('auth.buyerRole')}
                    </p>
                    <p className="font-body text-[11px] text-on-surface-subtle leading-tight truncate">
                      {t('auth.buyerHint')}
                    </p>
                  </div>
                </button>
              </div>

              {/* Fixed-Height Tabs + Grid-Locked Equal Height Forms */}
              <Tabs
                value={authTab}
                onValueChange={(v) => {
                  setAuthTab(v as 'signin' | 'register')
                  setServerError(null)
                }}
                className="flex flex-col gap-2.5"
              >
                <TabsList className="grid grid-cols-2 w-full h-9">
                  <TabsTrigger value="signin" className="h-7 truncate px-2 text-xs">
                    {t('auth.tabSignIn')}
                  </TabsTrigger>
                  <TabsTrigger value="register" className="h-7 truncate px-2 text-xs">
                    {t('auth.tabRegister')}
                  </TabsTrigger>
                </TabsList>

                {/* Equal-Height CSS Grid Overlay: both tabs occupy the exact same box */}
                <div className="grid [&>*]:col-start-1 [&>*]:row-start-1 items-stretch">
                  {/* Sign In Panel */}
                  <TabsContent
                    value="signin"
                    forceMount
                    aria-hidden={authTab !== 'signin'}
                    className={cn(
                      'mt-0 flex flex-col',
                      authTab === 'signin'
                        ? 'visible opacity-100 pointer-events-auto'
                        : 'invisible opacity-0 pointer-events-none select-none',
                    )}
                  >
                    <form
                      onSubmit={onSignInSubmit}
                      className="flex-1 flex flex-col justify-between gap-2.5"
                      noValidate
                    >
                      <div className="flex flex-col gap-2.5">
                        <div className="flex flex-col gap-1">
                          <label
                            htmlFor="signin-username"
                            className="font-label text-xs text-on-surface"
                          >
                            {t('auth.username')}
                          </label>
                          <div className="relative h-10">
                            <User
                              className="w-4 h-4 text-on-surface-subtle absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                              aria-hidden="true"
                            />
                            <Input
                              id="signin-username"
                              type="text"
                              autoComplete="username"
                              tabIndex={authTab === 'signin' ? undefined : -1}
                              aria-invalid={Boolean(signInForm.formState.errors.username)}
                              placeholder={t('auth.usernamePlaceholder')}
                              className="h-10 pl-9"
                              {...signInForm.register('username')}
                            />
                          </div>
                          <div className="min-h-[18px] flex items-center">
                            {signInForm.formState.errors.username ? (
                              <p className="text-[11px] leading-tight text-danger font-body truncate" role="alert">
                                {translateErr(signInForm.formState.errors.username.message)}
                              </p>
                            ) : null}
                          </div>
                        </div>

                        <div className="flex flex-col gap-1">
                          <label
                            htmlFor="signin-password"
                            className="font-label text-xs text-on-surface"
                          >
                            {t('auth.password')}
                          </label>
                          <div className="relative h-10">
                            <Lock
                              className="w-4 h-4 text-on-surface-subtle absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                              aria-hidden="true"
                            />
                            <Input
                              id="signin-password"
                              type={showPassword ? 'text' : 'password'}
                              autoComplete="current-password"
                              tabIndex={authTab === 'signin' ? undefined : -1}
                              aria-invalid={Boolean(signInForm.formState.errors.password)}
                              placeholder={t('auth.passwordPlaceholder')}
                              className="h-10 pl-9 pr-11"
                              {...signInForm.register('password')}
                            />
                            <button
                              type="button"
                              tabIndex={authTab === 'signin' ? undefined : -1}
                              onClick={() => setShowPassword((v) => !v)}
                              aria-label={
                                showPassword
                                  ? t('auth.hidePassword')
                                  : t('auth.showPassword')
                              }
                              className="absolute right-1.5 top-1/2 -translate-y-1/2 w-8 h-8 flex items-center justify-center rounded-md text-on-surface-muted hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/40 cursor-pointer"
                            >
                              {showPassword ? (
                                <EyeOff className="w-4 h-4" />
                              ) : (
                                <Eye className="w-4 h-4" />
                              )}
                            </button>
                          </div>
                          <div className="min-h-[18px] flex items-center">
                            {signInForm.formState.errors.password ? (
                              <p className="text-[11px] leading-tight text-danger font-body truncate" role="alert">
                                {translateErr(signInForm.formState.errors.password.message)}
                              </p>
                            ) : null}
                          </div>
                        </div>
                      </div>

                      <div className="flex flex-col gap-2.5">
                        {renderServerErrorSlot()}
                        <Button
                          type="submit"
                          disabled={loading}
                          tabIndex={authTab === 'signin' ? undefined : -1}
                          className="w-full h-11"
                        >
                          {loading ? (
                            <>
                              <Loader2 className="w-4 h-4 animate-spin shrink-0" aria-hidden="true" />
                              <span>{t('auth.submittingSignIn')}</span>
                            </>
                          ) : (
                            <>
                              <span>{t('auth.submitSignIn')}</span>
                              <ArrowRight className="w-4 h-4 shrink-0" aria-hidden="true" />
                            </>
                          )}
                        </Button>
                      </div>
                    </form>
                  </TabsContent>

                  {/* Register Operator Panel */}
                  <TabsContent
                    value="register"
                    forceMount
                    aria-hidden={authTab !== 'register'}
                    className={cn(
                      'mt-0 flex flex-col',
                      authTab === 'register'
                        ? 'visible opacity-100 pointer-events-auto'
                        : 'invisible opacity-0 pointer-events-none select-none',
                    )}
                  >
                    <form
                      onSubmit={onRegisterSubmit}
                      className="flex-1 flex flex-col justify-between gap-2.5"
                      noValidate
                    >
                      <div className="flex flex-col gap-1.5">
                        <div className="flex flex-col gap-0.5">
                          <label
                            htmlFor="reg-org"
                            className="font-label text-xs text-on-surface"
                          >
                            {t('auth.orgName')}
                          </label>
                          <Input
                            id="reg-org"
                            type="text"
                            tabIndex={authTab === 'register' ? undefined : -1}
                            aria-invalid={Boolean(
                              registerForm.formState.errors.organisationName,
                            )}
                            placeholder={t('auth.orgPlaceholder')}
                            className="h-9"
                            {...registerForm.register('organisationName')}
                          />
                          <div className="min-h-[16px] flex items-center">
                            {registerForm.formState.errors.organisationName ? (
                              <p className="text-[11px] leading-tight text-danger font-body truncate" role="alert">
                                {translateErr(
                                  registerForm.formState.errors.organisationName.message,
                                )}
                              </p>
                            ) : null}
                          </div>
                        </div>

                        <div className="flex flex-col gap-0.5">
                          <label
                            htmlFor="reg-username"
                            className="font-label text-xs text-on-surface"
                          >
                            {t('auth.operatorName')}
                          </label>
                          <Input
                            id="reg-username"
                            type="text"
                            autoComplete="name"
                            tabIndex={authTab === 'register' ? undefined : -1}
                            aria-invalid={Boolean(registerForm.formState.errors.username)}
                            placeholder={t('auth.usernamePlaceholder')}
                            className="h-9"
                            {...registerForm.register('username')}
                          />
                          <div className="min-h-[16px] flex items-center">
                            {registerForm.formState.errors.username ? (
                              <p className="text-[11px] leading-tight text-danger font-body truncate" role="alert">
                                {translateErr(registerForm.formState.errors.username.message)}
                              </p>
                            ) : null}
                          </div>
                        </div>

                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                          <div className="flex flex-col gap-0.5">
                            <label
                              htmlFor="reg-password"
                              className="font-label text-xs text-on-surface"
                            >
                              {t('auth.password')}
                            </label>
                            <div className="relative h-9">
                              <Input
                                id="reg-password"
                                type={showRegPassword ? 'text' : 'password'}
                                autoComplete="new-password"
                                tabIndex={authTab === 'register' ? undefined : -1}
                                aria-invalid={Boolean(registerForm.formState.errors.password)}
                                placeholder={t('auth.passwordPlaceholder')}
                                className="h-9 pr-10"
                                {...registerForm.register('password')}
                              />
                              <button
                                type="button"
                                tabIndex={authTab === 'register' ? undefined : -1}
                                onClick={() => setShowRegPassword((v) => !v)}
                                aria-label={
                                  showRegPassword
                                    ? t('auth.hidePassword')
                                    : t('auth.showPassword')
                                }
                                className="absolute right-1.5 top-1/2 -translate-y-1/2 w-7 h-7 flex items-center justify-center rounded-md text-on-surface-muted hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/40 cursor-pointer"
                              >
                                {showRegPassword ? (
                                  <EyeOff className="w-3.5 h-3.5" />
                                ) : (
                                  <Eye className="w-3.5 h-3.5" />
                                )}
                              </button>
                            </div>
                            <div className="min-h-[16px] flex items-center">
                              {registerForm.formState.errors.password ? (
                                <p className="text-[11px] leading-tight text-danger font-body truncate" role="alert">
                                  {translateErr(registerForm.formState.errors.password.message)}
                                </p>
                              ) : null}
                            </div>
                          </div>

                          <div className="flex flex-col gap-0.5">
                            <label
                              htmlFor="reg-confirm"
                              className="font-label text-xs text-on-surface"
                            >
                              {t('auth.confirmPassword')}
                            </label>
                            <Input
                              id="reg-confirm"
                              type={showRegPassword ? 'text' : 'password'}
                              autoComplete="new-password"
                              tabIndex={authTab === 'register' ? undefined : -1}
                              aria-invalid={Boolean(
                                registerForm.formState.errors.confirmPassword,
                              )}
                              placeholder={t('auth.confirmPlaceholder')}
                              className="h-9"
                              {...registerForm.register('confirmPassword')}
                            />
                            <div className="min-h-[16px] flex items-center">
                              {registerForm.formState.errors.confirmPassword ? (
                                <p className="text-[11px] leading-tight text-danger font-body truncate" role="alert">
                                  {translateErr(
                                    registerForm.formState.errors.confirmPassword.message,
                                  )}
                                </p>
                              ) : null}
                            </div>
                          </div>
                        </div>
                      </div>

                      <div className="flex flex-col gap-2.5">
                        {renderServerErrorSlot()}
                        <Button
                          type="submit"
                          disabled={loading}
                          tabIndex={authTab === 'register' ? undefined : -1}
                          className="w-full h-11"
                        >
                          {loading ? (
                            <>
                              <Loader2 className="w-4 h-4 animate-spin shrink-0" aria-hidden="true" />
                              <span>{t('auth.submittingRegister')}</span>
                            </>
                          ) : (
                            <>
                              <span>{t('auth.submitRegister')}</span>
                              <ArrowRight className="w-4 h-4 shrink-0" aria-hidden="true" />
                            </>
                          )}
                        </Button>
                      </div>
                    </form>
                  </TabsContent>
                </div>
              </Tabs>

              <p className="font-mono text-[11px] text-center text-on-surface-muted pt-2 border-t border-outline-variant">
                {t('auth.sessionFooter')}
              </p>
            </div>
          </div>

          {/* Right Half: Dedicated unobstructed showcase for 3D scene */}
          <div className="hidden lg:block lg:col-span-6 min-h-[420px]" aria-hidden="true" />
        </div>
      </main>

      <footer className="text-center text-xs text-on-surface-subtle font-mono">
        {t('auth.platformFooter')}
      </footer>
    </div>
  )
}
