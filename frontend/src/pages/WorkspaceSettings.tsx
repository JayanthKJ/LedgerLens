import * as React from 'react'
import { Check, RotateCcw, Save } from 'lucide-react'
import { AppShell } from '@/components/layout/AppShell'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input, Select } from '@/components/ui/input'
import { useLedgerLens } from '@/hooks/useLedgerLens'
import { useSceneTheme } from '@/hooks/useSceneTheme'
import type { DataMode, ThemeMode, WorkspaceSettings } from '@/types/ledgerlens'

export function WorkspaceSettingsPage() {
  const { settings, updateSettings, resetDemoData, showToast } = useLedgerLens()
  const { setSceneMode } = useSceneTheme()
  const [draft, setDraft] = React.useState<WorkspaceSettings>(settings)

  React.useEffect(() => {
    setSceneMode('settings')
  }, [setSceneMode])
  const [savedFlag, setSavedFlag] = React.useState(false)

  React.useEffect(() => {
    setDraft(settings)
  }, [settings])

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault()
    updateSettings(draft)
    setSavedFlag(true)
    showToast(
      `Workspace settings saved (Provider: ${draft.dataMode === 'api' ? 'Live FastAPI' : 'Mock Mode'}).`,
    )
    window.setTimeout(() => setSavedFlag(false), 1800)
  }

  return (
    <AppShell title="Workspace & Guardrail Settings" breadcrumb="Settings">
      <form
        onSubmit={handleSave}
        className="max-w-4xl w-full mx-auto flex flex-col gap-gutter-lg"
      >
        {/* Organisation Profile */}
        <Card className="p-gutter-lg flex flex-col gap-gutter-md">
          <div className="flex flex-wrap items-center justify-between gap-gutter-sm border-b border-outline-variant pb-gutter-sm">
            <div>
              <h2 className="font-title text-title-md text-on-surface">
                Organisation &amp; Account Perspective
              </h2>
              <p className="font-body text-body-sm text-on-surface-variant">
                Controls party normalization, default currency display, and
                appearance preferences.
              </p>
            </div>
            <Badge tone="info" className="font-mono">
              v1.0-mvp
            </Badge>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-gutter-md">
            <label className="flex flex-col gap-gutter-xs">
              <span className="font-label text-label-lg text-on-surface">
                Organisation Legal Name
              </span>
              <Input
                value={draft.organisationName}
                onChange={(e) =>
                  setDraft((p) => ({ ...p, organisationName: e.target.value }))
                }
              />
            </label>

            <label className="flex flex-col gap-gutter-xs">
              <span className="font-label text-label-lg text-on-surface">
                Synthetic Tax Identifier (Demo)
              </span>
              <Input
                value={draft.syntheticTaxId}
                onChange={(e) =>
                  setDraft((p) => ({ ...p, syntheticTaxId: e.target.value }))
                }
                className="font-mono text-mono-sm"
              />
            </label>

            <label className="flex flex-col gap-gutter-xs">
              <span className="font-label text-label-lg text-on-surface">
                Primary Reviewer Label
              </span>
              <Input
                value={draft.reviewerLabel}
                onChange={(e) =>
                  setDraft((p) => ({ ...p, reviewerLabel: e.target.value }))
                }
              />
            </label>

            <label className="flex flex-col gap-gutter-xs">
              <span className="font-label text-label-lg text-on-surface">
                Default Reporting Currency
              </span>
              <Select
                value={draft.defaultCurrency}
                onChange={(e) =>
                  setDraft((p) => ({
                    ...p,
                    defaultCurrency: e.target.value as 'INR' | 'USD',
                  }))
                }
                className="font-mono text-mono-sm"
              >
                <option value="INR">INR — Indian Rupee</option>
                <option value="USD">USD — US Dollar</option>
              </Select>
            </label>
          </div>
        </Card>

        {/* Data Provider & Appearance */}
        <Card className="p-gutter-lg flex flex-col gap-gutter-md">
          <div className="border-b border-outline-variant pb-gutter-sm">
            <h2 className="font-title text-title-md text-on-surface">
              Data Provider &amp; Display Preferences
            </h2>
            <p className="font-body text-body-sm text-on-surface-variant">
              Switch between deterministic Mock Mode and the FastAPI backend
              without reloading pages, or adjust theme mode.
            </p>
          </div>

          <div className="flex flex-col gap-gutter-sm">
            <div className="flex flex-wrap items-center justify-between gap-gutter-md py-gutter-xs border-b border-outline-variant">
              <div>
                <p className="font-label text-label-lg text-on-surface">
                  Active Data Provider
                </p>
                <p className="font-body text-body-sm text-on-surface-variant">
                  Defaults to VITE_DATA_MODE (
                  <code className="font-mono text-mono-sm">
                    {import.meta.env.VITE_DATA_MODE ?? 'mock'}
                  </code>
                  ). API base:{' '}
                  <code className="font-mono text-mono-sm">
                    {import.meta.env.VITE_API_BASE_URL ??
                      'http://localhost:8000/api/v1'}
                  </code>
                </p>
              </div>
              <Select
                aria-label="Active Data Provider"
                value={draft.dataMode}
                onChange={(e) =>
                  setDraft((p) => ({
                    ...p,
                    dataMode: e.target.value as DataMode,
                  }))
                }
              >
                <option value="mock">Mock Mode (Canonical LL-DEMO-001)</option>
                <option value="api">Live FastAPI Backend (/api/v1)</option>
              </Select>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-gutter-md py-gutter-xs border-b border-outline-variant">
              <div>
                <p className="font-label text-label-lg text-on-surface">
                  Theme Appearance
                </p>
                <p className="font-body text-body-sm text-on-surface-variant">
                  Midnight fintech dark theme (default) with optional light mode
                  or system preference.
                </p>
              </div>
              <Select
                aria-label="Theme Appearance"
                value={draft.themeMode}
                onChange={(e) =>
                  setDraft((p) => ({
                    ...p,
                    themeMode: e.target.value as ThemeMode,
                  }))
                }
              >
                <option value="dark">Midnight Fintech (Default)</option>
                <option value="light">Light</option>
                <option value="system">System Preference</option>
              </Select>
            </div>

            <label className="flex items-center justify-between gap-gutter-md py-gutter-xs border-b border-outline-variant cursor-pointer">
              <div>
                <p className="font-label text-label-lg text-on-surface">
                  Null Currency &amp; Unreadable Field Guard
                </p>
                <p className="font-body text-body-sm text-on-surface-variant">
                  Never guess missing currency or totals; route records with null
                  required fields to Needs Review.
                </p>
              </div>
              <input
                type="checkbox"
                checked={draft.nullCurrencyGuard}
                onChange={(e) =>
                  setDraft((p) => ({
                    ...p,
                    nullCurrencyGuard: e.target.checked,
                  }))
                }
                className="w-4 h-4 rounded border-outline text-primary focus:ring-primary"
              />
            </label>

            <label className="flex items-center justify-between gap-gutter-md py-gutter-xs cursor-pointer">
              <div>
                <p className="font-label text-label-lg text-on-surface">
                  SHA-256 Duplicate Upload Detection
                </p>
                <p className="font-body text-body-sm text-on-surface-variant">
                  Index file checksums on upload to prevent duplicate payment
                  rows from re-uploaded statements.
                </p>
              </div>
              <input
                type="checkbox"
                checked={draft.duplicateChecksumGuard}
                onChange={(e) =>
                  setDraft((p) => ({
                    ...p,
                    duplicateChecksumGuard: e.target.checked,
                  }))
                }
                className="w-4 h-4 rounded border-outline text-primary focus:ring-primary"
              />
            </label>
          </div>
        </Card>

        {/* Reconciliation Guardrails */}
        <Card className="p-gutter-lg flex flex-col gap-gutter-md">
          <div className="border-b border-outline-variant pb-gutter-sm">
            <h2 className="font-title text-title-md text-on-surface">
              Reconciliation &amp; Traceability Guardrails
            </h2>
            <p className="font-body text-body-sm text-on-surface-variant">
              Enforced server-side in PostgreSQL NUMERIC(14,2) transactional
              logic.
            </p>
          </div>

          <div className="flex flex-col gap-gutter-sm">
            <label className="flex items-center justify-between gap-gutter-md py-gutter-xs border-b border-outline-variant cursor-pointer">
              <div>
                <p className="font-label text-label-lg text-on-surface">
                  9-Guard Exact Reference Auto-Confirmation
                </p>
                <p className="font-body text-body-sm text-on-surface-variant">
                  Auto-confirm only when invoice number appears verbatim in bank
                  narration and all 9 allocation guards pass.
                </p>
              </div>
              <input
                type="checkbox"
                checked={draft.exactReferenceAutoConfirm}
                onChange={(e) =>
                  setDraft((p) => ({
                    ...p,
                    exactReferenceAutoConfirm: e.target.checked,
                  }))
                }
                className="w-4 h-4 rounded border-outline text-primary focus:ring-primary"
              />
            </label>

            <label className="flex items-center justify-between gap-gutter-md py-gutter-xs border-b border-outline-variant cursor-pointer">
              <div>
                <p className="font-label text-label-lg text-on-surface">
                  Enforce Allocation Ceiling
                </p>
                <p className="font-body text-body-sm text-on-surface-variant">
                  Block confirmed allocations exceeding payment amount or
                  invoice payable total.
                </p>
              </div>
              <input
                type="checkbox"
                checked={draft.enforceAllocationCeiling}
                onChange={(e) =>
                  setDraft((p) => ({
                    ...p,
                    enforceAllocationCeiling: e.target.checked,
                  }))
                }
                className="w-4 h-4 rounded border-outline text-primary focus:ring-primary"
              />
            </label>

            <div className="flex items-center justify-between gap-gutter-md py-gutter-xs">
              <div>
                <p className="font-label text-label-lg text-on-surface">
                  Indirect GRN-to-Invoice Traceability
                </p>
                <p className="font-body text-body-sm text-on-surface-variant">
                  Represent GRN and Invoice links strictly through their shared
                  Purchase Order (PO).
                </p>
              </div>
              <Badge tone="success">Schema Enforced</Badge>
            </div>
          </div>

          <div className="pt-gutter-sm flex justify-end">
            <Button type="submit">
              {savedFlag ? (
                <>
                  <Check className="w-4 h-4" aria-hidden="true" />
                  <span>Settings Saved</span>
                </>
              ) : (
                <>
                  <Save className="w-4 h-4" aria-hidden="true" />
                  <span>Save Workspace Settings</span>
                </>
              )}
            </Button>
          </div>
        </Card>

        {/* Workspace Reset */}
        <Card className="p-gutter-lg border-danger/40 flex flex-wrap items-center justify-between gap-gutter-md">
          <div>
            <h2 className="font-title text-title-md text-danger">
              Reset Demo Workspace
            </h2>
            <p className="font-body text-body-sm text-on-surface-variant">
              Restore canonical dataset (PO-2026-041, GRN-2026-088, INV-1042, and
              BANK-STATEMENT-2026-12.pdf) and clear verification events.
            </p>
          </div>
          <Button variant="danger" onClick={() => void resetDemoData()}>
            <RotateCcw className="w-4 h-4" aria-hidden="true" />
            <span>Reset Demo Dataset</span>
          </Button>
        </Card>
      </form>
    </AppShell>
  )
}
