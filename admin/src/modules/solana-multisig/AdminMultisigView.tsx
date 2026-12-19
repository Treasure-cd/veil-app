import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { useConnection, useWallet } from '@solana/wallet-adapter-react'
import { WalletMultiButton } from '@solana/wallet-adapter-react-ui'
import {
  PublicKey,
  TransactionMessage,
  VersionedTransaction,
  type TransactionInstruction,
} from '@solana/web3.js'
import { ArrowSquareOut, CheckCircle, ShieldCheck, XCircle } from '@phosphor-icons/react'
import { Button } from '../../components/ui/Button'
import { solanaExplorerTxUrl, truncateAddress } from '../../lib/format'
import {
  buildAdminApproveInstruction,
  buildAdminCancelInstruction,
  buildAdminExecuteSolInstruction,
  buildAdminProposeInstruction,
  fetchAdminProposals,
  fetchAdminTreasury,
  type MultisigProposal,
  type MultisigProposalKind,
  type MultisigTreasury,
} from './client'

function parseSolToLamports(raw: string): bigint {
  const cleaned = raw.trim()
  if (!/^\d+(\.\d+)?$/.test(cleaned)) throw new Error('Enter a valid positive SOL amount.')
  const [w, f = ''] = cleaned.split('.')
  if (f.length > 9) throw new Error('SOL supports up to 9 decimals.')
  const lamports = BigInt(`${w}${f.padEnd(9, '0')}`)
  if (lamports <= 0n) throw new Error('Amount must be greater than zero.')
  return lamports
}

function formatSol(lamports: bigint): string {
  const whole = lamports / 1_000_000_000n
  const frac = (lamports % 1_000_000_000n).toString().padStart(9, '0').replace(/0+$/, '')
  return frac ? `${whole}.${frac}` : whole.toString()
}

export function AdminMultisigView() {
  const { connection } = useConnection()
  const { publicKey, sendTransaction } = useWallet()

  const [identifier, setIdentifier] = useState('uniuyo-csc-demo')
  const [treasury, setTreasury] = useState<MultisigTreasury | null>(null)
  const [vaultLamports, setVaultLamports] = useState<bigint>(0n)
  const [proposals, setProposals] = useState<MultisigProposal[]>([])

  const [kind, setKind] = useState<MultisigProposalKind>('refund')
  const [destination, setDestination] = useState('')
  const [amountSol, setAmountSol] = useState('0.1')
  const [referenceId, setReferenceId] = useState('')
  const [memo, setMemo] = useState('')

  const [loading, setLoading] = useState(false)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<{ text: string; sig?: string } | null>(null)

  const load = useCallback(
    async (slug: string) => {
      if (!slug.trim()) return
      setLoading(true)
      setError(null)
      try {
        const found = await fetchAdminTreasury(connection, slug)
        setTreasury(found)
        if (!found) {
          setProposals([])
          setVaultLamports(0n)
          return
        }
        const [bal, list] = await Promise.all([
          connection.getBalance(found.vaultAddress, 'confirmed'),
          fetchAdminProposals(connection, found),
        ])
        setVaultLamports(BigInt(bal))
        setProposals(list)
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to load on-chain multisig treasury.')
      } finally {
        setLoading(false)
      }
    },
    [connection],
  )

  useEffect(() => {
    void load(identifier)
  }, [identifier, load])

  async function submit(label: string, ixs: TransactionInstruction[]): Promise<string> {
    if (!publicKey) throw new Error('Connect an authorized admin Solana wallet first.')
    setBusy(label)
    setError(null)
    setNotice(null)
    try {
      const blockhash = await connection.getLatestBlockhash('confirmed')
      const msg = new TransactionMessage({
        payerKey: publicKey,
        recentBlockhash: blockhash.blockhash,
        instructions: ixs,
      }).compileToV0Message()
      const tx = new VersionedTransaction(msg)
      const sim = await connection.simulateTransaction(tx, { commitment: 'confirmed' })
      if (sim.value.err) {
        throw new Error(`Simulation rejected: ${JSON.stringify(sim.value.err)}`)
      }
      const sig = await sendTransaction(tx, connection)
      const conf = await connection.confirmTransaction({ signature: sig, ...blockhash }, 'confirmed')
      if (conf.value.err) throw new Error('Transaction failed on Solana.')
      return sig
    } finally {
      setBusy(null)
    }
  }

  async function handlePropose(e: FormEvent) {
    e.preventDefault()
    if (!publicKey || !treasury) return
    try {
      const ix = await buildAdminProposeInstruction({
        kind,
        proposer: publicKey,
        treasuryPda: treasury.address,
        nextProposalId: treasury.proposalCount,
        destination: new PublicKey(destination.trim()),
        amountLamports: parseSolToLamports(amountSol),
        referenceId: kind === 'refund' ? referenceId : undefined,
        memo: memo.trim() || (kind === 'refund' ? 'Admin multisig refund' : 'Admin multisig withdrawal'),
      })
      const sig = await submit('Submitting multisig proposal…', [ix])
      setNotice({ text: `On-chain ${kind} proposal created (1/${treasury.threshold}).`, sig })
      setMemo('')
      setReferenceId('')
      await load(identifier)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not submit proposal.')
    }
  }

  const isAdmin =
    publicKey !== null &&
    treasury !== null &&
    treasury.admins.some((a) => a.equals(publicKey))

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-panel border border-primary/10 bg-surface p-5">
        <div>
          <h2 className="text-lg font-semibold text-foreground">
            On-Chain Admin Multisig — Refunds &amp; Withdrawals
          </h2>
          <p className="mt-1 text-xs text-foreground/60">
            Require M-of-N Solana admin signatures before triggering vault refunds or withdrawals.
          </p>
        </div>
        <WalletMultiButton />
      </div>

      {error && (
        <p role="alert" className="rounded-card border border-red-300 bg-red-50 px-4 py-3 text-xs text-red-700 dark:border-red-500/30 dark:bg-red-950/40 dark:text-red-300">
          {error}
        </p>
      )}
      {notice && (
        <div role="status" className="flex flex-wrap items-center justify-between gap-2 rounded-card border border-emerald-300 bg-emerald-50 px-4 py-3 text-xs text-emerald-900 dark:border-emerald-500/30 dark:bg-emerald-950/40 dark:text-emerald-200">
          <span>{notice.text}</span>
          {notice.sig && (
            <a href={solanaExplorerTxUrl(notice.sig)} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-semibold underline">
              Explorer <ArrowSquareOut size={13} />
            </a>
          )}
        </div>
      )}

      <div className="flex flex-wrap items-end gap-3 rounded-panel border border-primary/10 bg-surface p-5">
        <div className="min-w-[240px] flex-1">
          <label htmlFor="admin-treasury-slug" className="block text-xs font-semibold text-foreground/65">
            Treasury Identifier / Site Slug
          </label>
          <input
            id="admin-treasury-slug"
            value={identifier}
            onChange={(e) => setIdentifier(e.target.value)}
            className="mt-1.5 w-full rounded-card border border-primary/15 bg-background px-3 py-2 text-sm"
          />
        </div>
        <Button size="sm" variant="secondary" loading={loading} onClick={() => void load(identifier)}>
          Load On-Chain Treasury
        </Button>
      </div>

      {!treasury ? (
        <p className="rounded-panel border border-primary/10 bg-surface p-6 text-sm text-foreground/60">
          No on-chain treasury found for “{identifier}”. Initialize one from the main app&apos;s{' '}
          <code className="font-mono">/treasury</code> page first.
        </p>
      ) : (
        <>
          <div className="grid gap-4 md:grid-cols-3">
            <div className="rounded-panel border border-primary/10 bg-surface p-5 md:col-span-2">
              <h3 className="text-base font-semibold text-foreground">{treasury.label}</h3>
              <p className="mt-1 text-xs text-foreground/60">
                Multisig Policy: <strong>{treasury.threshold}</strong> of{' '}
                <strong>{treasury.admins.length}</strong> admin signatures required
              </p>
              <p className="mt-3 font-mono text-xs text-foreground/75">
                Vault PDA: {treasury.vaultAddress.toBase58()}
              </p>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {treasury.admins.map((admin) => (
                  <span
                    key={admin.toBase58()}
                    className="inline-flex items-center gap-1 rounded-pill border border-primary/15 bg-background px-2.5 py-0.5 font-mono text-[11px]"
                  >
                    <ShieldCheck size={12} weight="fill" className="text-primary" />
                    {truncateAddress(admin.toBase58(), 5)}
                    {publicKey?.equals(admin) ? ' (Connected)' : ''}
                  </span>
                ))}
              </div>
            </div>
            <div className="rounded-panel border border-primary/10 bg-surface p-5">
              <p className="text-xs font-semibold uppercase text-foreground/55">Vault Balance</p>
              <p className="mt-2 font-mono text-2xl font-semibold text-primary">
                {formatSol(vaultLamports)} SOL
              </p>
            </div>
          </div>

          {isAdmin && (
            <form onSubmit={(e) => void handlePropose(e)} className="space-y-3 rounded-panel border border-primary/10 bg-surface p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-foreground">
                  Trigger Multisig Refund or Withdrawal
                </h3>
                <div className="inline-flex rounded-card border border-primary/15 bg-background p-1">
                  <button
                    type="button"
                    onClick={() => setKind('refund')}
                    className={`rounded-tiny px-3 py-1 text-xs font-semibold ${kind === 'refund' ? 'bg-amber-600 text-white' : 'text-foreground/70'}`}
                  >
                    Refund
                  </button>
                  <button
                    type="button"
                    onClick={() => setKind('withdrawal')}
                    className={`rounded-tiny px-3 py-1 text-xs font-semibold ${kind === 'withdrawal' ? 'bg-primary text-white' : 'text-foreground/70'}`}
                  >
                    Withdrawal
                  </button>
                </div>
              </div>
              <div className="grid gap-3 sm:grid-cols-3">
                <input
                  required
                  value={destination}
                  onChange={(e) => setDestination(e.target.value)}
                  placeholder="Recipient / Payer Solana wallet"
                  className="rounded-card border border-primary/15 bg-background px-3 py-2 font-mono text-xs sm:col-span-2"
                />
                <input
                  required
                  value={amountSol}
                  onChange={(e) => setAmountSol(e.target.value)}
                  placeholder="SOL amount"
                  className="rounded-card border border-primary/15 bg-background px-3 py-2 text-sm"
                />
                {kind === 'refund' && (
                  <input
                    required
                    value={referenceId}
                    onChange={(e) => setReferenceId(e.target.value)}
                    placeholder="Payment Intent ID being refunded"
                    className="rounded-card border border-amber-400/50 bg-amber-50/40 px-3 py-2 font-mono text-xs sm:col-span-3 dark:bg-amber-950/25"
                  />
                )}
                <input
                  value={memo}
                  onChange={(e) => setMemo(e.target.value)}
                  placeholder="Reason / audit memo"
                  className="rounded-card border border-primary/15 bg-background px-3 py-2 text-sm sm:col-span-3"
                />
              </div>
              <Button size="sm" type="submit" loading={busy !== null}>
                {kind === 'refund' ? 'Propose Multisig Refund' : 'Propose Multisig Withdrawal'}
              </Button>
            </form>
          )}

          <div className="space-y-3 rounded-panel border border-primary/10 bg-surface p-5">
            <h3 className="text-sm font-semibold text-foreground">
              On-Chain Multisig Queue ({proposals.length})
            </h3>
            {proposals.length === 0 ? (
              <p className="text-xs text-foreground/60">No proposals recorded on-chain yet.</p>
            ) : (
              proposals.map((p) => {
                const pending = !p.executed && !p.cancelled
                const hasApproved =
                  publicKey !== null && p.approvals.some((s) => s.equals(publicKey))
                const ready = p.approvals.length >= treasury.threshold
                return (
                  <div
                    key={p.address.toBase58()}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-card border border-primary/10 bg-background p-4"
                  >
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs text-foreground/55">
                          #{p.proposalId.toString()}
                        </span>
                        <span
                          className={`rounded-pill px-2 py-0.5 text-[10px] font-bold uppercase ${
                            p.kind === 'refund'
                              ? 'bg-amber-500/15 text-amber-800 dark:text-amber-300'
                              : 'bg-primary/10 text-primary'
                          }`}
                        >
                          {p.kind}
                        </span>
                        <span className="text-sm font-semibold">{formatSol(p.amount)} SOL</span>
                        <span className="font-mono text-xs text-foreground/60">
                          → {truncateAddress(p.destination.toBase58(), 5)}
                        </span>
                        {p.executed ? (
                          <span className="inline-flex items-center gap-1 rounded-pill bg-emerald-500/15 px-2 py-0.5 text-[11px] font-semibold text-emerald-700 dark:text-emerald-300">
                            <CheckCircle size={12} weight="fill" /> Executed
                          </span>
                        ) : p.cancelled ? (
                          <span className="inline-flex items-center gap-1 rounded-pill bg-red-500/15 px-2 py-0.5 text-[11px] font-semibold text-red-700 dark:text-red-300">
                            <XCircle size={12} weight="fill" /> Cancelled
                          </span>
                        ) : (
                          <span className="rounded-pill bg-primary/10 px-2 py-0.5 text-[11px] font-semibold text-primary">
                            {p.approvals.length}/{treasury.threshold} approvals
                          </span>
                        )}
                      </div>
                      <p className="text-xs text-foreground/65">{p.memo}</p>
                    </div>

                    {pending && isAdmin && publicKey && (
                      <div className="flex flex-wrap gap-2">
                        {!hasApproved && (
                          <Button
                            size="sm"
                            variant="secondary"
                            disabled={busy !== null}
                            onClick={async () => {
                              try {
                                const ix = await buildAdminApproveInstruction({
                                  admin: publicKey,
                                  treasuryPda: treasury.address,
                                  proposalPda: p.address,
                                })
                                const sig = await submit('Approving…', [ix])
                                setNotice({ text: `Approved #${p.proposalId.toString()}.`, sig })
                                await load(identifier)
                              } catch (err) {
                                setError(err instanceof Error ? err.message : 'Approval failed.')
                              }
                            }}
                          >
                            Co-Sign Approve
                          </Button>
                        )}
                        {ready && (
                          <Button
                            size="sm"
                            disabled={busy !== null}
                            onClick={async () => {
                              try {
                                const ix = await buildAdminExecuteSolInstruction({
                                  executor: publicKey,
                                  treasuryPda: treasury.address,
                                  vaultPda: treasury.vaultAddress,
                                  proposalPda: p.address,
                                  destination: p.destination,
                                })
                                const sig = await submit('Executing…', [ix])
                                setNotice({ text: `Executed #${p.proposalId.toString()}.`, sig })
                                await load(identifier)
                              } catch (err) {
                                setError(err instanceof Error ? err.message : 'Execution failed.')
                              }
                            }}
                          >
                            Execute {p.kind === 'refund' ? 'Refund' : 'Withdrawal'}
                          </Button>
                        )}
                        <Button
                          size="sm"
                          variant="secondary"
                          disabled={busy !== null}
                          onClick={async () => {
                            try {
                              const ix = await buildAdminCancelInstruction({
                                admin: publicKey,
                                treasuryPda: treasury.address,
                                proposalPda: p.address,
                              })
                              const sig = await submit('Cancelling…', [ix])
                              setNotice({ text: `Cancelled #${p.proposalId.toString()}.`, sig })
                              await load(identifier)
                            } catch (err) {
                              setError(err instanceof Error ? err.message : 'Cancel failed.')
                            }
                          }}
                        >
                          Cancel
                        </Button>
                      </div>
                    )}
                  </div>
                )
              })
            )}
          </div>
        </>
      )}
    </div>
  )
}
