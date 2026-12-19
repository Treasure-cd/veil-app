import { useEffect, useState, type FormEvent } from 'react'
import { ArrowCounterClockwise, X } from '@phosphor-icons/react'
import { Button } from '../ui/Button'
import {
  refundCollectionSubmission,
  type SiteCollectionRefundRail,
  type SiteCollectionRefundResponse,
} from '../../services/siteCollections'

export interface RefundTargetSubmission {
  siteId: string
  collectionId: string
  collectionName: string
  submissionId: string
  payerLabel: string
  amountNgn: number
  paidVia?: string | null
}

interface CollectionRefundModalProps {
  target: RefundTargetSubmission | null
  onClose: () => void
  onCompleted: (result: SiteCollectionRefundResponse) => void | Promise<void>
}

const REASON_OPTIONS = [
  { value: 'duplicate_rail_payment', label: 'Duplicate payment (paid twice)' },
  { value: 'overpayment', label: 'Overpayment' },
  { value: 'merchant_dispute', label: 'Payer request / withdrawal' },
  { value: 'expired_late_payment', label: 'Late / expired payment' },
  { value: 'other', label: 'Other' },
]

export function CollectionRefundModal({
  target,
  onClose,
  onCompleted,
}: CollectionRefundModalProps) {
  const [rail, setRail] = useState<SiteCollectionRefundRail>('external_manual')
  const [reasonCode, setReasonCode] = useState('duplicate_rail_payment')
  const [reasonNote, setReasonNote] = useState('')
  const [amountNgn, setAmountNgn] = useState('')
  const [externalReference, setExternalReference] = useState('')
  const [txSignature, setTxSignature] = useState('')
  const [destinationWallet, setDestinationWallet] = useState('')
  const [bankName, setBankName] = useState('')
  const [bankCode, setBankCode] = useState('')
  const [accountNumber, setAccountNumber] = useState('')
  const [accountName, setAccountName] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!target) return
    setRail('external_manual')
    setReasonCode('duplicate_rail_payment')
    setReasonNote('')
    setAmountNgn(String(target.amountNgn))
    setExternalReference('')
    setTxSignature('')
    setDestinationWallet('')
    setBankName('')
    setBankCode('')
    setAccountNumber('')
    setAccountName('')
    setError(null)
  }, [target])

  if (!target) return null

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (!target) return
    setSubmitting(true)
    setError(null)
    try {
      const parsedAmount = Number.parseInt(amountNgn, 10)
      if (!Number.isFinite(parsedAmount) || parsedAmount < 1) {
        throw new Error('Enter a valid whole-NGN refund amount.')
      }
      const res = await refundCollectionSubmission(
        target.siteId,
        target.collectionId,
        target.submissionId,
        {
          rail,
          reason_code: reasonCode,
          reason_note: reasonNote.trim(),
          amount_ngn: parsedAmount,
          ...(rail === 'external_manual' && externalReference.trim()
            ? { external_reference: externalReference.trim() }
            : {}),
          ...(rail === 'onchain_verified'
            ? {
                tx_signature: txSignature.trim(),
                ...(destinationWallet.trim()
                  ? { destination_wallet_address: destinationWallet.trim() }
                  : {}),
              }
            : {}),
          ...(rail === 'fossapay_payout'
            ? {
                destination_bank_name: bankName.trim(),
                destination_bank_code: bankCode.trim(),
                destination_account_number: accountNumber.trim(),
                destination_account_name: accountName.trim(),
              }
            : {}),
        },
      )
      await onCompleted(res)
      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not process refund.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Refund collection payment"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs"
    >
      <div className="max-h-[90dvh] w-full max-w-lg overflow-y-auto rounded-panel border border-primary/15 bg-surface p-6 shadow-veil-lg">
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-primary">
              <ArrowCounterClockwise size={14} weight="bold" />
              Collection Refund
            </p>
            <h2 className="mt-1 text-lg font-semibold text-foreground">
              Refund {target.payerLabel}
            </h2>
            <p className="mt-0.5 text-xs text-foreground/60">
              {target.collectionName} · Collected ₦{target.amountNgn.toLocaleString()}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close refund dialog"
            className="rounded-pill p-1.5 text-foreground/55 hover:bg-primary/5 hover:text-foreground"
          >
            <X size={18} />
          </button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="mt-5 space-y-4">
          <div className="space-y-1.5">
            <label className="block text-xs font-semibold text-foreground/75">
              Refund method
            </label>
            <div className="grid gap-2 sm:grid-cols-3">
              {[
                { id: 'external_manual', title: 'Direct / Manual', desc: 'Returned directly; marks refunded & revokes receipt' },
                { id: 'onchain_verified', title: 'Crypto Refund', desc: 'Record Solana refund tx signature' },
                { id: 'fossapay_payout', title: 'FossaPay Payout', desc: 'Queue bank payout with Veil Ops' },
              ].map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setRail(opt.id as SiteCollectionRefundRail)}
                  className={`rounded-card border p-2.5 text-left transition-colors ${
                    rail === opt.id
                      ? 'border-primary bg-primary/10 text-primary'
                      : 'border-primary/15 bg-background text-foreground/75 hover:border-primary/35'
                  }`}
                >
                  <p className="text-xs font-semibold">{opt.title}</p>
                  <p className="mt-0.5 text-[11px] leading-snug opacity-75">{opt.desc}</p>
                </button>
              ))}
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block text-xs font-semibold text-foreground/75">
              Reason
              <select
                value={reasonCode}
                onChange={(e) => setReasonCode(e.target.value)}
                className="mt-1.5 h-9 w-full rounded-card border border-primary/15 bg-background px-2.5 text-xs text-foreground"
              >
                {REASON_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="block text-xs font-semibold text-foreground/75">
              Refund amount (NGN)
              <input
                type="number"
                min={1}
                max={target.amountNgn}
                required
                value={amountNgn}
                onChange={(e) => setAmountNgn(e.target.value)}
                className="mt-1.5 h-9 w-full rounded-card border border-primary/15 bg-background px-3 text-xs text-foreground"
              />
            </label>
          </div>

          <label className="block text-xs font-semibold text-foreground/75">
            Reason note (shown in audit trail &amp; exported sheet)
            <input
              required
              minLength={3}
              maxLength={500}
              value={reasonNote}
              onChange={(e) => setReasonNote(e.target.value)}
              placeholder="e.g. Student accidentally paid departmental dues twice"
              className="mt-1.5 h-9 w-full rounded-card border border-primary/15 bg-background px-3 text-xs text-foreground"
            />
          </label>

          {rail === 'external_manual' && (
            <label className="block text-xs font-semibold text-foreground/75">
              Transfer / Receipt reference (optional)
              <input
                value={externalReference}
                onChange={(e) => setExternalReference(e.target.value)}
                placeholder="e.g. NIP-20261219-001 or Cash Voucher #14"
                className="mt-1.5 h-9 w-full rounded-card border border-primary/15 bg-background px-3 font-mono text-xs text-foreground"
              />
            </label>
          )}

          {rail === 'onchain_verified' && (
            <div className="space-y-3">
              <label className="block text-xs font-semibold text-foreground/75">
                Solana refund transaction signature
                <input
                  required
                  value={txSignature}
                  onChange={(e) => setTxSignature(e.target.value)}
                  placeholder="Paste Solana transaction signature"
                  className="mt-1.5 h-9 w-full rounded-card border border-primary/15 bg-background px-3 font-mono text-xs text-foreground"
                />
              </label>
              <label className="block text-xs font-semibold text-foreground/75">
                Recipient Solana wallet (optional)
                <input
                  value={destinationWallet}
                  onChange={(e) => setDestinationWallet(e.target.value)}
                  placeholder="Payer wallet address"
                  className="mt-1.5 h-9 w-full rounded-card border border-primary/15 bg-background px-3 font-mono text-xs text-foreground"
                />
              </label>
            </div>
          )}

          {rail === 'fossapay_payout' && (
            <div className="grid gap-3 rounded-card border border-primary/10 bg-background p-3.5 sm:grid-cols-2">
              <p className="text-[11px] text-foreground/65 sm:col-span-2">
                FossaPay bank refunds are queued in Veil Ops Admin for dual-controlled payout execution.
              </p>
              <label className="block text-xs font-semibold text-foreground/75">
                Bank name
                <input
                  required
                  value={bankName}
                  onChange={(e) => setBankName(e.target.value)}
                  placeholder="e.g. GTBank"
                  className="mt-1 h-9 w-full rounded-card border border-primary/15 bg-surface px-2.5 text-xs"
                />
              </label>
              <label className="block text-xs font-semibold text-foreground/75">
                Bank code
                <input
                  required
                  value={bankCode}
                  onChange={(e) => setBankCode(e.target.value)}
                  placeholder="e.g. 058"
                  className="mt-1 h-9 w-full rounded-card border border-primary/15 bg-surface px-2.5 font-mono text-xs"
                />
              </label>
              <label className="block text-xs font-semibold text-foreground/75">
                Account number
                <input
                  required
                  value={accountNumber}
                  onChange={(e) => setAccountNumber(e.target.value)}
                  placeholder="10-digit NUBAN"
                  className="mt-1 h-9 w-full rounded-card border border-primary/15 bg-surface px-2.5 font-mono text-xs"
                />
              </label>
              <label className="block text-xs font-semibold text-foreground/75">
                Account name
                <input
                  required
                  value={accountName}
                  onChange={(e) => setAccountName(e.target.value)}
                  placeholder="Verified account holder name"
                  className="mt-1 h-9 w-full rounded-card border border-primary/15 bg-surface px-2.5 text-xs"
                />
              </label>
            </div>
          )}

          {error && (
            <p role="alert" className="rounded-card border border-red-300 bg-red-50 px-3 py-2 text-xs text-red-700 dark:border-red-500/30 dark:bg-red-950/40 dark:text-red-300">
              {error}
            </p>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" loading={submitting}>
              {rail === 'fossapay_payout' ? 'Submit Refund Request' : 'Confirm Refund'}
            </Button>
          </div>
        </form>
      </div>
    </div>
  )
}
