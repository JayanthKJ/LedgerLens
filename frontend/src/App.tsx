import * as React from 'react'
import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useLocation,
} from 'react-router-dom'
import { LoadingState } from '@/components/common/StateMessage'
import { LedgerLensProvider, useLedgerLens } from '@/hooks/useLedgerLens'
import { SceneThemeProvider } from '@/hooks/useSceneTheme'
import { BankTransactions } from '@/pages/BankTransactions'
import { DocumentManagement } from '@/pages/DocumentManagement'
import { ExtractionReview } from '@/pages/ExtractionReview'
import { LandingPage } from '@/pages/LandingPage'
import { LoginPage } from '@/pages/LoginPage'
import { OverviewDashboard } from '@/pages/OverviewDashboard'
import { ReconciliationWorkspace } from '@/pages/ReconciliationWorkspace'
import { ReportsAuditTrail } from '@/pages/ReportsAuditTrail'
import { WorkspaceSettingsPage } from '@/pages/WorkspaceSettings'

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

export function App() {
  return (
    <SceneThemeProvider>
      <LedgerLensProvider>
        <BrowserRouter>
          {/* Single persistent shared 3D canvas across Home, Login, and Seller Workspace */}
          <React.Suspense fallback={null}>
            <LedgerCanvas3D />
          </React.Suspense>

          <div className="relative z-10 min-h-screen">
            <React.Suspense
              fallback={<LoadingState compact label="Loading workspace..." />}
            >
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
        </BrowserRouter>
      </LedgerLensProvider>
    </SceneThemeProvider>
  )
}

export default App
