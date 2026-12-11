import * as React from 'react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import {
  AlertTriangle,
  ArrowLeftRight,
  Bell,
  BellRing,
  CheckCircle2,
  ChevronRight,
  Clock,
  FileCheck2,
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
  X,
} from 'lucide-react'
import { PageReveal } from '@/components/common/MotionPrimitives'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { useLedgerLens } from '@/hooks/useLedgerLens'
import { cn } from '@/lib/utils'

const SIDEBAR_OPEN_KEY = 'ledgerlens_sidebar_open_v1'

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
    toastMessage,
    globalSearch,
    setGlobalSearch,
  } = useLedgerLens()
  const navigate = useNavigate()
  const location = useLocation()
  const prefersReduced = useReducedMotion()

  const [sidebarOpen, setSidebarOpen] = React.useState<boolean>(() => {
    try {
      const saved = localStorage.getItem(SIDEBAR_OPEN_KEY)
      return saved === null ? true : saved === 'true'
    } catch {
      return true
    }
  })
  const [collapsedHovered, setCollapsedHovered] = React.useState(false)
  const [mobileMenuOpen, setMobileMenuOpen] = React.useState(false)
  const [notifOpen, setNotifOpen] = React.useState(false)

  const setPersistedSidebarOpen = (next: boolean) => {
    setSidebarOpen(next)
    setCollapsedHovered(false)
    try {
      localStorage.setItem(SIDEBAR_OPEN_KEY, String(next))
    } catch {
      // ignore storage errors
    }
  }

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
      label: 'Overview',
      icon: LayoutDashboard,
      matchSearch: '',
    },
    {
      to: '/documents',
      label: 'Documents',
      icon: FileText,
      badge: documentCount,
      badgeVariant: 'neutral' as const,
      matchSearch: '',
    },
    {
      to: '/reconciliation',
      label: 'Reconciliation',
      icon: ArrowLeftRight,
      matchSearch: 'all',
    },
    {
      to: '/reconciliation?filter=pending_review',
      label: 'Pending Verification',
      icon: Clock,
      badge: pendingMatchCount,
      badgeVariant: 'warning' as const,
      matchSearch: '?filter=pending_review',
    },
    {
      to: '/reports?view=discrepancies',
      label: 'Discrepancies',
      icon: AlertTriangle,
      matchSearch: '?view=discrepancies',
    },
    {
      to: '/transactions',
      label: 'Transactions',
      icon: Receipt,
      matchSearch: '',
    },
    {
      to: '/relationships',
      label: 'Evidence Graph',
      icon: GitFork,
      matchSearch: '',
    },
    {
      to: '/reports',
      label: 'Reports & Analytics',
      icon: ScrollText,
      matchSearch: 'reports',
    },
    {
      to: '/settings',
      label: 'Settings',
      icon: Settings,
      matchSearch: '',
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
    <div className="min-h-screen flex bg-transparent text-on-surface">
      {mobileMenuOpen ? (
        <div
          className="fixed inset-0 z-30 bg-scrim/60 backdrop-blur-xs lg:hidden"
          onClick={() => setMobileMenuOpen(false)}
          aria-hidden="true"
        />
      ) : null}

      {/* Left Glass Navigation Rail */}
      <aside
        id="app-sidebar"
        onMouseEnter={() => {
          if (!sidebarOpen) setCollapsedHovered(true)
        }}
        onMouseLeave={() => setCollapsedHovered(false)}
        onClick={(e) => {
          if (!sidebarOpen && e.target === e.currentTarget) {
            setPersistedSidebarOpen(true)
          }
        }}
        className={cn(
          'w-64 shrink-0 bg-nav-rail/80 backdrop-blur-xl text-on-nav-rail flex flex-col justify-between border-r border-cyan-400/15',
          'fixed inset-y-0 left-0 z-40 lg:sticky lg:top-0 lg:h-screen',
          'transition-[width,transform,border-color] duration-surface-enter ease-surface-enter',
          mobileMenuOpen
            ? 'translate-x-0'
            : '-translate-x-full lg:translate-x-0',
          sidebarOpen ? 'lg:w-64' : 'lg:w-16',
          !sidebarOpen && collapsedHovered && 'lg:border-r-primary/50',
        )}
      >
        <div className="flex flex-col gap-gutter-md p-3 overflow-y-auto">
          {/* Header Row */}
          <div className="relative flex items-center justify-between gap-gutter-xs px-1 pt-gutter-xs">
            {sidebarOpen ? (
              <>
                <Link
                  to="/"
                  className="flex items-center gap-gutter-sm focus:outline-none min-w-0 overflow-hidden group"
                  title="Back to LedgerLens Landing Page"
                >
                  <div className="w-8 h-8 shrink-0 rounded-lg bg-cyan-500/15 border border-cyan-400/40 flex items-center justify-center text-cyan-300 glow-cyan">
                    <FileCheck2 className="w-4 h-4" aria-hidden="true" />
                  </div>
                  <div className="flex flex-col min-w-0">
                    <span className="font-headline font-bold text-base text-on-nav-rail whitespace-nowrap leading-tight">
                      LedgerLens
                    </span>
                    <span className="font-mono text-[10px] text-cyan-400/80 whitespace-nowrap">
                      SELLER WORKSPACE
                    </span>
                  </div>
                </Link>
                <button
                  type="button"
                  onClick={() => setPersistedSidebarOpen(false)}
                  aria-expanded="true"
                  aria-label="Collapse sidebar"
                  title="Collapse sidebar"
                  className="hidden lg:flex w-8 h-8 shrink-0 rounded-md bg-white/5 text-nav-rail-muted hover:bg-white/10 hover:text-on-nav-rail items-center justify-center cursor-pointer transition-colors"
                >
                  <PanelLeftClose className="w-4 h-4" aria-hidden="true" />
                </button>
              </>
            ) : (
              <div className="hidden lg:flex items-center relative">
                <button
                  type="button"
                  onClick={() => setPersistedSidebarOpen(true)}
                  aria-expanded="false"
                  aria-label="Open sidebar"
                  title="Open sidebar"
                  className={cn(
                    'w-9 h-9 shrink-0 rounded-lg flex items-center justify-center cursor-pointer transition-all',
                    collapsedHovered
                      ? 'bg-cyan-500/20 text-cyan-200 ring-1 ring-cyan-400/40'
                      : 'bg-cyan-500/15 text-cyan-300 border border-cyan-400/30',
                  )}
                >
                  {collapsedHovered ? (
                    <PanelLeftOpen className="w-4 h-4" aria-hidden="true" />
                  ) : (
                    <FileCheck2 className="w-4 h-4" aria-hidden="true" />
                  )}
                </button>
                {collapsedHovered ? (
                  <span
                    role="tooltip"
                    className="pointer-events-none absolute left-12 top-1/2 -translate-y-1/2 z-50 px-gutter-sm py-gutter-xs rounded bg-surface-container-high text-on-surface font-label text-label-sm whitespace-nowrap shadow-lg border border-cyan-400/30"
                  >
                    Open sidebar
                  </span>
                ) : null}
              </div>
            )}

            {!sidebarOpen ? (
              <Link
                to="/"
                className="lg:hidden flex items-center gap-gutter-sm focus:outline-none min-w-0"
              >
                <div className="w-8 h-8 shrink-0 rounded-lg bg-cyan-500/15 border border-cyan-400/40 flex items-center justify-center text-cyan-300">
                  <FileCheck2 className="w-4 h-4" aria-hidden="true" />
                </div>
                <span className="font-headline font-bold text-base text-on-nav-rail whitespace-nowrap">
                  LedgerLens
                </span>
              </Link>
            ) : null}
            <button
              type="button"
              onClick={() => setMobileMenuOpen(false)}
              aria-label="Close navigation menu"
              className="lg:hidden w-7 h-7 shrink-0 rounded bg-white/5 text-nav-rail-muted hover:text-on-nav-rail flex items-center justify-center cursor-pointer"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>

          {/* Primary Navigation */}
          <nav aria-label="Primary" className="flex flex-col gap-1 pt-2">
            {navItems.map((item) => {
              const Icon = item.icon
              const active = isNavItemActive(item)
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  title={sidebarOpen ? undefined : item.label}
                  onClick={() => setMobileMenuOpen(false)}
                  className={cn(
                    'relative flex items-center justify-between gap-gutter-sm px-2.5 py-2 rounded-lg transition-all duration-state-change overflow-hidden',
                    active
                      ? 'bg-cyan-500/14 text-cyan-200 border border-cyan-400/30 shadow-[inset_3px_0_0_0_#22d3ee]'
                      : 'text-nav-rail-muted border border-transparent hover:bg-white/5 hover:text-on-nav-rail',
                  )}
                >
                  <div className="flex items-center gap-gutter-sm min-w-0">
                    <Icon className="w-4 h-4 shrink-0" aria-hidden="true" />
                    <span
                      className={cn(
                        'font-label text-label-lg whitespace-nowrap transition-opacity duration-state-change',
                        sidebarOpen
                          ? 'opacity-100'
                          : 'lg:opacity-0 lg:pointer-events-none',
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
                            : 'bg-white/10 text-on-nav-rail',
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
            })}
          </nav>
        </div>

        {/* Footer Actions (No API-live badge) */}
        <div className="p-3 pt-gutter-md border-t border-cyan-400/10 flex flex-col gap-gutter-xs overflow-hidden">
          <Link
            to="/"
            title="Home Showcase"
            className="w-full inline-flex items-center justify-center gap-gutter-xs px-2.5 py-1.5 rounded-md text-nav-rail-muted hover:text-cyan-300 hover:bg-white/5 transition-colors overflow-hidden"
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
              Home Showcase
            </span>
          </Link>

          <button
            type="button"
            onClick={() => void resetDemoData()}
            title={
              provider.mode === 'mock' ? 'Reset Demo Data' : 'Refresh Workspace'
            }
            aria-label={
              provider.mode === 'mock' ? 'Reset Demo Data' : 'Refresh Workspace'
            }
            className="w-full inline-flex items-center justify-center gap-gutter-xs px-2.5 py-1.5 rounded-md border border-white/15 text-on-nav-rail hover:bg-white/10 hover:border-cyan-400/35 transition-colors cursor-pointer overflow-hidden"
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
                ? 'Reset Demo Data'
                : 'Refresh Workspace'}
            </span>
          </button>

          <button
            type="button"
            onClick={() => {
              signOutSeller()
              navigate('/login', { replace: true })
            }}
            title="Sign Out"
            aria-label="Sign Out"
            className="w-full inline-flex items-center justify-center gap-gutter-xs px-2.5 py-1.5 rounded-md text-nav-rail-muted hover:text-danger hover:bg-danger-container/20 transition-colors cursor-pointer overflow-hidden"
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
              Sign Out
            </span>
          </button>
        </div>
      </aside>

      {/* Main Workspace Column */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Sticky 64px Glass Top Bar */}
        <header className="h-16 glass-surface border-x-0 border-t-0 px-gutter-md lg:px-gutter-lg flex items-center justify-between gap-gutter-md sticky top-0 z-20 rounded-none">
          <div className="flex items-center gap-gutter-sm min-w-0">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Open navigation menu"
              className="lg:hidden inline-flex items-center justify-center w-9 h-9 rounded border border-outline-variant bg-surface/60 text-on-surface-variant hover:bg-surface-container-low cursor-pointer"
            >
              <Menu className="w-4 h-4" aria-hidden="true" />
            </button>
            <div className="flex flex-col min-w-0">
              <nav
                aria-label="Breadcrumb"
                className="flex items-center gap-gutter-xs text-on-surface-variant"
              >
                <Link
                  to="/dashboard"
                  className="font-mono text-[11px] text-primary hover:underline"
                >
                  LedgerLens
                </Link>
                <ChevronRight className="w-3 h-3" aria-hidden="true" />
                <span className="font-body text-[11px] text-on-surface-variant truncate">
                  {breadcrumb}
                </span>
              </nav>
              <h1 className="font-headline font-semibold text-headline-md text-on-surface truncate">
                {title}
              </h1>
            </div>
          </div>

          <div className="flex items-center gap-gutter-md">
            {/* Global Search */}
            <div className="relative hidden md:flex items-center w-72">
              <Search
                className="w-4 h-4 text-on-surface-variant absolute left-3 pointer-events-none"
                aria-hidden="true"
              />
              <input
                type="search"
                value={globalSearch}
                onChange={(e) => setGlobalSearch(e.target.value)}
                placeholder="Search PO, invoice, UTR, or party..."
                aria-label="Global search"
                className="w-full pl-9 pr-gutter-md py-1.5 rounded-lg border border-outline-variant bg-surface-container-low/70 text-on-surface font-body text-body-sm placeholder:text-on-surface-variant/70 focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary/60 transition-colors"
              />
            </div>

            {/* Notifications */}
            <button
              type="button"
              onClick={() => setNotifOpen(true)}
              aria-label={`Notifications (${unreadCount} unread)`}
              className="relative inline-flex items-center justify-center w-9 h-9 rounded-lg border border-outline-variant bg-surface-container-low/60 text-on-surface-variant hover:border-primary/40 hover:text-primary transition-colors cursor-pointer"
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
              title="Open Workspace Settings"
              className="flex items-center gap-gutter-sm pl-gutter-sm border-l border-outline-variant hover:opacity-85 transition-opacity"
            >
              <div className="w-8 h-8 rounded-full bg-primary/20 border border-primary/40 text-primary flex items-center justify-center font-mono text-xs font-semibold">
                {initials}
              </div>
              <div className="hidden sm:flex flex-col">
                <span className="font-label text-label-lg text-on-surface leading-tight">
                  {displayName}
                </span>
                <span className="font-body text-[11px] text-on-surface-variant leading-tight">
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

      {/* Animated Toast Notification */}
      <AnimatePresence>
        {toastMessage ? (
          <motion.div
            role="status"
            aria-live="polite"
            initial={prefersReduced ? false : { opacity: 0, y: 16, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={prefersReduced ? undefined : { opacity: 0, y: 12, scale: 0.96 }}
            transition={{ duration: 0.2 }}
            className="fixed bottom-6 right-6 z-50 glass-surface border-emerald-400/40 px-gutter-md py-gutter-sm rounded-lg shadow-2xl flex items-center gap-gutter-sm max-w-md glow-emerald"
          >
            <CheckCircle2
              className="w-4 h-4 text-success shrink-0"
              aria-hidden="true"
            />
            <span className="font-body text-body-sm text-on-surface">
              {toastMessage}
            </span>
          </motion.div>
        ) : null}
      </AnimatePresence>

      {/* Notifications Queue Native Modal Dialog */}
      <Dialog
        open={notifOpen}
        onClose={() => setNotifOpen(false)}
        labelledBy="notif-modal-title"
      >
        <div className="px-gutter-lg py-gutter-md bg-surface-container-low/90 border-b border-outline-variant flex items-center justify-between gap-gutter-sm">
          <div className="flex items-center gap-gutter-sm">
            <BellRing className="w-5 h-5 text-primary" aria-hidden="true" />
            <div>
              <h1
                id="notif-modal-title"
                className="font-headline text-headline-md text-on-surface"
              >
                Notifications Queue
              </h1>
              <p className="font-body text-body-sm text-on-surface-variant">
                Extraction alerts, pending payment verifications, and discrepancy
                notices.
              </p>
            </div>
          </div>
          <div className="flex items-center gap-gutter-sm">
            <Button
              variant="outline"
              size="sm"
              onClick={() => void markAllRead()}
            >
              Mark all read
            </Button>
            <Button
              variant="outline"
              size="icon"
              aria-label="Close notifications"
              onClick={() => setNotifOpen(false)}
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </Button>
          </div>
        </div>

        <div className="p-gutter-lg flex flex-col gap-gutter-sm bg-background/85 max-h-[70vh] overflow-y-auto">
          {notifications.length === 0 ? (
            <p className="font-body text-body-sm text-on-surface-variant text-center py-gutter-md">
              No active notifications.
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
                    {n.badgeTone === 'warning' ? 'Review' : 'Inspect'}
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
