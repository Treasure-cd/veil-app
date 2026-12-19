import { useCallback, useContext, useEffect, useState } from 'react'
import { Bell, BellSlash, CheckCircle, WhatsappLogo } from '@phosphor-icons/react'
import { AuthContext } from '../../auth/useAuth'
import {
  getSiteSubscriptionStatus,
  subscribeToSite,
  unsubscribeFromSite,
} from '../../services/sites'

interface SiteSubscribeBarProps {
  siteSlug: string
  siteName: string
}

export function SiteSubscribeBar({ siteSlug, siteName }: SiteSubscribeBarProps) {
  const auth = useContext(AuthContext)
  const authStatus = auth?.status ?? 'guest'
  const isSignedIn = authStatus === 'authenticated'

  const [subscribed, setSubscribed] = useState(false)
  const [subscriberCount, setSubscriberCount] = useState<number | null>(null)
  const [guestFormOpen, setGuestFormOpen] = useState(false)
  const [phoneInput, setPhoneInput] = useState('')
  const [emailInput, setEmailInput] = useState('')
  const [channel, setChannel] = useState<'whatsapp' | 'email' | 'both'>('whatsapp')
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const loadStatus = useCallback(async () => {
    try {
      const res = await getSiteSubscriptionStatus(siteSlug)
      setSubscribed(res.subscribed)
      setSubscriberCount(res.subscriber_count)
    } catch {
      // Non-fatal on public page
    }
  }, [siteSlug])

  useEffect(() => {
    void loadStatus()
  }, [loadStatus, isSignedIn])

  async function handleSignedInToggle() {
    setBusy(true)
    setError(null)
    setFeedback(null)
    try {
      if (subscribed) {
        const res = await unsubscribeFromSite(siteSlug)
        setSubscribed(false)
        setSubscriberCount(res.subscriber_count)
        setFeedback(`Unsubscribed from ${siteName} collection alerts.`)
      } else {
        const res = await subscribeToSite(siteSlug)
        setSubscribed(true)
        setSubscriberCount(res.subscriber_count)
        setFeedback(`Subscribed via ${res.channel}. You’ll be notified when ${siteName} publishes new collections.`)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update subscription.')
    } finally {
      setBusy(false)
    }
  }

  async function handleGuestSubscribe(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    setFeedback(null)
    try {
      const payload: { phone_e164?: string; email?: string; channel?: 'whatsapp' | 'email' | 'both' } = {
        channel,
      }
      if (phoneInput.trim()) payload.phone_e164 = phoneInput.trim()
      if (emailInput.trim()) payload.email = emailInput.trim()
      const res = await subscribeToSite(siteSlug, payload)
      setSubscribed(true)
      setSubscriberCount(res.subscriber_count)
      setGuestFormOpen(false)
      setFeedback(
        `Subscribed to ${siteName} via ${res.channel}. You’ll get notified as soon as a new collection goes live.`,
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not subscribe.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section
      aria-label={`Subscribe to ${siteName}`}
      className="border-t border-black/10 bg-neutral-50 px-4 py-6 text-neutral-900 sm:px-6"
    >
      <div className="mx-auto max-w-5xl rounded-2xl border border-neutral-200 bg-white p-5 shadow-xs sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-semibold text-neutral-900 sm:text-base">
                Get notified about new collections from {siteName}
              </h2>
              {subscriberCount !== null && subscriberCount > 0 && (
                <span className="rounded-full bg-neutral-100 px-2.5 py-0.5 text-[11px] font-medium text-neutral-600">
                  {subscriberCount} {subscriberCount === 1 ? 'subscriber' : 'subscribers'}
                </span>
              )}
            </div>
            <p className="mt-1 text-xs text-neutral-600 sm:text-sm">
              Receive instant WhatsApp (default) or email alerts whenever a new payment collection is published. You can also message Veil on WhatsApp with{' '}
              <code className="rounded bg-neutral-100 px-1.5 py-0.5 font-mono text-[11px] text-neutral-800">
                subscribe {siteSlug}
              </code>
              .
            </p>
          </div>

          <div className="shrink-0">
            {isSignedIn ? (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleSignedInToggle()}
                className={`inline-flex h-10 items-center gap-2 rounded-lg px-4 text-sm font-medium transition-colors disabled:opacity-60 ${
                  subscribed
                    ? 'border border-neutral-300 bg-white text-neutral-800 hover:bg-neutral-50'
                    : 'bg-neutral-900 text-white hover:bg-neutral-800'
                }`}
              >
                {subscribed ? (
                  <>
                    <BellSlash size={16} /> Unsubscribe
                  </>
                ) : (
                  <>
                    <Bell size={16} weight="fill" /> Subscribe
                  </>
                )}
              </button>
            ) : (
              <button
                type="button"
                onClick={() => {
                  setGuestFormOpen((open) => !open)
                  setError(null)
                }}
                className="inline-flex h-10 items-center gap-2 rounded-lg bg-neutral-900 px-4 text-sm font-medium text-white transition-colors hover:bg-neutral-800"
              >
                <Bell size={16} weight="fill" />
                {subscribed ? 'Subscribed' : 'Subscribe for updates'}
              </button>
            )}
          </div>
        </div>

        {!isSignedIn && guestFormOpen && (
          <form
            onSubmit={(e) => void handleGuestSubscribe(e)}
            className="mt-4 space-y-3 border-t border-neutral-100 pt-4"
          >
            <div className="flex flex-wrap gap-2 text-xs">
              {(
                [
                  { id: 'whatsapp', label: 'WhatsApp (Default)' },
                  { id: 'email', label: 'Email' },
                  { id: 'both', label: 'Both' },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setChannel(opt.id)}
                  className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 font-medium transition-colors ${
                    channel === opt.id
                      ? 'bg-neutral-900 text-white'
                      : 'border border-neutral-200 bg-white text-neutral-700 hover:bg-neutral-50'
                  }`}
                >
                  {opt.id === 'whatsapp' && <WhatsappLogo size={13} weight="fill" />}
                  {opt.label}
                </button>
              ))}
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              {(channel === 'whatsapp' || channel === 'both') && (
                <div>
                  <label htmlFor="site-sub-phone" className="block text-xs font-medium text-neutral-700">
                    WhatsApp number (with country code)
                  </label>
                  <input
                    id="site-sub-phone"
                    type="tel"
                    required
                    value={phoneInput}
                    onChange={(e) => setPhoneInput(e.target.value)}
                    placeholder="+2348012345678"
                    className="mt-1 h-10 w-full rounded-lg border border-neutral-300 bg-white px-3 text-sm text-neutral-900 outline-none focus:border-neutral-900"
                  />
                </div>
              )}
              {(channel === 'email' || channel === 'both') && (
                <div>
                  <label htmlFor="site-sub-email" className="block text-xs font-medium text-neutral-700">
                    Email address
                  </label>
                  <input
                    id="site-sub-email"
                    type="email"
                    required
                    value={emailInput}
                    onChange={(e) => setEmailInput(e.target.value)}
                    placeholder="you@example.com"
                    className="mt-1 h-10 w-full rounded-lg border border-neutral-300 bg-white px-3 text-sm text-neutral-900 outline-none focus:border-neutral-900"
                  />
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="submit"
                disabled={busy}
                className="inline-flex h-9 items-center rounded-lg bg-neutral-900 px-4 text-xs font-medium text-white hover:bg-neutral-800 disabled:opacity-60"
              >
                {busy ? 'Subscribing…' : 'Confirm subscription'}
              </button>
              <button
                type="button"
                onClick={() => setGuestFormOpen(false)}
                className="inline-flex h-9 items-center rounded-lg border border-neutral-300 px-3 text-xs font-medium text-neutral-700 hover:bg-neutral-50"
              >
                Cancel
              </button>
            </div>
          </form>
        )}

        {feedback && (
          <p
            role="status"
            className="mt-3 flex items-center gap-1.5 text-xs font-medium text-emerald-700"
          >
            <CheckCircle size={15} weight="fill" /> {feedback}
          </p>
        )}
        {error && (
          <p role="alert" className="mt-3 text-xs font-medium text-red-600">
            {error}
          </p>
        )}
      </div>
    </section>
  )
}
