import { useState, type FormEvent } from 'react'
import { Envelope, Key, ShieldCheck, Wallet } from '@phosphor-icons/react'
import { useWallet } from '@solana/wallet-adapter-react'
import { WalletMultiButton } from '@solana/wallet-adapter-react-ui'
import { QRCodeSVG } from 'qrcode.react'
import { useAdminAuth } from '../auth/AdminAuthProvider'
import Logo from '../components/Logo'
import { Button } from '../components/ui/Button'
import { truncateAddress } from '../lib/format'
import { adminConfirmTotp, adminSetupTotp } from '../services/admin'

export function LoginPage() {
  const {
    status,
    admin,
    mfaToken,
    error,
    busy,
    clearError,
    cancelMfa,
    loginWithPassword,
    loginWithWallet,
    verifyTotp,
    completeCredentialSetup,
    refreshProfile,
    logout,
  } = useAdminAuth()
  const { publicKey } = useWallet()

  const [tab, setTab] = useState<'password' | 'wallet'>('password')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [totpCode, setTotpCode] = useState('')

  // Onboarding / credential setup state for wallet-seeded admins
  const [setupEmail, setSetupEmail] = useState('')
  const [setupName, setSetupName] = useState('')
  const [setupPassword, setSetupPassword] = useState('')
  const [setupConfirm, setSetupConfirm] = useState('')
  const [setupValidationError, setSetupValidationError] = useState<string | null>(null)
  const [totpEnroll, setTotpEnroll] = useState<{ secret: string; otpauthUrl: string } | null>(null)
  const [enrollCode, setEnrollCode] = useState('')
  const [enrollMsg, setEnrollMsg] = useState<string | null>(null)

  async function handlePasswordSubmit(e: FormEvent) {
    e.preventDefault()
    await loginWithPassword(email.trim(), password)
  }

  async function handleMfaSubmit(e: FormEvent) {
    e.preventDefault()
    await verifyTotp(totpCode.trim())
  }

  async function handleSetupSubmit(e: FormEvent) {
    e.preventDefault()
    setSetupValidationError(null)
    if (setupPassword.length < 10) {
      setSetupValidationError('Password must be at least 10 characters.')
      return
    }
    if (setupPassword !== setupConfirm) {
      setSetupValidationError('Passwords do not match.')
      return
    }
    await completeCredentialSetup(setupEmail.trim(), setupPassword, setupName.trim() || undefined)
  }

  async function handleStart2fa() {
    setSetupValidationError(null)
    try {
      const data = await adminSetupTotp()
      setTotpEnroll(data)
    } catch (err) {
      setSetupValidationError(err instanceof Error ? err.message : 'Could not start 2FA enrollment.')
    }
  }

  async function handleConfirm2fa(e: FormEvent) {
    e.preventDefault()
    setSetupValidationError(null)
    try {
      await adminConfirmTotp(enrollCode.trim())
      setTotpEnroll(null)
      setEnrollCode('')
      setEnrollMsg('2FA authenticator enabled.')
      await refreshProfile()
    } catch (err) {
      setSetupValidationError(err instanceof Error ? err.message : 'Invalid 2FA code.')
    }
  }

  if (status === 'setup_required' && admin) {
    return (
      <main className="flex min-h-dvh items-center justify-center px-4 py-10">
        <section className="w-full max-w-lg rounded-panel border border-primary/15 bg-surface p-6 shadow-veil-lg sm:p-8">
          <div className="flex items-center justify-between gap-3 border-b border-primary/10 pb-4">
            <div className="flex items-center gap-2.5">
              <Logo className="h-5" />
              <span className="rounded-pill bg-primary/10 px-2.5 py-0.5 text-xs font-semibold text-primary">
                Admin Onboarding
              </span>
            </div>
            <button
              type="button"
              onClick={() => void logout()}
              className="text-xs font-medium text-foreground/60 hover:text-primary"
            >
              Sign out
            </button>
          </div>

          <h1 className="mt-5 text-xl font-semibold text-primary">Complete admin account setup</h1>
          <p className="mt-1.5 text-xs leading-relaxed text-foreground/65">
            Wallet <span className="font-mono text-foreground">{admin.walletAddress ? truncateAddress(admin.walletAddress, 6) : 'authorized'}</span> is authorized, but production access requires binding an email address and password. You can also enable 2FA below.
          </p>

          {(error || setupValidationError) && (
            <p role="alert" className="mt-4 rounded-card border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-700 dark:border-red-500/30 dark:bg-red-950/40 dark:text-red-300">
              {setupValidationError || error}
            </p>
          )}
          {enrollMsg && (
            <p role="status" className="mt-4 rounded-card border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-950/40 dark:text-emerald-300">
              {enrollMsg}
            </p>
          )}

          {/* Optional 2FA setup before finishing */}
          <div className="mt-5 rounded-card border border-primary/15 bg-background/60 p-4">
            <div className="flex items-center justify-between gap-2">
              <div>
                <p className="text-xs font-semibold text-primary">Authenticator 2FA (Recommended)</p>
                <p className="text-[11px] text-foreground/60">
                  {admin.totpEnabled ? '2FA is active on your account.' : 'Protect future logins with TOTP.'}
                </p>
              </div>
              {!admin.totpEnabled && !totpEnroll && (
                <Button size="sm" variant="secondary" onClick={() => void handleStart2fa()}>
                  Enroll 2FA
                </Button>
              )}
            </div>
            {totpEnroll && (
              <form onSubmit={(e) => void handleConfirm2fa(e)} className="mt-3 space-y-3 border-t border-primary/10 pt-3">
                <div className="flex flex-wrap items-center gap-4">
                  <div className="rounded-card bg-white p-2">
                    <QRCodeSVG value={totpEnroll.otpauthUrl} size={112} />
                  </div>
                  <div className="min-w-0 flex-1 space-y-1.5 text-xs">
                    <p className="text-foreground/70">Scan in Google Authenticator / 1Password, or enter secret:</p>
                    <p className="break-all font-mono text-[11px] font-semibold text-primary">{totpEnroll.secret}</p>
                  </div>
                </div>
                <div className="flex gap-2">
                  <input
                    type="text"
                    inputMode="numeric"
                    required
                    value={enrollCode}
                    onChange={(e) => setEnrollCode(e.target.value)}
                    placeholder="6-digit code"
                    className="h-9 flex-1 rounded-card border border-primary/15 bg-surface px-3 font-mono text-xs outline-none focus:border-primary/40"
                  />
                  <Button type="submit" size="sm">Confirm 2FA</Button>
                </div>
              </form>
            )}
          </div>

          <form onSubmit={(e) => void handleSetupSubmit(e)} className="mt-5 space-y-3.5">
            <div>
              <label htmlFor="setup-name" className="mb-1 block text-xs font-medium text-foreground/75">
                Full name (optional)
              </label>
              <input
                id="setup-name"
                type="text"
                value={setupName}
                onChange={(e) => setSetupName(e.target.value)}
                placeholder="Operations Lead"
                className="h-10 w-full rounded-card border border-primary/15 bg-background px-3 text-sm outline-none focus:border-primary/40"
              />
            </div>
            <div>
              <label htmlFor="setup-email" className="mb-1 block text-xs font-medium text-foreground/75">
                Work email
              </label>
              <input
                id="setup-email"
                type="email"
                required
                value={setupEmail}
                onChange={(e) => setSetupEmail(e.target.value)}
                placeholder="ops@yourveil.xyz"
                className="h-10 w-full rounded-card border border-primary/15 bg-background px-3 text-sm outline-none focus:border-primary/40"
              />
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="setup-password" className="mb-1 block text-xs font-medium text-foreground/75">
                  Password (min 10 chars)
                </label>
                <input
                  id="setup-password"
                  type="password"
                  required
                  minLength={10}
                  value={setupPassword}
                  onChange={(e) => setSetupPassword(e.target.value)}
                  className="h-10 w-full rounded-card border border-primary/15 bg-background px-3 text-sm outline-none focus:border-primary/40"
                />
              </div>
              <div>
                <label htmlFor="setup-confirm" className="mb-1 block text-xs font-medium text-foreground/75">
                  Confirm password
                </label>
                <input
                  id="setup-confirm"
                  type="password"
                  required
                  minLength={10}
                  value={setupConfirm}
                  onChange={(e) => setSetupConfirm(e.target.value)}
                  className="h-10 w-full rounded-card border border-primary/15 bg-background px-3 text-sm outline-none focus:border-primary/40"
                />
              </div>
            </div>
            <Button type="submit" fullWidth loading={busy}>
              Save credentials &amp; enter portal
            </Button>
          </form>
        </section>
      </main>
    )
  }

  return (
    <main className="flex min-h-dvh items-center justify-center px-4 py-10">
      <section className="w-full max-w-md rounded-panel border border-primary/15 bg-surface p-6 shadow-veil-lg sm:p-8">
        <div className="flex items-center justify-between gap-3">
          <Logo className="h-5" />
          <span className="inline-flex items-center gap-1 rounded-pill bg-primary/10 px-2.5 py-0.5 text-xs font-semibold text-primary">
            <ShieldCheck size={13} weight="fill" />
            Operations Console
          </span>
        </div>

        <h1 className="mt-5 text-2xl font-semibold tracking-tight text-primary">Veil Admin Sign In</h1>
        <p className="mt-1 text-xs leading-relaxed text-foreground/60">
          Detached operations console for payment tracing, Paj Cash reconciliation, and NGN/crypto refunds.
        </p>

        {error && (
          <p role="alert" className="mt-4 rounded-card border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-700 dark:border-red-500/30 dark:bg-red-950/40 dark:text-red-300">
            {error}
          </p>
        )}

        {mfaToken ? (
          <form onSubmit={(e) => void handleMfaSubmit(e)} className="mt-6 space-y-4">
            <div className="rounded-card border border-primary/15 bg-background p-3.5 text-xs text-foreground/75">
              Enter the 6-digit verification code from your authenticator app to finish signing in.
            </div>
            <div>
              <label htmlFor="totp-code" className="mb-1.5 block text-xs font-medium text-foreground/75">
                2FA Code
              </label>
              <input
                id="totp-code"
                type="text"
                inputMode="numeric"
                autoFocus
                required
                value={totpCode}
                onChange={(e) => setTotpCode(e.target.value)}
                placeholder="123456"
                className="h-11 w-full rounded-card border border-primary/15 bg-background px-3 text-center font-mono text-lg tracking-widest outline-none focus:border-primary/40"
              />
            </div>
            <div className="flex gap-2">
              <Button
                type="button"
                variant="secondary"
                className="flex-1"
                onClick={() => {
                  cancelMfa()
                  clearError()
                }}
              >
                Back
              </Button>
              <Button type="submit" className="flex-1" loading={busy}>
                Verify 2FA
              </Button>
            </div>
          </form>
        ) : (
          <>
            <div className="mt-5 grid grid-cols-2 rounded-card border border-primary/10 bg-background p-1">
              <button
                type="button"
                onClick={() => {
                  setTab('password')
                  clearError()
                }}
                className={`flex h-9 items-center justify-center gap-1.5 rounded-tiny text-xs font-semibold transition-colors ${
                  tab === 'password' ? 'bg-primary-action text-white' : 'text-foreground/65 hover:text-primary'
                }`}
              >
                <Envelope size={14} />
                Email &amp; Password
              </button>
              <button
                type="button"
                onClick={() => {
                  setTab('wallet')
                  clearError()
                }}
                className={`flex h-9 items-center justify-center gap-1.5 rounded-tiny text-xs font-semibold transition-colors ${
                  tab === 'wallet' ? 'bg-primary-action text-white' : 'text-foreground/65 hover:text-primary'
                }`}
              >
                <Wallet size={14} />
                Seeded Wallet
              </button>
            </div>

            {tab === 'password' ? (
              <form onSubmit={(e) => void handlePasswordSubmit(e)} className="mt-5 space-y-4">
                <div>
                  <label htmlFor="admin-email" className="mb-1 block text-xs font-medium text-foreground/75">
                    Admin email
                  </label>
                  <input
                    id="admin-email"
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="ops@yourveil.xyz"
                    className="h-10 w-full rounded-card border border-primary/15 bg-background px-3 text-sm outline-none focus:border-primary/40"
                  />
                </div>
                <div>
                  <label htmlFor="admin-password" className="mb-1 block text-xs font-medium text-foreground/75">
                    Password
                  </label>
                  <input
                    id="admin-password"
                    type="password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="h-10 w-full rounded-card border border-primary/15 bg-background px-3 text-sm outline-none focus:border-primary/40"
                  />
                </div>
                <Button type="submit" fullWidth loading={busy} leftIcon={<Key size={15} />}>
                  Sign in
                </Button>
              </form>
            ) : (
              <div className="mt-5 space-y-4">
                <p className="rounded-card bg-background p-3 text-xs leading-relaxed text-foreground/65">
                  Connect an authorized Solana wallet seeded via <code className="font-mono text-primary">ADMIN_SEED_WALLETS</code>. First-time sign-ins must bind an email and password before accessing ops controls.
                </p>
                <div className="flex justify-center">
                  <WalletMultiButton />
                </div>
                {publicKey && (
                  <Button fullWidth loading={busy} leftIcon={<Wallet size={15} />} onClick={() => void loginWithWallet()}>
                    Sign in as {truncateAddress(publicKey.toBase58(), 5)}
                  </Button>
                )}
              </div>
            )}
          </>
        )}
      </section>
    </main>
  )
}
