import { useCallback, useEffect, useState } from 'react'
import { ArrowsClockwise, Bank, Check, Play, Warning, X } from '@phosphor-icons/react'
import { Button } from './ui/Button'
import { SiteAccountingModal } from './SiteAccountingModal'
import { formatDateTime, formatNgn, truncateAddress } from '../lib/format'
import {
  approveAdminRefund,
  executeAdminRefund,
  listAdminRefunds,
  reconcileAdminRefund,
  rejectAdminRefund,
  type AdminRole,
  type RefundItem,
} from '../services/admin'

const REFUND_BADGE: Record<string, string> = {
  requested: 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300',
  approved: 'bg-primary/10 text-primary',
  processing: 'bg-primary/15 text-primary',
  completed: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300',
  failed: 'bg-red-100 text-red-700 dark:bg-red-500/15 dark:text-red-300',
  rejected: 'bg-foreground/10 text-foreground/65',
}

export function RefundsView({
  currentAdminId,
  adminRole,
  onJumpToFlow,
}: {
  currentAdminId: string
  adminRole: AdminRole
  onJumpToFlow: (intentId: string) => void
}) {
  const [statusFilter, setStatusFilter] = useState('all')
  const [items, setItems] = useState<RefundItem[]>([])
  const [busyId, setBusyId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [feedback, setFeedback] = useState<string | null>(null)
  const [accountingTarget, setAccountingTarget] = useState<RefundItem | null>(null)

  const canOps = adminRole === 'ops_admin' || adminRole === 'super_admin'

  const load = useCallback(async () => {
    setError(null)
    try {
      const res = await listAdminRefunds(statusFilter)
      setItems(res.items)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load refunds.')
    }
  }, [statusFilter])

  useEffect(() => {
    void load()
  }, [load])

  async function runAction(id: string, fn: () => Promise<RefundItem>, msg: string) {
    setBusyId(id)
    setError(null)
    setFeedback(null)
    try {
      await fn()
      setFeedback(msg)
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Refund action failed.')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1.5">
          {['all', 'requested', 'approved', 'processing', 'completed', 'failed', 'rejected'].map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => setStatusFilter(st)}
              className={`rounded-pill px-3 py-1 text-xs font-semibold capitalize transition-colors ${
                statusFilter === st ? 'bg-primary text-white' : 'bg-primary/5 text-foreground/70 hover:text-primary'
              }`}
            >
              {st}
            </button>
          ))}
        </div>
        <Button size="sm" variant="secondary" leftIcon={<ArrowsClockwise size={14} />} onClick={() => void load()}>
          Refresh Refunds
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

      <section className="overflow-hidden rounded-panel border border-primary/10 bg-surface">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[780px] text-left text-xs">
            <thead className="border-b border-primary/10 bg-primary/[0.03] uppercase text-foreground/55">
              <tr>
                <th className="px-4 py-3">Refund / Reason</th>
                <th className="px-4 py-3">Site &amp; Affordability</th>
                <th className="px-4 py-3">Rail &amp; Destination</th>
                <th className="px-4 py-3">Amount</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Created</th>
                <th className="px-4 py-3 text-right">Controls</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-primary/5">
              {items.map((r) => {
                const selfRequester = r.requestedByAdminId !== null && r.requestedByAdminId === currentAdminId
                const canApprove = canOps && r.status === 'requested' && (!r.requiresDualApproval || !selfRequester)
                const canExecute = canOps && (r.status === 'approved' || r.status === 'failed')
                const canReject = canOps && (r.status === 'requested' || r.status === 'approved')
                const acct = r.siteAccounting ?? null
                const insufficientSiteFunds =
                  r.rail === 'fossapay_payout' && acct !== null && !acct.canAffordRefund
                return (
                  <tr key={r.id}>
                    <td className="px-4 py-3">
                      <p className="font-semibold text-foreground">{r.reasonCode.replaceAll('_', ' ')}</p>
                      <p className="mt-0.5 max-w-xs truncate text-foreground/60" title={r.reasonNote}>{r.reasonNote}</p>
                      <div className="mt-1 flex flex-wrap items-center gap-2">
                        {r.paymentIntentId && (
                          <button
                            type="button"
                            onClick={() => onJumpToFlow(r.paymentIntentId!)}
                            className="font-mono text-[11px] text-primary hover:underline"
                          >
                            Intent {truncateAddress(r.paymentIntentId, 5)}
                          </button>
                        )}
                        {r.requestedByUserId && !r.requestedByAdminId && (
                          <span className="rounded-pill bg-primary/10 px-2 py-0.5 text-[10px] font-semibold text-primary">
                            Site owner request
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      {r.siteId ? (
                        <div className="space-y-1">
                          <p className="font-semibold text-foreground">
                            {r.siteName ?? 'Site'}{' '}
                            {r.siteSlug && <span className="font-mono font-normal text-foreground/55">/{r.siteSlug}</span>}
                          </p>
                          {r.collectionName && (
                            <p className="text-[11px] text-foreground/60">{r.collectionName}</p>
                          )}
                          {acct && (
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span
                                className={`inline-flex items-center gap-1 rounded-pill px-2 py-0.5 text-[10px] font-semibold ${
                                  acct.affordabilityStatus === 'insufficient'
                                    ? 'bg-red-100 text-red-700 dark:bg-red-500/15 dark:text-red-300'
                                    : acct.affordabilityStatus === 'tight_with_pending'
                                      ? 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300'
                                      : 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300'
                                }`}
                              >
                                {acct.affordabilityStatus === 'insufficient' && <Warning size={11} weight="fill" />}
                                {acct.affordabilityStatus === 'insufficient'
                                  ? `Insufficient · Short ${formatNgn(acct.shortfallNgn)}`
                                  : acct.affordabilityStatus === 'tight_with_pending'
                                    ? `Tight w/ pending · Avail ${formatNgn(acct.effectiveAvailableNgn)}`
                                    : `Covered · Avail ${formatNgn(acct.effectiveAvailableNgn)}`}
                              </span>
                              <button
                                type="button"
                                onClick={() => setAccountingTarget(r)}
                                className="inline-flex items-center gap-1 text-[11px] font-semibold text-primary hover:underline"
                              >
                                <Bank size={12} /> Accounting
                              </button>
                            </div>
                          )}
                        </div>
                      ) : (
                        <span className="text-foreground/45">Merchant / Direct</span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <p className="font-mono text-foreground">{r.rail}</p>
                      {r.destinationBankName && (
                        <p className="text-foreground/60">
                          {r.destinationBankName} · {r.destinationAccountNumber} ({r.destinationAccountName})
                        </p>
                      )}
                    </td>
                    <td className="px-4 py-3 font-mono font-semibold text-primary">
                      {r.amountNgn ? formatNgn(r.amountNgn) : `${r.amountAtomic ?? '—'} ${r.tokenSymbol ?? ''}`}
                      {r.requiresDualApproval && (
                        <span className="mt-0.5 block text-[10px] font-normal text-amber-700 dark:text-amber-300">
                          Dual-approval (&gt;₦10k)
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <span className={`rounded-pill px-2 py-0.5 text-[11px] font-semibold capitalize ${REFUND_BADGE[r.status] ?? 'bg-foreground/10'}`}>
                        {r.status}
                      </span>
                      {r.failureReason && (
                        <p className="mt-1 max-w-xs text-[11px] text-red-600 dark:text-red-400">{r.failureReason}</p>
                      )}
                    </td>
                    <td className="px-4 py-3 text-foreground/60">{formatDateTime(r.createdAt)}</td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap justify-end gap-1.5">
                        {canApprove && (
                          <Button
                            size="sm"
                            variant="secondary"
                            loading={busyId === r.id}
                            leftIcon={<Check size={13} />}
                            onClick={() => void runAction(r.id, () => approveAdminRefund(r.id), 'Refund approved.')}
                          >
                            Approve
                          </Button>
                        )}
                        {canExecute && (
                          <Button
                            size="sm"
                            variant={insufficientSiteFunds ? 'danger' : 'primary'}
                            loading={busyId === r.id}
                            leftIcon={<Play size={13} />}
                            title={
                              insufficientSiteFunds
                                ? 'Site wallet balance appears insufficient for this refund'
                                : undefined
                            }
                            onClick={() => {
                              if (r.rail === 'fossapay_payout') {
                                void runAction(r.id, () => executeAdminRefund(r.id), 'Refund payout triggered.')
                              } else if (r.rail === 'onchain_verified') {
                                const sig = window.prompt('Enter refund Solana tx signature:', r.txSignature ?? '')
                                if (sig) void runAction(r.id, () => executeAdminRefund(r.id, { txSignature: sig }), 'On-chain refund recorded.')
                              } else {
                                const ref = window.prompt('Enter external refund reference:', r.externalReference ?? '')
                                if (ref) void runAction(r.id, () => executeAdminRefund(r.id, { externalReference: ref }), 'External refund recorded.')
                              }
                            }}
                          >
                            {r.status === 'failed' ? 'Retry Execute' : 'Execute'}
                          </Button>
                        )}
                        {r.status === 'processing' && adminRole !== 'readonly' && (
                          <Button
                            size="sm"
                            variant="secondary"
                            loading={busyId === r.id}
                            onClick={() => void runAction(r.id, () => reconcileAdminRefund(r.id), 'Refund status reconciled.')}
                          >
                            Reconcile
                          </Button>
                        )}
                        {canReject && (
                          <Button
                            size="sm"
                            variant="secondary"
                            loading={busyId === r.id}
                            leftIcon={<X size={13} />}
                            onClick={() => {
                              const reason = window.prompt('Reason for rejecting refund:')
                              if (reason && reason.trim().length >= 3) {
                                void runAction(r.id, () => rejectAdminRefund(r.id, reason.trim()), 'Refund rejected.')
                              }
                            }}
                          >
                            Reject
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                )
              })}
              {items.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-foreground/50">
                    No refund records match this filter.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {accountingTarget?.siteId && (
        <SiteAccountingModal
          siteId={accountingTarget.siteId}
          siteName={accountingTarget.siteName}
          refundContext={{
            amountNgn: accountingTarget.amountNgn,
            collectionName: accountingTarget.collectionName,
            summary: accountingTarget.siteAccounting,
          }}
          onClose={() => setAccountingTarget(null)}
        />
      )}
    </div>
  )
}
