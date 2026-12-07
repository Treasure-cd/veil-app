import { useCallback, useEffect, useState } from 'react'
import {
  ArrowsClockwise,
  ArrowSquareOut,
  CheckCircle,
  MagnifyingGlass,
  Pulse,
  Warning,
} from '@phosphor-icons/react'
import { Button } from './ui/Button'
import { formatDateTime, formatNgn, solanaExplorerTxUrl, truncateAddress } from '../lib/format'
import {
  getPajOrderDetail,
  listPajBankAccounts,
  listPajOrders,
  listPajWebhooks,
  listProviderApiLogs,
  reconcilePajOrderAdmin,
  scanPajOrderDeposit,
  type AdminRole,
  type MerchantBankAccount,
  type PajOfframpOrder,
  type PajOrderDetailResponse,
  type PajScanDepositResponse,
  type PajWebhookEventItem,
  type ProviderApiLogItem,
} from '../services/admin'

type SubView = 'orders' | 'webhooks' | 'banks' | 'api_logs'

const PAJ_BADGE: Record<string, string> = {
  COMPLETED: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300',
  PROCESSING: 'bg-primary/10 text-primary',
  INIT: 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300',
  ERROR: 'bg-red-100 text-red-700 dark:bg-red-500/15 dark:text-red-300',
}

export function PajOpsView({
  adminRole,
  onJumpToFlow,
}: {
  adminRole: AdminRole
  onJumpToFlow: (intentId: string) => void
}) {
  const [subView, setSubView] = useState<SubView>('orders')
  const [statusFilter, setStatusFilter] = useState('all')
  const [query, setQuery] = useState('')
  const [orders, setOrders] = useState<PajOfframpOrder[]>([])
  const [selectedOrderId, setSelectedOrderId] = useState<string | null>(null)
  const [detail, setDetail] = useState<PajOrderDetailResponse | null>(null)
  const [scanResult, setScanResult] = useState<PajScanDepositResponse | null>(null)

  const [webhooks, setWebhooks] = useState<PajWebhookEventItem[]>([])
  const [onlyInvalidWebhooks, setOnlyInvalidWebhooks] = useState(false)
  const [banks, setBanks] = useState<MerchantBankAccount[]>([])
  const [apiLogs, setApiLogs] = useState<ProviderApiLogItem[]>([])
  const [onlyApiErrors, setOnlyApiErrors] = useState(false)

  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [feedback, setFeedback] = useState<string | null>(null)

  const canWrite = adminRole !== 'readonly'
  const canApplyScan = adminRole === 'ops_admin' || adminRole === 'super_admin'

  const loadData = useCallback(async () => {
    setError(null)
    try {
      if (subView === 'orders') {
        const res = await listPajOrders({ status: statusFilter, q: query })
        setOrders(res.items)
      } else if (subView === 'webhooks') {
        const res = await listPajWebhooks(onlyInvalidWebhooks)
        setWebhooks(res.items)
      } else if (subView === 'banks') {
        const res = await listPajBankAccounts()
        setBanks(res.items)
      } else {
        const res = await listProviderApiLogs('pajcash', onlyApiErrors)
        setApiLogs(res.items)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load Paj Cash trace data.')
    }
  }, [subView, statusFilter, query, onlyInvalidWebhooks, onlyApiErrors])

  useEffect(() => {
    void loadData()
  }, [loadData])

  async function inspectOrder(orderId: string) {
    setSelectedOrderId(orderId)
    setScanResult(null)
    setFeedback(null)
    setError(null)
    try {
      const data = await getPajOrderDetail(orderId)
      setDetail(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load Paj order trace.')
    }
  }

  async function handleReconcile(orderId: string) {
    setBusy('reconcile')
    setError(null)
    setFeedback(null)
    try {
      const updated = await reconcilePajOrderAdmin(orderId)
      setDetail(updated)
      setFeedback(`Reconciled Paj order (${updated.order.status}).`)
      await loadData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Paj reconciliation failed.')
    } finally {
      setBusy(null)
    }
  }

  async function handleScanDeposit(orderId: string, applyIfMatched: boolean) {
    setBusy(applyIfMatched ? 'scan_apply' : 'scan')
    setError(null)
    setFeedback(null)
    try {
      const res = await scanPajOrderDeposit(orderId, applyIfMatched)
      setScanResult(res)
      if (res.applied) {
        setFeedback(`Matched and applied Solana deposit ${res.matchedSignature?.slice(0, 12)}...`)
        await inspectOrder(orderId)
        await loadData()
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'On-chain deposit scan failed.')
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex flex-wrap rounded-pill border border-primary/10 bg-surface p-1 shadow-veil-sm">
          {(
            [
              { key: 'orders', label: 'Offramp Orders' },
              { key: 'webhooks', label: 'Paj Webhooks' },
              { key: 'banks', label: 'Registered Bank Accounts' },
              { key: 'api_logs', label: 'Paj API Calls' },
            ] as const
          ).map((item) => (
            <button
              key={item.key}
              type="button"
              onClick={() => setSubView(item.key)}
              className={`rounded-pill px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                subView === item.key ? 'bg-primary-action text-white' : 'text-foreground/65 hover:text-primary'
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>
        <Button size="sm" variant="secondary" leftIcon={<ArrowsClockwise size={14} />} onClick={() => void loadData()}>
          Refresh Paj Traces
        </Button>
      </div>

      {error && (
        <p role="alert" className="rounded-card border border-red-200 bg-red-50 px-4 py-2.5 text-xs text-red-700 dark:border-red-500/30 dark:bg-red-950/40 dark:text-red-300">
          {error}
        </p>
      )}
      {feedback && (
        <p role="status" className="rounded-card border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-950/40 dark:text-emerald-300">
          {feedback}
        </p>
      )}

      {subView === 'orders' && (
        <div className="grid gap-6 xl:grid-cols-[1.05fr_0.95fr] xl:items-start">
          <section className="rounded-panel border border-primary/10 bg-surface">
            <div className="space-y-3 border-b border-primary/10 p-4">
              <div className="flex flex-wrap gap-2">
                <div className="relative min-w-0 flex-1 basis-48">
                  <MagnifyingGlass size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-foreground/40" />
                  <input
                    type="search"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder="Search Paj order ID, email, deposit address, tx sig, account..."
                    className="h-9 w-full rounded-card border border-primary/15 bg-background pl-9 pr-3 text-xs outline-none focus:border-primary/40"
                  />
                </div>
                <select
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="h-9 rounded-card border border-primary/15 bg-background px-2.5 text-xs font-medium"
                >
                  <option value="all">All statuses</option>
                  <option value="INIT">INIT</option>
                  <option value="PROCESSING">PROCESSING</option>
                  <option value="COMPLETED">COMPLETED</option>
                  <option value="ERROR">ERROR</option>
                </select>
              </div>
            </div>

            {orders.length === 0 ? (
              <p className="px-6 py-12 text-center text-xs text-foreground/50">No Paj Cash offramp orders found.</p>
            ) : (
              <ul className="divide-y divide-primary/5">
                {orders.map((o) => (
                  <li key={o.id}>
                    <button
                      type="button"
                      onClick={() => void inspectOrder(o.id)}
                      className={`flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors ${
                        selectedOrderId === o.id ? 'bg-primary/[0.07]' : 'hover:bg-primary/[0.03]'
                      }`}
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-xs font-semibold text-foreground">
                            {o.pajOrderId ?? truncateAddress(o.id)}
                          </span>
                          <span className={`rounded-pill px-2 py-0.5 text-[11px] font-semibold ${PAJ_BADGE[o.status] ?? 'bg-foreground/10'}`}>
                            {o.status}
                          </span>
                          <span className="text-[11px] font-medium text-foreground/65">
                            {o.tokenAmount} {o.tokenSymbol}
                          </span>
                        </div>
                        <p className="mt-1 truncate font-mono text-[11px] text-foreground/55">
                          {o.merchantEmail ? `${o.merchantEmail} · ` : ''}Deposit: {truncateAddress(o.depositAddress, 6)} · {o.bankName || 'Bank'} ({o.accountNumber || '—'})
                        </p>
                      </div>
                      <div className="text-right">
                        <p className="font-mono text-sm font-semibold text-primary">
                          {formatNgn(o.fiatAmount)}
                        </p>
                        <p className="text-[11px] text-foreground/45">{formatDateTime(o.createdAt)}</p>
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <aside className="rounded-panel border border-primary/10 bg-surface p-5 xl:sticky xl:top-20">
            {!detail ? (
              <div className="py-12 text-center">
                <Pulse size={32} weight="duotone" className="mx-auto text-primary/60" />
                <h3 className="mt-3 text-sm font-semibold text-primary">Select a Paj Cash Order</h3>
                <p className="mt-1 text-xs text-foreground/55">
                  Inspect Paj lifecycle traces, webhook hits, outbound API calls, and scan deposit addresses on-chain.
                </p>
              </div>
            ) : (
              <div className="space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-2 border-b border-primary/10 pb-3">
                  <div>
                    <p className="font-mono text-[11px] text-foreground/50">{detail.order.id}</p>
                    <h3 className="mt-0.5 font-mono text-base font-semibold text-primary">
                      Paj ID: {detail.order.pajOrderId ?? 'Pending'}
                    </h3>
                    <p className="mt-1 text-xs text-foreground/60">
                      {detail.order.tokenAmount} {detail.order.tokenSymbol} → {formatNgn(detail.order.fiatAmount)} (rate {detail.order.rate ?? '—'})
                    </p>
                  </div>
                  <span className={`rounded-pill px-2.5 py-0.5 text-xs font-semibold ${PAJ_BADGE[detail.order.status] ?? 'bg-foreground/10'}`}>
                    {detail.order.status}
                  </span>
                </div>

                {detail.order.failureReason && (
                  <p className="flex items-center gap-1.5 rounded-card border border-red-200 bg-red-50 p-2.5 text-xs text-red-700 dark:border-red-500/30 dark:bg-red-950/35 dark:text-red-300">
                    <Warning size={14} weight="fill" />
                    {detail.order.failureReason}
                  </p>
                )}

                <div className="flex flex-wrap gap-2">
                  {canWrite && (
                    <>
                      <Button
                        size="sm"
                        variant="secondary"
                        loading={busy === 'reconcile'}
                        onClick={() => void handleReconcile(detail.order.id)}
                      >
                        Reconcile Paj Status
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        loading={busy === 'scan'}
                        onClick={() => void handleScanDeposit(detail.order.id, false)}
                      >
                        Scan Deposit On-Chain
                      </Button>
                    </>
                  )}
                  {canApplyScan && scanResult?.matchedSignature && !scanResult.applied && (
                    <Button
                      size="sm"
                      loading={busy === 'scan_apply'}
                      onClick={() => void handleScanDeposit(detail.order.id, true)}
                    >
                      Apply Matched Deposit
                    </Button>
                  )}
                  {detail.order.paymentIntentId && (
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => onJumpToFlow(detail.order.paymentIntentId!)}
                    >
                      Open Parent Intent
                    </Button>
                  )}
                </div>

                {scanResult && (
                  <div className="rounded-card border border-primary/15 bg-background p-3 text-xs">
                    <p className="font-semibold text-primary">
                      On-chain Deposit Scan ({scanResult.candidates.length} tx checked)
                    </p>
                    <p className="mt-1 text-foreground/70">
                      Matched signature:{' '}
                      <span className="font-mono font-semibold">
                        {scanResult.matchedSignature ? truncateAddress(scanResult.matchedSignature, 8) : 'None'}
                      </span>
                    </p>
                  </div>
                )}

                <div className="grid gap-1.5 rounded-card bg-background p-3 text-xs">
                  <div className="flex justify-between gap-2">
                    <span className="text-foreground/50">Deposit address</span>
                    <span className="font-mono text-foreground">{detail.order.depositAddress}</span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span className="text-foreground/50">Bank destination</span>
                    <span className="text-foreground">
                      {detail.order.bankName} · {detail.order.accountNumber} ({detail.order.accountName ?? '—'})
                    </span>
                  </div>
                  {detail.order.txSignature && (
                    <div className="flex justify-between gap-2">
                      <span className="text-foreground/50">Tx signature</span>
                      <a
                        href={solanaExplorerTxUrl(detail.order.txSignature)}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 font-mono text-primary hover:underline"
                      >
                        {truncateAddress(detail.order.txSignature, 8)}
                        <ArrowSquareOut size={12} />
                      </a>
                    </div>
                  )}
                </div>

                <div>
                  <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-foreground/50">
                    Paj Trace Events ({detail.traces.length})
                  </p>
                  <ul className="space-y-2 border-l border-primary/15 pl-3 text-xs">
                    {detail.traces.map((t) => (
                      <li key={t.id}>
                        <p className="font-semibold text-foreground">{t.summary}</p>
                        <p className="font-mono text-[11px] text-foreground/50">
                          {t.eventType} · {formatDateTime(t.createdAt)}
                        </p>
                      </li>
                    ))}
                    {detail.traces.length === 0 && (
                      <li className="text-foreground/45">No Paj trace events recorded.</li>
                    )}
                  </ul>
                </div>

                <div>
                  <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-foreground/50">
                    Paj Webhook Hits ({detail.webhooks.length}) &amp; API Calls ({detail.apiLogs.length})
                  </p>
                  <div className="space-y-1.5 text-xs">
                    {detail.webhooks.map((w) => (
                      <div key={w.id} className="flex items-center justify-between rounded-card bg-background px-3 py-1.5">
                        <span className="font-mono">
                          Webhook: {w.statusReported ?? '—'} · sig {w.signatureValid ? 'valid' : 'INVALID'}
                        </span>
                        <span className="text-foreground/50">{formatDateTime(w.receivedAt)}</span>
                      </div>
                    ))}
                    {detail.apiLogs.map((a) => (
                      <div key={a.id} className="flex items-center justify-between rounded-card bg-background px-3 py-1.5">
                        <span className="font-mono">
                          {a.method} {a.path} → {a.httpStatus ?? 'err'} ({a.latencyMs}ms)
                        </span>
                        <span className={a.success ? 'text-emerald-600' : 'text-red-600'}>
                          {a.success ? 'OK' : 'FAIL'}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </aside>
        </div>
      )}

      {subView === 'webhooks' && (
        <section className="rounded-panel border border-primary/10 bg-surface">
          <div className="flex items-center justify-between border-b border-primary/10 px-5 py-3">
            <h3 className="text-sm font-semibold text-primary">Paj Cash Webhook Audit Log</h3>
            <label className="inline-flex items-center gap-2 text-xs text-foreground/70">
              <input
                type="checkbox"
                checked={onlyInvalidWebhooks}
                onChange={(e) => setOnlyInvalidWebhooks(e.target.checked)}
                className="accent-primary"
              />
              Invalid or unmatched only
            </label>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[680px] text-left text-xs">
              <thead className="border-b border-primary/10 bg-primary/[0.03] uppercase text-foreground/55">
                <tr>
                  <th className="px-4 py-2.5">Received</th>
                  <th className="px-4 py-2.5">Paj Order ID</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5">HMAC</th>
                  <th className="px-4 py-2.5">Matched</th>
                  <th className="px-4 py-2.5">Note</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-primary/5">
                {webhooks.map((w) => (
                  <tr key={w.id}>
                    <td className="px-4 py-2.5">{formatDateTime(w.receivedAt)}</td>
                    <td className="px-4 py-2.5 font-mono">{w.pajOrderId ?? '—'}</td>
                    <td className="px-4 py-2.5 font-semibold">{w.statusReported ?? '—'}</td>
                    <td className="px-4 py-2.5">
                      {w.signatureValid ? (
                        <span className="inline-flex items-center gap-1 text-emerald-600"><CheckCircle size={13} /> Valid</span>
                      ) : (
                        <span className="font-semibold text-red-600">Invalid</span>
                      )}
                    </td>
                    <td className="px-4 py-2.5">{w.matched ? 'Yes' : 'No'}</td>
                    <td className="px-4 py-2.5 text-foreground/60">{w.errorReason ?? '—'}</td>
                  </tr>
                ))}
                {webhooks.length === 0 && (
                  <tr>
                    <td colSpan={6} className="px-4 py-8 text-center text-foreground/50">No Paj webhook events logged.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {subView === 'banks' && (
        <section className="overflow-hidden rounded-panel border border-primary/10 bg-surface">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[680px] text-left text-xs">
              <thead className="border-b border-primary/10 bg-primary/[0.03] uppercase text-foreground/55">
                <tr>
                  <th className="px-4 py-2.5">Bank</th>
                  <th className="px-4 py-2.5">Account</th>
                  <th className="px-4 py-2.5">Merchant</th>
                  <th className="px-4 py-2.5">Paj Solana Deposit</th>
                  <th className="px-4 py-2.5">Paj Account ID</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-primary/5">
                {banks.map((b) => (
                  <tr key={b.id}>
                    <td className="px-4 py-2.5 font-medium">{b.bankName}</td>
                    <td className="px-4 py-2.5 font-mono">{b.accountNumber} · {b.accountName}</td>
                    <td className="px-4 py-2.5 font-mono">{b.merchantAddress ? truncateAddress(b.merchantAddress) : '—'}</td>
                    <td className="px-4 py-2.5 font-mono">{b.solanaAddress ? truncateAddress(b.solanaAddress, 6) : '—'}</td>
                    <td className="px-4 py-2.5 font-mono">{b.pajAccountId ?? '—'}</td>
                  </tr>
                ))}
                {banks.length === 0 && (
                  <tr>
                    <td colSpan={5} className="px-4 py-8 text-center text-foreground/50">No Paj bank accounts registered.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {subView === 'api_logs' && (
        <section className="rounded-panel border border-primary/10 bg-surface">
          <div className="flex items-center justify-between border-b border-primary/10 px-5 py-3">
            <h3 className="text-sm font-semibold text-primary">Paj Cash Outbound HTTP Calls</h3>
            <label className="inline-flex items-center gap-2 text-xs text-foreground/70">
              <input
                type="checkbox"
                checked={onlyApiErrors}
                onChange={(e) => setOnlyApiErrors(e.target.checked)}
                className="accent-primary"
              />
              Errors only
            </label>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[680px] text-left text-xs">
              <thead className="border-b border-primary/10 bg-primary/[0.03] uppercase text-foreground/55">
                <tr>
                  <th className="px-4 py-2.5">Time</th>
                  <th className="px-4 py-2.5">Endpoint</th>
                  <th className="px-4 py-2.5">HTTP</th>
                  <th className="px-4 py-2.5">Latency</th>
                  <th className="px-4 py-2.5">Request ID</th>
                  <th className="px-4 py-2.5">Error</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-primary/5">
                {apiLogs.map((l) => (
                  <tr key={l.id}>
                    <td className="px-4 py-2.5">{formatDateTime(l.createdAt)}</td>
                    <td className="px-4 py-2.5 font-mono">{l.method} {l.path}</td>
                    <td className={`px-4 py-2.5 font-mono font-semibold ${l.success ? 'text-emerald-600' : 'text-red-600'}`}>
                      {l.httpStatus ?? 'ERR'}
                    </td>
                    <td className="px-4 py-2.5 font-mono">{l.latencyMs}ms</td>
                    <td className="px-4 py-2.5 font-mono">{l.requestId ? l.requestId.slice(0, 10) : '—'}</td>
                    <td className="px-4 py-2.5 text-foreground/65">{l.errorMessage ?? '—'}</td>
                  </tr>
                ))}
                {apiLogs.length === 0 && (
                  <tr>
                    <td colSpan={6} className="px-4 py-8 text-center text-foreground/50">No Paj API call logs yet.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  )
}
