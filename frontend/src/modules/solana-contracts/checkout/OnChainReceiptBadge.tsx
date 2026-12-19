import { useEffect, useState } from 'react'
import { useConnection } from '@solana/wallet-adapter-react'
import { ArrowSquareOut, ShieldCheck } from '@phosphor-icons/react'
import { IS_DEVNET } from '../../../lib/network'
import { isOnChainCheckoutEnabled } from '../config'
import { fetchOnChainPaymentReceipt, type OnChainPaymentReceipt } from './client'

interface OnChainReceiptBadgeProps {
  intentId: string
  refreshKey?: string | null
}

function explorerAccountUrl(address: string): string {
  const cluster = IS_DEVNET ? '?cluster=devnet' : ''
  return `https://explorer.solana.com/address/${encodeURIComponent(address)}${cluster}`
}

export function OnChainReceiptBadge({ intentId, refreshKey }: OnChainReceiptBadgeProps) {
  const { connection } = useConnection()
  const [receipt, setReceipt] = useState<OnChainPaymentReceipt | null>(null)
  const enabled = isOnChainCheckoutEnabled()

  useEffect(() => {
    if (!enabled || !intentId) return
    let cancelled = false
    void fetchOnChainPaymentReceipt(connection, intentId)
      .then((found) => {
        if (!cancelled) setReceipt(found)
      })
      .catch(() => {
        if (!cancelled) setReceipt(null)
      })
    return () => {
      cancelled = true
    }
  }, [connection, enabled, intentId, refreshKey])

  if (!enabled || !receipt) return null

  const shortPda = `${receipt.address.toBase58().slice(0, 6)}…${receipt.address.toBase58().slice(-6)}`

  return (
    <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-card border border-emerald-500/25 bg-emerald-500/5 px-3.5 py-2.5 text-xs text-emerald-800 dark:text-emerald-200">
      <div className="flex items-center gap-2 font-medium">
        <ShieldCheck size={16} weight="fill" className="shrink-0 text-emerald-600 dark:text-emerald-400" />
        <span>On-chain receipt verified ({shortPda})</span>
      </div>
      <a
        href={explorerAccountUrl(receipt.address.toBase58())}
        target="_blank"
        rel="noreferrer"
        className="inline-flex items-center gap-1 font-semibold underline underline-offset-2 hover:opacity-80"
      >
        Inspect PDA
        <ArrowSquareOut size={14} />
      </a>
    </div>
  )
}
