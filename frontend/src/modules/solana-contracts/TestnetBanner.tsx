import { ArrowSquareOut, Flask } from '@phosphor-icons/react'
import { IS_DEVNET } from '../../lib/network'

interface TestnetBannerProps {
  surface: string
  programId?: string | null
  className?: string
}

export function TestnetBanner({ surface, programId, className = '' }: TestnetBannerProps) {
  if (!IS_DEVNET) return null

  const shortProgram = programId ? `${programId.slice(0, 6)}…${programId.slice(-6)}` : null

  return (
    <div
      role="status"
      data-testid="testnet-highlight-banner"
      className={`flex flex-wrap items-center justify-between gap-2.5 rounded-card border-2 border-amber-400/70 bg-amber-50 px-4 py-3 text-xs text-amber-950 shadow-sm dark:border-amber-400/50 dark:bg-amber-950/50 dark:text-amber-100 ${className}`}
    >
      <div className="flex items-center gap-2.5">
        <span className="inline-flex items-center gap-1 rounded-pill bg-amber-500 px-2.5 py-0.5 text-[11px] font-bold uppercase tracking-wider text-white">
          <Flask size={13} weight="fill" />
          Testnet · Solana Devnet
        </span>
        <span className="font-medium leading-snug">
          {surface} is running on <strong>Solana Devnet (Testnet)</strong> — test SOL/USDC have no real value.
        </span>
      </div>
      {programId && shortProgram && (
        <a
          href={`https://explorer.solana.com/address/${encodeURIComponent(programId)}?cluster=devnet`}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1 rounded-pill border border-amber-500/40 bg-amber-100/70 px-2.5 py-1 font-mono text-[11px] font-semibold text-amber-950 hover:bg-amber-200/70 dark:bg-amber-900/50 dark:text-amber-100"
        >
          Program {shortProgram}
          <ArrowSquareOut size={12} />
        </a>
      )}
    </div>
  )
}
