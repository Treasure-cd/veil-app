import { ArrowSquareOut, Flask } from '@phosphor-icons/react'
import { IS_DEVNET } from '../../lib/format'
import { ADMIN_TREASURY_PROGRAM_ID } from './config'

export function AdminTestnetBanner() {
  if (!IS_DEVNET) return null

  const programId = ADMIN_TREASURY_PROGRAM_ID?.toBase58() ?? null
  const shortProgram = programId ? `${programId.slice(0, 6)}…${programId.slice(-6)}` : null

  return (
    <div
      role="status"
      data-testid="admin-testnet-banner"
      className="border-b-2 border-amber-400/70 bg-amber-50 px-4 py-2.5 text-xs text-amber-950 sm:px-6 lg:px-8 dark:border-amber-400/45 dark:bg-amber-950/55 dark:text-amber-100"
    >
      <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1 rounded-pill bg-amber-500 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-white">
            <Flask size={12} weight="fill" />
            Testnet · Solana Devnet
          </span>
          <span className="font-medium">
            Admin Portal is connected to <strong>Solana Devnet (Testnet)</strong> — multisig refunds &amp; withdrawals use test funds only.
          </span>
        </div>
        {programId && shortProgram && (
          <a
            href={`https://explorer.solana.com/address/${encodeURIComponent(programId)}?cluster=devnet`}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 rounded-pill border border-amber-500/40 bg-amber-100/80 px-2.5 py-0.5 font-mono text-[11px] font-semibold text-amber-950 dark:bg-amber-900/50 dark:text-amber-100"
          >
            Multisig Program {shortProgram}
            <ArrowSquareOut size={12} />
          </a>
        )}
      </div>
    </div>
  )
}
