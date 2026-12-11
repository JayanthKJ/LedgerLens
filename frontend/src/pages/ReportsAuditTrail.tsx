import * as React from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { AlertTriangle, CheckCircle2, FileDown, Info, Receipt, TableProperties, Wallet } from 'lucide-react'
import { Stat } from '@/components/ui/stat'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { StatusBadge } from '@/components/common/StatusBadge'
import { ErrorState, LoadingState } from '@/components/common/StateMessage'
import { AppShell } from '@/components/layout/AppShell'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  TableWrapper,
} from '@/components/ui/table'
import { useLedgerLens } from '@/hooks/useLedgerLens'
import { useSceneTheme } from '@/hooks/useSceneTheme'
import type {
  AuditTrailEntry,
  DashboardSummaryResponse,
  DiscrepancyListItem,
  InvoiceReconciliationResponse,
  RecordListItem,
  TransactionTimelineResponse,
} from '@/types/ledgerlens'
import { formatDateIso, formatMoney } from '@/utils/format'

export function ReportsAuditTrail() {
  const { provider, revision, showToast } = useLedgerLens()
  const { setSceneMode } = useSceneTheme()
  const [searchParams] = useSearchParams()

  const [loading, setLoading] = React.useState(true)
  const [error, setError] = React.useState<string | null>(null)
  const [banner, setBanner] = React.useState<string | null>(null)
  const [downloading, setDownloading] = React.useState(false)

  const [fromDate, setFromDate] = React.useState('2026-11-25')
  const [toDate, setToDate] = React.useState('2026-12-09')
  const [activeTab, setActiveTab] = React.useState<
    'summary' | 'timeline' | 'audit'
  >('summary')

  const [summary, setSummary] = React.useState<DashboardSummaryResponse | null>(
    null,
  )
  const [discrepancies, setDiscrepancies] = React.useState<
    DiscrepancyListItem[]
  >([])
  const [focalInvoice, setFocalInvoice] =
    React.useState<InvoiceReconciliationResponse | null>(null)
  const [timeline, setTimeline] =
    React.useState<TransactionTimelineResponse | null>(null)
  const [auditTrail, setAuditTrail] = React.useState<AuditTrailEntry[]>([])
  const [invoiceRecord, setInvoiceRecord] =
    React.useState<RecordListItem | null>(null)

  const loadData = React.useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [sumRes, discRes, recsRes, auditRes] = await Promise.all([
        provider.getDashboardSummary('INR'),
        provider.listDiscrepancies({ limit: 100 }),
        provider.listRecords({ record_type: 'invoice', limit: 20 }),
        provider.getAuditTrail(),
      ])
      setSummary(sumRes)
      setDiscrepancies(discRes.discrepancies)
      setAuditTrail(auditRes)

      const inv =
        recsRes.records.find(
          (r) =>
            r.record_type === 'invoice' &&
            (r.currency ?? '').trim().toUpperCase() === 'INR',
        ) ??
        recsRes.records[0] ??
        null
      setInvoiceRecord(inv)
      if (inv) {
        const [invRecon, tl] = await Promise.all([
          provider.getInvoiceReconciliation(inv.id),
          provider.getTransactionTimeline(inv.id),
        ])
        setFocalInvoice(invRecon)
        setTimeline(tl)
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Failed to load reports and audit trail',
      )
    } finally {
      setLoading(false)
    }
  }, [provider])

  React.useEffect(() => {
    void loadData()
  }, [loadData, revision])

  const isDiscrepancyView = searchParams.get('view') === 'discrepancies'
  React.useEffect(() => {
    if (isDiscrepancyView) {
      setActiveTab('summary')
      setSceneMode('discrepancies')
    } else {
      setSceneMode('reports')
    }
  }, [isDiscrepancyView, setSceneMode])

  const handleDownloadPdf = async () => {
    if (!invoiceRecord) return
    setDownloading(true)
    try {
      await provider.downloadInvoiceReport(invoiceRecord.id)
      setBanner(
        `Evidence PDF downloaded for ${invoiceRecord.record_number ?? invoiceRecord.id}. Confirmed balances are separated from pending suggestions.`,
      )
      showToast('Invoice evidence PDF report downloaded.')
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Failed to download PDF report',
      )
    } finally {
      setDownloading(false)
    }
  }

  const handleExportCsv = () => {
    const csvRows = [
      ['Type/ID', 'Description', 'Severity', 'Status'],
      ...(focalInvoice
        ? [
            [
              focalInvoice.invoice_number ?? 'INV-1042',
              `Confirmed paid ${focalInvoice.confirmed_paid.toFixed(2)}; Confirmed outstanding ${focalInvoice.confirmed_outstanding.toFixed(2)}; Pending ${focalInvoice.pending_payment.toFixed(2)}`,
              'info',
              focalInvoice.confirmed_outstanding > 0 ? 'partially_paid' : 'paid',
            ],
          ]
        : []),
      ...discrepancies.map((d) => [
        d.discrepancy_type,
        d.description.replace(/"/g, '""'),
        d.severity,
        d.status,
      ]),
    ]
    const csv = csvRows
      .map((row) => row.map((cell) => `"${cell}"`).join(','))
      .join('\n')
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `LedgerLens-Audit-Summary-${fromDate}-to-${toDate}.csv`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
    setBanner(
      `CSV summary exported for ${focalInvoice?.invoice_number ?? 'workspace'} and discrepancies.`,
    )
  }

  const openCount = discrepancies.filter((d) => d.status === 'open').length

  const subBar = (
    <>
      <div className="flex flex-wrap items-center gap-gutter-sm">
        <label className="flex items-center gap-gutter-xs font-label text-label-lg text-on-surface-variant">
          <span>From:</span>
          <Input
            type="date"
            value={fromDate}
            onChange={(e) => setFromDate(e.target.value)}
            className="w-auto font-mono text-mono-sm"
          />
        </label>
        <label className="flex items-center gap-gutter-xs font-label text-label-lg text-on-surface-variant">
          <span>To:</span>
          <Input
            type="date"
            value={toDate}
            onChange={(e) => setToDate(e.target.value)}
            className="w-auto font-mono text-mono-sm"
          />
        </label>
      </div>

      <div className="flex items-center gap-gutter-sm">
        <Button variant="outline" size="sm" onClick={handleExportCsv}>
          <TableProperties className="w-4 h-4" aria-hidden="true" />
          <span>Export CSV</span>
        </Button>
        <Button
          size="sm"
          disabled={downloading || !invoiceRecord}
          onClick={() => void handleDownloadPdf()}
        >
          <FileDown className="w-4 h-4" aria-hidden="true" />
          <span>
            {downloading ? 'Generating PDF...' : 'Download Evidence PDF'}
          </span>
        </Button>
      </div>
    </>
  )

  return (
    <AppShell
      title="Reports & Evidence Audit Trail"
      breadcrumb="Reports & Audit Trail"
      subBar={subBar}
    >
      {banner ? (
        <div className="bg-info-container text-on-info-container px-gutter-md py-gutter-sm rounded-md border border-primary/30 flex items-center justify-between gap-gutter-sm">
          <div className="flex items-center gap-gutter-sm">
            <Info className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span className="font-body text-body-sm">{banner}</span>
          </div>
          <button
            type="button"
            onClick={() => setBanner(null)}
            className="font-label text-label-sm underline cursor-pointer"
          >
            Dismiss
          </button>
        </div>
      ) : null}

      {loading ? (
        <LoadingState label="Assembling audit trail and reconciliation summary..." />
      ) : error ? (
        <ErrorState message={error} onRetry={() => void loadData()} />
      ) : summary ? (
        <>
          {/* Summary Metrics Strip */}
          <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-gutter-md">
            <Stat
              label={`Total Invoiced (${summary.currency ?? 'INR'})`}
              value={summary.total_invoiced}
              formatter={(v) =>
                formatMoney(v, summary.currency, { includeCurrency: false })
              }
              tone="primary"
              icon={<Receipt className="w-4 h-4 text-primary" aria-hidden="true" />}
              subtitle="INR invoiced total"
            />
            <Stat
              label={`Confirmed Paid (${summary.currency ?? 'INR'})`}
              value={summary.total_confirmed_paid}
              formatter={(v) =>
                formatMoney(v, summary.currency, { includeCurrency: false })
              }
              tone="success"
              icon={<CheckCircle2 className="w-4 h-4 text-success" aria-hidden="true" />}
              subtitle="Verified allocations"
            />
            <Stat
              label={`Confirmed Outstanding (${summary.currency ?? 'INR'})`}
              value={summary.total_confirmed_outstanding}
              formatter={(v) =>
                formatMoney(v, summary.currency, { includeCurrency: false })
              }
              tone="default"
              icon={<Wallet className="w-4 h-4 text-electric" aria-hidden="true" />}
              subtitle="Remaining INR balance"
            />
            <Stat
              label="Open Discrepancies"
              value={openCount}
              formatter={(v) => `${Math.round(v)} Open`}
              tone={openCount > 0 ? 'danger' : 'success'}
              icon={<AlertTriangle className="w-4 h-4 text-danger" aria-hidden="true" />}
              subtitle="Flagged audit exceptions"
            />
          </section>

          {/* Report Tabs */}
          <Card className="overflow-hidden flex flex-col">
            <Tabs
              value={activeTab}
              onValueChange={(v) =>
                setActiveTab(v as 'summary' | 'timeline' | 'audit')
              }
            >
              <div className="px-gutter-lg py-gutter-sm border-b border-outline-variant flex items-center justify-between gap-4 overflow-x-auto">
                <TabsList aria-label="Report views">
                  <TabsTrigger value="summary">
                    Outstanding &amp; Discrepancies
                  </TabsTrigger>
                  <TabsTrigger value="timeline">
                    Evidence Timeline ({timeline?.events.length ?? 0})
                  </TabsTrigger>
                  <TabsTrigger value="audit">
                    Evidence Audit Trail ({auditTrail.length})
                  </TabsTrigger>
                </TabsList>
              </div>

              <TabsContent value="summary">
                <TableWrapper label="Outstanding invoices and discrepancies">
                  <Table>
                    <TableHeader>
                      <tr>
                        <TableHead>Type / ID</TableHead>
                        <TableHead>Description</TableHead>
                        <TableHead>Severity / Status</TableHead>
                        <TableHead className="text-right">Source Record</TableHead>
                      </tr>
                    </TableHeader>
                    <TableBody>
                      {focalInvoice ? (
                        <TableRow>
                          <TableCell>
                            <span className="font-mono text-mono-md text-primary">
                              {focalInvoice.invoice_number}
                            </span>
                          </TableCell>
                          <TableCell>
                            <span className="font-body text-body-sm">
                              Confirmed outstanding:{' '}
                              {formatMoney(
                                focalInvoice.confirmed_outstanding,
                                focalInvoice.currency,
                              )}{' '}
                              (
                              {formatMoney(
                                focalInvoice.pending_payment,
                                focalInvoice.currency,
                              )}{' '}
                              pending human review).
                            </span>
                          </TableCell>
                          <TableCell>
                            <Badge tone="warning">
                              {focalInvoice.confirmed_outstanding > 0
                                ? 'Partially Paid'
                                : 'Settled'}
                            </Badge>
                          </TableCell>
                          <TableCell className="text-right">
                            <Link
                              to="/reconciliation"
                              className="text-primary hover:underline font-label text-label-lg"
                            >
                              Inspect Match
                            </Link>
                          </TableCell>
                        </TableRow>
                      ) : null}

                      {discrepancies.map((d) => (
                        <TableRow key={d.id}>
                          <TableCell>
                            <span className="font-mono text-mono-md text-warning">
                              {d.discrepancy_type}
                            </span>
                          </TableCell>
                          <TableCell>
                            <span className="font-body text-body-sm">
                              {d.description}
                            </span>
                          </TableCell>
                          <TableCell>
                            <StatusBadge
                              status={d.status}
                              labelOverride={`${d.severity} · ${d.status}`}
                            />
                          </TableCell>
                          <TableCell className="text-right">
                            <Link
                              to={
                                d.discrepancy_type === 'missing_document'
                                  ? '/relationships'
                                  : '/reconciliation'
                              }
                              className="text-primary hover:underline font-label text-label-lg"
                            >
                              {d.discrepancy_type === 'missing_document'
                                ? 'View Graph'
                                : 'Review'}
                            </Link>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </TableWrapper>
              </TabsContent>

              <TabsContent value="timeline">
                <div className="p-gutter-lg flex flex-col gap-gutter-md">
                  {timeline && timeline.events.length > 0 ? (
                    <ol className="flex flex-col gap-gutter-sm border-l-2 border-primary/30 pl-gutter-md">
                      {timeline.events.map((ev, idx) => (
                        <li key={idx} className="flex flex-col gap-gutter-xs">
                          <div className="flex items-center gap-gutter-sm flex-wrap">
                            <span className="font-mono text-mono-sm text-primary">
                              {formatDateIso(ev.event_date)}
                            </span>
                            <Badge tone="info">{ev.event_type}</Badge>
                          </div>
                          <p className="font-body text-body-md text-on-surface">
                            {ev.description}
                          </p>
                          {ev.source_document_id ? (
                            <Link
                              to={`/documents/${ev.source_document_id}/review`}
                              className="font-mono text-mono-sm text-primary hover:underline"
                            >
                              View source document →
                            </Link>
                          ) : null}
                        </li>
                      ))}
                    </ol>
                  ) : (
                    <p className="font-body text-body-sm text-on-surface-variant">
                      No timeline events found.
                    </p>
                  )}
                </div>
              </TabsContent>

              <TabsContent value="audit">
                <TableWrapper label="Evidence audit trail">
                  <Table>
                    <TableHeader>
                      <tr>
                        <TableHead>Timestamp</TableHead>
                        <TableHead>Event</TableHead>
                        <TableHead>Actor</TableHead>
                        <TableHead>Source Reference</TableHead>
                      </tr>
                    </TableHeader>
                    <TableBody>
                      {auditTrail.map((entry) => (
                        <TableRow key={entry.id}>
                          <TableCell className="font-mono text-mono-sm tabular-nums whitespace-nowrap">
                            {entry.timestamp}
                          </TableCell>
                          <TableCell className="font-body text-body-sm">
                            {entry.event}
                          </TableCell>
                          <TableCell className="font-label text-label-sm whitespace-nowrap">
                            {entry.actor}
                          </TableCell>
                          <TableCell className="font-mono text-mono-sm text-primary whitespace-nowrap">
                            {entry.document_id ? (
                              <Link
                                to={`/documents/${entry.document_id}/review`}
                                className="hover:underline"
                              >
                                {entry.source_reference}
                              </Link>
                            ) : (
                              entry.source_reference
                            )}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </TableWrapper>
              </TabsContent>
            </Tabs>
          </Card>
        </>
      ) : null}
    </AppShell>
  )
}
