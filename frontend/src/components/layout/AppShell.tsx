import * as React from 'react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom'
import {
  AlertTriangle,
  ArrowLeftRight,
  Bell,
  BellRing,
  Bot,
  ChevronRight,
  Clock,
  Command as CommandIcon,
  FileText,
  GitFork,
  Home,
  LayoutDashboard,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Receipt,
  RotateCcw,
  ScrollText,
  Search,
  Settings,
  TrendingUp,
  X,
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { LanguageSelector } from '@/components/common/LanguageSelector'
import { Logo } from '@/components/common/Logo'
import { PageReveal } from '@/components/common/MotionPrimitives'
import { ThemeToggle } from '@/components/common/ThemeToggle'
import { CommandPalette } from '@/components/layout/CommandPalette'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from '@/components/ui/tooltip'
import { useLedgerLens } from '@/hooks/useLedgerLens'
import { cn } from '@/lib/utils'
import { useUiStore } from '@/stores/uiStore'

interface AppShellProps {
  title: string
  breadcrumb: string
  subBar?: React.ReactNode
  children: React.ReactNode
}

export function AppShell({
  title,
  breadcrumb,
  subBar,
  children,
}: AppShellProps) {
  const { t } = useTranslation()
  const {
    provider,
    settings,
    sellerSession,
    signOutSeller,
    documentCount,
    pendingMatchCount,
    notifications,
    unreadCount,
    markAllRead,
    resetDemoData,
    globalSearch,
    setGlobalSearch,
  } = useLedgerLens()
  const navigate = useNavigate()
  const location = useLocation()

  const sidebarOpen = useUiStore((s) => s.sidebarOpen)
  const setSidebarOpen = useUiStore((s) => s.setSidebarOpen)
  const setCommandOpen = useUiStore((s) => s.setCommandOpen)

  const [mobileMenuOpen, setMobileMenuOpen] = React.useState(false)
  const [notifOpen, setNotifOpen] = React.useState(false)

  const displayName =
    sellerSession?.username ?? settings.reviewerLabel.split('(')[0].trim()

  const initials = React.useMemo(() => {
    const parts = displayName.trim().split(/\s+/)
    return (
      parts
        .slice(0, 2)
        .map((p) => p[0]?.toUpperCase() ?? '')
        .join('') || 'SL'
    )
  }, [displayName])

  const navItems = [
    {
      to: '/dashboard',
      label: t('nav.overview'),
      icon: LayoutDashboard,
    },
    {
      to: '/chat',
      label: t('nav.aiChatbot'),
      icon: Bot,
    },
    {
      to: '/forecasting',
      label: t('nav.cashFlow'),
      icon: TrendingUp,
    },
    {
      to: '/documents',
      label: t('nav.documents'),
      icon: FileText,
      badge: documentCount,
      badgeVariant: 'neutral' as const,
    },
    {
      to: '/reconciliation',
      label: t('nav.reconciliation'),
      icon: ArrowLeftRight,
    },
    {
      to: '/reconciliation?filter=pending_review',
      label: t('nav.pendingVerification'),
      icon: Clock,
      badge: pendingMatchCount,
      badgeVariant: 'warning' as const,
    },
    {
      to: '/reports?view=discrepancies',
      label: t('nav.discrepancies'),
      icon: AlertTriangle,
    },
    {
      to: '/transactions',
      label: t('nav.transactions'),
      icon: Receipt,
    },
    {
      to: '/relationships',
      label: t('nav.evidenceGraph'),
      icon: GitFork,
    },
    {
      to: '/reports',
      label: t('nav.reports'),
      icon: ScrollText,
    },
    {
      to: '/settings',
      label: t('nav.settings'),
      icon: Settings,
    },
  ]

  const isNavItemActive = (item: (typeof navItems)[number]) => {
    if (item.to === '/reconciliation?filter=pending_review') {
      return (
        location.pathname === '/reconciliation' &&
        location.search.includes('pending_review')
      )
    }
    if (item.to === '/reconciliation') {
      return (
        location.pathname === '/reconciliation' &&
        !location.search.includes('pending_review')
      )
    }
    if (item.to === '/reports?view=discrepancies') {
      return (
        location.pathname === '/reports' &&
        location.search.includes('discrepancies')
      )
    }
    if (item.to === '/reports') {
      return (
        location.pathname === '/reports' &&
        !location.search.includes('discrepancies')
      )
    }
    if (item.to === '/documents') {
      return location.pathname.startsWith('/documents')
    }
    return location.pathname === item.to
  }

  return (
    <div className="min-h-screen w-full max-w-full overflow-x-clip flex bg-transparent text-on-surface">
      <CommandPalette />

      {mobileMenuOpen ? (
        <div
          className="fixed inset-0 z-40 bg-scrim/65 backdrop-blur-xs lg:hidden"
          onClick={() => setMobileMenuOpen(false)}
          aria-hidden="true"
        />
      ) : null}

      {/* Left Collapsible Glass Sidebar */}
      <aside
        id="app-sidebar"
        aria-label="Workspace navigation"
        className={cn(
          'w-64 shrink-0 bg-nav-rail/95 backdrop-blur-2xl text-on-nav-rail flex flex-col justify-between border-r border-outline-variant',
          'fixed inset-y-0 left-0 z-50 lg:sticky lg:top-0 lg:h-screen',
          'transition-[width,transform] duration-surface-enter ease-surface-enter',
          mobileMenuOpen
            ? 'translate-x-0'
            : '-translate-x-full lg:translate-x-0',
          sidebarOpen ? 'lg:w-64' : 'lg:w-[70px]',
        )}
      >
        <div className="flex flex-col gap-gutter-md p-3 overflow-y-auto">
          {/* Header Row */}
          <div className="relative flex items-center justify-between gap-gutter-xs px-1 pt-1">
            {sidebarOpen ? (
              <>
                <Link
                  to="/"
                  className="focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/40 rounded-lg min-w-0 overflow-hidden shrink"
                  title={t('nav.homeShowcase')}
                >
                  <Logo variant="sidebar" priority />
                </Link>
                <button
                  type="button"
                  onClick={() => setSidebarOpen(false)}
                  aria-expanded="true"
                  aria-label={t('nav.collapseSidebar')}
                  title={t('nav.collapseSidebar')}
                  className="hidden lg:flex w-8 h-8 shrink-0 rounded-lg bg-slate-200/70 dark:bg-white/5 text-nav-rail-muted hover:bg-slate-200 dark:hover:bg-white/10 hover:text-on-nav-rail items-center justify-center cursor-pointer transition-colors"
                >
                  <PanelLeftClose className="w-4 h-4" aria-hidden="true" />
                </button>
              </>
            ) : (
              <div className="hidden lg:flex flex-col items-center gap-2 w-full">
                <Link
                  to="/"
                  className="focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/40 rounded-xl"
                  title={t('nav.homeShowcase')}
                >
                  <Logo variant="sidebar" collapsed priority />
                </Link>
                <Tooltip>
                  <TooltipTrigger asChild>
                    <button
                      type="button"
                      onClick={() => setSidebarOpen(true)}
                      aria-expanded="false"
                      aria-label={t('nav.expandSidebar')}
                      className="w-9 h-9 rounded-xl bg-blue-500/12 border border-blue-500/35 dark:border-cyan-400/35 text-blue-600 dark:text-cyan-300 hover:bg-blue-500/20 flex items-center justify-center cursor-pointer transition-colors"
                    >
                      <PanelLeftOpen className="w-4 h-4" aria-hidden="true" />
                    </button>
                  </TooltipTrigger>
                  <TooltipContent side="right">{t('nav.expandSidebar')}</TooltipContent>
                </Tooltip>
              </div>
            )}

            {!sidebarOpen ? (
              <Link
                to="/"
                className="lg:hidden focus-visible:outline-none min-w-0"
                onClick={() => setMobileMenuOpen(false)}
              >
                <Logo variant="sidebar" priority />
              </Link>
            ) : null}
            <button
              type="button"
              onClick={() => setMobileMenuOpen(false)}
              aria-label={t('nav.closeMenu')}
              className="lg:hidden w-10 h-10 shrink-0 rounded-lg bg-slate-200/70 dark:bg-white/5 text-nav-rail-muted hover:text-on-nav-rail flex items-center justify-center cursor-pointer"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>

          {/* Primary Navigation */}
          <nav aria-label="Primary" className="flex flex-col gap-1 pt-2">
            {navItems.map((item) => {
              const Icon = item.icon
              const active = isNavItemActive(item)
              const linkNode = (
                <NavLink
                  key={item.to}
                  to={item.to}
                  onClick={() => setMobileMenuOpen(false)}
                  className={cn(
                    'relative flex items-center justify-between gap-gutter-sm px-2.5 py-2.5 sm:py-2 rounded-xl transition-colors duration-state-change overflow-hidden',
                    active
                      ? 'bg-gradient-to-r from-blue-600/12 to-sky-500/10 dark:from-blue-500/18 dark:to-cyan-500/12 text-blue-700 dark:text-cyan-200 border border-blue-600/30 dark:border-cyan-400/30 shadow-[inset_3px_0_0_0_#2563eb] dark:shadow-[inset_3px_0_0_0_#22d3ee]'
                      : 'text-nav-rail-muted border border-transparent hover:bg-slate-200/60 dark:hover:bg-white/5 hover:text-on-nav-rail',
                  )}
                >
                  <div className="flex items-center gap-gutter-sm min-w-0">
                    <Icon className="w-4 h-4 shrink-0" aria-hidden="true" />
                    <span
                      className={cn(
                        'font-label text-label-lg whitespace-nowrap transition-opacity duration-state-change truncate',
                        sidebarOpen
                          ? 'opacity-100'
                          : 'lg:opacity-0 lg:w-0 lg:overflow-hidden',
                      )}
                    >
                      {item.label}
                    </span>
                  </div>
                  {item.badge !== undefined ? (
                    sidebarOpen ? (
                      <span
                        className={cn(
                          'px-2 py-0.5 rounded-full font-mono text-[11px] tabular-nums shrink-0',
                          item.badgeVariant === 'warning'
                            ? 'bg-warning-container text-on-warning-container'
                            : 'bg-slate-200/80 dark:bg-white/10 text-on-nav-rail',
                        )}
                      >
                        {item.badge}
                      </span>
                    ) : item.badgeVariant === 'warning' && item.badge > 0 ? (
                      <span
                        className="hidden lg:block absolute top-2 right-2 w-2 h-2 rounded-full bg-amber-400"
                        aria-hidden="true"
                      />
                    ) : null
                  ) : null}
                </NavLink>
              )

              if (!sidebarOpen) {
                return (
                  <Tooltip key={item.to}>
                    <TooltipTrigger asChild>{linkNode}</TooltipTrigger>
                    <TooltipContent side="right">
                      {item.label}
                      {item.badge !== undefined ? ` (${item.badge})` : ''}
                    </TooltipContent>
                  </Tooltip>
                )
              }

              return linkNode
            })}
          </nav>
        </div>

        {/* Footer Actions */}
        <div className="p-3 pt-gutter-md border-t border-outline-variant flex flex-col gap-gutter-xs overflow-hidden">
          <Link
            to="/"
            title={t('nav.homeShowcase')}
            className="w-full inline-flex items-center justify-center gap-gutter-xs px-2.5 py-2 rounded-lg text-nav-rail-muted hover:text-primary hover:bg-slate-200/60 dark:hover:bg-white/5 transition-colors overflow-hidden"
          >
            <Home className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span
              className={cn(
                'font-label text-label-sm whitespace-nowrap transition-all',
                sidebarOpen
                  ? 'opacity-100 w-auto'
                  : 'lg:opacity-0 lg:w-0 lg:overflow-hidden',
              )}
            >
              {t('nav.homeShowcase')}
            </span>
          </Link>

          <button
            type="button"
            onClick={() => void resetDemoData()}
            title={
              provider.mode === 'mock'
                ? t('nav.resetDemoData')
                : t('nav.refreshWorkspace')
            }
            aria-label={
              provider.mode === 'mock'
                ? t('nav.resetDemoData')
                : t('nav.refreshWorkspace')
            }
            className="w-full inline-flex items-center justify-center gap-gutter-xs px-2.5 py-2 rounded-lg border border-outline-variant text-on-nav-rail hover:bg-slate-200/70 dark:hover:bg-white/10 hover:border-primary/40 transition-colors cursor-pointer overflow-hidden"
          >
            <RotateCcw className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span
              className={cn(
                'font-label text-label-sm whitespace-nowrap transition-all',
                sidebarOpen
                  ? 'opacity-100 w-auto'
                  : 'lg:opacity-0 lg:w-0 lg:overflow-hidden',
              )}
            >
              {provider.mode === 'mock'
                ? t('nav.resetDemoData')
                : t('nav.refreshWorkspace')}
            </span>
          </button>

          <button
            type="button"
            onClick={() => {
              signOutSeller()
              navigate('/login', { replace: true })
            }}
            title={t('nav.signOut')}
            aria-label={t('nav.signOut')}
            className="w-full inline-flex items-center justify-center gap-gutter-xs px-2.5 py-2 rounded-lg text-nav-rail-muted hover:text-danger hover:bg-danger-container/25 transition-colors cursor-pointer overflow-hidden"
          >
            <LogOut className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span
              className={cn(
                'font-label text-label-sm whitespace-nowrap transition-all',
                sidebarOpen
                  ? 'opacity-100 w-auto'
                  : 'lg:opacity-0 lg:w-0 lg:overflow-hidden',
              )}
            >
              {t('nav.signOut')}
            </span>
          </button>
        </div>
      </aside>

      {/* Main Workspace Column */}
      <div className="flex-1 w-full min-w-0 flex flex-col pb-20 lg:pb-0">
        {/* Sticky 64px Glass Top Bar */}
        <header className="h-16 w-full glass-surface border-x-0 border-t-0 px-3 sm:px-gutter-md lg:px-gutter-lg flex items-center justify-between gap-2 sm:gap-gutter-md sticky top-0 z-20 rounded-none">
          <div className="flex items-center gap-2 sm:gap-gutter-sm min-w-0 flex-1">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              aria-label={t('nav.openMenu')}
              className="lg:hidden shrink-0 inline-flex items-center justify-center w-11 h-11 rounded-lg border border-outline-variant bg-surface/70 text-on-surface-variant hover:bg-surface-container-low cursor-pointer"
            >
              <Menu className="w-4 h-4" aria-hidden="true" />
            </button>
            <div className="flex flex-col min-w-0 flex-1">
              <nav
                aria-label="Breadcrumb"
                className="hidden sm:flex items-center gap-gutter-xs text-on-surface-variant"
              >
                <Link
                  to="/dashboard"
                  className="font-mono text-xs font-bold text-primary hover:underline tracking-tight"
                >
                  LedgerLens
                </Link>
                <ChevronRight className="w-3 h-3" aria-hidden="true" />
                <span className="font-body text-[11px] text-on-surface-variant truncate">
                  {breadcrumb}
                </span>
              </nav>
              <h1 className="type-page-heading text-base sm:text-xl text-on-surface truncate">
                {title}
              </h1>
            </div>
          </div>

          <div className="flex items-center gap-1.5 sm:gap-2 shrink-0">
            {/* Inline Global Search */}
            <div className="relative hidden xl:flex items-center w-56">
              <Search
                className="w-4 h-4 text-on-surface-variant absolute left-3 pointer-events-none"
                aria-hidden="true"
              />
              <input
                type="search"
                value={globalSearch}
                onChange={(e) => setGlobalSearch(e.target.value)}
                placeholder={t('nav.filterView')}
                aria-label={t('nav.filterView')}
                className="w-full pl-9 pr-3 py-1.5 rounded-lg border border-outline-variant bg-surface-container-low/75 text-on-surface font-body text-body-sm placeholder:text-on-surface-variant/70 focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/30 transition-colors"
              />
            </div>

            {/* Cmd/Ctrl+K Command Palette Trigger */}
            <button
              type="button"
              onClick={() => setCommandOpen(true)}
              title={`${t('nav.quickJump')} (Ctrl+K)`}
              className="inline-flex items-center justify-center gap-1.5 min-w-[40px] min-h-[40px] sm:min-h-[36px] px-2.5 rounded-lg border border-outline-variant bg-surface-container-low/75 text-on-surface-variant hover:border-primary/45 hover:text-primary transition-colors cursor-pointer"
            >
              <CommandIcon className="w-3.5 h-3.5" aria-hidden="true" />
              <span className="sr-only sm:not-sr-only text-xs font-label">
                {t('nav.quickJump')}
              </span>
              <kbd className="hidden md:inline-flex items-center px-1.5 py-0.5 rounded border border-outline-variant bg-surface text-[10px] font-mono">
                Ctrl K
              </kbd>
            </button>

            <LanguageSelector compact />
            <ThemeToggle compact />

            {/* Notifications */}
            <button
              type="button"
              onClick={() => setNotifOpen(true)}
              aria-label={t('nav.notifications', { count: unreadCount })}
              className="relative inline-flex items-center justify-center w-10 h-10 sm:w-9 sm:h-9 rounded-lg border border-outline-variant bg-surface-container-low/70 text-on-surface-variant hover:border-primary/40 hover:text-primary transition-colors cursor-pointer"
            >
              <Bell className="w-4 h-4" aria-hidden="true" />
              {unreadCount > 0 ? (
                <span
                  className="absolute top-1.5 right-1.5 w-2 h-2 rounded-full bg-danger animate-pulse"
                  aria-hidden="true"
                />
              ) : null}
            </button>

            {/* User & Organisation Context */}
            <Link
              to="/settings"
              title={t('nav.settings')}
              className="flex items-center gap-gutter-sm pl-2 border-l border-outline-variant hover:opacity-85 transition-opacity"
            >
              <div className="w-8 h-8 rounded-full bg-gradient-to-br from-blue-500/20 to-cyan-500/20 border border-blue-500/40 dark:border-cyan-400/40 text-primary flex items-center justify-center font-mono text-xs font-semibold shrink-0">
                {initials}
              </div>
              <div className="hidden md:flex flex-col">
                <span className="font-label text-label-lg text-on-surface leading-tight">
                  {displayName}
                </span>
                <span className="font-body text-[11px] text-on-surface-variant leading-tight max-w-[120px] truncate">
                  {settings.organisationName}
                </span>
              </div>
            </Link>
          </div>
        </header>

        {subBar ? (
          <div className="glass-surface border-x-0 border-t-0 rounded-none">
            <div className="max-w-7xl w-full mx-auto px-gutter-md lg:px-gutter-lg py-gutter-sm flex flex-wrap items-center justify-between gap-gutter-md">
              {subBar}
            </div>
          </div>
        ) : null}

        <main className="flex-1 p-gutter-md lg:p-gutter-lg max-w-7xl w-full mx-auto">
          <PageReveal className="flex flex-col gap-gutter-lg">
            {children}
          </PageReveal>
        </main>
      </div>

      {/* Mobile Bottom Navigation Bar (<1024px) */}
      <nav
        aria-label="Mobile navigation"
        className="lg:hidden fixed bottom-0 inset-x-0 z-30 glass-surface border-x-0 border-b-0 rounded-none px-2 py-1.5 grid grid-cols-5 gap-1"
      >
        {[
          { to: '/dashboard', label: t('nav.overview'), icon: LayoutDashboard },
          { to: '/documents', label: t('nav.docsShort'), icon: FileText },
          { to: '/reconciliation', label: t('nav.reconShort'), icon: ArrowLeftRight },
          { to: '/transactions', label: t('nav.ledgerShort'), icon: Receipt },
        ].map((item) => {
          const Icon = item.icon
          const active =
            item.to === '/documents'
              ? location.pathname.startsWith('/documents')
              : location.pathname === item.to
          return (
            <NavLink
              key={item.to}
              to={item.to}
              className={cn(
                'flex flex-col items-center justify-center gap-0.5 min-h-[44px] py-1 px-1 rounded-lg text-[11px] font-label transition-colors',
                active
                  ? 'text-primary bg-primary/12'
                  : 'text-on-surface-variant hover:text-on-surface',
              )}
            >
              <Icon className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span className="truncate max-w-full">{item.label}</span>
            </NavLink>
          )
        })}
        <button
          type="button"
          onClick={() => setMobileMenuOpen(true)}
          className="flex flex-col items-center justify-center gap-0.5 min-h-[44px] py-1 px-1 rounded-lg text-[11px] font-label text-on-surface-variant hover:text-on-surface cursor-pointer"
        >
          <Menu className="w-4 h-4 shrink-0" aria-hidden="true" />
          <span className="truncate max-w-full">{t('nav.more')}</span>
        </button>
      </nav>

      {/* Notifications Queue Radix Modal */}
      <Dialog
        open={notifOpen}
        onClose={() => setNotifOpen(false)}
        labelledBy="notif-modal-title"
      >
        <div className="px-gutter-lg py-gutter-md bg-surface-container-low/90 border-b border-outline-variant flex items-center justify-between gap-gutter-sm">
          <div className="flex items-center gap-gutter-sm">
            <BellRing className="w-5 h-5 text-primary" aria-hidden="true" />
            <div>
              <h2
                id="notif-modal-title"
                className="font-headline text-headline-md text-on-surface"
              >
                {t('dialogs.notificationsTitle')}
              </h2>
              <p className="font-body text-body-sm text-on-surface-variant">
                {t('dialogs.notificationsSub')}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-gutter-sm">
            <Button
              variant="outline"
              size="sm"
              onClick={() => void markAllRead()}
            >
              {t('dialogs.markAllRead')}
            </Button>
            <Button
              variant="outline"
              size="icon"
              aria-label={t('common.close')}
              onClick={() => setNotifOpen(false)}
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </Button>
          </div>
        </div>

        <div className="p-gutter-lg flex flex-col gap-gutter-sm bg-background/85 max-h-[70vh] overflow-y-auto">
          {notifications.length === 0 ? (
            <p className="font-body text-body-sm text-on-surface-variant text-center py-gutter-md">
              {t('dialogs.noNotifications')}
            </p>
          ) : (
            notifications.map((n) => (
              <article
                key={n.id}
                className={cn(
                  'glass-surface rounded-md p-gutter-md flex items-start justify-between gap-gutter-md',
                  n.read && 'opacity-70',
                )}
              >
                <div className="flex items-start gap-gutter-sm">
                  <span
                    className={cn(
                      'w-2.5 h-2.5 rounded-full mt-1.5 shrink-0',
                      n.badgeTone === 'warning' && 'bg-warning',
                      n.badgeTone === 'danger' && 'bg-danger',
                      n.badgeTone === 'success' && 'bg-success',
                      n.badgeTone === 'info' && 'bg-info',
                    )}
                    aria-hidden="true"
                  />
                  <div className="flex flex-col gap-gutter-xs">
                    <div className="flex items-center gap-gutter-sm flex-wrap">
                      <span className="font-label text-label-lg text-on-surface">
                        {n.title}
                      </span>
                      <Badge
                        tone={n.badgeTone}
                        className="font-mono text-mono-sm"
                      >
                        {n.reference}
                      </Badge>
                    </div>
                    <p className="font-body text-body-sm text-on-surface-variant">
                      {n.message}
                    </p>
                    <span className="font-mono text-mono-sm text-on-surface-variant">
                      {n.timestamp}
                    </span>
                  </div>
                </div>
                {!n.read ? (
                  <Button
                    size="sm"
                    variant={n.badgeTone === 'warning' ? 'primary' : 'outline'}
                    onClick={() => {
                      setNotifOpen(false)
                      navigate(n.route)
                    }}
                  >
                    {n.badgeTone === 'warning' ? t('common.review') : t('common.inspect')}
                  </Button>
                ) : (
                  <span className="font-label text-label-sm text-on-surface-variant shrink-0">
                    Read
                  </span>
                )}
              </article>
            ))
          )}
        </div>
      </Dialog>
    </div>
  )
}
