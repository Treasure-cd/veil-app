import { Fragment, useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { ArrowLeft, ArrowsClockwise, Bank, DownloadSimple, TrendUp } from '@phosphor-icons/react'
import { Button } from '../components/ui/Button'
import {
  CollectionRefundModal,
  type RefundTargetSubmission,
} from '../components/sites/CollectionRefundModal'
import {
  downloadCollectionReportXlsx,
  downloadSiteReceiptPdf,
  getCollectionReport,
  getSiteFinancials,
  getSiteFossaPayBalance,
  listSiteCollections,
  type CollectionReportFilters,
  type CollectionReportResponse,
  type CollectionReportRow,
  type SiteCollection,
  type SiteFinancials,
  type SiteWalletBalance,
} from '../services/siteCollections'

function money(value: string | number | null | undefined) {
  return new Intl.NumberFormat('en-NG', {
    style: 'currency',
    currency: 'NGN',
    maximumFractionDigits: 0,
  }).format(Number(value) || 0)
}

function statusPill(status: string) {
  if (status === 'paid' || status === 'historical_approved') {
    return 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300'
  }
  if (status === 'refunded') {
    return 'bg-sky-100 text-sky-800 dark:bg-sky-500/15 dark:text-sky-300'
  }
  if (status === 'rejected' || status === 'failed' || status === 'cancelled' || status === 'expired') {
    return 'bg-red-100 text-red-700 dark:bg-red-500/15 dark:text-red-300'
  }
  return 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300'
}

export default function SiteInsights() {
  const { siteId = '' } = useParams()
  const [financials, setFinancials] = useState<SiteFinancials | null>(null)
  const [collections, setCollections] = useState<SiteCollection[]>([])
  const [report, setReport] = useState<CollectionReportResponse | null>(null)
  const [walletBalance, setWalletBalance] = useState<SiteWalletBalance | null>(null)
  const [balanceError, setBalanceError] = useState<string | null>(null)
  const [balanceLoading, setBalanceLoading] = useState(false)

  const [collectionFilter, setCollectionFilter] = useState('all')
  const [statusFilter, setStatusFilter] = useState('all')
  const [routeFilter, setRouteFilter] = useState('all')
  const [includeRefunded, setIncludeRefunded] = useState(true)
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [searchQ, setSearchQ] = useState('')
  const [page, setPage] = useState(1)
  const [expandedRow, setExpandedRow] = useState<string | null>(null)
  const [refundTarget, setRefundTarget] = useState<RefundTargetSubmission | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const [loading, setLoading] = useState(true)
  const [exporting, setExporting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const activeFilters: CollectionReportFilters = {
    collection_id: collectionFilter,
    status_filter: statusFilter,
    route_filter: routeFilter,
    include_refunded: includeRefunded,
    start_date: startDate || undefined,
    end_date: endDate || undefined,
    search_q: searchQ || undefined,
    page,
    page_size: 20,
  }

  const loadBase = useCallback(async () => {
    try {
      const [fin, cols] = await Promise.all([
        getSiteFinancials(siteId),
        listSiteCollections(siteId),
      ])
      setFinancials(fin)
      setCollections(cols)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load site insights.')
    } finally {
      setLoading(false)
    }
  }, [siteId])

  const loadReport = useCallback(async () => {
    try {
      const res = await getCollectionReport(siteId, {
        collection_id: collectionFilter,
        status_filter: statusFilter,
        route_filter: routeFilter,
        include_refunded: includeRefunded,
        start_date: startDate || undefined,
        end_date: endDate || undefined,
        search_q: searchQ || undefined,
        page,
        page_size: 20,
      })
      setReport(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load collection report.')
    }
  }, [siteId, collectionFilter, statusFilter, routeFilter, includeRefunded, startDate, endDate, searchQ, page])

  useEffect(() => {
    void loadBase()
  }, [loadBase])

  useEffect(() => {
    void loadReport()
  }, [loadReport])

  async function refreshBalance() {
    setBalanceLoading(true)
    setBalanceError(null)
    try {
      setWalletBalance(await getSiteFossaPayBalance(siteId))
    } catch (err) {
      setBalanceError(err instanceof Error ? err.message : 'Could not load wallet balance.')
    } finally {
      setBalanceLoading(false)
    }
  }

  async function exportFilteredWorkbook() {
    setExporting(true)
    setError(null)
    try {
      await downloadCollectionReportXlsx(
        siteId,
        activeFilters,
        `${(financials?.site_name || 'site').toLowerCase().replace(/\s+/g, '-')}-collections-report.xlsx`,
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not export filtered Excel report.')
    } finally {
      setExporting(false)
    }
  }

  async function handleDownloadReceipt(row: CollectionReportRow) {
    if (!row.receipt_id) return
    try {
      await downloadSiteReceiptPdf(
        siteId,
        row.receipt_id,
        `${row.receipt_number || row.receipt_id}.pdf`,
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not download receipt PDF.')
    }
  }

  if (loading) return <p className="py-12 text-sm text-foreground/55">Loading site insights…</p>
  if (!financials) return <p role="alert" className="py-12 text-sm text-red-700">{error || 'Insights unavailable.'}</p>

  const summary = report?.summary
  const totalPages = Math.max(1, Math.ceil((report?.total || 0) / (report?.page_size || 20)))

  return (
    <div className="space-y-7 pb-10">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link to="/sites" className="inline-flex items-center gap-2 text-sm text-foreground/55 hover:text-primary">
            <ArrowLeft size={15} /> Sites
          </Link>
          <span className="mx-2 text-foreground/30">·</span>
          <Link to={`/sites/${siteId}/collections`} className="text-sm text-foreground/55 hover:text-primary">
            Manage collections
          </Link>
          <h1 className="mt-3 text-3xl font-semibold tracking-tight text-primary">{financials.site_name} insights & reports</h1>
          <p className="mt-2 text-sm text-foreground/60">
            Authoritative online inflows, historical teller review metrics, and filtered Excel exports. OCR candidates are never counted as paid revenue.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <label className="inline-flex items-center gap-2 rounded-card border border-primary/15 bg-surface px-3 py-2 text-xs font-medium text-foreground/80">
            <input
              type="checkbox"
              checked={includeRefunded}
              onChange={(e) => {
                setIncludeRefunded(e.target.checked)
                setPage(1)
              }}
            />
            Include refunded in sheet
          </label>
          <Button
            variant="secondary"
            loading={exporting}
            leftIcon={<DownloadSimple size={17} />}
            onClick={() => void exportFilteredWorkbook()}
          >
            Export Filtered Excel (.xlsx)
          </Button>
        </div>
      </header>

      {notice && (
        <p role="status" className="rounded-card border border-emerald-500/30 bg-emerald-500/5 px-4 py-2.5 text-sm text-emerald-800 dark:text-emerald-200">
          {notice}
        </p>
      )}

      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <div className="rounded-panel border border-primary/10 bg-surface p-5">
          <p className="text-xs uppercase tracking-[0.16em] text-foreground/45">Paid online</p>
          <p className="mt-2 text-2xl font-semibold text-primary">
            {money(summary?.paid_online_ngn ?? financials.total_received_ngn)}
          </p>
          <p className="mt-1 text-xs text-foreground/50">
            {summary?.paid_online_count ?? financials.paid_submissions} confirmed payments
          </p>
        </div>
        <div className="rounded-panel border border-primary/10 bg-surface p-5">
          <p className="text-xs uppercase tracking-[0.16em] text-foreground/45">Pending online</p>
          <p className="mt-2 text-2xl font-semibold text-primary">{summary?.pending_count ?? 0}</p>
          <p className="mt-1 text-xs text-foreground/50">Awaiting transfer / chain confirm</p>
        </div>
        <div className="rounded-panel border border-primary/10 bg-surface p-5">
          <p className="text-xs uppercase tracking-[0.16em] text-foreground/45">Failed / Cancelled</p>
          <p className="mt-2 text-2xl font-semibold text-primary">{summary?.failed_or_cancelled_count ?? 0}</p>
          <p className="mt-1 text-xs text-foreground/50">Refunded: {summary?.refunded_count ?? 0}</p>
        </div>
        <div className="rounded-panel border border-primary/10 bg-surface p-5">
          <p className="text-xs uppercase tracking-[0.16em] text-foreground/45">Historical approved</p>
          <p className="mt-2 text-2xl font-semibold text-primary">
            {money(summary?.historical_approved_ngn ?? 0)}
          </p>
          <p className="mt-1 text-xs text-foreground/50">
            {summary?.historical_approved_count ?? 0} verified backfills
          </p>
        </div>
        <div className="rounded-panel border border-primary/10 bg-surface p-5">
          <p className="text-xs uppercase tracking-[0.16em] text-foreground/45">Historical review</p>
          <p className="mt-2 text-2xl font-semibold text-primary">{summary?.historical_review_count ?? 0}</p>
          <p className="mt-1 text-xs text-foreground/50">
            Rejected: {summary?.historical_rejected_count ?? 0}
          </p>
        </div>
      </section>

      <div className="grid gap-4 lg:grid-cols-2">
        <section className="rounded-panel border border-primary/10 bg-surface p-5 sm:p-6">
          <div className="flex items-start gap-3">
            <TrendUp size={22} className="mt-0.5 text-primary" />
            <div>
              <h2 className="font-semibold text-primary">Highest online collection</h2>
              <p className="mt-1 text-sm text-foreground/55">The collection bringing in the highest confirmed online total.</p>
            </div>
          </div>
          {financials.highest_collection ? (
            <div className="mt-5 flex flex-wrap items-end justify-between gap-4">
              <div>
                <p className="text-xl font-semibold text-primary">{financials.highest_collection.name}</p>
                <p className="mt-1 text-sm text-foreground/55">
                  {financials.highest_collection.paid_count} paid of {financials.highest_collection.submissions} submissions
                </p>
              </div>
              <p className="text-2xl font-semibold text-primary">{money(financials.highest_collection.received_ngn)}</p>
            </div>
          ) : (
            <p className="mt-5 text-sm text-foreground/55">No collection payments yet.</p>
          )}
        </section>

        <section className="rounded-panel border border-primary/10 bg-surface p-5 sm:p-6">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-start gap-3">
              <Bank size={22} className="mt-0.5 text-primary" />
              <div>
                <h2 className="font-semibold text-primary">Site FossaPay wallet balance</h2>
                <p className="mt-1 text-sm text-foreground/55">Queried directly from FossaPay for this site’s wallet.</p>
              </div>
            </div>
            <Button
              size="sm"
              variant="secondary"
              loading={balanceLoading}
              leftIcon={<ArrowsClockwise size={14} />}
              onClick={() => void refreshBalance()}
            >
              Check balance
            </Button>
          </div>
          {walletBalance ? (
            <div className="mt-4">
              <p className="text-2xl font-semibold text-primary">
                {walletBalance.currency} {walletBalance.balance ?? '—'}
              </p>
              <p className="mt-1 text-xs text-foreground/50">
                As of {new Date(walletBalance.as_of).toLocaleString()}
              </p>
            </div>
          ) : balanceError ? (
            <p role="alert" className="mt-4 text-xs text-red-700">{balanceError}</p>
          ) : (
            <p className="mt-4 text-xs text-foreground/55">
              Click “Check balance” to fetch live balance from FossaPay.
            </p>
          )}
        </section>
      </div>

      {/* Collection Performance Breakdown */}
      <section className="overflow-hidden rounded-panel border border-primary/10 bg-surface">
        <div className="border-b border-primary/10 p-5">
          <h2 className="font-semibold text-primary">Collection performance</h2>
          <p className="mt-1 text-sm text-foreground/55">Collections with custom forms are tracked alongside no-form collections.</p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] text-left text-sm">
            <thead className="bg-primary/5 text-xs uppercase tracking-wide text-foreground/45">
              <tr>
                <th className="px-5 py-3">Collection</th>
                <th className="px-5 py-3">Price</th>
                <th className="px-5 py-3">Form</th>
                <th className="px-5 py-3">Submissions</th>
                <th className="px-5 py-3">Paid</th>
                <th className="px-5 py-3">Received</th>
                <th className="px-5 py-3">Conversion</th>
              </tr>
            </thead>
            <tbody>
              {financials.collections.map((c) => (
                <tr key={c.id} className="border-t border-primary/8">
                  <td className="px-5 py-4 font-medium text-primary">{c.name}</td>
                  <td className="px-5 py-4">{money(c.amount_ngn)}</td>
                  <td className="px-5 py-4">{c.has_form ? `${c.form_fields} fields` : 'No form'}</td>
                  <td className="px-5 py-4">{c.submissions}</td>
                  <td className="px-5 py-4">{c.paid_count}</td>
                  <td className="px-5 py-4 font-medium">{money(c.received_ngn)}</td>
                  <td className="px-5 py-4">{c.conversion_rate}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Filtered Detailed Report */}
      <section className="overflow-hidden rounded-panel border border-primary/10 bg-surface">
        <div className="space-y-4 border-b border-primary/10 p-5">
          <div>
            <h2 className="font-semibold text-primary">Detailed payment & teller ledger</h2>
            <p className="mt-1 text-xs text-foreground/55">
              Filter by collection, state, route, date range, or payer details. Exports mirror these exact filters.
            </p>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
            <select
              aria-label="Filter by collection"
              value={collectionFilter}
              onChange={(e) => { setCollectionFilter(e.target.value); setPage(1) }}
              className="h-9 rounded-card border border-primary/15 bg-background px-2.5 text-xs"
            >
              <option value="all">All collections</option>
              {collections.map((c) => (
                <option key={c.id} value={c.id}>{c.name}</option>
              ))}
            </select>
            <select
              aria-label="Filter by status"
              value={statusFilter}
              onChange={(e) => { setStatusFilter(e.target.value); setPage(1) }}
              className="h-9 rounded-card border border-primary/15 bg-background px-2.5 text-xs"
            >
              <option value="all">All statuses</option>
              <option value="paid">Paid online</option>
              <option value="pending">Pending</option>
              <option value="failed_cancelled">Failed / Cancelled</option>
              <option value="refunded">Refunded</option>
              <option value="historical_review">Historical in review</option>
              <option value="historical_approved">Historical approved</option>
              <option value="rejected">Historical rejected</option>
            </select>
            <select
              aria-label="Filter by payment route"
              value={routeFilter}
              onChange={(e) => { setRouteFilter(e.target.value); setPage(1) }}
              className="h-9 rounded-card border border-primary/15 bg-background px-2.5 text-xs"
            >
              <option value="all">All routes</option>
              <option value="fossapay">FossaPay</option>
              <option value="paj">Paj Cash</option>
              <option value="crypto">Solana crypto</option>
              <option value="web">Web checkout</option>
              <option value="whatsapp">WhatsApp</option>
              <option value="historical_teller">Historical teller</option>
            </select>
            <input
              type="date"
              aria-label="Start date"
              value={startDate}
              onChange={(e) => { setStartDate(e.target.value); setPage(1) }}
              className="h-9 rounded-card border border-primary/15 bg-background px-2.5 text-xs"
            />
            <input
              type="date"
              aria-label="End date"
              value={endDate}
              onChange={(e) => { setEndDate(e.target.value); setPage(1) }}
              className="h-9 rounded-card border border-primary/15 bg-background px-2.5 text-xs"
            />
            <input
              type="search"
              value={searchQ}
              onChange={(e) => { setSearchQ(e.target.value); setPage(1) }}
              placeholder="Search payer, ref, receipt..."
              className="h-9 rounded-card border border-primary/15 bg-background px-3 text-xs"
            />
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[820px] text-left text-xs">
            <thead className="bg-primary/5 uppercase tracking-wide text-foreground/50">
              <tr>
                <th className="px-4 py-3">Date (UTC)</th>
                <th className="px-4 py-3">Collection</th>
                <th className="px-4 py-3">Payer</th>
                <th className="px-4 py-3">Route / Fee</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Amount</th>
                <th className="px-4 py-3 text-right">Details / Receipt</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-primary/5">
              {(report?.rows ?? []).map((row) => (
                <Fragment key={row.id}>
                  <tr>
                    <td className="px-4 py-3 text-foreground/65">{new Date(row.submitted_at).toLocaleString()}</td>
                    <td className="px-4 py-3 font-medium text-primary">{row.collection_name}</td>
                    <td className="px-4 py-3">
                      <p className="text-foreground">{row.payer_name || row.payer_email || 'Guest'}</p>
                      {row.payer_reference && <p className="font-mono text-[11px] text-foreground/55">{row.payer_reference}</p>}
                    </td>
                    <td className="px-4 py-3">
                      <span className="capitalize">{row.route.replaceAll('_', ' ')}</span>
                      {row.fee_bearer && (
                        <span className="ml-1 text-[11px] text-foreground/50">({row.fee_bearer} pays fee)</span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <span className={`rounded-pill px-2 py-0.5 text-[11px] font-semibold ${statusPill(row.status)}`}>
                        {row.status.replaceAll('_', ' ')}
                      </span>
                    </td>
                    <td className="px-4 py-3 font-mono font-semibold text-primary">{money(row.amount_ngn)}</td>
                    <td className="px-4 py-3 text-right">
                      <div className="flex justify-end gap-2">
                        {Object.keys(row.responses || {}).length > 0 && (
                          <button
                            type="button"
                            onClick={() => setExpandedRow(expandedRow === row.id ? null : row.id)}
                            className="font-medium text-primary hover:underline"
                          >
                            {expandedRow === row.id ? 'Hide answers' : 'Answers'}
                          </button>
                        )}
                        {row.record_type === 'online_checkout' &&
                          row.status === 'paid' &&
                          !row.refund_status && (
                            <button
                              type="button"
                              onClick={() =>
                                setRefundTarget({
                                  siteId,
                                  collectionId: row.collection_id,
                                  collectionName: row.collection_name,
                                  submissionId: row.id,
                                  payerLabel: row.payer_name || row.payer_email || 'Guest',
                                  amountNgn: row.amount_ngn,
                                  paidVia: row.route,
                                })
                              }
                              className="font-medium text-primary hover:underline"
                            >
                              Refund
                            </button>
                          )}
                        {row.receipt_id && (
                          <button
                            type="button"
                            onClick={() => void handleDownloadReceipt(row)}
                            className="font-medium text-primary hover:underline"
                          >
                            Receipt PDF
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                  {expandedRow === row.id && (
                    <tr className="bg-primary/[0.02]">
                      <td colSpan={7} className="px-4 py-3">
                        <div className="flex flex-wrap gap-4 text-xs">
                          {Object.entries(row.responses).map(([k, v]) => (
                            <span key={k}>
                              <strong className="text-foreground/70">{k}:</strong> {String(v)}
                            </span>
                          ))}
                          {row.refund_status && (
                            <span className="text-sky-800 dark:text-sky-300">
                              <strong>Refund ({row.refund_status}):</strong>{' '}
                              {row.refund_amount_ngn ? money(row.refund_amount_ngn) : ''}{' '}
                              {row.refund_reason_note || row.refund_reason_code || ''}
                              {row.refund_reference ? ` · Ref: ${row.refund_reference}` : ''}
                            </span>
                          )}
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
              {(report?.rows.length ?? 0) === 0 && (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-foreground/50">
                    No records match the current filters.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        <div className="flex items-center justify-between border-t border-primary/10 px-5 py-3 text-xs text-foreground/60">
          <span>
            Showing page {report?.page ?? 1} of {totalPages} ({report?.total ?? 0} total matching)
          </span>
          <div className="flex gap-2">
            <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>
              Previous
            </Button>
            <Button size="sm" variant="secondary" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)}>
              Next
            </Button>
          </div>
        </div>
      </section>

      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      <CollectionRefundModal
        target={refundTarget}
        onClose={() => setRefundTarget(null)}
        onCompleted={async (res) => {
          setNotice(
            res.submission_status === 'refunded'
              ? 'Refund recorded and receipt revoked. You can toggle "Include refunded in sheet" before exporting.'
              : 'FossaPay refund request queued for Veil Ops review.',
          )
          await Promise.all([loadBase(), loadReport()])
        }}
      />
    </div>
  )
}
