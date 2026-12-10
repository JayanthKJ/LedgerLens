import * as React from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { LoadingState } from '@/components/common/StateMessage'
import { LedgerLensProvider } from '@/hooks/useLedgerLens'
import { BankTransactions } from '@/pages/BankTransactions'
import { DocumentManagement } from '@/pages/DocumentManagement'
import { ExtractionReview } from '@/pages/ExtractionReview'
import { OverviewDashboard } from '@/pages/OverviewDashboard'
import { ReconciliationWorkspace } from '@/pages/ReconciliationWorkspace'
import { ReportsAuditTrail } from '@/pages/ReportsAuditTrail'
import { WorkspaceSettingsPage } from '@/pages/WorkspaceSettings'

const RelationshipExplorer = React.lazy(() =>
  import('@/pages/RelationshipExplorer').then((m) => ({
    default: m.RelationshipExplorer,
  })),
)

export function App() {
  return (
    <LedgerLensProvider>
      <BrowserRouter>
        <React.Suspense fallback={<LoadingState label="Loading workspace..." />}>
          <Routes>
            <Route path="/" element={<OverviewDashboard />} />
            <Route path="/documents" element={<DocumentManagement />} />
            <Route path="/documents/review" element={<ExtractionReview />} />
            <Route
              path="/documents/:documentId/review"
              element={<ExtractionReview />}
            />
            <Route
              path="/reconciliation"
              element={<ReconciliationWorkspace />}
            />
            <Route path="/transactions" element={<BankTransactions />} />
            <Route path="/relationships" element={<RelationshipExplorer />} />
            <Route path="/reports" element={<ReportsAuditTrail />} />
            <Route path="/settings" element={<WorkspaceSettingsPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </React.Suspense>
      </BrowserRouter>
    </LedgerLensProvider>
  )
}

export default App
