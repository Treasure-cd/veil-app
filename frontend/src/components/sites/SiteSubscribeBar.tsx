import { useCallback, useContext, useEffect, useState } from 'react'
import { Bell, BellSlash, CheckCircle, Tag, WhatsappLogo } from '@phosphor-icons/react'
import { loadSession } from '../../auth/auth.storage'
import { AuthContext } from '../../auth/useAuth'
import {
  getSiteSubscriptionStatus,
  subscribeToSite,
  unsubscribeFromSite,
  type PublicSiteCategory,
} from '../../services/sites'

interface SiteSubscribeBarProps {
  siteSlug: string
  siteName: string
  categories?: PublicSiteCategory[]
  onSubscriptionChanged?: () => void
}

export function SiteSubscribeBar({
  siteSlug,
  siteName,
  categories: initialCategories = [],
  onSubscriptionChanged,
}: SiteSubscribeBarProps) {
  const auth = useContext(AuthContext)
  const isSignedIn =
    auth ? auth.status === 'authenticated' : Boolean(loadSession()?.token)

  const [subscribed, setSubscribed] = useState(false)
  const [subscriberCount, setSubscriberCount] = useState<number | null>(null)
  const [categories, setCategories] = useState<PublicSiteCategory[]>(initialCategories)
  const [selectedCategoryIds, setSelectedCategoryIds] = useState<string[]>([])
  const [savedCategoryIds, setSavedCategoryIds] = useState<string[]>([])
  const [guestFormOpen, setGuestFormOpen] = useState(false)
  const [phoneInput, setPhoneInput] = useState('')
  const [emailInput, setEmailInput] = useState('')
  const [channel, setChannel] = useState<'whatsapp' | 'email' | 'both'>('whatsapp')
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (initialCategories.length > 0) {
      setCategories(initialCategories)
    }
  }, [initialCategories])

  const loadStatus = useCallback(async () => {
    try {
      const res = await getSiteSubscriptionStatus(siteSlug)
      setSubscribed(res.subscribed)
      setSubscriberCount(res.subscriber_count)
      if (res.categories) setCategories(res.categories)
      const ids = res.category_ids ?? []
      setSelectedCategoryIds(ids)
      setSavedCategoryIds(ids)
    } catch {
      // Non-fatal on public page
    }
  }, [siteSlug])

  useEffect(() => {
    void loadStatus()
  }, [loadStatus, isSignedIn])

  function toggleCategory(catId: string) {
    setSelectedCategoryIds((curr) =>
      curr.includes(catId) ? curr.filter((id) => id !== catId) : [...curr, catId],
    )
  }

  const categoriesDirty =
    subscribed &&
    (selectedCategoryIds.length !== savedCategoryIds.length ||
      selectedCategoryIds.some((id) => !savedCategoryIds.includes(id)))

  function selectedCategoryNames(ids: string[]): string {
    if (ids.length === 0) return 'all categories'
    const names = categories
      .filter((c) => ids.includes(c.id))
      .map((c) => c.name)
    return names.length > 0 ? names.join(', ') : 'selected categories'
  }

  async function handleSignedInSubscribeOrSave() {
    setBusy(true)
    setError(null)
    setFeedback(null)
    try {
      const res = await subscribeToSite(siteSlug, {
        category_ids: selectedCategoryIds,
      })
      const saved = res.category_ids ?? []
      setSubscribed(true)
      setSubscriberCount(res.subscriber_count)
      setSavedCategoryIds(saved)
      setSelectedCategoryIds(saved)
      setFeedback(
        `Subscribed via ${res.channel} (${selectedCategoryNames(saved)}). Matching collections appear first on this site.`,
      )
      onSubscriptionChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update subscription.')
    } finally {
      setBusy(false)
    }
  }

  async function handleSignedInUnsubscribe() {
    setBusy(true)
    setError(null)
    setFeedback(null)
    try {
      const res = await unsubscribeFromSite(siteSlug)
      setSubscribed(false)
      setSubscriberCount(res.subscriber_count)
      setSavedCategoryIds([])
      setFeedback(`Unsubscribed from ${siteName} collection alerts.`)
      onSubscriptionChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not unsubscribe.')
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
      const payload: {
        phone_e164?: string
        email?: string
        channel?: 'whatsapp' | 'email' | 'both'
        category_ids?: string[]
      } = {
        channel,
        category_ids: selectedCategoryIds,
      }
      if (phoneInput.trim()) payload.phone_e164 = phoneInput.trim()
      if (emailInput.trim()) payload.email = emailInput.trim()
      const res = await subscribeToSite(siteSlug, payload)
      setSubscribed(true)
      setSubscriberCount(res.subscriber_count)
      setSavedCategoryIds(res.category_ids ?? [])
      setGuestFormOpen(false)
      setFeedback(
        `Subscribed to ${siteName} (${selectedCategoryNames(res.category_ids ?? [])}) via ${res.channel}.`,
      )
      onSubscriptionChanged?.()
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
              Choose your category below to receive instant WhatsApp (default) or email alerts — signed-in subscribers also see their category’s collections first. You can also message Veil on WhatsApp with{' '}
              <code className="rounded bg-neutral-100 px-1.5 py-0.5 font-mono text-[11px] text-neutral-800">
                subscribe {siteSlug}
              </code>
              .
            </p>
          </div>

          <div className="flex shrink-0 flex-wrap items-center gap-2">
            {isSignedIn ? (
              <>
                {(!subscribed || categoriesDirty) && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleSignedInSubscribeOrSave()}
                    className="inline-flex h-10 items-center gap-2 rounded-lg bg-neutral-900 px-4 text-sm font-medium text-white transition-colors hover:bg-neutral-800 disabled:opacity-60"
                  >
                    <Bell size={16} weight="fill" />
                    {subscribed ? 'Save categories' : 'Subscribe'}
                  </button>
                )}
                {subscribed && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleSignedInUnsubscribe()}
                    className="inline-flex h-10 items-center gap-2 rounded-lg border border-neutral-300 bg-white px-4 text-sm font-medium text-neutral-800 transition-colors hover:bg-neutral-50 disabled:opacity-60"
                  >
                    <BellSlash size={16} /> Unsubscribe
                  </button>
                )}
              </>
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

        {/* Category selector pills */}
        {categories.length > 0 && (
          <div className="mt-4 border-t border-neutral-100 pt-3.5">
            <p className="flex items-center gap-1.5 text-xs font-medium text-neutral-600">
              <Tag size={13} />
              Notify me for categories:
              <span className="font-normal text-neutral-500">
                (leave unselected for all categories)
              </span>
            </p>
            <div className="mt-2 flex flex-wrap gap-2" role="group" aria-label="Subscription categories">
              <button
                type="button"
                onClick={() => setSelectedCategoryIds([])}
                className={`rounded-full px-3 py-1 text-xs font-medium transition-colors ${
                  selectedCategoryIds.length === 0
                    ? 'bg-neutral-900 text-white'
                    : 'border border-neutral-200 bg-white text-neutral-700 hover:bg-neutral-50'
                }`}
              >
                All categories
              </button>
              {categories.map((cat) => {
                const active = selectedCategoryIds.includes(cat.id)
                return (
                  <button
                    key={cat.id}
                    type="button"
                    aria-pressed={active}
                    onClick={() => toggleCategory(cat.id)}
                    className={`rounded-full px-3 py-1 text-xs font-medium transition-colors ${
                      active
                        ? 'bg-neutral-900 text-white'
                        : 'border border-neutral-200 bg-white text-neutral-700 hover:bg-neutral-50'
                    }`}
                  >
                    {cat.name}
                  </button>
                )
              })}
            </div>
          </div>
        )}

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
