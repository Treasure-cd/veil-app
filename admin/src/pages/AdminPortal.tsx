import { useCallback, useEffect, useState, type ReactNode } from 'react'
import {
  ArrowCounterClockwise,
  ArrowsClockwise,
  ArrowSquareOut,
  Bell,
  CheckCircle,
  MagnifyingGlass,
  Moon,
  SignOut,
  Sun,
  Timer,
  Warning,
  Wrench,
} from '@phosphor-icons/react'
import { useAdminAuth } from '../auth/AdminAuthProvider'
import Logo from '../components/Logo'
import { BroadcastsView } from '../components/BroadcastsView'
import { PajOpsView } from '../components/PajOpsView'
import {
  MerchantsView,
  PayrollAndFiatView,
  SitesView,
  TeamAndAuditView,
  WebhooksAndWhatsAppView,
} from '../components/PlatformViews'
import { RefundModal } from '../components/RefundModal'
import { RefundsView } from '../components/RefundsView'
import { AdminMultisigView } from '../modules/solana-multisig/AdminMultisigView'
import { AdminTestnetBanner } from '../modules/solana-multisig/AdminTestnetBanner'
import { isAdminMultisigEnabled } from '../modules/solana-multisig/config'
import { Button } from '../components/ui/Button'
import {
  formatDateTime,
  formatNgn,
  formatTokenAmount,
  solanaExplorerTxUrl,
  truncateAddress,
} from '../lib/format'
import {
  expireAdminFlowCheckout,
  getAdminFlowDetail,
  getAdminOverview,
  getProviderHealth,
  listAdminFlows,
  notifyAdminMerchant,
  reconcileAdminFlow,
  resolveAdminAnomaly,
  retryAdminPayout,
  verifySignatureRecovery,
  type AdminDecisionRecord,
  type AdminFlowDetail,
  type AdminFlowSummary,
  type AdminOverview,
  type ProviderHealthResponse,
  type VerifySignatureRecoveryResponse,
} from '../services/admin'

type AdminTab =
  | 'flows'
  | 'paj'
  | 'refunds'
  | 'multisig'
  | 'merchants'
  | 'sites'
  | 'payroll'
  | 'webhooks'
  | 'broadcasts'
  | 'team'

const STATUS_FILTERS = [
  { key: 'all', label: 'All' },
  { key: 'anomalies', label: 'Anomalies' },
  { key: 'settling', label: 'Settling' },
  { key: 'settled', label: 'Settled' },
  { key: 'awaiting_claim', label: 'Awaiting claim' },
  { key: 'pending', label: 'Pending' },
  { key: 'expired', label: 'Expired' },
  { key: 'failed', label: 'Failed' },
] as const

const STATUS_BADGE: Record<string, string> = {
  settled: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300',
  settling: 'bg-primary/10 text-primary',
  awaiting_claim: 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300',
  pending: 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300',
  expired: 'bg-foreground/10 text-foreground/70',
  failed: 'bg-red-100 text-red-700 dark:bg-red-500/15 dark:text-red-300',
}

const TRACE_BADGE: Record<string, string> = {
  ok: 'bg-emerald-500',
  warn: 'bg-amber-500',
  error: 'bg-red-500',
  info: 'bg-primary/60',
}

const DECISION_BADGE: Record<string, { label: string; className: string }> = {
  valid: {
    label: 'Signature valid',
    className: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300',
  },
  invalid: {
    label: 'Signature invalid',
    className: 'bg-red-100 text-red-700 dark:bg-red-500/15 dark:text-red-300',
  },
  unknown_key: {
    label: 'Unknown signing key',
    className: 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300',
  },
}

function DecisionRecordPanel({ record, token }: { record: AdminDecisionRecord; token: string }) {
  const badge = DECISION_BADGE[record.signatureStatus] ?? {
    label: record.signatureStatus,
    className: 'bg-foreground/10 text-foreground/70',
  }
  const parsed = record.parsed ?? {}
  return (
    <div className="space-y-2.5 rounded-panel border border-primary/15 bg-background/60 p-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs font-semibold text-primary">WhatsApp provenance</p>
        <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${badge.className}`}>
          {badge.label}
        </span>
      </div>

      <div className="grid gap-1.5 text-xs">
        <div className="flex flex-wrap justify-between gap-2">
          <span className="text-foreground/50">Parser</span>
          <span className="font-mono text-foreground">
            {record.parserSource}
            {record.parserModel ? ` · ${record.parserModel}` : ''}
          </span>
        </div>
        <div className="flex flex-wrap justify-between gap-2">
          <span className="text-foreground/50">Parsed amount</span>
          <span className="font-medium text-foreground">{formatNgn(parsed.amountNgn)}</span>
        </div>
        <div className="flex flex-wrap justify-between gap-2">
          <span className="text-foreground/50">Memo</span>
          <span className="font-medium text-foreground">{parsed.memo || '—'}</span>
        </div>
        <div className="flex flex-wrap justify-between gap-2">
          <span className="text-foreground/50">Receive mode</span>
          <span className="text-foreground">
            {parsed.receiveMode || '—'}
            {parsed.cryptoOnly ? ' · USDC only' : ''}
          </span>
        </div>
        <div className="flex flex-wrap justify-between gap-2">
          <span className="text-foreground/50">Rate used</span>
          <span className="text-foreground">
            {record.rateNgnPerToken ? `${formatNgn(record.rateNgnPerToken)} / ${token}` : '—'}
          </span>
        </div>
        <div className="flex flex-wrap justify-between gap-2">
          <span className="text-foreground/50">Recorded</span>
          <span className="text-foreground">{formatDateTime(record.createdAt)}</span>
        </div>
        <div className="flex flex-wrap justify-between gap-2">
          <span className="text-foreground/50">Signing key</span>
          <span className="font-mono text-foreground" title={record.signingKeyId}>
            {truncateAddress(record.signingKeyId, 6)}
          </span>
        </div>
      </div>

      {parsed.amountError && (
        <p className="rounded-panel bg-red-50 p-2 text-xs leading-relaxed text-red-700 dark:bg-red-950/30 dark:text-red-300">
          Parser warning: {parsed.amountError}
        </p>
      )}

      <div>
        <p className="mb-1 text-[11px] font-medium uppercase tracking-wider text-foreground/45">Message</p>
        {record.messageTextStored && record.messageText ? (
          <p className="whitespace-pre-wrap break-words rounded-panel bg-surface p-2.5 text-xs leading-relaxed text-foreground/80">
            {record.messageText}
          </p>
        ) : (
          <p className="text-xs text-foreground/45">Not stored: hash only</p>
        )}
      </div>

      <div>
        <p className="mb-1 text-[11px] font-medium uppercase tracking-wider text-foreground/45">Message SHA-256</p>
        <p className="break-all font-mono text-[11px] leading-relaxed text-foreground/60">{record.messageSha256}</p>
      </div>
    </div>
  )
}

function KpiCard({ label, children }: { label: string; children: ReactNode }) {
  return (
    <article className="rounded-panel border border-primary/10 bg-surface p-5">
      <p className="mb-1.5 text-xs font-medium text-foreground/55">{label}</p>
      {children}
    </article>
  )
}

export function AdminPortal() {
  const { admin, logout } = useAdminAuth()
  const [tab, setTab] = useState<AdminTab>('flows')
  const [dark, setDark] = useState(() => document.documentElement.classList.contains('dark'))

  const [overview, setOverview] = useState<AdminOverview | null>(null)
  const [health, setHealth] = useState<ProviderHealthResponse | null>(null)
  const [flows, setFlows] = useState<AdminFlowSummary[]>([])
  const [flowsTotal, setFlowsTotal] = useState(0)
  const [statusFilter, setStatusFilter] = useState('all')
  const [railFilter, setRailFilter] = useState('all')
  const [searchQuery, setSearchQuery] = useState('')
  const [debouncedQuery, setDebouncedQuery] = useState('')

  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [detail, setDetail] = useState<AdminFlowDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)

  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [actionBusy, setActionBusy] = useState<string | null>(null)
  const [actionFeedback, setActionFeedback] = useState<string | null>(null)

  const [refundOpen, setRefundOpen] = useState(false)

  // Signature recovery state
  const [recoverySig, setRecoverySig] = useState('')
  const [recoveryRail, setRecoveryRail] = useState<'direct' | 'paj' | 'umbra'>('direct')
  const [ignoreExpiry, setIgnoreExpiry] = useState(false)
  const [recoveryNote, setRecoveryNote] = useState('')
  const [dryRunResult, setDryRunResult] = useState<VerifySignatureRecoveryResponse | null>(null)

  const canSupport = admin ? admin.role !== 'readonly' : false
  const canOps = admin ? admin.role === 'ops_admin' || admin.role === 'super_admin' : false

  useEffect(() => {
    const id = window.setTimeout(() => setDebouncedQuery(searchQuery), 220)
    return () => window.clearTimeout(id)
  }, [searchQuery])

  const loadWorkspace = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [ov, fl] = await Promise.all([
        getAdminOverview(),
        listAdminFlows({ status: statusFilter, rail: railFilter, q: debouncedQuery, limit: 80 }),
      ])
      setOverview(ov)
      setFlows(fl.items)
      setFlowsTotal(fl.total)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load admin overview.')
    } finally {
      setLoading(false)
    }
  }, [statusFilter, railFilter, debouncedQuery])

  const loadHealth = useCallback(async () => {
    try {
      const h = await getProviderHealth()
      setHealth(h)
    } catch {
      // non-fatal
    }
  }, [])

  useEffect(() => {
    void loadWorkspace()
    void loadHealth()
  }, [loadWorkspace, loadHealth])

  const inspectFlow = useCallback(async (intentId: string) => {
    setTab('flows')
    setSelectedId(intentId)
    setDetailLoading(true)
    setDryRunResult(null)
    setActionFeedback(null)
    try {
      const data = await getAdminFlowDetail(intentId)
      setDetail(data)
      setRecoveryRail(data.primaryPaj ? 'paj' : data.receiveMode === 'private' ? 'umbra' : 'direct')
      setRecoverySig(data.fundSignature ?? data.primaryPaj?.txSignature ?? '')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load flow trace.')
    } finally {
      setDetailLoading(false)
    }
  }, [])

  function toggleTheme() {
    const next = !dark
    setDark(next)
    document.documentElement.classList.toggle('dark', next)
    document.documentElement.style.colorScheme = next ? 'dark' : 'light'
    try {
      localStorage.setItem('veil-admin-theme', next ? 'dark' : 'light')
    } catch {
      // ignore
    }
  }

  async function runFlowAction(
    key: string,
    fn: () => Promise<AdminFlowDetail>,
    successMsg: string,
  ) {
    setActionBusy(key)
    setActionFeedback(null)
    setError(null)
    try {
      const updated = await fn()
      setDetail(updated)
      setActionFeedback(successMsg)
      await loadWorkspace()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Action failed.')
    } finally {
      setActionBusy(null)
    }
  }

  async function handleVerifySignature(dryRun: boolean) {
    if (!detail || !recoverySig.trim()) return
    setActionBusy(dryRun ? 'verify_dry' : 'verify_apply')
    setActionFeedback(null)
    setError(null)
    try {
      const res = await verifySignatureRecovery(detail.id, {
        signature: recoverySig.trim(),
        rail: recoveryRail,
        pajOfframpOrderId: recoveryRail === 'paj' ? detail.primaryPaj?.id : undefined,
        dryRun,
        ignoreExpiryWindow: ignoreExpiry,
        note: recoveryNote.trim() || undefined,
      })
      setDryRunResult(res)
      setDetail(res.flow)
      if (res.applied) {
        setActionFeedback('Signature verified and applied to recover payment intent.')
        await loadWorkspace()
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Signature verification failed.')
    } finally {
      setActionBusy(null)
    }
  }

  const masterWalletBal =
    health?.fossapay.masterWallet?.availableBalance ?? health?.fossapay.masterWallet?.balance

  return (
    <div className="min-h-dvh pb-12">
      <AdminTestnetBanner />
      <header className="sticky top-0 z-20 border-b border-primary/10 bg-background/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6 lg:px-8">
          <div className="flex items-center gap-3">
            <Logo className="h-5" />
            <span className="rounded-pill bg-primary/10 px-2.5 py-0.5 text-xs font-semibold text-primary">
              Admin Console
            </span>
            {overview && (
              <span className="hidden rounded-pill border border-primary/15 px-2.5 py-0.5 font-mono text-[11px] text-foreground/70 sm:inline">
                {overview.network}
              </span>
            )}
          </div>

          {/* Live provider health pills */}
          <div className="flex flex-wrap items-center gap-2 text-xs">
            {health && (
              <>
                <span className="inline-flex items-center gap-1.5 rounded-pill border border-primary/10 bg-surface px-2.5 py-1">
                  <span className={`size-2 rounded-full ${health.fossapay.ok ? 'bg-emerald-500' : 'bg-red-500'}`} />
                  FossaPay{masterWalletBal !== undefined ? `: ${formatNgn(String(masterWalletBal))}` : ''}
                </span>
                <span className="inline-flex items-center gap-1.5 rounded-pill border border-primary/10 bg-surface px-2.5 py-1">
                  <span className={`size-2 rounded-full ${health.pajcash.ok ? 'bg-emerald-500' : 'bg-amber-500'}`} />
                  Paj Cash
                </span>
                <span className="hidden items-center gap-1.5 rounded-pill border border-primary/10 bg-surface px-2.5 py-1 sm:inline-flex">
                  <span className={`size-2 rounded-full ${health.solana.ok ? 'bg-emerald-500' : 'bg-red-500'}`} />
                  Solana {health.solana.slot ? `#${health.solana.slot}` : ''}
                </span>
              </>
            )}

            <button
              type="button"
              onClick={toggleTheme}
              aria-label="Toggle theme"
              className="flex size-9 items-center justify-center rounded-card border border-primary/10 bg-surface text-foreground/75 hover:text-primary"
            >
              {dark ? <Sun size={16} /> : <Moon size={16} />}
            </button>

            {admin && (
              <div className="flex items-center gap-2 rounded-pill border border-primary/15 bg-surface py-1 pl-3 pr-1.5">
                <span className="max-w-[16ch] truncate font-mono text-[11px] text-foreground">
                  {admin.email ?? truncateAddress(admin.walletAddress || admin.id)}
                </span>
                <span className="rounded-pill bg-primary/10 px-2 py-0.5 font-mono text-[10px] font-semibold text-primary">
                  {admin.role}
                </span>
                <button
                  type="button"
                  onClick={() => void logout()}
                  title="Sign out"
                  aria-label="Sign out"
                  className="rounded-pill p-1 text-foreground/60 hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-950/40"
                >
                  <SignOut size={14} />
                </button>
              </div>
            )}
          </div>
        </div>

        {/* Section Tabs */}
        <div className="mx-auto flex max-w-[1600px] items-center justify-between gap-3 overflow-x-auto border-t border-primary/5 px-4 py-2 sm:px-6 lg:px-8">
          <nav className="flex items-center gap-1" role="tablist" aria-label="Admin sections">
            {(
              [
                { key: 'flows', label: 'Flows & Traces' },
                { key: 'paj', label: 'Paj Cash Trace' },
                { key: 'refunds', label: `Refunds${overview?.pendingRefundCount ? ` (${overview.pendingRefundCount})` : ''}` },
                ...(isAdminMultisigEnabled() ? [{ key: 'multisig' as const, label: 'On-Chain Multisig' }] : []),
                { key: 'merchants', label: 'Merchants' },
                { key: 'sites', label: 'Sites' },
                { key: 'payroll', label: 'Payroll & Fiat' },
                { key: 'webhooks', label: 'Webhooks & WA' },
                { key: 'broadcasts', label: 'Broadcasts' },
                { key: 'team', label: 'Team & Audit' },
              ] as const
            ).map((item) => (
              <button
                key={item.key}
                type="button"
                role="tab"
                aria-selected={tab === item.key}
                onClick={() => setTab(item.key)}
                className={`shrink-0 rounded-pill px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                  tab === item.key
                    ? 'bg-primary-action text-white'
                    : 'text-foreground/65 hover:bg-primary/5 hover:text-primary'
                }`}
              >
                {item.label}
              </button>
            ))}
          </nav>

          <Button
            size="sm"
            variant="secondary"
            loading={loading}
            leftIcon={<ArrowsClockwise size={14} />}
            onClick={() => {
              void loadWorkspace()
              void loadHealth()
            }}
          >
            Refresh
          </Button>
        </div>
      </header>

      <main className="mx-auto max-w-[1600px] space-y-6 px-4 pt-6 sm:px-6 lg:px-8">
        {error && (
          <p role="alert" className="rounded-card border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700 dark:border-red-500/30 dark:bg-red-950/45 dark:text-red-300">
            {error}
          </p>
        )}
        {actionFeedback && (
          <p role="status" className="rounded-card border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-950/40 dark:text-emerald-300">
            {actionFeedback}
          </p>
        )}

        {overview && (
          <section aria-label="Platform metrics" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard label="Total Platform Volume">
              <div className="font-mono text-2xl font-semibold tabular-nums text-primary">
                {formatNgn(overview.totalVolumeNgn)}
              </div>
              <p className="mt-1.5 text-xs text-foreground/55">
                {overview.totalIntents.toLocaleString()} intents · {overview.traceEventCount.toLocaleString()} trace events
              </p>
            </KpiCard>

            <KpiCard label="Settled vs Refunded">
              <div className="font-mono text-2xl font-semibold tabular-nums text-emerald-700 dark:text-emerald-400">
                {formatNgn(overview.settledVolumeNgn)}
              </div>
              <p className="mt-1.5 text-xs text-foreground/55">
                {formatNgn(overview.inFlightVolumeNgn)} in-flight · {formatNgn(overview.refundedVolumeNgn)} refunded
              </p>
            </KpiCard>

            <KpiCard label="Active Anomalies">
              <div className={`font-mono text-2xl font-semibold tabular-nums ${overview.anomalousIntentCount > 0 ? 'text-red-600 dark:text-red-400' : 'text-primary'}`}>
                {overview.anomalousIntentCount.toLocaleString()}
              </div>
              <div className="mt-1.5 flex items-center justify-between gap-2 text-xs text-foreground/55">
                <span>Drifts, duplicates, or stuck payouts</span>
                {overview.anomalousIntentCount > 0 && (
                  <button
                    type="button"
                    onClick={() => {
                      setTab('flows')
                      setStatusFilter('anomalies')
                    }}
                    className="font-semibold text-primary hover:underline"
                  >
                    Filter
                  </button>
                )}
              </div>
            </KpiCard>

            <KpiCard label="Paj Cash &amp; Rails">
              <div className="font-mono text-2xl font-semibold tabular-nums text-primary">
                {overview.pajOrderCount.toLocaleString()} Paj orders
              </div>
              <p className="mt-1.5 text-xs text-foreground/55">
                Paj {overview.railCounts.paj ?? 0} · FossaPay {overview.railCounts.fossapay ?? 0} · Solana {overview.railCounts.crypto ?? 0}
              </p>
            </KpiCard>
          </section>
        )}

        {tab === 'flows' && (
          <div className="grid gap-6 xl:grid-cols-[1.1fr_0.9fr] xl:items-start">
            {/* Flows List */}
            <section className="rounded-panel border border-primary/10 bg-surface">
              <div className="space-y-3 border-b border-primary/10 p-4 sm:p-5">
                <div className="flex flex-wrap items-center gap-3">
                  <div className="relative min-w-0 flex-1 basis-56">
                    <MagnifyingGlass size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-foreground/40" />
                    <input
                      type="search"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      placeholder="Search ref, ID, email, wallet, signature, FossaPay/Paj ref..."
                      className="h-10 w-full rounded-card border border-primary/15 bg-background pl-9 pr-3 text-sm outline-none focus:border-primary/40"
                    />
                  </div>
                  <select
                    aria-label="Filter by rail"
                    value={railFilter}
                    onChange={(e) => setRailFilter(e.target.value)}
                    className="h-10 rounded-card border border-primary/15 bg-background px-3 text-xs font-medium"
                  >
                    <option value="all">All rails</option>
                    <option value="paj">Paj Cash</option>
                    <option value="fossapay">FossaPay</option>
                    <option value="crypto">Direct Solana</option>
                    <option value="unpaid">Unpaid</option>
                  </select>
                </div>

                <div className="flex flex-wrap gap-1.5">
                  {STATUS_FILTERS.map((f) => (
                    <button
                      key={f.key}
                      type="button"
                      onClick={() => setStatusFilter(f.key)}
                      className={`rounded-pill px-3 py-1 text-xs font-medium transition-colors ${
                        statusFilter === f.key
                          ? 'bg-primary text-white'
                          : 'bg-primary/5 text-foreground/70 hover:bg-primary/10 hover:text-primary'
                      }`}
                    >
                      {f.label}
                    </button>
                  ))}
                  <span className="ml-auto self-center text-xs text-foreground/45">
                    {flowsTotal.toLocaleString()} matching
                  </span>
                </div>
              </div>

              {flows.length === 0 ? (
                <p className="px-6 py-12 text-center text-sm text-foreground/50">
                  No payment flows match the selected filters.
                </p>
              ) : (
                <ul className="divide-y divide-primary/5">
                  {flows.map((flow) => (
                    <li key={flow.id}>
                      <button
                        type="button"
                        onClick={() => void inspectFlow(flow.id)}
                        className={`flex w-full flex-wrap items-center justify-between gap-3 px-4 py-3.5 text-left transition-colors sm:px-5 ${
                          selectedId === flow.id ? 'bg-primary/[0.07]' : 'hover:bg-primary/[0.03]'
                        }`}
                      >
                        <div className="min-w-0 flex-1 basis-52">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="truncate text-sm font-semibold text-foreground">
                              {flow.memo || flow.merchantRef}
                            </span>
                            <span className={`inline-flex rounded-pill px-2 py-0.5 text-[11px] font-medium ${STATUS_BADGE[flow.settlementStatus] ?? 'bg-foreground/10'}`}>
                              {flow.settlementStatus.replace('_', ' ')}
                            </span>
                            {flow.refundStatus !== 'none' && (
                              <span className="inline-flex rounded-pill bg-primary/10 px-2 py-0.5 text-[11px] font-semibold text-primary">
                                refund: {flow.refundStatus.replace('_', ' ')}
                              </span>
                            )}
                            {flow.anomalies.length > 0 && (
                              <span className="inline-flex items-center gap-1 rounded-pill bg-red-100 px-2 py-0.5 text-[11px] font-semibold text-red-700 dark:bg-red-500/15 dark:text-red-300">
                                <Warning size={12} weight="fill" />
                                {flow.anomalies.length}
                              </span>
                            )}
                          </div>
                          <p className="mt-1 truncate text-xs text-foreground/55">
                            <span className="font-mono">{flow.merchantRef}</span>
                            {' · '}
                            <span>{flow.settlementTarget.toUpperCase()}</span>
                            {flow.paidVia ? ` · via ${flow.paidVia}` : ''}
                            {flow.merchantEmail ? ` · ${flow.merchantEmail}` : ''}
                            {flow.merchantAddress ? ` · ${truncateAddress(flow.merchantAddress)}` : ''}
                            {' · '}
                            <span>{flow.traceCount} events</span>
                          </p>
                        </div>

                        <div className="text-right">
                          <p className="font-mono text-sm font-semibold tabular-nums text-primary">
                            {formatNgn(flow.amountNgn)}
                          </p>
                          <p className="font-mono text-xs text-foreground/50">
                            {formatTokenAmount(flow.tokenAmount)} {flow.token}
                          </p>
                        </div>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            {/* Right: Flow Inspector, Controls & Refunds */}
            <aside className="rounded-panel border border-primary/10 bg-surface p-5 xl:sticky xl:top-28 sm:p-6">
              {detailLoading ? (
                <div className="space-y-3 animate-pulse">
                  <div className="h-6 w-2/3 rounded bg-primary/10" />
                  <div className="h-24 rounded-card bg-primary/5" />
                  <div className="h-44 rounded-card bg-primary/5" />
                </div>
              ) : !detail ? (
                <div className="py-12 text-center">
                  <Wrench size={32} weight="duotone" className="mx-auto text-primary/60" />
                  <h2 className="mt-3 text-base font-semibold text-primary">Select a payment flow</h2>
                  <p className="mt-1 text-xs leading-relaxed text-foreground/55">
                    Click any payment on the left to inspect its multi-rail trace, Paj orders, webhooks, and trigger recovery or refunds.
                  </p>
                </div>
              ) : (
                <div className="space-y-5">
                  <div className="flex flex-wrap items-start justify-between gap-3 border-b border-primary/10 pb-4">
                    <div className="min-w-0">
                      <p className="font-mono text-xs text-foreground/50">{detail.id}</p>
                      <h2 className="mt-0.5 truncate text-lg font-semibold text-primary">
                        {detail.memo || detail.merchantRef}
                      </h2>
                      <p className="mt-1 text-xs text-foreground/60">
                        Status: <span className="font-semibold text-foreground">{detail.intentStatus}</span>
                        {' · '}Target: <span className="uppercase">{detail.settlementTarget}</span>
                        {detail.paidVia ? ` · Paid via ${detail.paidVia}` : ''}
                      </p>
                    </div>
                    <div className="text-right">
                      <p className="font-mono text-lg font-semibold text-primary">{formatNgn(detail.amountNgn)}</p>
                      <p className="font-mono text-xs text-foreground/55">
                        {formatTokenAmount(detail.tokenAmount)} {detail.token}
                      </p>
                    </div>
                  </div>

                  {detail.anomalies.length > 0 && (
                    <div className="space-y-2 rounded-card border border-red-200 bg-red-50/70 p-3.5 dark:border-red-500/30 dark:bg-red-950/30">
                      <p className="flex items-center gap-1.5 text-xs font-semibold text-red-700 dark:text-red-300">
                        <Warning size={15} weight="fill" />
                        Detected anomalies
                      </p>
                      {detail.anomalies.map((a, idx) => (
                        <p key={`${a.code}-${idx}`} className="text-xs leading-relaxed text-red-800 dark:text-red-200">
                          <span className="font-mono font-semibold">[{a.code}]</span> {a.message}
                        </p>
                      ))}
                    </div>
                  )}

                  {/* Operational Controls & Refund Trigger */}
                  {canSupport && (
                    <div className="flex flex-wrap gap-2">
                      <Button
                        size="sm"
                        variant="secondary"
                        loading={actionBusy === 'reconcile'}
                        disabled={Boolean(actionBusy)}
                        leftIcon={<ArrowsClockwise size={14} />}
                        onClick={() =>
                          void runFlowAction(
                            'reconcile',
                            () => reconcileAdminFlow(detail.id),
                            'Reconciled all payment rails and updated trace.',
                          )
                        }
                      >
                        Reconcile Rails
                      </Button>

                      {canOps &&
                        detail.settlementTarget === 'fiat' &&
                        detail.checkouts.some((c) => c.status === 'completed') && (
                          <Button
                            size="sm"
                            loading={actionBusy === 'retry_payout'}
                            disabled={Boolean(actionBusy)}
                            onClick={() =>
                              void runFlowAction(
                                'retry_payout',
                                () => retryAdminPayout(detail.id),
                                'Triggered fresh FossaPay settlement payout attempt.',
                              )
                            }
                          >
                            Retry Payout
                          </Button>
                        )}

                      {canOps &&
                        detail.checkouts.some((c) => c.status === 'pending' || c.status === 'processing') && (
                          <Button
                            size="sm"
                            variant="secondary"
                            loading={actionBusy === 'expire_chk'}
                            disabled={Boolean(actionBusy)}
                            leftIcon={<Timer size={14} />}
                            onClick={() =>
                              void runFlowAction(
                                'expire_chk',
                                () => expireAdminFlowCheckout(detail.id),
                                'Expired pending FossaPay checkout.',
                              )
                            }
                          >
                            Expire Checkout
                          </Button>
                        )}

                      <Button
                        size="sm"
                        variant="danger"
                        disabled={Boolean(actionBusy)}
                        leftIcon={<ArrowCounterClockwise size={14} />}
                        onClick={() => setRefundOpen(true)}
                      >
                        Trigger Refund
                      </Button>

                      <Button
                        size="sm"
                        variant="secondary"
                        loading={actionBusy === 'notify'}
                        disabled={Boolean(actionBusy)}
                        leftIcon={<Bell size={14} />}
                        onClick={() =>
                          void runFlowAction(
                            'notify',
                            () => notifyAdminMerchant(detail.id),
                            'Re-sent merchant payment notification.',
                          )
                        }
                      >
                        Notify Merchant
                      </Button>

                      {canOps && (
                        <Button
                          size="sm"
                          variant="secondary"
                          loading={actionBusy === 'resolve'}
                          disabled={Boolean(actionBusy)}
                          leftIcon={<CheckCircle size={14} />}
                          onClick={() => {
                            const note = window.prompt('Ops resolution / audit note:')
                            if (note && note.trim().length >= 3) {
                              void runFlowAction(
                                'resolve',
                                () => resolveAdminAnomaly(detail.id, note.trim(), detail.anomalies[0]?.code),
                                'Recorded ops resolution note in trace.',
                              )
                            }
                          }}
                        >
                          Add Ops Note
                        </Button>
                      )}
                    </div>
                  )}

                  {/* Addresses */}
                  <div className="grid gap-2 rounded-card bg-background p-3.5 text-xs">
                    <div className="flex flex-wrap justify-between gap-2">
                      <span className="text-foreground/50">Merchant</span>
                      <span className="font-mono text-foreground">{detail.merchantAddress ?? '—'}</span>
                    </div>
                    <div className="flex flex-wrap justify-between gap-2">
                      <span className="text-foreground/50">Destination</span>
                      <span className="font-mono text-foreground">{detail.recipientAddress}</span>
                    </div>
                    {detail.bankAccount && (
                      <div className="flex flex-wrap justify-between gap-2">
                        <span className="text-foreground/50">Merchant bank</span>
                        <span className="font-medium text-foreground">
                          {detail.bankAccount.bankName} · {detail.bankAccount.accountNumber} ({detail.bankAccount.accountName})
                        </span>
                      </div>
                    )}
                    {detail.fundSignature && (
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-foreground/50">Fund signature</span>
                        <a
                          href={solanaExplorerTxUrl(detail.fundSignature)}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 font-mono text-primary hover:underline"
                        >
                          {truncateAddress(detail.fundSignature, 8)}
                          <ArrowSquareOut size={12} />
                        </a>
                      </div>
                    )}
                  </div>

                  {/* Refunds linked to this flow */}
                  {detail.refunds.length > 0 && (
                    <div className="space-y-1.5">
                      <p className="text-xs font-semibold uppercase tracking-wider text-foreground/50">
                        Refunds ({detail.refunds.length})
                      </p>
                      {detail.refunds.map((r) => (
                        <div key={r.id} className="flex items-center justify-between rounded-card bg-background px-3 py-2 text-xs">
                          <span>
                            {r.rail} · {r.reasonCode}
                          </span>
                          <span className="font-mono font-semibold text-primary">
                            {r.amountNgn ? formatNgn(r.amountNgn) : ''} ({r.status})
                          </span>
                        </div>
                      ))}
                    </div>
                  )}

                  {/* Signature Recovery */}
                  {canSupport && (
                    <div className="space-y-2.5 rounded-card border border-primary/15 bg-background/60 p-3.5">
                      <p className="text-xs font-semibold text-primary">On-chain Signature Verification &amp; Recovery</p>
                      <input
                        type="text"
                        value={recoverySig}
                        onChange={(e) => setRecoverySig(e.target.value)}
                        placeholder="Solana transaction signature..."
                        className="h-9 w-full rounded-card border border-primary/15 bg-surface px-3 font-mono text-xs outline-none focus:border-primary/40"
                      />
                      <div className="flex flex-wrap items-center gap-2">
                        <select
                          value={recoveryRail}
                          onChange={(e) => setRecoveryRail(e.target.value as 'direct' | 'paj' | 'umbra')}
                          className="h-9 rounded-card border border-primary/15 bg-surface px-2.5 text-xs"
                        >
                          <option value="direct">Direct wallet</option>
                          <option value="paj">Paj deposit</option>
                          <option value="umbra">Umbra private</option>
                        </select>
                        <label className="inline-flex items-center gap-1.5 text-xs text-foreground/70">
                          <input
                            type="checkbox"
                            checked={ignoreExpiry}
                            onChange={(e) => setIgnoreExpiry(e.target.checked)}
                            className="accent-primary"
                          />
                          Ignore expiry
                        </label>
                      </div>
                      <input
                        type="text"
                        value={recoveryNote}
                        onChange={(e) => setRecoveryNote(e.target.value)}
                        placeholder="Audit note (ticket / reason)..."
                        className="h-9 w-full rounded-card border border-primary/15 bg-surface px-3 text-xs outline-none focus:border-primary/40"
                      />
                      <div className="flex flex-wrap gap-2">
                        <Button
                          size="sm"
                          variant="secondary"
                          loading={actionBusy === 'verify_dry'}
                          disabled={!recoverySig.trim() || Boolean(actionBusy)}
                          onClick={() => void handleVerifySignature(true)}
                        >
                          Dry-run verify
                        </Button>
                        {canOps && (
                          <Button
                            size="sm"
                            loading={actionBusy === 'verify_apply'}
                            disabled={!recoverySig.trim() || Boolean(actionBusy)}
                            onClick={() => void handleVerifySignature(false)}
                          >
                            Verify &amp; apply
                          </Button>
                        )}
                      </div>
                      {dryRunResult && (
                        <div className="rounded-card bg-surface p-2.5 text-xs">
                          <p>
                            With memo: <strong>{dryRunResult.matchedWithMemo ? 'Matched' : 'No'}</strong> · Amount/dest only:{' '}
                            <strong>{dryRunResult.matchedWithoutMemo ? 'Matched' : 'No'}</strong>
                          </p>
                        </div>
                      )}
                    </div>
                  )}

                  {/* Audit Trace Timeline */}
                  <div>
                    <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-foreground/50">
                      Audit Trace Timeline ({detail.traces.length})
                    </p>
                    <ol className="space-y-2.5 border-l border-primary/15 pl-3.5">
                      {detail.traces.map((t) => (
                        <li key={t.id} className="relative">
                          <span
                            className={`absolute -left-[1.15rem] top-1.5 size-2 rounded-full ${TRACE_BADGE[t.status] ?? TRACE_BADGE.info}`}
                            aria-hidden="true"
                          />
                          <div className="flex flex-wrap items-baseline justify-between gap-2 text-xs">
                            <span className="font-semibold text-foreground">{t.summary}</span>
                            <span className="font-mono text-[11px] text-foreground/45">{formatDateTime(t.createdAt)}</span>
                          </div>
                          <p className="mt-0.5 font-mono text-[11px] text-foreground/55">
                            {t.source}/{t.eventType}
                            {t.requestId ? ` · req:${t.requestId.slice(0, 8)}` : ''}
                          </p>
                        </li>
                      ))}
                      {detail.traces.length === 0 && (
                        <li className="text-xs text-foreground/45">No trace events recorded.</li>
                      )}
                    </ol>
                  </div>

                  {/* WhatsApp-signed decision provenance */}
                  {detail.decisionRecord && (
                    <DecisionRecordPanel record={detail.decisionRecord} token={detail.token} />
                  )}
                </div>
              )}
            </aside>
          </div>
        )}

        {tab === 'paj' && admin && (
          <PajOpsView adminRole={admin.role} onJumpToFlow={(id) => void inspectFlow(id)} />
        )}

        {tab === 'refunds' && admin && (
          <RefundsView
            currentAdminId={admin.id}
            adminRole={admin.role}
            onJumpToFlow={(id) => void inspectFlow(id)}
          />
        )}

        {tab === 'multisig' && isAdminMultisigEnabled() && <AdminMultisigView />}

        {tab === 'merchants' && admin && <MerchantsView adminRole={admin.role} />}
        {tab === 'sites' && admin && <SitesView adminRole={admin.role} />}
        {tab === 'payroll' && admin && <PayrollAndFiatView adminRole={admin.role} />}
        {tab === 'webhooks' && admin && <WebhooksAndWhatsAppView adminRole={admin.role} />}
        {tab === 'broadcasts' && admin && <BroadcastsView adminRole={admin.role} />}
        {tab === 'team' && <TeamAndAuditView />}
      </main>

      {detail && admin && (
        <RefundModal
          open={refundOpen}
          flow={detail}
          adminRole={admin.role}
          dualApprovalThresholdNgn={overview?.dualApprovalThresholdNgn ?? 10000}
          onClose={() => setRefundOpen(false)}
          onCreated={async () => {
            setActionFeedback('Refund record submitted.')
            const updated = await getAdminFlowDetail(detail.id)
            setDetail(updated)
            await loadWorkspace()
          }}
        />
      )}
    </div>
  )
}
