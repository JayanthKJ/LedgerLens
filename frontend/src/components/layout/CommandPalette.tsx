import * as React from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Command } from 'cmdk'
import { useTranslation } from 'react-i18next'
import {
  AlertTriangle,
  ArrowLeftRight,
  Bot,
  Clock,
  FileText,
  GitFork,
  Home,
  LayoutDashboard,
  Moon,
  Receipt,
  RotateCcw,
  ScrollText,
  Search,
  Settings,
  Sun,
  TrendingUp,
} from 'lucide-react'
import { useLedgerLens } from '@/hooks/useLedgerLens'
import { useUiStore } from '@/stores/uiStore'
import { formatMoney, humanizeDocumentType } from '@/utils/format'

export function CommandPalette() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { provider, settings, updateSettings, resetDemoData } = useLedgerLens()
  const open = useUiStore((s) => s.commandOpen)
  const setOpen = useUiStore((s) => s.setCommandOpen)

  React.useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setOpen(!useUiStore.getState().commandOpen)
      } else if (e.key === 'Escape' && useUiStore.getState().commandOpen) {
        e.preventDefault()
        setOpen(false)
      }
    }
    window.addEventListener('keydown', onKeyDown, true)
    return () => window.removeEventListener('keydown', onKeyDown, true)
  }, [setOpen])

  const { data: searchIndex } = useQuery({
    queryKey: ['command-palette-index', provider.mode],
    enabled: open,
    staleTime: 15_000,
    queryFn: async () => {
      const [docsRes, recsRes, discRes] = await Promise.all([
        provider.listDocuments({ limit: 30 }),
        provider.listRecords({ limit: 30 }),
        provider.listDiscrepancies({ status: 'open', limit: 15 }),
      ])
      return {
        documents: docsRes.documents,
        records: recsRes.records,
        discrepancies: discRes.discrepancies,
      }
    },
  })

  if (!open) return null

  const go = (route: string) => {
    setOpen(false)
    navigate(route)
  }

  return (
    <div
      className="fixed inset-0 z-[60] flex items-start justify-center pt-[12vh] px-4 bg-scrim/75 backdrop-blur-md"
      onClick={() => setOpen(false)}
      onKeyDownCapture={(e) => {
        if (e.key === 'Escape') {
          e.preventDefault()
          e.stopPropagation()
          setOpen(false)
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t('nav.quickJump')}
        className="w-full max-w-xl glass-surface hairline-gradient rounded-lg shadow-2xl overflow-hidden animate-[dialogIn_160ms_ease-out]"
        onClick={(e) => e.stopPropagation()}
      >
        <Command label={t('nav.quickJump')} className="w-full">
          <div className="flex items-center gap-2.5 px-4 py-3 border-b border-outline-variant bg-surface-container-low/80">
            <Search className="w-4 h-4 text-primary shrink-0" aria-hidden="true" />
            <Command.Input
              autoFocus
              placeholder={t('command.placeholder')}
              className="w-full bg-transparent text-sm text-on-surface placeholder:text-on-surface-variant focus:outline-none"
            />
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label={t('command.closeLabel')}
              className="inline-flex items-center px-1.5 py-0.5 rounded border border-outline-variant bg-surface text-[10px] font-mono text-on-surface-variant hover:text-on-surface hover:border-primary/40 cursor-pointer shrink-0"
            >
              ESC
            </button>
          </div>

          <Command.List className="max-h-[58vh] overflow-y-auto p-2 space-y-2">
            <Command.Empty className="py-8 text-center text-sm text-on-surface-variant">
              {t('command.noResults')}
            </Command.Empty>

            <Command.Group
              heading={t('command.navGroup')}
              className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1 [&_[cmdk-group-heading]]:font-mono [&_[cmdk-group-heading]]:text-[10px] [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-wider [&_[cmdk-group-heading]]:text-on-surface-variant"
            >
              {[
                { label: t('nav.overview'), to: '/dashboard', icon: LayoutDashboard },
                { label: t('nav.aiChatbot'), to: '/chat', icon: Bot },
                { label: t('nav.cashFlow'), to: '/forecasting', icon: TrendingUp },
                { label: t('nav.documents'), to: '/documents', icon: FileText },
                { label: t('nav.reconciliation'), to: '/reconciliation', icon: ArrowLeftRight },
                { label: t('nav.pendingVerification'), to: '/reconciliation?filter=pending_review', icon: Clock },
                { label: t('nav.transactions'), to: '/transactions', icon: Receipt },
                { label: t('nav.evidenceGraph'), to: '/relationships', icon: GitFork },
                { label: t('nav.reports'), to: '/reports', icon: ScrollText },
                { label: t('nav.discrepancies'), to: '/reports?view=discrepancies', icon: AlertTriangle },
                { label: t('nav.settings'), to: '/settings', icon: Settings },
                { label: t('nav.homeShowcase'), to: '/', icon: Home },
              ].map((item) => {
                const Icon = item.icon
                return (
                  <Command.Item
                    key={item.to}
                    value={item.label}
                    onSelect={() => go(item.to)}
                    className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm text-on-surface cursor-pointer aria-selected:bg-primary/15 aria-selected:text-primary"
                  >
                    <Icon className="w-4 h-4 shrink-0" aria-hidden="true" />
                    <span>{item.label}</span>
                  </Command.Item>
                )
              })}
            </Command.Group>

            {searchIndex?.documents.length ? (
              <Command.Group
                heading={t('command.docsGroup')}
                className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1 [&_[cmdk-group-heading]]:font-mono [&_[cmdk-group-heading]]:text-[10px] [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-wider [&_[cmdk-group-heading]]:text-on-surface-variant"
              >
                {searchIndex.documents.slice(0, 8).map((doc) => (
                  <Command.Item
                    key={doc.id}
                    value={`doc ${doc.file_name} ${doc.document_type} ${doc.record_number ?? ''}`}
                    onSelect={() => go(`/documents/${doc.id}/review`)}
                    className="flex items-center justify-between gap-3 px-3 py-2 rounded-lg text-sm text-on-surface cursor-pointer aria-selected:bg-primary/15 aria-selected:text-primary"
                  >
                    <span className="truncate font-mono text-xs">{doc.file_name}</span>
                    <span className="text-[11px] text-on-surface-variant shrink-0">
                      {humanizeDocumentType(doc.document_type)}
                    </span>
                  </Command.Item>
                ))}
              </Command.Group>
            ) : null}

            {searchIndex?.records.length ? (
              <Command.Group
                heading={t('command.recordsGroup')}
                className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1 [&_[cmdk-group-heading]]:font-mono [&_[cmdk-group-heading]]:text-[10px] [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-wider [&_[cmdk-group-heading]]:text-on-surface-variant"
              >
                {searchIndex.records.slice(0, 8).map((rec) => (
                  <Command.Item
                    key={rec.id}
                    value={`record ${rec.record_number ?? ''} ${rec.party_name ?? ''} ${rec.record_type}`}
                    onSelect={() => go(`/documents/${rec.document_id}/review`)}
                    className="flex items-center justify-between gap-3 px-3 py-2 rounded-lg text-sm text-on-surface cursor-pointer aria-selected:bg-primary/15 aria-selected:text-primary"
                  >
                    <div className="min-w-0">
                      <span className="font-mono text-xs">{rec.record_number ?? rec.id.slice(0, 10)}</span>
                      {rec.party_name ? (
                        <span className="ml-2 text-xs text-on-surface-variant truncate">
                          {rec.party_name}
                        </span>
                      ) : null}
                    </div>
                    <span className="font-mono text-xs text-on-surface-variant shrink-0 tabular-nums">
                      {rec.total_amount !== null
                        ? formatMoney(rec.total_amount, rec.currency)
                        : t('status.needs_review')}
                    </span>
                  </Command.Item>
                ))}
              </Command.Group>
            ) : null}

            {searchIndex?.discrepancies.length ? (
              <Command.Group
                heading={t('command.discrepanciesGroup')}
                className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1 [&_[cmdk-group-heading]]:font-mono [&_[cmdk-group-heading]]:text-[10px] [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-wider [&_[cmdk-group-heading]]:text-on-surface-variant"
              >
                {searchIndex.discrepancies.slice(0, 5).map((disc) => (
                  <Command.Item
                    key={disc.id}
                    value={`discrepancy ${disc.discrepancy_type} ${disc.description}`}
                    onSelect={() => go('/reports?view=discrepancies')}
                    className="flex items-center justify-between gap-3 px-3 py-2 rounded-lg text-sm text-on-surface cursor-pointer aria-selected:bg-primary/15 aria-selected:text-primary"
                  >
                    <span className="truncate text-xs">{disc.description}</span>
                    <span className="font-mono text-[10px] uppercase text-warning shrink-0">
                      {disc.severity}
                    </span>
                  </Command.Item>
                ))}
              </Command.Group>
            ) : null}

            <Command.Group
              heading={t('command.actionsGroup')}
              className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1 [&_[cmdk-group-heading]]:font-mono [&_[cmdk-group-heading]]:text-[10px] [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-wider [&_[cmdk-group-heading]]:text-on-surface-variant"
            >
              <Command.Item
                value="Toggle Light Dark Theme"
                onSelect={() => {
                  const nextTheme = settings.themeMode === 'dark' ? 'light' : 'dark'
                  updateSettings({ ...settings, themeMode: nextTheme })
                  setOpen(false)
                }}
                className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm text-on-surface cursor-pointer aria-selected:bg-primary/15 aria-selected:text-primary"
              >
                {settings.themeMode === 'dark' ? (
                  <Sun className="w-4 h-4 shrink-0" />
                ) : (
                  <Moon className="w-4 h-4 shrink-0" />
                )}
                <span>
                  {settings.themeMode === 'dark'
                    ? t('command.toggleThemeToLight')
                    : t('command.toggleThemeToDark')}
                </span>
              </Command.Item>
              <Command.Item
                value={provider.mode === 'mock' ? 'Reset Demo Data' : 'Refresh Workspace'}
                onSelect={() => {
                  setOpen(false)
                  void resetDemoData()
                }}
                className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm text-on-surface cursor-pointer aria-selected:bg-primary/15 aria-selected:text-primary"
              >
                <RotateCcw className="w-4 h-4 shrink-0" />
                <span>
                  {provider.mode === 'mock'
                    ? t('nav.resetDemoData')
                    : t('nav.refreshWorkspace')}
                </span>
              </Command.Item>
            </Command.Group>
          </Command.List>
        </Command>
      </div>
    </div>
  )
}
