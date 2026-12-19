import { useCallback, useEffect, useState } from 'react'
import { ArrowsClockwise, CheckCircle, Warning, X } from '@phosphor-icons/react'
import { Button } from './ui/Button'
import { formatNgn } from '../lib/format'
import {
  getAdminSiteAccounting,
  type AdminSiteAccounting,
  type RefundSiteAccountingSummary,
} from '../services/admin'

export function SiteAccountingModal({
  siteId,
  siteName,
  refundContext,
  onClose,
}: {
  siteId: string
  siteName?: string | null
  refundContext?: {
    amountNgn: string | null
    collectionName?: string | null
    summary?: RefundSiteAccountingSummary | null
  } | null
  onClose: () => void
}) {
  const [data, setData] = useState<AdminSiteAccounting | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await getAdminSiteAccounting(siteId)
      setData(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load site accounting.')
    } finally {
      setLoading(false)
    }
  }, [siteId])

  useEffect(() => {
    void load()
  }, [load])

  const refundAmountNum = refundContext?.amountNgn ? Number(refundContext.amountNgn) : null
  const effectiveAvailNum = data ? Number(data.summary.effectiveAvailableNgn) : null
  const canAfford =
    refundAmountNum !== null && effectiveAvailNum !== null
      ? effectiveAvailNum >= refundAmountNum
      : refundContext?.summary?.canAffordRefund ?? null
  const shortfallNum =
    refundAmountNum !== null && effectiveAvailNum !== null
      ? Math.max(0, refundAmountNum - effectiveAvailNum)
      : null

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="site-accounting-title"
        className="flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden rounded-panel border border-primary/15 bg-surface shadow-veil-lg"
      >
        <div className="flex items-center justify-between gap-3 border-b border-primary/10 px-6 py-4">
          <div className="min-w-0">
            <h3 id="site-accounting-title" className="truncate text-base font-semibold text-primary">
              Site Accounting · {data?.site.name ?? siteName ?? siteId}
            </h3>
            <p className="text-xs text-foreground/55">
              {data ? `/${data.site.slug} · ` : ''}
              Live FossaPay site wallet balance reconciled against collections, payouts, and queued refunds.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="secondary"
              loading={loading}
              leftIcon={<ArrowsClockwise size={13} />}
              onClick={() => void load()}
            >
              Refresh
            </Button>
            <button
              type="button"
              aria-label="Close site accounting modal"
              onClick={onClose}
              className="rounded-card p-1.5 text-foreground/60 hover:bg-primary/10 hover:text-primary"
            >
              <X size={16} />
            </button>
          </div>
        </div>

        <div className="overflow-y-auto p-6 space-y-5 text-xs">
          {error && (
            <p role="alert" className="rounded-card border border-red-200 bg-red-50 px-4 py-2.5 text-red-700 dark:border-red-500/30 dark:bg-red-950/40 dark:text-red-300">
              {error}
            </p>
          )}

          {loading && !data && (
            <p className="py-10 text-center text-foreground/55">Loading site accounting ledger...</p>
          )}

          {data && (
            <>
              {refundContext && refundAmountNum !== null && (
                <div
                  className={`flex items-start gap-2.5 rounded-card border px-4 py-3 ${
                    canAfford === false
                      ? 'border-red-300 bg-red-50 text-red-800 dark:border-red-500/35 dark:bg-red-950/40 dark:text-red-200'
                      : refundContext.summary?.affordabilityStatus === 'tight_with_pending'
                        ? 'border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-500/35 dark:bg-amber-950/40 dark:text-amber-200'
                        : 'border-emerald-300 bg-emerald-50 text-emerald-900 dark:border-emerald-500/35 dark:bg-emerald-950/40 dark:text-emerald-200'
                  }`}
                >
                  {canAfford === false || refundContext.summary?.affordabilityStatus === 'tight_with_pending' ? (
                    <Warning size={16} weight="fill" className="mt-0.5 shrink-0" />
                  ) : (
                    <CheckCircle size={16} weight="fill" className="mt-0.5 shrink-0" />
                  )}
                  <div className="space-y-0.5">
                    <p className="font-semibold">
                      {canAfford === false
                        ? `Insufficient site funds for ${formatNgn(refundAmountNum)} refund (short by ${formatNgn(shortfallNum ?? 0)})`
                        : refundContext.summary?.affordabilityStatus === 'tight_with_pending'
                          ? `Covers this ${formatNgn(refundAmountNum)} refund, but total queued FossaPay refunds (${formatNgn(data.summary.refundsPendingNgn)}) exceed available funds`
                          : `Site can afford this ${formatNgn(refundAmountNum)} refund`}
                    </p>
                    <p className="opacity-85">
                      {refundContext.collectionName ? `Collection: ${refundContext.collectionName} · ` : ''}
                      Effective available: {formatNgn(data.summary.effectiveAvailableNgn)} (
                      {data.summary.balanceSource === 'live_fossapay_wallet'
                        ? 'live FossaPay site wallet'
                        : 'ledger estimate'}
                      ) · Total queued FossaPay refunds: {formatNgn(data.summary.refundsPendingNgn)}
                    </p>
                  </div>
                </div>
              )}

              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <div className="rounded-card border border-primary/10 bg-background p-3">
                  <p className="text-[11px] text-foreground/55">Live Site Wallet Balance</p>
                  <p className="mt-1 font-mono text-base font-semibold text-primary">
                    {data.wallet.liveAvailableBalanceNgn !== null
                      ? formatNgn(data.wallet.liveAvailableBalanceNgn)
                      : 'Unavailable'}
                  </p>
                  <p className="mt-0.5 truncate text-[10px] text-foreground/50" title={data.wallet.liveBalanceError ?? data.wallet.walletId ?? undefined}>
                    {data.wallet.liveBalanceError
                      ? data.wallet.liveBalanceError
                      : `${data.wallet.bankName ?? 'FossaPay'} · ${data.wallet.accountNumber ?? data.wallet.walletId ?? '—'}`}
                  </p>
                </div>

                <div className="rounded-card border border-primary/10 bg-background p-3">
                  <p className="text-[11px] text-foreground/55">Net Fiat Collected</p>
                  <p className="mt-1 font-mono text-base font-semibold text-primary">
                    {formatNgn(data.summary.netCollectedNgn)}
                  </p>
                  <p className="mt-0.5 text-[10px] text-foreground/50">
                    Gross {formatNgn(data.summary.collectedGrossNgn)} · Fees {formatNgn(data.summary.checkoutFeesNgn)}
                  </p>
                </div>

                <div className="rounded-card border border-primary/10 bg-background p-3">
                  <p className="text-[11px] text-foreground/55">Payouts &amp; Completed Refunds</p>
                  <p className="mt-1 font-mono text-base font-semibold text-foreground">
                    {formatNgn(
                      Number(data.summary.payoutsCompletedNgn) +
                        Number(data.summary.fossapayRefundsCompletedNgn),
                    )}
                  </p>
                  <p className="mt-0.5 text-[10px] text-foreground/50">
                    Payouts {formatNgn(data.summary.payoutsCompletedNgn)} (in-flight {formatNgn(data.summary.payoutsInFlightNgn)}) · FP refunds {formatNgn(data.summary.fossapayRefundsCompletedNgn)}
                  </p>
                </div>

                <div className="rounded-card border border-primary/10 bg-background p-3">
                  <p className="text-[11px] text-foreground/55">Available After Queued Refunds</p>
                  <p
                    className={`mt-1 font-mono text-base font-semibold ${
                      Number(data.summary.effectiveAfterPendingRefundsNgn) < 0
                        ? 'text-red-600 dark:text-red-400'
                        : 'text-emerald-700 dark:text-emerald-400'
                    }`}
                  >
                    {formatNgn(data.summary.effectiveAfterPendingRefundsNgn)}
                  </p>
                  <p className="mt-0.5 text-[10px] text-foreground/50">
                    Queued FP refunds: {formatNgn(data.summary.refundsPendingNgn)} ({data.summary.pendingRefundCount})
                  </p>
                </div>
              </div>

              <div className="grid gap-2 rounded-card border border-primary/10 bg-primary/[0.02] p-3 sm:grid-cols-3 text-[11px]">
                <div>
                  <span className="text-foreground/55">Ledger Estimate:</span>{' '}
                  <span className="font-mono font-semibold text-foreground">{formatNgn(data.summary.ledgerAvailableNgn)}</span>
                  {data.summary.liveMinusLedgerNgn !== null && (
                    <span className="ml-1 text-foreground/50">(live Δ {formatNgn(data.summary.liveMinusLedgerNgn)})</span>
                  )}
                </div>
                <div>
                  <span className="text-foreground/55">Manual / On-chain Refunds:</span>{' '}
                  <span className="font-mono font-semibold text-foreground">{formatNgn(data.summary.manualOrOnchainRefundsCompletedNgn)}</span>
                </div>
                <div>
                  <span className="text-foreground/55">Crypto Collected (equiv.):</span>{' '}
                  <span className="font-mono font-semibold text-foreground">{formatNgn(data.summary.cryptoCollectedNgn)}</span>
                </div>
              </div>

              <div>
                <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-foreground/60">
                  Collections Breakdown ({data.collections.length})
                </h4>
                <div className="overflow-x-auto rounded-card border border-primary/10">
                  <table className="w-full min-w-[540px] text-left text-xs">
                    <thead className="border-b border-primary/10 bg-primary/[0.03] uppercase text-foreground/55">
                      <tr>
                        <th className="px-3 py-2">Collection</th>
                        <th className="px-3 py-2 text-right">Paid</th>
                        <th className="px-3 py-2 text-right">Gross</th>
                        <th className="px-3 py-2 text-right">Net</th>
                        <th className="px-3 py-2 text-right">Refunded</th>
                        <th className="px-3 py-2 text-right">Pending</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-primary/5">
                      {data.collections.map((c) => (
                        <tr key={c.collectionId}>
                          <td className="px-3 py-2">
                            <p className="font-semibold text-foreground">{c.name}</p>
                            <p className="font-mono text-[10px] text-foreground/50">/{c.slug}</p>
                          </td>
                          <td className="px-3 py-2 text-right font-mono">{c.paidCount}</td>
                          <td className="px-3 py-2 text-right font-mono">{formatNgn(c.collectedGrossNgn)}</td>
                          <td className="px-3 py-2 text-right font-mono font-semibold text-primary">{formatNgn(c.netCollectedNgn)}</td>
                          <td className="px-3 py-2 text-right font-mono text-amber-700 dark:text-amber-300">{formatNgn(c.refundedCompletedNgn)}</td>
                          <td className="px-3 py-2 text-right font-mono text-foreground/70">{formatNgn(c.refundsPendingNgn)}</td>
                        </tr>
                      ))}
                      {data.collections.length === 0 && (
                        <tr>
                          <td colSpan={6} className="px-3 py-6 text-center text-foreground/50">
                            No collections created for this site yet.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
