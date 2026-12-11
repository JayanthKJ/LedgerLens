import * as React from 'react'
import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useLocation,
} from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Toaster } from 'sonner'
import { LoadingState } from '@/components/common/StateMessage'
import { TooltipProvider } from '@/components/ui/tooltip'
import { LedgerLensProvider, useLedgerLens } from '@/hooks/useLedgerLens'
import { SceneThemeProvider } from '@/hooks/useSceneTheme'
import { LandingPage } from '@/pages/LandingPage'

const LoginPage = React.lazy(() =>
  import('@/pages/LoginPage').then((m) => ({ default: m.LoginPage })),
)
const OverviewDashboard = React.lazy(() =>
  import('@/pages/OverviewDashboard').then((m) => ({
    default: m.OverviewDashboard,
  })),
)
const DocumentManagement = React.lazy(() =>
  import('@/pages/DocumentManagement').then((m) => ({
    default: m.DocumentManagement,
  })),
)
const ExtractionReview = React.lazy(() =>
  import('@/pages/ExtractionReview').then((m) => ({
    default: m.ExtractionReview,
  })),
)
const ReconciliationWorkspace = React.lazy(() =>
  import('@/pages/ReconciliationWorkspace').then((m) => ({
    default: m.ReconciliationWorkspace,
  })),
)
const ReportsAuditTrail = React.lazy(() =>
  import('@/pages/ReportsAuditTrail').then((m) => ({
    default: m.ReportsAuditTrail,
  })),
)
const CashInflowForecasting = React.lazy(() =>
  import('@/pages/CashInflowForecasting').then((m) => ({
    default: m.CashInflowForecasting,
  })),
)
const AiChatbotPage = React.lazy(() =>
  import('@/pages/AiChatbotPage').then((m) => ({
    default: m.AiChatbotPage,
  })),
)
const WorkspaceSettingsPage = React.lazy(() =>
  import('@/pages/WorkspaceSettings').then((m) => ({
    default: m.WorkspaceSettingsPage,
  })),
)
const BankTransactions = React.lazy(() =>
  import('@/pages/BankTransactions').then((m) => ({
    default: m.BankTransactions,
  })),
)

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: 1,
      staleTime: 10_000,
    },
  },
})

const LedgerCanvas3D = React.lazy(() =>
  import('@/components/three/LedgerCanvas3D').then((m) => ({
    default: m.LedgerCanvas3D,
  })),
)

const RelationshipExplorer = React.lazy(() =>
  import('@/pages/RelationshipExplorer').then((m) => ({
    default: m.RelationshipExplorer,
  })),
)

function RequireSellerSession({ children }: { children: React.ReactNode }) {
  const { sellerSession } = useLedgerLens()
  const location = useLocation()
  if (!sellerSession) {
    return <Navigate to="/login" state={{ from: location }} replace />
  }
  return <>{children}</>
}

function useResolvedTheme(): 'light' | 'dark' {
  const { settings } = useLedgerLens()
  const [sysDark, setSysDark] = React.useState(() =>
    typeof window !== 'undefined'
      ? window.matchMedia('(prefers-color-scheme: dark)').matches
      : true,
  )

  React.useEffect(() => {
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    const onChange = () => setSysDark(mq.matches)
    mq.addEventListener('change', onChange)
    return () => mq.removeEventListener('change', onChange)
  }, [])

  if (settings.themeMode === 'dark') return 'dark'
  if (settings.themeMode === 'light') return 'light'
  return sysDark ? 'dark' : 'light'
}

function ThemedToaster() {
  const resolvedTheme = useResolvedTheme()
  return (
    <Toaster
      theme={resolvedTheme}
      position="bottom-right"
      richColors
      closeButton
      toastOptions={{
        className:
          'glass-surface border border-cyan-500/25 font-body text-body-sm',
      }}
    />
  )
}

function AppSuspenseFallback() {
  const { t } = useTranslation()
  return <LoadingState compact label={t('loading.workspace')} />
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider delayDuration={200}>
        <SceneThemeProvider>
          <LedgerLensProvider>
            <BrowserRouter>
              {/* Single persistent shared 3D canvas across Home, Login, and Seller Workspace */}
              <React.Suspense fallback={null}>
                <LedgerCanvas3D />
              </React.Suspense>

              <div className="relative z-10 min-h-screen w-full">
                <React.Suspense fallback={<AppSuspenseFallback />}>
                  <Routes>
                    <Route path="/" element={<LandingPage />} />
                    <Route path="/login" element={<LoginPage />} />
                    <Route
                      path="/dashboard"
                      element={
                        <RequireSellerSession>
                          <OverviewDashboard />
                        </RequireSellerSession>
                      }
                    />
                    <Route
                      path="/documents"
                      element={
                        <RequireSellerSession>
                          <DocumentManagement />
                        </RequireSellerSession>
                      }
                    />
                    <Route
                      path="/documents/review"
                      element={
                        <RequireSellerSession>
                          <ExtractionReview />
                        </RequireSellerSession>
                      }
                    />
                    <Route
                      path="/documents/:documentId/review"
                      element={
                        <RequireSellerSession>
                          <ExtractionReview />
                        </RequireSellerSession>
                      }
                    />
                    <Route
                      path="/reconciliation"
                      element={
                        <RequireSellerSession>
                          <ReconciliationWorkspace />
                        </RequireSellerSession>
                      }
                    />
                    <Route
                      path="/transactions"
                      element={
                        <RequireSellerSession>
                          <BankTransactions />
                        </RequireSellerSession>
                      }
                    />
                    <Route
                      path="/relationships"
                      element={
                        <RequireSellerSession>
                          <RelationshipExplorer />
                        </RequireSellerSession>
                      }
                    />
                    <Route
                      path="/reports"
                      element={
                        <RequireSellerSession>
                          <ReportsAuditTrail />
                        </RequireSellerSession>
                      }
                    />
                    <Route
                      path="/forecasting"
                      element={
                        <RequireSellerSession>
                          <CashInflowForecasting />
                        </RequireSellerSession>
                      }
                    />
                    <Route
                      path="/chat"
                      element={
                        <RequireSellerSession>
                          <AiChatbotPage />
                        </RequireSellerSession>
                      }
                    />
                    <Route
                      path="/settings"
                      element={
                        <RequireSellerSession>
                          <WorkspaceSettingsPage />
                        </RequireSellerSession>
                      }
                    />
                    <Route path="*" element={<Navigate to="/" replace />} />
                  </Routes>
                </React.Suspense>
              </div>
              <ThemedToaster />
            </BrowserRouter>
          </LedgerLensProvider>
        </SceneThemeProvider>
      </TooltipProvider>
    </QueryClientProvider>
  )
}

export default App
