import * as React from 'react'
import {
  getActiveDataProvider,
  type LedgerLensDataProvider,
} from '@/services'
import {
  applyThemeMode,
  loadWorkspaceSettings,
  saveWorkspaceSettings,
} from '@/services/settingsStore'
import type {
  NotificationItem,
  WorkspaceSettings,
} from '@/types/ledgerlens'

interface AppContextValue {
  provider: LedgerLensDataProvider
  settings: WorkspaceSettings
  updateSettings: (next: WorkspaceSettings) => void
  documentCount: number
  pendingMatchCount: number
  notifications: NotificationItem[]
  unreadCount: number
  refreshBadges: () => Promise<void>
  markAllRead: () => Promise<void>
  resetDemoData: () => Promise<void>
  toastMessage: string | null
  showToast: (msg: string) => void
  globalSearch: string
  setGlobalSearch: (q: string) => void
  revision: number
}

const AppContext = React.createContext<AppContextValue | null>(null)

export function LedgerLensProvider({
  children,
}: {
  children: React.ReactNode
}) {
  const [settings, setSettings] = React.useState<WorkspaceSettings>(() =>
    loadWorkspaceSettings(),
  )
  const [provider, setProvider] = React.useState<LedgerLensDataProvider>(() =>
    getActiveDataProvider(),
  )
  const [documentCount, setDocumentCount] = React.useState(0)
  const [pendingMatchCount, setPendingMatchCount] = React.useState(0)
  const [notifications, setNotifications] = React.useState<NotificationItem[]>([])
  const [toastMessage, setToastMessage] = React.useState<string | null>(null)
  const [globalSearch, setGlobalSearch] = React.useState('')
  const [revision, setRevision] = React.useState(0)

  const toastTimerRef = React.useRef<number | null>(null)

  const showToast = React.useCallback((msg: string) => {
    setToastMessage(msg)
    if (toastTimerRef.current) {
      window.clearTimeout(toastTimerRef.current)
    }
    toastTimerRef.current = window.setTimeout(() => {
      setToastMessage(null)
    }, 3400)
  }, [])

  React.useEffect(() => {
    applyThemeMode(settings.themeMode)
  }, [settings.themeMode])

  React.useEffect(() => {
    if (settings.themeMode !== 'system') return
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    const onChange = () => applyThemeMode('system')
    mq.addEventListener('change', onChange)
    return () => mq.removeEventListener('change', onChange)
  }, [settings.themeMode])

  const refreshBadges = React.useCallback(async () => {
    try {
      const [docs, matches, notifs] = await Promise.all([
        provider.listDocuments({ limit: 100 }),
        provider.listPaymentMatches({ status: 'pending_review', limit: 100 }),
        provider.getNotifications(),
      ])
      setDocumentCount(docs.total)
      setPendingMatchCount(matches.total)
      setNotifications(notifs)
    } catch {
      // Pages surface API connectivity errors individually
    }
  }, [provider])

  React.useEffect(() => {
    void refreshBadges()
  }, [refreshBadges, revision])

  const updateSettings = React.useCallback(
    (next: WorkspaceSettings) => {
      saveWorkspaceSettings(next)
      setSettings(next)
      setProvider(getActiveDataProvider())
      setRevision((r) => r + 1)
    },
    [],
  )

  const markAllRead = React.useCallback(async () => {
    await provider.markAllNotificationsRead()
    setNotifications((prev) => prev.map((n) => ({ ...n, read: true })))
  }, [provider])

  const resetDemoData = React.useCallback(async () => {
    await provider.resetDemoData()
    setRevision((r) => r + 1)
    showToast(
      provider.mode === 'mock'
        ? 'Demo dataset reset to canonical baseline (INV-1042: INR 70,000.00 confirmed outstanding).'
        : 'Live API state refreshed from backend.',
    )
  }, [provider, showToast])

  const unreadCount = React.useMemo(
    () => notifications.filter((n) => !n.read).length,
    [notifications],
  )

  const value = React.useMemo<AppContextValue>(
    () => ({
      provider,
      settings,
      updateSettings,
      documentCount,
      pendingMatchCount,
      notifications,
      unreadCount,
      refreshBadges,
      markAllRead,
      resetDemoData,
      toastMessage,
      showToast,
      globalSearch,
      setGlobalSearch,
      revision,
    }),
    [
      provider,
      settings,
      updateSettings,
      documentCount,
      pendingMatchCount,
      notifications,
      unreadCount,
      refreshBadges,
      markAllRead,
      resetDemoData,
      toastMessage,
      showToast,
      globalSearch,
      revision,
    ],
  )

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>
}

export function useLedgerLens(): AppContextValue {
  const ctx = React.useContext(AppContext)
  if (!ctx) {
    throw new Error('useLedgerLens must be used inside LedgerLensProvider')
  }
  return ctx
}
