import { useCallback, useEffect, useMemo, useState } from 'react'
import { PublicKey } from '@solana/web3.js'
import { useWallet } from '@solana/wallet-adapter-react'
import { WalletMultiButton } from '@solana/wallet-adapter-react-ui'
import {
  ArrowSquareOut,
  CheckCircle,
  Clock,
  LockKey,
  Plus,
  ShieldCheck,
  Trash,
  WarningCircle,
} from '@phosphor-icons/react'
import { Button } from '../components/ui/Button'
import { truncateAddress } from '../lib/format'
import { formatTokenAmount } from '../lib/money'
import {
  ESCROW_MAX_RECIPIENTS,
  cancelEscrow,
  fundEscrow,
  initializeEscrow,
  isEscrowConfigured,
  isRecipientReleased,
  lockEscrow,
  nextReleaseBatch,
  refundEscrow,
  releaseEscrow,
  type EscrowChainAgreement,
} from '../lib/escrow'
import { NETWORK, NETWORK_LABEL, USDT_MINT, solanaExplorerTxUrl } from '../lib/network'
import {
  cancelEscrowDraft,
  confirmEscrowCancelled,
  confirmEscrowFunded,
  confirmEscrowInitialized,
  confirmEscrowLocked,
  confirmEscrowRefunded,
  confirmEscrowRelease,
  createEscrowAgreement,
  listEscrowAgreements,
  listEscrowEvents,
  syncEscrowAgreement,
  type EscrowAgreement,
  type EscrowEvent,
  type EscrowRecipient,
  type EscrowStatus,
} from '../services/escrow'

interface DraftRecipient {
  id: string
  name: string
  address: string
  amount: string
}

const inputClass =
  'h-10 w-full min-w-0 rounded-lg border border-primary/15 bg-transparent px-3 text-sm focus:border-primary/40 focus:outline-none focus:ring-1 focus:ring-primary/40'

const STATUS_LABEL: Record<EscrowStatus, string> = {
  draft: 'Draft',
  initialized: 'Initialized',
  funded: 'Funded',
  locked: 'Locked',
  released: 'Released',
  cancelled: 'Cancelled',
  refunded: 'Refunded',
}

const STATUS_CLASS: Record<EscrowStatus, string> = {
  draft: 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300',
  initialized: 'bg-sky-100 text-sky-800 dark:bg-sky-500/15 dark:text-sky-300',
  funded: 'bg-indigo-100 text-indigo-800 dark:bg-indigo-500/15 dark:text-indigo-300',
  locked: 'bg-primary/10 text-primary',
  released: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300',
  cancelled: 'bg-red-100 text-red-700 dark:bg-red-500/15 dark:text-red-300',
  refunded: 'bg-zinc-100 text-zinc-700 dark:bg-zinc-500/15 dark:text-zinc-300',
}

const EVENT_LABEL: Record<string, string> = {
  agreement_created: 'Agreement created',
  escrow_initialized: 'Escrow initialized',
  escrow_funded: 'Vault funded',
  escrow_locked: 'Terms locked',
  escrow_released: 'Release confirmed',
  escrow_cancelled: 'Escrow cancelled',
  escrow_refunded: 'Funds refunded',
  escrow_synced: 'State synced',
  draft_cancelled: 'Draft cancelled',
}

function parseAtomic(value: string, decimals = 6): string | null {
  const trimmed = value.trim()
  if (!/^\d+(\.\d+)?$/.test(trimmed)) return null
  const [whole, fraction = ''] = trimmed.split('.')
  if (fraction.length > decimals) return null
  const atomic =
    BigInt(whole || '0') * 10n ** BigInt(decimals) +
    BigInt(fraction.padEnd(decimals, '0') || '0')
  return atomic > 0n ? atomic.toString() : null
}

function formatAtomic(value: string, decimals = 6): string {
  const atomic = BigInt(value || '0')
  const scale = 10n ** BigInt(decimals)
  const whole = atomic / scale
  const fraction = (atomic % scale)
    .toString()
    .padStart(decimals, '0')
    .replace(/0+$/, '')
  return fraction ? `${whole}.${fraction}` : whole.toString()
}

function chainAgreement(agreement: EscrowAgreement): EscrowChainAgreement {
  if (!agreement.escrowAddress || !agreement.vaultAddress || !agreement.agreementHash) {
    throw new Error('This escrow is missing its on-chain commitments.')
  }
  return {
    escrowId: agreement.escrowId,
    depositor: agreement.depositor,
    mint: agreement.mint,
    escrowAddress: agreement.escrowAddress,
    vaultAddress: agreement.vaultAddress,
    agreementHash: agreement.agreementHash,
    releaseAt: agreement.releaseAt,
    totalAmountAtomic: agreement.totalAmountAtomic,
    recipients: agreement.recipients.map(({ walletAddress, amountAtomic }) => ({
      walletAddress,
      amountAtomic,
    })),
  }
}

function signatureLinks(agreement: EscrowAgreement): Array<[string, string]> {
  const entries: Array<[string, string | null]> = [
    ['Initialize', agreement.initSignature],
    ['Fund', agreement.fundSignature],
    ['Lock', agreement.lockSignature],
    ['Cancel', agreement.cancelSignature],
    ['Refund', agreement.refundSignature],
    ...agreement.releaseSignatures.map((signature, index) => [
      `Release ${index + 1}`,
      signature,
    ] as [string, string]),
  ]
  return entries.filter((entry): entry is [string, string] => Boolean(entry[1]))
}

export default function Escrow() {
  const wallet = useWallet()
  const configured = isEscrowConfigured()

  const [agreements, setAgreements] = useState<EscrowAgreement[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [events, setEvents] = useState<EscrowEvent[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)

  const [title, setTitle] = useState('')
  const [token, setToken] = useState('USDC')
  const [releaseDate, setReleaseDate] = useState('')
  const [releaseTime, setReleaseTime] = useState('12:00')
  const [recipients, setRecipients] = useState<DraftRecipient[]>([
    { id: crypto.randomUUID(), name: '', address: '', amount: '' },
  ])

  const selected = useMemo(
    () => agreements.find((agreement) => agreement.id === selectedId) ?? null,
    [agreements, selectedId],
  )

  const loadAgreements = useCallback(async (preferredId?: string) => {
    const items = await listEscrowAgreements()
    setAgreements(items)
    setSelectedId((current) => preferredId ?? current ?? items[0]?.id ?? null)
    return items
  }, [])

  const loadEvents = useCallback(async (agreementId: string | null) => {
    if (!agreementId) {
      setEvents([])
      return
    }
    try {
      setEvents(await listEscrowEvents(agreementId))
    } catch {
      setEvents([])
    }
  }, [])

  useEffect(() => {
    let active = true
    const load = async () => {
      try {
        const items = await listEscrowAgreements()
        if (!active) return
        setAgreements(items)
        setSelectedId((current) => current ?? items[0]?.id ?? null)
        setError(null)
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : 'Could not load escrows.')
      } finally {
        if (active) setLoading(false)
      }
    }
    void load()
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    void loadEvents(selected?.id ?? null)
  }, [loadEvents, selected?.id, selected?.updatedAt])

  const totalAtomic = useMemo(
    () =>
      recipients.reduce((sum, recipient) => {
        const atomic = parseAtomic(recipient.amount)
        return atomic ? sum + BigInt(atomic) : sum
      }, 0n),
    [recipients],
  )
  const totalToken = formatAtomic(totalAtomic.toString())

  const refreshed = async (agreementId?: string) => {
    await loadAgreements(agreementId)
    await loadEvents(agreementId ?? selectedId)
  }

  const confirmWithSync = async (id: string, confirm: () => Promise<unknown>) => {
    try {
      await confirm()
    } catch {
      // The transaction is already on-chain. Reconcile from the program if
      // the specific confirmation endpoint failed or the tab was interrupted.
      await syncEscrowAgreement(id)
    }
  }

  const runAction = async (label: string, action: () => Promise<void>) => {
    setBusy(label)
    setError(null)
    setNotice(null)
    try {
      await action()
      await refreshed()
      setNotice(`${label} confirmed.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : `${label} failed.`)
    } finally {
      setBusy(null)
      setLoading(false)
    }
  }

  const addRecipient = () => {
    setRecipients((current) => [
      ...current,
      { id: crypto.randomUUID(), name: '', address: '', amount: '' },
    ])
  }

  const updateRecipient = (
    id: string,
    field: keyof Omit<DraftRecipient, 'id'>,
    value: string,
  ) => {
    setRecipients((current) =>
      current.map((recipient) =>
        recipient.id === id ? { ...recipient, [field]: value } : recipient,
      ),
    )
  }

  const removeRecipient = (id: string) => {
    setRecipients((current) =>
      current.length === 1 ? current : current.filter((recipient) => recipient.id !== id),
    )
  }

  const createDraft = async () => {
    setError(null)
    setNotice(null)
    if (!title.trim()) {
      setError('Give the escrow agreement a title.')
      return
    }
    if (!releaseDate) {
      setError('Choose a release date.')
      return
    }
    const releaseAt = new Date(`${releaseDate}T${releaseTime || '12:00'}`)
    if (!Number.isFinite(releaseAt.getTime()) || releaseAt.getTime() <= Date.now()) {
      setError('The release time must be in the future.')
      return
    }
    if (recipients.length > ESCROW_MAX_RECIPIENTS) {
      setError(`Escrow supports at most ${ESCROW_MAX_RECIPIENTS} recipients.`)
      return
    }

    const normalized: EscrowRecipient[] = []
    for (const recipient of recipients) {
      const name = recipient.name.trim()
      const walletAddress = recipient.address.trim()
      const amountAtomic = parseAtomic(recipient.amount)
      if (!name || !walletAddress || !amountAtomic) {
        setError('Every recipient needs a name, wallet, and positive amount.')
        return
      }
      try {
        new PublicKey(walletAddress)
      } catch {
        setError(`${name} does not have a valid Solana address.`)
        return
      }
      normalized.push({ name, walletAddress, amountAtomic })
    }
    if (new Set(normalized.map((recipient) => recipient.walletAddress)).size !== normalized.length) {
      setError('Recipient wallets must be unique.')
      return
    }

    setBusy('Create draft')
    try {
      const created = await createEscrowAgreement({
        title: title.trim(),
        token,
        releaseAt: releaseAt.toISOString(),
        recipients: normalized,
      })
      setTitle('')
      setReleaseDate('')
      setRecipients([{ id: crypto.randomUUID(), name: '', address: '', amount: '' }])
      await refreshed(created.id)
      setNotice('Draft created. Initialize it on-chain to continue.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create the escrow.')
    } finally {
      setBusy(null)
    }
  }

  const selectedChain = () => {
    if (!selected) throw new Error('Select an escrow first.')
    return chainAgreement(selected)
  }

  const actionInitialize = () =>
    runAction('Initialize', async () => {
      if (!selected) return
      const signature = await initializeEscrow({
        wallet,
        agreement: selectedChain(),
        onStatus: setNotice,
      })
      await confirmWithSync(selected.id, () => confirmEscrowInitialized(selected.id, signature))
    })

  const actionFund = () =>
    runAction('Fund', async () => {
      if (!selected) return
      const signature = await fundEscrow({
        wallet,
        agreement: selectedChain(),
        onStatus: setNotice,
      })
      await confirmWithSync(selected.id, () => confirmEscrowFunded(selected.id, signature))
    })

  const actionLock = () =>
    runAction('Lock', async () => {
      if (!selected) return
      const signature = await lockEscrow({
        wallet,
        agreement: selectedChain(),
        onStatus: setNotice,
      })
      await confirmWithSync(selected.id, () => confirmEscrowLocked(selected.id, signature))
    })

  const actionRelease = () =>
    runAction('Release', async () => {
      if (!selected) return
      const bitmap = BigInt(selected.releasedBitmap || '0')
      const indexes = nextReleaseBatch(bitmap, selected.recipients.length)
      if (indexes.length === 0) throw new Error('All recipients have already been paid.')
      const signature = await releaseEscrow({
        wallet,
        agreement: selectedChain(),
        indexes,
        onStatus: setNotice,
      })
      await confirmWithSync(selected.id, () => confirmEscrowRelease(selected.id, [signature]))
    })

  const actionRefund = () =>
    runAction('Refund', async () => {
      if (!selected) return
      const signature = await refundEscrow({
        wallet,
        agreement: selectedChain(),
        onStatus: setNotice,
      })
      await confirmWithSync(selected.id, () => confirmEscrowRefunded(selected.id, signature))
    })

  const actionCancel = () =>
    runAction('Cancel', async () => {
      if (!selected) return
      if (selected.status === 'draft') {
        await cancelEscrowDraft(selected.id)
        return
      }
      const signature = await cancelEscrow({
        wallet,
        agreement: selectedChain(),
        onStatus: setNotice,
      })
      await confirmWithSync(selected.id, () => confirmEscrowCancelled(selected.id, signature))
    })

  const actionSync = () =>
    runAction('Sync', async () => {
      if (!selected) return
      await syncEscrowAgreement(selected.id)
    })

  const releaseReady = selected?.status === 'locked' && Date.parse(selected.releaseAt) <= Date.now()
  const refundReady =
    selected?.status === 'funded' ||
    (selected?.status === 'locked' && Date.parse(selected.releaseAt) > Date.now())
  const pendingRecipients = selected
    ? nextReleaseBatch(BigInt(selected.releasedBitmap || '0'), selected.recipients.length)
    : []

  return (
    <div className="w-full space-y-8 pb-8">
      <header className="flex flex-col gap-1">
        <h1 className="text-3xl font-bold tracking-tight text-primary">Escrow</h1>
        <p className="max-w-3xl text-foreground/70">
          Hold funds securely until work, delivery, approval, or another agreed condition is
          complete. The escrow program enforces the exact recipients and amounts.
        </p>
      </header>

      {!configured && (
        <div className="rounded-card bg-amber-50 p-4 text-sm text-amber-800 dark:bg-amber-500/10 dark:text-amber-300">
          Escrow is not configured for this deployment. Set `VITE_ESCROW_PROGRAM_ID` to the
          deployed program ID.
        </div>
      )}

      {error && (
        <div className="flex items-center gap-3 rounded-card bg-red-50 p-4 text-red-700 dark:bg-red-950/45 dark:text-red-300">
          <WarningCircle className="shrink-0" size={22} weight="fill" />
          <span className="min-w-0 break-words text-sm font-medium">{error}</span>
        </div>
      )}
      {notice && !error && (
        <div className="flex items-center gap-3 rounded-card bg-emerald-50 p-4 text-emerald-800 dark:bg-emerald-500/10 dark:text-emerald-300">
          <CheckCircle className="shrink-0" size={22} weight="fill" />
          <span className="min-w-0 break-words text-sm font-medium">{notice}</span>
        </div>
      )}

      <div className="grid grid-cols-1 gap-8 lg:grid-cols-3">
        <section className="space-y-6 lg:col-span-2">
          <div className="rounded-2xl border border-primary/10 bg-surface p-6 shadow-sm">
            <div className="mb-5 flex items-center gap-2">
              <LockKey size={20} className="text-primary" />
              <h2 className="text-lg font-semibold tracking-tight text-primary">
                New escrow agreement
              </h2>
            </div>

            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <label className="flex flex-col gap-1.5 md:col-span-2">
                <span className="text-sm font-medium text-foreground/70">Agreement title</span>
                <input
                  className={inputClass}
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                  placeholder="Website redesign milestone"
                />
              </label>
              <label className="flex flex-col gap-1.5">
                <span className="text-sm font-medium text-foreground/70">Asset</span>
                <select
                  className={inputClass}
                  value={token}
                  onChange={(event) => setToken(event.target.value)}
                >
                  <option value="USDC">USDC</option>
                  {USDT_MINT && <option value="USDT">USDT</option>}
                </select>
              </label>
              <div className="grid grid-cols-2 gap-3">
                <label className="flex flex-col gap-1.5">
                  <span className="text-sm font-medium text-foreground/70">Release date</span>
                  <input
                    className={inputClass}
                    type="date"
                    value={releaseDate}
                    onChange={(event) => setReleaseDate(event.target.value)}
                  />
                </label>
                <label className="flex flex-col gap-1.5">
                  <span className="text-sm font-medium text-foreground/70">Time</span>
                  <input
                    className={inputClass}
                    type="time"
                    value={releaseTime}
                    onChange={(event) => setReleaseTime(event.target.value)}
                  />
                </label>
              </div>
            </div>

            <div className="mt-6 flex items-center justify-between">
              <h3 className="text-sm font-semibold text-primary">Beneficiaries</h3>
              <span className="text-xs text-foreground/50">
                {recipients.length}/{ESCROW_MAX_RECIPIENTS}
              </span>
            </div>

            <div className="mt-3 space-y-3">
              {recipients.map((recipient, index) => (
                <div
                  key={recipient.id}
                  className="flex min-w-0 flex-col gap-2 rounded-xl bg-primary/[0.02] p-2 xl:flex-row xl:items-center"
                >
                  <span className="hidden w-6 shrink-0 text-center font-mono text-xs font-semibold text-primary/40 xl:block">
                    {index + 1}
                  </span>
                  <input
                    className={inputClass}
                    placeholder="Name"
                    value={recipient.name}
                    onChange={(event) => updateRecipient(recipient.id, 'name', event.target.value)}
                  />
                  <input
                    className={`${inputClass} font-mono`}
                    placeholder="Solana wallet"
                    value={recipient.address}
                    onChange={(event) =>
                      updateRecipient(recipient.id, 'address', event.target.value)
                    }
                  />
                  <div className="flex min-w-0 items-center gap-2 xl:w-40 xl:shrink-0">
                    <input
                      className={inputClass}
                      inputMode="decimal"
                      placeholder={`Amount (${token})`}
                      value={recipient.amount}
                      onChange={(event) =>
                        updateRecipient(recipient.id, 'amount', event.target.value)
                      }
                    />
                    <button
                      type="button"
                      aria-label={`Remove recipient ${index + 1}`}
                      onClick={() => removeRecipient(recipient.id)}
                      className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg text-foreground/40 hover:bg-red-50 hover:text-red-500 dark:hover:bg-red-950/40"
                    >
                      <Trash size={18} />
                    </button>
                  </div>
                </div>
              ))}
            </div>

            <Button
              variant="secondary"
              size="md"
              className="mt-4 border-dashed"
              fullWidth
              onClick={addRecipient}
              leftIcon={<Plus size={16} />}
              disabled={recipients.length >= ESCROW_MAX_RECIPIENTS}
            >
              Add another recipient
            </Button>

            <div className="mt-6 flex flex-col gap-3 border-t border-primary/10 pt-4 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className="text-xs uppercase tracking-wide text-foreground/50">Total</p>
                <p className="font-mono text-2xl font-bold tabular-nums text-primary">
                  {formatTokenAmount(totalToken)} {token}
                </p>
              </div>
              <Button
                size="lg"
                onClick={() => void createDraft()}
                loading={busy === 'Create draft'}
                disabled={!configured || Boolean(busy)}
                leftIcon={<ShieldCheck size={18} />}
              >
                Create draft
              </Button>
            </div>
            <p className="mt-3 text-xs leading-relaxed text-foreground/50">
              Creating a draft is off-chain. Nothing moves until you initialize and fund the
              escrow from your wallet on {NETWORK_LABEL[NETWORK]}.
            </p>
          </div>
        </section>

        <aside className="space-y-4">
          <div className="sticky top-24 space-y-4 rounded-2xl border border-primary/10 bg-surface p-6 shadow-sm">
            <h2 className="text-lg font-semibold tracking-tight text-primary">
              {selected ? selected.title : 'Select an escrow'}
            </h2>

            {!selected ? (
              <p className="text-sm leading-relaxed text-foreground/60">
                Create a draft or choose an existing escrow to see its on-chain status and next
                action.
              </p>
            ) : (
              <>
                <div className="flex flex-wrap items-center gap-2">
                  <span
                    className={`rounded-pill px-2.5 py-1 text-xs font-medium ${STATUS_CLASS[selected.status]}`}
                  >
                    {STATUS_LABEL[selected.status]}
                  </span>
                  <span className="text-xs text-foreground/50">
                    {selected.token} · {selected.recipients.length} recipient
                    {selected.recipients.length === 1 ? '' : 's'}
                  </span>
                </div>

                <div className="space-y-2 rounded-xl bg-primary/[0.03] p-3 text-sm">
                  <div className="flex justify-between gap-3">
                    <span className="text-foreground/60">Total</span>
                    <span className="font-mono font-semibold tabular-nums text-primary">
                      {formatAtomic(selected.totalAmountAtomic)} {selected.token}
                    </span>
                  </div>
                  <div className="flex justify-between gap-3">
                    <span className="text-foreground/60">Released</span>
                    <span className="font-mono tabular-nums text-foreground">
                      {formatAtomic(selected.releasedAmountAtomic)} {selected.token}
                    </span>
                  </div>
                  <div className="flex justify-between gap-3">
                    <span className="text-foreground/60">Release</span>
                    <span className="text-right text-xs text-foreground">
                      {new Date(selected.releaseAt).toLocaleString()}
                    </span>
                  </div>
                  <div className="flex justify-between gap-3">
                    <span className="text-foreground/60">Escrow</span>
                    <span className="font-mono text-xs text-foreground">
                      {selected.escrowAddress ? truncateAddress(selected.escrowAddress, 5) : '—'}
                    </span>
                  </div>
                </div>

                <div className="space-y-1.5">
                  {selected.recipients.map((recipient, index) => {
                    const paid = isRecipientReleased(
                      BigInt(selected.releasedBitmap || '0'),
                      index,
                    )
                    return (
                      <div
                        key={`${recipient.walletAddress}-${index}`}
                        className="flex items-center justify-between gap-3 rounded-lg px-2 py-1.5 text-sm"
                      >
                        <div className="min-w-0">
                          <p className="truncate font-medium text-foreground">{recipient.name}</p>
                          <p className="truncate font-mono text-xs text-foreground/50">
                            {truncateAddress(recipient.walletAddress, 5)}
                          </p>
                        </div>
                        <div className="flex shrink-0 items-center gap-2">
                          <span className="font-mono text-xs tabular-nums text-foreground/70">
                            {formatAtomic(recipient.amountAtomic)} {selected.token}
                          </span>
                          <span
                            className={`rounded-pill px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${
                              paid
                                ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300'
                                : 'bg-primary/5 text-foreground/50'
                            }`}
                          >
                            {paid ? 'Paid' : 'Pending'}
                          </span>
                        </div>
                      </div>
                    )
                  })}
                </div>

                {wallet.publicKey ? (
                  <div className="flex flex-col gap-2 pt-2">
                    {selected.status === 'draft' && (
                      <>
                        <Button
                          fullWidth
                          loading={busy === 'Initialize'}
                          disabled={Boolean(busy)}
                          onClick={() => void actionInitialize()}
                          leftIcon={<ShieldCheck size={18} />}
                        >
                          Initialize on-chain
                        </Button>
                        <Button
                          fullWidth
                          variant="secondary"
                          loading={busy === 'Cancel'}
                          disabled={Boolean(busy)}
                          onClick={() => void actionCancel()}
                        >
                          Cancel draft
                        </Button>
                      </>
                    )}

                    {selected.status === 'initialized' && (
                      <>
                        <Button
                          fullWidth
                          loading={busy === 'Fund'}
                          disabled={Boolean(busy)}
                          onClick={() => void actionFund()}
                          leftIcon={<LockKey size={18} />}
                        >
                          Fund escrow
                        </Button>
                        <Button
                          fullWidth
                          variant="secondary"
                          loading={busy === 'Cancel'}
                          disabled={Boolean(busy)}
                          onClick={() => void actionCancel()}
                        >
                          Cancel escrow
                        </Button>
                      </>
                    )}

                    {selected.status === 'funded' && (
                      <>
                        <Button
                          fullWidth
                          loading={busy === 'Lock'}
                          disabled={Boolean(busy)}
                          onClick={() => void actionLock()}
                          leftIcon={<LockKey size={18} />}
                        >
                          Lock terms
                        </Button>
                        <Button
                          fullWidth
                          variant="secondary"
                          loading={busy === 'Refund'}
                          disabled={Boolean(busy)}
                          onClick={() => void actionRefund()}
                        >
                          Refund depositor
                        </Button>
                      </>
                    )}

                    {selected.status === 'locked' && (
                      <>
                        {releaseReady && pendingRecipients.length > 0 && (
                          <Button
                            fullWidth
                            loading={busy === 'Release'}
                            disabled={Boolean(busy)}
                            onClick={() => void actionRelease()}
                            leftIcon={<CheckCircle size={18} />}
                          >
                            Release recipient{pendingRecipients.length === 1 ? '' : 's'}{' '}
                            {pendingRecipients.map((index) => index + 1).join(', ')}
                          </Button>
                        )}
                        {!releaseReady && (
                          <p className="flex items-center justify-center gap-2 rounded-lg bg-primary/5 px-3 py-2 text-xs text-foreground/60">
                            <Clock size={14} /> Release opens{' '}
                            {new Date(selected.releaseAt).toLocaleString()}
                          </p>
                        )}
                        {refundReady && (
                          <Button
                            fullWidth
                            variant="secondary"
                            loading={busy === 'Refund'}
                            disabled={Boolean(busy)}
                            onClick={() => void actionRefund()}
                          >
                            Refund before release
                          </Button>
                        )}
                      </>
                    )}

                    {['draft', 'initialized', 'funded', 'locked', 'released'].includes(
                      selected.status,
                    ) && (
                      <Button
                        fullWidth
                        variant="secondary"
                        loading={busy === 'Sync'}
                        disabled={Boolean(busy)}
                        onClick={() => void actionSync()}
                      >
                        Sync from chain
                      </Button>
                    )}
                  </div>
                ) : (
                  <div className="flex flex-col items-center gap-3 pt-2">
                    <p className="text-center text-sm font-medium text-red-500 dark:text-red-400">
                      Connect the depositor wallet to act on this escrow.
                    </p>
                    <WalletMultiButton className="!h-11 !w-full !justify-center !rounded-lg !bg-primary-action !text-sm !font-semibold hover:!bg-primary-action-hover" />
                  </div>
                )}

                {signatureLinks(selected).length > 0 && (
                  <div className="border-t border-primary/10 pt-3">
                    <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-foreground/50">
                      On-chain evidence
                    </p>
                    <div className="space-y-1">
                      {signatureLinks(selected).map(([label, signature]) => (
                        <a
                          key={`${label}-${signature}`}
                          href={solanaExplorerTxUrl(signature)}
                          target="_blank"
                          rel="noreferrer"
                          className="flex items-center justify-between gap-3 rounded-lg px-2 py-1 text-xs text-foreground/60 hover:bg-primary/5 hover:text-primary"
                        >
                          <span>{label}</span>
                          <span className="flex items-center gap-1 font-mono">
                            {truncateAddress(signature, 4)}
                            <ArrowSquareOut size={12} />
                          </span>
                        </a>
                      ))}
                    </div>
                  </div>
                )}

                {events.length > 0 && (
                  <div className="border-t border-primary/10 pt-3">
                    <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-foreground/50">
                      Activity
                    </p>
                    <ol className="space-y-1.5">
                      {events.slice(-5).reverse().map((event) => (
                        <li
                          key={event.id}
                          className="flex items-start justify-between gap-3 text-xs text-foreground/60"
                        >
                          <span>{EVENT_LABEL[event.eventType] ?? event.eventType}</span>
                          <span className="shrink-0 text-foreground/40">
                            {new Date(event.createdAt).toLocaleDateString()}
                          </span>
                        </li>
                      ))}
                    </ol>
                  </div>
                )}
              </>
            )}
          </div>
        </aside>
      </div>

      <section className="space-y-4">
        <div className="flex items-end justify-between gap-4">
          <div>
            <h2 className="text-xl font-semibold tracking-tight text-primary">Your escrows</h2>
            <p className="text-sm text-foreground/60">
              On-chain custody with deterministic release and refund rules.
            </p>
          </div>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void refreshed().catch(() => undefined)}
            disabled={loading}
          >
            Refresh
          </Button>
        </div>

        {loading ? (
          <div className="rounded-panel border border-primary/10 bg-surface p-8 text-sm text-foreground/60">
            Loading escrows…
          </div>
        ) : agreements.length === 0 ? (
          <div className="rounded-panel border border-primary/10 bg-surface p-10 text-center">
            <h3 className="text-lg font-semibold text-primary">No escrows yet</h3>
            <p className="mt-2 text-sm text-foreground/60">
              Create an agreement above to hold funds until delivery or approval.
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
            {agreements.map((agreement) => (
              <button
                key={agreement.id}
                type="button"
                onClick={() => setSelectedId(agreement.id)}
                className={`rounded-panel border p-4 text-left transition-colors ${
                  agreement.id === selectedId
                    ? 'border-primary/40 bg-primary/[0.04]'
                    : 'border-primary/10 bg-surface hover:border-primary/25'
                }`}
              >
                <div className="flex items-start justify-between gap-3">
                  <h3 className="min-w-0 truncate font-semibold text-primary">
                    {agreement.title}
                  </h3>
                  <span
                    className={`shrink-0 rounded-pill px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${STATUS_CLASS[agreement.status]}`}
                  >
                    {STATUS_LABEL[agreement.status]}
                  </span>
                </div>
                <p className="mt-2 font-mono text-lg font-semibold tabular-nums text-foreground">
                  {formatAtomic(agreement.totalAmountAtomic)} {agreement.token}
                </p>
                <p className="mt-1 text-xs text-foreground/50">
                  {agreement.recipients.length} recipient
                  {agreement.recipients.length === 1 ? '' : 's'} · releases{' '}
                  {new Date(agreement.releaseAt).toLocaleDateString()}
                </p>
              </button>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}
