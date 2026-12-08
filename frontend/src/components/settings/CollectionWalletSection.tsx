import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Button } from '../ui/Button'
import { formatNgn } from '../../lib/money'
import {
  getPayoutPreferences,
  getUserFossaPayWallet,
  getUserFossaPayWalletBalance,
  procureUserFossaPayWallet,
  updatePayoutPreferences,
  type PayoutPreferences,
  type UserFossaPayWallet,
  type UserWalletBalance,
} from '../../services/fiat'

export function CollectionWalletSection() {
  const [prefs, setPrefs] = useState<PayoutPreferences | null>(null)
  const [wallet, setWallet] = useState<UserFossaPayWallet | null>(null)
  const [balance, setBalance] = useState<UserWalletBalance | null>(null)
  const [savingPrefs, setSavingPrefs] = useState(false)
  const [procuring, setProcuring] = useState(false)
  const [balanceLoading, setBalanceLoading] = useState(false)
  const [feedback, setFeedback] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [showKycForm, setShowKycForm] = useState(false)

  const [payoutMode, setPayoutMode] = useState<'immediate' | 'scheduled'>('immediate')
  const [payoutSchedule, setPayoutSchedule] = useState<'daily' | 'weekly'>('daily')
  const [payoutMinNgn, setPayoutMinNgn] = useState('0')

  const [firstName, setFirstName] = useState('')
  const [lastName, setLastName] = useState('')
  const [middleName, setMiddleName] = useState('')
  const [emailAddress, setEmailAddress] = useState('')
  const [mobileNumber, setMobileNumber] = useState('')
  const [dateOfBirth, setDateOfBirth] = useState('')
  const [address, setAddress] = useState('')
  const [city, setCity] = useState('')
  const [country, setCountry] = useState('Nigeria')
  const [consent, setConsent] = useState(false)

  const loadAll = useCallback(async () => {
    try {
      const [p, w] = await Promise.all([getPayoutPreferences(), getUserFossaPayWallet()])
      setPrefs(p)
      setWallet(w)
      setPayoutMode(p.payout_mode)
      setPayoutSchedule(p.payout_schedule ?? 'daily')
      setPayoutMinNgn(String(p.payout_min_ngn ?? 0))
    } catch {
      // ignore initial auth loading gaps
    }
  }, [])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  async function handleSavePrefs(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSavingPrefs(true)
    setError(null)
    setFeedback(null)
    try {
      const updated = await updatePayoutPreferences({
        payout_mode: payoutMode,
        payout_schedule: payoutMode === 'scheduled' ? payoutSchedule : null,
        payout_min_ngn: Math.max(0, Number(payoutMinNgn) || 0),
      })
      setPrefs(updated)
      setFeedback(
        updated.payout_mode === 'scheduled'
          ? `Saved scheduled ${updated.payout_schedule} batch payout preference.`
          : 'Saved immediate payout preference.',
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update payout preferences.')
    } finally {
      setSavingPrefs(false)
    }
  }

  async function handleProcureWallet(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setProcuring(true)
    setError(null)
    setFeedback(null)
    try {
      const created = await procureUserFossaPayWallet({
        firstName: firstName.trim(),
        lastName: lastName.trim(),
        ...(middleName.trim() ? { middleName: middleName.trim() } : {}),
        emailAddress: emailAddress.trim(),
        mobileNumber: mobileNumber.trim(),
        dateOfBirth,
        address: address.trim(),
        city: city.trim(),
        country: country.trim() || 'Nigeria',
        consent,
      })
      setWallet(created)
      setShowKycForm(false)
      setFeedback('Procured your dedicated FossaPay collection wallet.')
      await loadAll()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not procure FossaPay wallet.')
    } finally {
      setProcuring(false)
    }
  }

  async function handleCheckBalance() {
    setBalanceLoading(true)
    setError(null)
    try {
      setBalance(await getUserFossaPayWalletBalance())
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not fetch FossaPay wallet balance.')
    } finally {
      setBalanceLoading(false)
    }
  }

  const walletReady = wallet?.status === 'ready'

  return (
    <section
      aria-labelledby="collection-wallet-title"
      className="space-y-6 rounded-panel border border-primary/10 bg-surface p-5 sm:p-6"
    >
      <div>
        <h2 id="collection-wallet-title" className="font-semibold text-primary">
          Collection Wallet & Payout Flow
        </h2>
        <p className="mt-1 max-w-2xl text-sm text-foreground/60">
          By default, NGN checkouts collect through Veil’s master wallet before settling to your linked bank account. Choose whether payouts run immediately per checkout or on a scheduled batch, and optionally procure your own dedicated FossaPay wallet.
        </p>
      </div>

      <form onSubmit={(e) => void handleSavePrefs(e)} className="space-y-4 rounded-card border border-primary/10 bg-background p-4">
        <div className="grid gap-3 sm:grid-cols-2">
          {([
            {
              value: 'immediate' as const,
              title: 'Immediate payout flow',
              desc: 'Automatically disburse each completed collection right away.',
            },
            {
              value: 'scheduled' as const,
              title: 'Scheduled batch payout',
              desc: 'Hold cleared funds and sweep on your daily or weekly schedule (or Settle Now).',
            },
          ]).map((opt) => (
            <label
              key={opt.value}
              className={`cursor-pointer rounded-card border p-3.5 transition-colors ${
                payoutMode === opt.value
                  ? 'border-primary-action bg-primary/5'
                  : 'border-primary/10 bg-surface hover:border-primary/25'
              }`}
            >
              <input
                type="radio"
                name="payout-mode"
                value={opt.value}
                checked={payoutMode === opt.value}
                onChange={() => setPayoutMode(opt.value)}
                className="sr-only"
              />
              <p className="text-sm font-semibold text-primary">{opt.title}</p>
              <p className="mt-1 text-xs text-foreground/60">{opt.desc}</p>
            </label>
          ))}
        </div>

        {payoutMode === 'scheduled' && (
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block text-xs font-medium text-foreground/75">
              Payout frequency
              <select
                aria-label="Payout frequency"
                value={payoutSchedule}
                onChange={(e) => setPayoutSchedule(e.target.value as 'daily' | 'weekly')}
                className="mt-1.5 h-10 w-full rounded-card border border-primary/15 bg-surface px-3 text-sm"
              >
                <option value="daily">Daily sweep</option>
                <option value="weekly">Weekly sweep</option>
              </select>
            </label>
            <label className="block text-xs font-medium text-foreground/75">
              Minimum balance threshold (NGN, optional)
              <input
                type="number"
                min={0}
                value={payoutMinNgn}
                onChange={(e) => setPayoutMinNgn(e.target.value)}
                className="mt-1.5 h-10 w-full rounded-card border border-primary/15 bg-surface px-3 text-sm"
              />
            </label>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs text-foreground/50">
            Current mode: <strong className="text-primary capitalize">{prefs?.payout_mode ?? payoutMode}</strong>
            {prefs?.payout_schedule ? ` (${prefs.payout_schedule})` : ''}
          </p>
          <Button type="submit" size="sm" loading={savingPrefs}>
            Save payout flow
          </Button>
        </div>
      </form>

      <div className="rounded-card border border-primary/10 bg-background p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-semibold text-primary">Own FossaPay Collection Wallet (Opt-In)</h3>
            <p className="mt-0.5 text-xs text-foreground/60">
              {walletReady
                ? 'Active: your personal payment checkouts route directly into your dedicated FossaPay wallet via split code.'
                : 'Available to any user (not site-admin only). Keep using Veil’s master wallet, or procure your own dedicated FossaPay collection wallet.'}
            </p>
          </div>
          {walletReady ? (
            <Button size="sm" variant="secondary" loading={balanceLoading} onClick={() => void handleCheckBalance()}>
              Check FossaPay balance
            </Button>
          ) : (
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setShowKycForm((v) => !v)}
            >
              {showKycForm ? 'Hide wallet form' : 'Opt in & procure wallet'}
            </Button>
          )}
        </div>

        {walletReady && (
          <div className="mt-3 grid gap-2 rounded-card border border-emerald-200 bg-emerald-50/70 p-3 text-xs text-emerald-900 dark:border-emerald-500/30 dark:bg-emerald-950/30 dark:text-emerald-200 sm:grid-cols-3">
            <div>
              <p className="text-[11px] opacity-75">Collection Account</p>
              <p className="font-semibold">
                {wallet.bank_name} · <span className="font-mono">{wallet.account_number}</span>
              </p>
            </div>
            <div>
              <p className="text-[11px] opacity-75">Split Code / Wallet</p>
              <p className="font-mono">{wallet.split_code} · {wallet.wallet_id}</p>
            </div>
            <div>
              <p className="text-[11px] opacity-75">Live Wallet Balance</p>
              <p className="font-mono font-semibold">
                {balance ? `${balance.currency} ${formatNgn(balance.balance ?? 0)}` : 'Click Check balance'}
              </p>
            </div>
          </div>
        )}

        {!walletReady && showKycForm && (
          <form onSubmit={(e) => void handleProcureWallet(e)} className="mt-4 space-y-3 border-t border-primary/10 pt-4">
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block text-xs font-medium">
                First name (single word) *
                <input required value={firstName} onChange={(e) => setFirstName(e.target.value)} className="mt-1 h-10 w-full rounded-card border border-primary/15 bg-surface px-3 text-sm" />
              </label>
              <label className="block text-xs font-medium">
                Last name (single word) *
                <input required value={lastName} onChange={(e) => setLastName(e.target.value)} className="mt-1 h-10 w-full rounded-card border border-primary/15 bg-surface px-3 text-sm" />
              </label>
              <label className="block text-xs font-medium">
                Middle name (optional)
                <input value={middleName} onChange={(e) => setMiddleName(e.target.value)} className="mt-1 h-10 w-full rounded-card border border-primary/15 bg-surface px-3 text-sm" />
              </label>
              <label className="block text-xs font-medium">
                Email address *
                <input required type="email" value={emailAddress} onChange={(e) => setEmailAddress(e.target.value)} className="mt-1 h-10 w-full rounded-card border border-primary/15 bg-surface px-3 text-sm" />
              </label>
              <label className="block text-xs font-medium">
                Mobile number *
                <input required value={mobileNumber} onChange={(e) => setMobileNumber(e.target.value)} placeholder="+2348011112222" className="mt-1 h-10 w-full rounded-card border border-primary/15 bg-surface px-3 text-sm" />
              </label>
              <label className="block text-xs font-medium">
                Date of birth *
                <input required type="date" value={dateOfBirth} onChange={(e) => setDateOfBirth(e.target.value)} className="mt-1 h-10 w-full rounded-card border border-primary/15 bg-surface px-3 text-sm" />
              </label>
              <label className="block text-xs font-medium sm:col-span-2">
                Street address *
                <input required value={address} onChange={(e) => setAddress(e.target.value)} className="mt-1 h-10 w-full rounded-card border border-primary/15 bg-surface px-3 text-sm" />
              </label>
              <label className="block text-xs font-medium">
                City *
                <input required value={city} onChange={(e) => setCity(e.target.value)} className="mt-1 h-10 w-full rounded-card border border-primary/15 bg-surface px-3 text-sm" />
              </label>
              <label className="block text-xs font-medium">
                Country *
                <input required value={country} onChange={(e) => setCountry(e.target.value)} className="mt-1 h-10 w-full rounded-card border border-primary/15 bg-surface px-3 text-sm" />
              </label>
            </div>
            <label className="flex items-start gap-2 text-xs text-foreground/75">
              <input
                type="checkbox"
                required
                checked={consent}
                onChange={(e) => setConsent(e.target.checked)}
                className="mt-0.5"
              />
              <span>I consent to Veil submitting my KYC details to FossaPay to procure my personal collection wallet.</span>
            </label>
            <Button type="submit" size="sm" loading={procuring}>
              Procure FossaPay wallet
            </Button>
          </form>
        )}
      </div>

      {feedback && <p role="status" className="text-xs text-emerald-700 dark:text-emerald-400">{feedback}</p>}
      {error && <p role="alert" className="text-xs text-red-700 dark:text-red-300">{error}</p>}
    </section>
  )
}
