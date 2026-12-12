import * as React from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import i18n from '@/i18n'
import {
  getActiveDataProvider,
  type LedgerLensDataProvider,
} from '@/services'
import {
  clearAuthToken,
  hasValidStoredAuthToken,
} from '@/services/authToken'
import {
  applyThemeMode,
  loadWorkspaceSettings,
  saveWorkspaceSettings,
} from '@/services/settingsStore'
import type {
  NotificationItem,
  WorkspaceSettings,
} from '@/types/ledgerlens'

export interface SellerSession {
  username: string
  role: 'seller'
  signedInAt: string
}

const SESSION_KEY = 'ledgerlens_seller_session_v1'

function loadSellerSession(): SellerSession | null {
  try {
    const raw = sessionStorage.getItem(SESSION_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<SellerSession>
    if (parsed.role === 'seller' && parsed.username) {
      const settings = loadWorkspaceSettings()
      if (settings.dataMode === 'api' && !hasValidStoredAuthToken()) {
        sessionStorage.removeItem(SESSION_KEY)
        clearAuthToken()
        return null
      }
      return {
        username: parsed.username,
        role: 'seller',
        signedInAt: parsed.signedInAt ?? new Date().toISOString(),
      }
    }
    return null
  } catch {
    return null
  }
}

interface AppContextValue {
  provider: LedgerLensDataProvider
  settings: WorkspaceSettings
  updateSettings: (next: WorkspaceSettings) => void
  sellerSession: SellerSession | null
  signInSeller: (username: string) => void
  signOutSeller: () => void
  documentCount: number
  pendingMatchCount: number
  notifications: NotificationItem[]
  unreadCount: number
  refreshBadges: () => Promise<void>
  markAllRead: () => Promise<void>
  resetDemoData: () => Promise<void>
  toastMessage: string | null
  showToast: (msg: string, tone?: 'success' | 'info' | 'error') => void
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
  const queryClient = useQueryClient()
  const [settings, setSettings] = React.useState<WorkspaceSettings>(() =>
    loadWorkspaceSettings(),
  )
  const [provider, setProvider] = React.useState<LedgerLensDataProvider>(() =>
    getActiveDataProvider(),
  )
  const [sellerSession, setSellerSession] = React.useState<SellerSession | null>(
    () => loadSellerSession(),
  )
  const [documentCount, setDocumentCount] = React.useState(0)
  const [pendingMatchCount, setPendingMatchCount] = React.useState(0)
  const [notifications, setNotifications] = React.useState<NotificationItem[]>([])
  const [toastMessage, setToastMessage] = React.useState<string | null>(null)
  const [globalSearch, setGlobalSearch] = React.useState('')
  const [revision, setRevision] = React.useState(0)

  const toastTimerRef = React.useRef<number | null>(null)

  const showToast = React.useCallback(
    (msg: string, tone: 'success' | 'info' | 'error' = 'success') => {
      setToastMessage(msg)
      if (tone === 'error') {
        toast.error(msg)
      } else if (tone === 'info') {
        toast.info(msg)
      } else {
        toast.success(msg)
      }
      if (toastTimerRef.current) {
        window.clearTimeout(toastTimerRef.current)
      }
      toastTimerRef.current = window.setTimeout(() => {
        setToastMessage(null)
      }, 3400)
    },
    [],
  )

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
    if (!sellerSession) return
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
  }, [provider, sellerSession])

  React.useEffect(() => {
    void refreshBadges()
  }, [refreshBadges, revision])

  const updateSettings = React.useCallback(
    (next: WorkspaceSettings) => {
      saveWorkspaceSettings(next)
      setSettings(next)
      setProvider(getActiveDataProvider())
      if (next.dataMode === 'api' && sellerSession && !hasValidStoredAuthToken()) {
        try {
          sessionStorage.removeItem(SESSION_KEY)
        } catch {
          // ignore storage errors
        }
        clearAuthToken()
        setSellerSession(null)
      }
      setRevision((r) => r + 1)
      void queryClient.invalidateQueries()
    },
    [queryClient, sellerSession],
  )

  const signInSeller = React.useCallback(
    (username: string) => {
      const cleanName = username.trim()
      const session: SellerSession = {
        username: cleanName,
        role: 'seller',
        signedInAt: new Date().toISOString(),
      }
      try {
        sessionStorage.setItem(SESSION_KEY, JSON.stringify(session))
      } catch {
        // ignore storage errors
      }
      setSellerSession(session)
      const nextSettings: WorkspaceSettings = {
        ...settings,
        reviewerLabel: `${cleanName} (Seller Ops)`,
      }
      saveWorkspaceSettings(nextSettings)
      setSettings(nextSettings)
      setRevision((r) => r + 1)
      void queryClient.invalidateQueries()
    },
    [settings, queryClient],
  )

  const signOutSeller = React.useCallback(() => {
    clearAuthToken()
    try {
      sessionStorage.removeItem(SESSION_KEY)
    } catch {
      // ignore storage errors
    }
    setSellerSession(null)
    setDocumentCount(0)
    setPendingMatchCount(0)
    setNotifications([])
    queryClient.clear()
  }, [queryClient])

  const markAllRead = React.useCallback(async () => {
    await provider.markAllNotificationsRead()
    setNotifications((prev) => prev.map((n) => ({ ...n, read: true })))
    showToast(i18n.t('toasts.notificationsRead'), 'info')
  }, [provider, showToast])

  const resetDemoData = React.useCallback(async () => {
    await provider.resetDemoData()
    setRevision((r) => r + 1)
    await queryClient.invalidateQueries()
    showToast(
      provider.mode === 'mock'
        ? i18n.t('toasts.workspaceRefreshed')
        : i18n.t('toasts.workspaceRefreshed'),
    )
  }, [provider, queryClient, showToast])

  const unreadCount = React.useMemo(
    () => notifications.filter((n) => !n.read).length,
    [notifications],
  )

  const value = React.useMemo<AppContextValue>(
    () => ({
      provider,
      settings,
      updateSettings,
      sellerSession,
      signInSeller,
      signOutSeller,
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
      sellerSession,
      signInSeller,
      signOutSeller,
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
