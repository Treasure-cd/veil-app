import { useEffect, useState, type FormEvent } from 'react'
import { CheckCircle, Warning, X } from '@phosphor-icons/react'
import { Button } from './ui/Button'
import { formatNgn } from '../lib/format'
import {
  createAdminRefund,
  listFossaPayBanks,
  refundBankEnquiry,
  type AdminFlowDetail,
  type AdminRole,
} from '../services/admin'

interface RefundModalProps {
  open: boolean
  flow: AdminFlowDetail
  adminRole: AdminRole
  dualApprovalThresholdNgn: number
  onClose: () => void
  onCreated: () => Promise<void>
}

const REASON_OPTIONS = [
  { value: 'duplicate_rail_payment', label: 'Duplicate rail payment (paid NGN + crypto)' },
  { value: 'expired_late_payment', label: 'Expired / late payment' },
  { value: 'overpayment', label: 'Overpayment' },
  { value: 'failed_settlement', label: 'Failed settlement' },
  { value: 'merchant_dispute', label: 'Merchant dispute' },
  { value: 'other', label: 'Other' },
]

export function RefundModal({
  open,
  flow,
  adminRole,
  dualApprovalThresholdNgn,
  onClose,
  onCreated,
}: RefundModalProps) {
  const completedCheckout = flow.checkouts.find((c) => c.status === 'completed') ?? null
  const [rail, setRail] = useState<'fossapay_payout' | 'onchain_verified' | 'external_manual'>(
    completedCheckout ? 'fossapay_payout' : 'external_manual',
  )
  const [reasonCode, setReasonCode] = useState(
    flow.anomalies.some((a) => a.code === 'duplicate_rail_payment')
      ? 'duplicate_rail_payment'
      : 'other',
  )
  const [reasonNote, setReasonNote] = useState('')
  const [amountNgn, setAmountNgn] = useState(
    completedCheckout?.amount ? String(Math.floor(Number(completedCheckout.amount))) : flow.amountNgn || '',
  )

  const [banks, setBanks] = useState<{ code: string; name: string }[]>([])
  const [bankCode, setBankCode] = useState('')
  const [bankName, setBankName] = useState('')
  const [accountNumber, setAccountNumber] = useState('')
  const [verifiedAccountName, setVerifiedAccountName] = useState('')
  const [feeDisplay, setFeeDisplay] = useState<string | null>(null)
  const [walletBalanceDisplay, setWalletBalanceDisplay] = useState<string | null>(null)

  const [txSignature, setTxSignature] = useState('')
  const [externalReference, setExternalReference] = useState('')
  const [destWallet, setDestWallet] = useState('')

  const [busy, setBusy] = useState(false)
  const [verifyingBank, setVerifyingBank] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    void listFossaPayBanks().then((rows) => {
      if (Array.isArray(rows)) setBanks(rows)
    })
  }, [open])

  if (!open) return null

  const numericNgn = Number(amountNgn || '0')
  const requiresDual = Number.isFinite(numericNgn) && numericNgn > dualApprovalThresholdNgn
  const canAutoExecute =
    !requiresDual && (adminRole === 'ops_admin' || adminRole === 'super_admin')

  async function handleVerifyBank() {
    if (!bankCode.trim() || accountNumber.trim().length < 10) return
    setVerifyingBank(true)
    setError(null)
    try {
      const res = await refundBankEnquiry(
        bankCode.trim(),
        accountNumber.trim(),
        numericNgn > 0 ? Math.floor(numericNgn) : undefined,
      )
      setVerifiedAccountName(res.account.accountName)
      if (!bankName && res.account.bankName) setBankName(res.account.bankName)
      if (res.fee?.fee !== undefined) setFeeDisplay(formatNgn(res.fee.fee))
      const bal = res.masterWallet?.availableBalance ?? res.masterWallet?.balance
      if (bal !== undefined && bal !== null) setWalletBalanceDisplay(formatNgn(String(bal)))
    } catch (err) {
      setVerifiedAccountName('')
      setError(err instanceof Error ? err.message : 'Bank verification failed.')
    } finally {
      setVerifyingBank(false)
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await createAdminRefund({
        paymentIntentId: flow.id,
        fiatPaymentId: completedCheckout?.id,
        pajOrderId: flow.primaryPaj?.id,
        rail,
        reasonCode,
        reasonNote: reasonNote.trim(),
        amountNgn: numericNgn > 0 ? numericNgn : undefined,
        destinationBankCode: rail === 'fossapay_payout' ? bankCode.trim() : undefined,
        destinationBankName: rail === 'fossapay_payout' ? (bankName.trim() || bankCode.trim()) : undefined,
        destinationAccountNumber: rail === 'fossapay_payout' ? accountNumber.trim() : undefined,
        destinationAccountName: rail === 'fossapay_payout' ? verifiedAccountName.trim() : undefined,
        destinationWalletAddress: rail === 'onchain_verified' ? destWallet.trim() || undefined : undefined,
        txSignature: txSignature.trim() || undefined,
        externalReference: externalReference.trim() || undefined,
        autoExecute: canAutoExecute,
      })
      await onCreated()
      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not submit refund.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="refund-modal-title"
        className="max-h-[90dvh] w-full max-w-lg overflow-y-auto rounded-panel border border-primary/15 bg-surface p-6 shadow-veil-lg"
      >
        <div className="flex items-center justify-between border-b border-primary/10 pb-3">
          <div>
            <h2 id="refund-modal-title" className="text-lg font-semibold text-primary">
              Trigger Customer Refund
            </h2>
            <p className="font-mono text-xs text-foreground/55">{flow.merchantRef}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close refund dialog"
            className="rounded-card p-1.5 text-foreground/60 hover:bg-primary/10 hover:text-primary"
          >
            <X size={18} />
          </button>
        </div>

        {error && (
          <p role="alert" className="mt-4 rounded-card border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700 dark:border-red-500/30 dark:bg-red-950/40 dark:text-red-300">
            {error}
          </p>
        )}

        <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 space-y-4">
          <div>
            <label className="mb-1 block text-xs font-medium text-foreground/75">Refund Rail</label>
            <select
              value={rail}
              onChange={(e) => setRail(e.target.value as typeof rail)}
              className="h-10 w-full rounded-card border border-primary/15 bg-background px-3 text-xs font-medium"
            >
              {completedCheckout && (
                <option value="fossapay_payout">FossaPay Master Wallet Payout (NGN Bank Transfer)</option>
              )}
              <option value="onchain_verified">On-chain Solana Refund (Verified Tx Signature)</option>
              <option value="external_manual">External / Paj Escalation Refund Record</option>
            </select>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-foreground/75">Reason Code</label>
              <select
                value={reasonCode}
                onChange={(e) => setReasonCode(e.target.value)}
                className="h-10 w-full rounded-card border border-primary/15 bg-background px-3 text-xs"
              >
                {REASON_OPTIONS.map((o) => (
                  <option key={o.value} value={o.value}>{o.label}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-foreground/75">Amount (NGN)</label>
              <input
                type="number"
                min={1}
                step={1}
                required={rail === 'fossapay_payout'}
                value={amountNgn}
                onChange={(e) => setAmountNgn(e.target.value)}
                className="h-10 w-full rounded-card border border-primary/15 bg-background px-3 font-mono text-sm outline-none focus:border-primary/40"
              />
            </div>
          </div>

          {requiresDual && (
            <div className="flex items-start gap-2 rounded-card border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900 dark:border-amber-500/30 dark:bg-amber-950/35 dark:text-amber-200">
              <Warning size={16} weight="fill" className="mt-0.5 shrink-0" />
              <span>
                Amount exceeds <strong>{formatNgn(dualApprovalThresholdNgn)}</strong>. Dual-control requires a second{' '}
                <code className="font-mono">ops_admin</code> or <code className="font-mono">super_admin</code> to approve before payout execution.
              </span>
            </div>
          )}

          {rail === 'fossapay_payout' && (
            <div className="space-y-3 rounded-card border border-primary/15 bg-background/70 p-3.5">
              <p className="text-xs font-semibold text-primary">Customer Bank Destination (Name Enquiry Required)</p>
              <div className="grid gap-2.5 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-[11px] text-foreground/65">Bank</label>
                  {banks.length > 0 ? (
                    <select
                      required
                      value={bankCode}
                      onChange={(e) => {
                        const code = e.target.value
                        setBankCode(code)
                        const found = banks.find((b) => b.code === code)
                        setBankName(found?.name || '')
                        setVerifiedAccountName('')
                      }}
                      className="h-9 w-full rounded-card border border-primary/15 bg-surface px-2.5 text-xs"
                    >
                      <option value="">Select bank...</option>
                      {banks.map((b) => (
                        <option key={b.code} value={b.code}>{b.name}</option>
                      ))}
                    </select>
                  ) : (
                    <input
                      type="text"
                      required
                      value={bankCode}
                      onChange={(e) => {
                        setBankCode(e.target.value)
                        setVerifiedAccountName('')
                      }}
                      placeholder="Bank code (e.g. 058)"
                      className="h-9 w-full rounded-card border border-primary/15 bg-surface px-2.5 text-xs"
                    />
                  )}
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-foreground/65">Account Number</label>
                  <input
                    type="text"
                    required
                    minLength={10}
                    maxLength={20}
                    value={accountNumber}
                    onChange={(e) => {
                      setAccountNumber(e.target.value)
                      setVerifiedAccountName('')
                    }}
                    placeholder="0123456789"
                    className="h-9 w-full rounded-card border border-primary/15 bg-surface px-2.5 font-mono text-xs"
                  />
                </div>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  loading={verifyingBank}
                  disabled={!bankCode.trim() || accountNumber.trim().length < 10}
                  onClick={() => void handleVerifyBank()}
                >
                  Verify Account &amp; Check Wallet
                </Button>
                {verifiedAccountName && (
                  <span className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-700 dark:text-emerald-400">
                    <CheckCircle size={14} weight="fill" />
                    {verifiedAccountName}
                  </span>
                )}
              </div>
              {(feeDisplay || walletBalanceDisplay) && (
                <p className="text-[11px] text-foreground/60">
                  {walletBalanceDisplay ? `Master Wallet: ${walletBalanceDisplay}` : ''}
                  {walletBalanceDisplay && feeDisplay ? ' · ' : ''}
                  {feeDisplay ? `Estimated Payout Fee: ${feeDisplay}` : ''}
                </p>
              )}
            </div>
          )}

          {rail === 'onchain_verified' && (
            <div className="space-y-2.5 rounded-card border border-primary/15 bg-background/70 p-3.5">
              <input
                type="text"
                value={destWallet}
                onChange={(e) => setDestWallet(e.target.value)}
                placeholder="Customer refund wallet address (optional)"
                className="h-9 w-full rounded-card border border-primary/15 bg-surface px-3 font-mono text-xs"
              />
              <input
                type="text"
                required={!requiresDual}
                value={txSignature}
                onChange={(e) => setTxSignature(e.target.value)}
                placeholder="Solana refund transaction signature..."
                className="h-9 w-full rounded-card border border-primary/15 bg-surface px-3 font-mono text-xs"
              />
            </div>
          )}

          {rail === 'external_manual' && (
            <input
              type="text"
              required={!requiresDual}
              value={externalReference}
              onChange={(e) => setExternalReference(e.target.value)}
              placeholder="External refund reference / Paj ticket ID..."
              className="h-10 w-full rounded-card border border-primary/15 bg-background px-3 font-mono text-xs"
            />
          )}

          <div>
            <label className="mb-1 block text-xs font-medium text-foreground/75">
              Audit Note (Required)
            </label>
            <textarea
              required
              minLength={3}
              rows={2}
              value={reasonNote}
              onChange={(e) => setReasonNote(e.target.value)}
              placeholder="Ticket #, payer evidence, why refund is triggered..."
              className="w-full rounded-card border border-primary/15 bg-background p-2.5 text-xs outline-none focus:border-primary/40"
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={onClose}>
              Cancel
            </Button>
            <Button
              type="submit"
              variant={canAutoExecute ? 'danger' : 'primary'}
              loading={busy}
              disabled={rail === 'fossapay_payout' && !verifiedAccountName}
            >
              {canAutoExecute ? 'Submit & Execute Refund' : 'Submit Refund Request'}
            </Button>
          </div>
        </form>
      </div>
    </div>
  )
}
