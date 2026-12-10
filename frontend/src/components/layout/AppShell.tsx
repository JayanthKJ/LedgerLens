import * as React from 'react'
import { Link, NavLink, useNavigate } from 'react-router-dom'
import {
  ArrowLeftRight,
  Bell,
  BellRing,
  CheckCircle2,
  ChevronRight,
  FileCheck2,
  FileText,
  GitFork,
  LayoutDashboard,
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

  const initials = React.useMemo(() => {
    const parts = settings.reviewerLabel.split('(')[0].trim().split(/\s+/)
    return (
      parts
        .slice(0, 2)
        .map((p) => p[0]?.toUpperCase() ?? '')
        .join('') || 'AR'
    )
  }, [settings.reviewerLabel])

  const reviewerName = settings.reviewerLabel.split('(')[0].trim()

  const navItems = [
    {
      to: '/',
      label: 'Overview',
      icon: LayoutDashboard,
      end: true,
    },
    {
      to: '/documents',
      label: 'Documents',
      icon: FileText,
      badge: documentCount,
      badgeVariant: 'neutral' as const,
    },
    {
      to: '/reconciliation',
      label: 'Reconciliation',
      icon: ArrowLeftRight,
      badge: pendingMatchCount,
      badgeVariant: 'warning' as const,
    },
    {
      to: '/transactions',
      label: 'Transactions',
      icon: Receipt,
    },
    {
      to: '/relationships',
      label: 'Relationships',
      icon: GitFork,
    },
    {
      to: '/reports',
      label: 'Reports',
      icon: ScrollText,
    },
    {
      to: '/settings',
      label: 'Settings',
      icon: Settings,
    },
  ]

  return (
    <div className="min-h-screen flex bg-background text-on-surface">
      {/* Mobile Drawer Backdrop */}
      {mobileMenuOpen ? (
        <div
          className="fixed inset-0 z-30 bg-scrim/40 lg:hidden"
          onClick={() => setMobileMenuOpen(false)}
          aria-hidden="true"
        />
      ) : null}

      {/* Left Navigation Rail: button-controlled collapse to w-16 (64px) on the left; hover indicates option to open */}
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
          'w-60 shrink-0 bg-nav-rail text-on-nav-rail flex flex-col justify-between border-r border-nav-rail-active',
          'fixed inset-y-0 left-0 z-40 lg:sticky lg:top-0 lg:h-screen',
          'transition-[width,transform,border-color] duration-surface-enter ease-surface-enter',
          mobileMenuOpen
            ? 'translate-x-0'
            : '-translate-x-full lg:translate-x-0',
          sidebarOpen ? 'lg:w-60' : 'lg:w-16',
          !sidebarOpen && collapsedHovered && 'lg:border-r-primary/60',
        )}
      >
        <div className="flex flex-col gap-gutter-lg p-3">
          {/* Header Row: Brand + Collapse Button (when open) OR Hover-Reveal Open Button (when collapsed) */}
          <div className="relative flex items-center justify-between gap-gutter-xs px-1 pt-gutter-xs">
            {sidebarOpen ? (
              <>
                <Link
                  to="/"
                  className="flex items-center gap-gutter-sm focus:outline-none min-w-0 overflow-hidden"
                >
                  <div className="w-8 h-8 shrink-0 rounded bg-primary-container flex items-center justify-center text-on-nav-rail">
                    <FileCheck2 className="w-5 h-5" aria-hidden="true" />
                  </div>
                  <span className="font-headline text-headline-md text-on-nav-rail whitespace-nowrap">
                    LedgerLens
                  </span>
                </Link>
                <button
                  type="button"
                  onClick={() => setPersistedSidebarOpen(false)}
                  aria-expanded="true"
                  aria-label="Collapse sidebar"
                  title="Collapse sidebar"
                  className="hidden lg:flex w-8 h-8 shrink-0 rounded bg-nav-rail-active/70 text-nav-rail-muted hover:bg-nav-rail-active hover:text-on-nav-rail items-center justify-center cursor-pointer transition-colors duration-state-change"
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
                    'w-8 h-8 shrink-0 rounded flex items-center justify-center cursor-pointer transition-colors duration-state-change',
                    collapsedHovered
                      ? 'bg-nav-rail-active text-on-nav-rail ring-1 ring-nav-rail-muted/40'
                      : 'bg-primary-container text-on-nav-rail',
                  )}
                >
                  {collapsedHovered ? (
                    <PanelLeftOpen className="w-4 h-4" aria-hidden="true" />
                  ) : (
                    <FileCheck2 className="w-5 h-5" aria-hidden="true" />
                  )}
                </button>
                {collapsedHovered ? (
                  <span
                    role="tooltip"
                    className="pointer-events-none absolute left-12 top-1/2 -translate-y-1/2 z-50 px-gutter-sm py-gutter-xs rounded bg-inverse-surface text-inverse-on-surface font-label text-label-sm whitespace-nowrap shadow-sm border border-outline-variant/30"
                  >
                    Open sidebar
                  </span>
                ) : null}
              </div>
            )}

            {/* Mobile brand + close button */}
            {!sidebarOpen ? (
              <Link
                to="/"
                className="lg:hidden flex items-center gap-gutter-sm focus:outline-none min-w-0"
              >
                <div className="w-8 h-8 shrink-0 rounded bg-primary-container flex items-center justify-center text-on-nav-rail">
                  <FileCheck2 className="w-5 h-5" aria-hidden="true" />
                </div>
                <span className="font-headline text-headline-md text-on-nav-rail whitespace-nowrap">
                  LedgerLens
                </span>
              </Link>
            ) : null}
            <button
              type="button"
              onClick={() => setMobileMenuOpen(false)}
              aria-label="Close navigation menu"
              className="lg:hidden w-7 h-7 shrink-0 rounded bg-nav-rail-active text-nav-rail-muted hover:text-on-nav-rail flex items-center justify-center cursor-pointer"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>

          {/* Environment Badge */}
          <div className="px-1 flex items-center overflow-hidden">
            {provider.mode === 'mock' ? (
              <span
                title="DEMO DATA"
                className="inline-flex items-center justify-center px-gutter-xs py-0.5 rounded-sm bg-warning-container text-on-warning-container font-label text-label-sm whitespace-nowrap"
              >
                <span className="lg:hidden">DEMO DATA</span>
                <span className="hidden lg:inline">
                  {sidebarOpen ? 'DEMO DATA' : 'DEMO'}
                </span>
              </span>
            ) : (
              <span
                title="LIVE API"
                className="inline-flex items-center justify-center px-gutter-xs py-0.5 rounded-sm bg-success-container text-on-success-container font-label text-label-sm whitespace-nowrap"
              >
                <span className="lg:hidden">LIVE API</span>
                <span className="hidden lg:inline">
                  {sidebarOpen ? 'LIVE API' : 'API'}
                </span>
              </span>
            )}
          </div>

          {/* Primary Navigation */}
          <nav aria-label="Primary" className="flex flex-col gap-gutter-xs">
            {navItems.map((item) => {
              const Icon = item.icon
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  title={sidebarOpen ? undefined : item.label}
                  onClick={() => setMobileMenuOpen(false)}
                  className={({ isActive }) =>
                    cn(
                      'relative flex items-center justify-between gap-gutter-sm px-2.5 py-2 rounded transition-colors duration-state-change overflow-hidden',
                      isActive
                        ? 'bg-nav-rail-active text-on-nav-rail'
                        : 'text-nav-rail-muted hover:bg-nav-rail-active hover:text-on-nav-rail',
                    )
                  }
                >
                  <div className="flex items-center gap-gutter-sm min-w-0">
                    <Icon className="w-5 h-5 shrink-0" aria-hidden="true" />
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
                          'px-gutter-xs rounded-full font-label text-label-sm tabular-nums shrink-0',
                          item.badgeVariant === 'warning'
                            ? 'bg-warning-container text-on-warning-container'
                            : 'bg-nav-rail-active text-on-nav-rail',
                        )}
                      >
                        {item.badge}
                      </span>
                    ) : item.badgeVariant === 'warning' && item.badge > 0 ? (
                      <span
                        className="hidden lg:block absolute top-1.5 right-1.5 w-2 h-2 rounded-full bg-warning"
                        aria-hidden="true"
                      />
                    ) : null
                  ) : null}
                </NavLink>
              )
            })}
          </nav>
        </div>

        {/* Footer: Mode & Reset */}
        <div className="p-3 pt-gutter-md border-t border-nav-rail-active flex flex-col gap-gutter-sm overflow-hidden">
          <div
            className={cn(
              'flex items-center justify-between text-nav-rail-muted whitespace-nowrap transition-opacity duration-state-change',
              sidebarOpen
                ? 'opacity-100'
                : 'lg:opacity-0 lg:h-0 lg:overflow-hidden',
            )}
          >
            <span className="font-body text-body-sm">
              Provider: {provider.mode === 'mock' ? 'Mock Mode' : 'API Mode'}
            </span>
            <span className="font-mono text-mono-sm">v1.0-mvp</span>
          </div>
          <button
            type="button"
            onClick={() => void resetDemoData()}
            title={
              provider.mode === 'mock' ? 'Reset Demo Data' : 'Refresh Data'
            }
            aria-label={
              provider.mode === 'mock' ? 'Reset Demo Data' : 'Refresh Data'
            }
            className="w-full inline-flex items-center justify-center gap-gutter-xs px-2.5 py-gutter-xs rounded border border-nav-rail-muted/40 text-on-nav-rail hover:bg-nav-rail-active transition-colors duration-state-change cursor-pointer overflow-hidden"
          >
            <RotateCcw className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span
              className={cn(
                'font-label text-label-lg whitespace-nowrap transition-all duration-state-change',
                sidebarOpen
                  ? 'opacity-100 w-auto'
                  : 'lg:opacity-0 lg:w-0 lg:overflow-hidden',
              )}
            >
              {provider.mode === 'mock' ? 'Reset Demo Data' : 'Refresh Data'}
            </span>
          </button>
        </div>
      </aside>

      {/* Main Workspace Column */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Sticky 64px Top Bar */}
        <header className="h-16 bg-surface border-b border-outline-variant px-gutter-md lg:px-gutter-lg flex items-center justify-between gap-gutter-md sticky top-0 z-20">
          <div className="flex items-center gap-gutter-sm min-w-0">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Open navigation menu"
              className="lg:hidden inline-flex items-center justify-center w-9 h-9 rounded border border-outline-variant bg-surface text-on-surface-variant hover:bg-surface-container-low cursor-pointer"
            >
              <Menu className="w-4 h-4" aria-hidden="true" />
            </button>
            <div className="flex flex-col min-w-0">
              <nav
                aria-label="Breadcrumb"
                className="flex items-center gap-gutter-xs text-on-surface-variant"
              >
                <span className="font-body text-body-sm">LedgerLens</span>
                <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
                <span className="font-body text-body-sm text-on-surface truncate">
                  {breadcrumb}
                </span>
              </nav>
              <h1 className="font-headline text-headline-md text-on-surface truncate">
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
                className="w-full pl-9 pr-gutter-md py-gutter-xs rounded border border-outline-variant bg-background text-on-surface font-body text-body-sm placeholder:text-on-surface-variant focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary"
              />
            </div>

            {/* Notifications */}
            <button
              type="button"
              onClick={() => setNotifOpen(true)}
              aria-label={`Notifications (${unreadCount} unread)`}
              className="relative inline-flex items-center justify-center w-9 h-9 rounded border border-outline-variant bg-surface text-on-surface-variant hover:bg-surface-container-low transition-colors duration-state-change cursor-pointer"
            >
              <Bell className="w-4 h-4" aria-hidden="true" />
              {unreadCount > 0 ? (
                <span
                  className="absolute top-1.5 right-1.5 w-2 h-2 rounded-full bg-danger"
                  aria-hidden="true"
                />
              ) : null}
            </button>

            {/* User & Organisation Context */}
            <div className="flex items-center gap-gutter-sm pl-gutter-sm border-l border-outline-variant">
              <div className="w-8 h-8 rounded-full bg-primary text-on-primary flex items-center justify-center font-label text-label-lg">
                {initials}
              </div>
              <div className="hidden sm:flex flex-col">
                <span className="font-label text-label-lg text-on-surface">
                  {reviewerName}
                </span>
                <span className="font-body text-body-sm text-on-surface-variant">
                  {settings.organisationName}
                </span>
              </div>
            </div>
          </div>
        </header>

        {subBar ? (
          <div className="bg-surface border-b border-outline-variant">
            <div className="max-w-6xl w-full mx-auto px-gutter-md lg:px-gutter-lg py-gutter-sm flex flex-wrap items-center justify-between gap-gutter-md">
              {subBar}
            </div>
          </div>
        ) : null}

        <main className="flex-1 p-gutter-md lg:p-gutter-lg max-w-6xl w-full mx-auto flex flex-col gap-gutter-lg">
          {children}
        </main>
      </div>

      {/* Toast Notification */}
      {toastMessage ? (
        <div
          role="status"
          aria-live="polite"
          className="fixed bottom-6 right-6 z-50 bg-inverse-surface text-inverse-on-surface px-gutter-md py-gutter-sm rounded shadow-sm flex items-center gap-gutter-sm max-w-md"
        >
          <CheckCircle2
            className="w-4 h-4 text-success-container shrink-0"
            aria-hidden="true"
          />
          <span className="font-body text-body-sm">{toastMessage}</span>
        </div>
      ) : null}

      {/* Notifications Queue Native Modal Dialog */}
      <Dialog
        open={notifOpen}
        onClose={() => setNotifOpen(false)}
        labelledBy="notif-modal-title"
      >
        <div className="px-gutter-lg py-gutter-md bg-surface-container-low border-b border-outline-variant flex items-center justify-between gap-gutter-sm">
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

        <div className="p-gutter-lg flex flex-col gap-gutter-sm bg-background max-h-[70vh] overflow-y-auto">
          {notifications.length === 0 ? (
            <p className="font-body text-body-sm text-on-surface-variant text-center py-gutter-md">
              No active notifications.
            </p>
          ) : (
            notifications.map((n) => (
              <article
                key={n.id}
                className={cn(
                  'bg-surface border border-outline-variant rounded p-gutter-md flex items-start justify-between gap-gutter-md',
                  n.read && 'opacity-75',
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
