import { useState } from 'react'
import { Button } from '../ui/Button'
import { formatNgn } from '../../lib/money'
import { settlePendingFiat, type UserFiatSummary } from '../../services/fiat'

export function CollectionSettlementSummaryCard({
  summary,
  hasProcuredWallet = false,
  onSettled,
}: {
  summary: UserFiatSummary
  hasProcuredWallet?: boolean
  onSettled?: () => Promise<void> | void
}) {
  const [settling, setSettling] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const pendingMaster = Number(summary.masterWallet.pendingBalanceNgn || 0)
  const heldProcured = Number(summary.procuredWallet.heldBalanceNgn || 0)

  async function handleSettleNow(includeProcured: boolean) {
    setSettling(true)
    setError(null)
    setNotice(null)
    try {
      const res = await settlePendingFiat(includeProcured)
      setNotice(
        res.settledIntentCount > 0
          ? `Disbursed ${formatNgn(res.totalSettledNgn)} across ${res.settledIntentCount} collection(s).`
          : 'No eligible unsettled fiat collections ready to disburse.',
      )
      await onSettled?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not settle pending funds.')
    } finally {
      setSettling(false)
    }
  }

  return (
    <section
      aria-label="Collection vs settlement summary"
      className="rounded-panel border border-primary/10 bg-surface p-5 shadow-veil-sm sm:p-6"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-semibold text-primary">Collections vs Settlements</h2>
          <p className="mt-0.5 text-xs text-foreground/55">
            Track gross NGN collected, checkout fees, settled payouts, and funds held in Veil’s master wallet or your procured FossaPay wallet.
          </p>
        </div>
        {(pendingMaster > 0 || (hasProcuredWallet && heldProcured > 0)) && (
          <div className="flex flex-wrap gap-2">
            {pendingMaster > 0 && (
              <Button size="sm" loading={settling} onClick={() => void handleSettleNow(false)}>
                Settle master balance ({formatNgn(summary.masterWallet.pendingBalanceNgn)})
              </Button>
            )}
            {hasProcuredWallet && heldProcured > 0 && (
              <Button size="sm" variant="secondary" loading={settling} onClick={() => void handleSettleNow(true)}>
                Withdraw wallet ({formatNgn(summary.procuredWallet.heldBalanceNgn)})
              </Button>
            )}
          </div>
        )}
      </div>

      <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-card border border-primary/10 bg-background p-3.5">
          <p className="text-[11px] font-medium uppercase tracking-wide text-foreground/50">Total Collected</p>
          <p className="mt-1 font-mono text-xl font-semibold text-primary tabular-nums">
            {formatNgn(summary.grossCollectedNgn)}
          </p>
          <p className="mt-1 text-[11px] text-foreground/50">Fees: {formatNgn(summary.checkoutFeesNgn)}</p>
        </div>

        <div className="rounded-card border border-primary/10 bg-background p-3.5">
          <p className="text-[11px] font-medium uppercase tracking-wide text-foreground/50">Total Settled to Bank</p>
          <p className="mt-1 font-mono text-xl font-semibold text-emerald-700 tabular-nums dark:text-emerald-400">
            {formatNgn(summary.totalSettledNgn)}
          </p>
          <p className="mt-1 text-[11px] text-foreground/50">
            Master settled: {formatNgn(summary.masterWallet.settledNgn)}
          </p>
        </div>

        <div className="rounded-card border border-primary/10 bg-background p-3.5">
          <p className="text-[11px] font-medium uppercase tracking-wide text-foreground/50">Master Wallet Pending</p>
          <p className="mt-1 font-mono text-xl font-semibold text-amber-700 tabular-nums dark:text-amber-300">
            {formatNgn(summary.masterWallet.pendingBalanceNgn)}
          </p>
          <p className="mt-1 text-[11px] text-foreground/50">
            {summary.masterWallet.pendingIntentCount} awaiting payout · {formatNgn(summary.masterWallet.processingNgn)} processing
          </p>
        </div>

        <div className="rounded-card border border-primary/10 bg-background p-3.5">
          <p className="text-[11px] font-medium uppercase tracking-wide text-foreground/50">Procured Wallet Held</p>
          <p className="mt-1 font-mono text-xl font-semibold text-primary tabular-nums">
            {formatNgn(summary.procuredWallet.heldBalanceNgn)}
          </p>
          <p className="mt-1 text-[11px] text-foreground/50">
            {hasProcuredWallet ? 'Dedicated FossaPay split enabled' : 'Not opted in · using master wallet'}
          </p>
        </div>
      </div>

      {notice && (
        <p role="status" className="mt-3 text-xs text-emerald-700 dark:text-emerald-400">
          {notice}
        </p>
      )}
      {error && (
        <p role="alert" className="mt-3 text-xs text-red-700 dark:text-red-300">
          {error}
        </p>
      )}
    </section>
  )
}
