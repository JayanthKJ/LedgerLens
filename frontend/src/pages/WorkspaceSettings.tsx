import * as React from 'react'
import { Check, RotateCcw, Save } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { AppShell } from '@/components/layout/AppShell'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input, Select } from '@/components/ui/input'
import { useLedgerLens } from '@/hooks/useLedgerLens'
import { useSceneTheme } from '@/hooks/useSceneTheme'
import {
  normalizeLanguage,
  setAppLanguage,
  SUPPORTED_LANGUAGES,
  type AppLanguage,
} from '@/i18n'
import type { DataMode, ThemeMode, WorkspaceSettings } from '@/types/ledgerlens'

export function WorkspaceSettingsPage() {
  const { t, i18n } = useTranslation()
  const { settings, updateSettings, resetDemoData, showToast } = useLedgerLens()
  const { setSceneMode } = useSceneTheme()
  const [draft, setDraft] = React.useState<WorkspaceSettings>(settings)
  const [savedFlag, setSavedFlag] = React.useState(false)

  React.useEffect(() => {
    setSceneMode('settings')
  }, [setSceneMode])

  React.useEffect(() => {
    setDraft(settings)
  }, [settings])

  const currentLang = normalizeLanguage(i18n.language)

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault()
    updateSettings(draft)
    setSavedFlag(true)
    showToast(t('settings.savedToast'))
    window.setTimeout(() => setSavedFlag(false), 1800)
  }

  return (
    <AppShell title={t('settings.title')} breadcrumb={t('settings.breadcrumb')}>
      <form
        onSubmit={handleSave}
        className="max-w-4xl w-full mx-auto flex flex-col gap-gutter-lg"
      >
        {/* Organisation Profile */}
        <Card hairline className="p-gutter-lg flex flex-col gap-gutter-md">
          <div className="flex flex-wrap items-center justify-between gap-gutter-sm border-b border-outline-variant pb-gutter-sm">
            <div>
              <h2 className="type-section-heading text-on-surface">
                {t('settings.orgProfile')}
              </h2>
              <p className="font-body text-body-sm text-on-surface-variant">
                {t('settings.orgProfileSub')}
              </p>
            </div>
            <Badge tone="info" className="font-mono">
              v1.0-mvp
            </Badge>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-gutter-md">
            <label className="flex flex-col gap-gutter-xs">
              <span className="font-label text-label-lg text-on-surface">
                {t('settings.orgName')}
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
                {t('settings.taxId')}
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
                {t('settings.reviewerLabel')}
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
                {t('settings.reportingCurrency')}
              </span>
              <Select
                value={draft.defaultCurrency}
                onChange={(e) =>
                  setDraft((p) => ({
                    ...p,
                    defaultCurrency: e.target.value as 'INR',
                  }))
                }
                className="font-mono text-mono-sm"
              >
                <option value="INR">INR — Indian Rupee</option>
              </Select>
            </label>
          </div>
        </Card>

        {/* Data Provider, Theme & Language */}
        <Card className="p-gutter-lg flex flex-col gap-gutter-md">
          <div className="border-b border-outline-variant pb-gutter-sm">
            <h2 className="type-section-heading text-on-surface">
              {t('settings.preferencesTitle')}
            </h2>
            <p className="font-body text-body-sm text-on-surface-variant">
              {t('settings.preferencesSub')}
            </p>
          </div>

          <div className="flex flex-col gap-gutter-sm">
            <div className="flex flex-wrap items-center justify-between gap-gutter-md py-gutter-xs border-b border-outline-variant">
              <div className="min-w-0">
                <p className="font-label text-label-lg text-on-surface">
                  {t('settings.languageLabel')}
                </p>
              </div>
              <Select
                aria-label={t('settings.languageLabel')}
                value={currentLang}
                onChange={(e) => setAppLanguage(e.target.value as AppLanguage)}
              >
                {SUPPORTED_LANGUAGES.map((lang) => (
                  <option key={lang.code} value={lang.code}>
                    {lang.nativeLabel} ({lang.englishLabel})
                  </option>
                ))}
              </Select>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-gutter-md py-gutter-xs border-b border-outline-variant">
              <div className="min-w-0">
                <p className="font-label text-label-lg text-on-surface">
                  {t('settings.themeLabel')}
                </p>
              </div>
              <Select
                aria-label={t('settings.themeLabel')}
                value={draft.themeMode}
                onChange={(e) => {
                  const nextMode = e.target.value as ThemeMode
                  const updated = { ...draft, themeMode: nextMode }
                  setDraft(updated)
                  updateSettings(updated)
                }}
              >
                <option value="system">{t('settings.themeSystem')}</option>
                <option value="dark">{t('settings.themeDark')}</option>
                <option value="light">{t('settings.themeLight')}</option>
              </Select>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-gutter-md py-gutter-xs border-b border-outline-variant">
              <div className="min-w-0">
                <p className="font-label text-label-lg text-on-surface">
                  {t('settings.dataProvider')}
                </p>
                <p className="font-mono text-xs text-on-surface-variant mt-0.5 break-all">
                  {import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000/api/v1'}
                </p>
              </div>
              <Select
                aria-label={t('settings.dataProvider')}
                value={draft.dataMode}
                onChange={(e) =>
                  setDraft((p) => ({
                    ...p,
                    dataMode: e.target.value as DataMode,
                  }))
                }
              >
                <option value="mock">{t('settings.mockMode')}</option>
                <option value="api">{t('settings.liveApiMode')}</option>
              </Select>
            </div>

            <label className="flex items-center justify-between gap-gutter-md py-gutter-xs border-b border-outline-variant cursor-pointer min-h-[44px]">
              <p className="font-label text-label-lg text-on-surface">
                Null Currency &amp; Unreadable Field Guard
              </p>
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

            <label className="flex items-center justify-between gap-gutter-md py-gutter-xs cursor-pointer min-h-[44px]">
              <p className="font-label text-label-lg text-on-surface">
                SHA-256 Duplicate Upload Detection
              </p>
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

        {/* Integrity Guardrails */}
        <Card className="p-gutter-lg flex flex-col gap-gutter-md">
          <div className="border-b border-outline-variant pb-gutter-sm">
            <h2 className="type-section-heading text-on-surface">
              {t('settings.guardrailsTitle')}
            </h2>
          </div>

          <div className="flex flex-col gap-gutter-sm">
            <label className="flex items-center justify-between gap-gutter-md py-gutter-xs border-b border-outline-variant cursor-pointer min-h-[44px]">
              <p className="font-label text-label-lg text-on-surface">
                9-Guard Exact Reference Auto-Confirmation
              </p>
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

            <label className="flex items-center justify-between gap-gutter-md py-gutter-xs border-b border-outline-variant cursor-pointer min-h-[44px]">
              <p className="font-label text-label-lg text-on-surface">
                Enforce Allocation Ceiling
              </p>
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
              <p className="font-label text-label-lg text-on-surface">
                Indirect GRN-to-Invoice Traceability (via PO)
              </p>
              <Badge tone="success">{t('common.active')}</Badge>
            </div>
          </div>

          <div className="pt-gutter-sm flex justify-end">
            <Button type="submit">
              {savedFlag ? (
                <>
                  <Check className="w-4 h-4" aria-hidden="true" />
                  <span>{t('settings.savedToast')}</span>
                </>
              ) : (
                <>
                  <Save className="w-4 h-4" aria-hidden="true" />
                  <span>{t('settings.saveSettings')}</span>
                </>
              )}
            </Button>
          </div>
        </Card>

        {/* Workspace Reset */}
        <Card className="p-gutter-lg border-danger/40 flex flex-wrap items-center justify-between gap-gutter-md">
          <div>
            <h2 className="type-section-heading text-danger">
              {t('nav.resetDemoData')}
            </h2>
            <p className="font-body text-body-sm text-on-surface-variant">
              PO-2026-041, GRN-2026-088, INV-1042, BANK-STATEMENT-2026-12.pdf
            </p>
          </div>
          <Button type="button" variant="danger" onClick={() => void resetDemoData()}>
            <RotateCcw className="w-4 h-4" aria-hidden="true" />
            <span>{t('nav.resetDemoData')}</span>
          </Button>
        </Card>
      </form>
    </AppShell>
  )
}
