import { useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import {
  ArrowClockwise,
  ArrowLeft,
  ChatCircle,
  CheckCircle,
  ClockCounterClockwise,
  FileArrowUp,
  Info,
  Lightning,
  LinkSimple,
  Lock,
  Receipt,
  Tag,
} from '@phosphor-icons/react'
import {
  clearPendingCollectionCheckout,
  inferFieldAutocomplete,
  readPendingCollectionCheckout,
  savePendingCollectionCheckout,
  type PendingCollectionCheckout,
} from '../lib/publicCollectionUx'
import { ApiError } from '../services/api'
import {
  getPublicCollection,
  submitPublicCollection,
  submitPublicHistoricalTeller,
  type CollectionFormField,
  type HistoricalTellerItem,
  type PublicCollection,
} from '../services/siteCollections'

type FormValue = string | boolean

const ACCEPTED_TELLER_TYPES = new Set([
  'image/png',
  'image/jpeg',
  'image/webp',
  'application/pdf',
])

function formatNgn(amount: number) {
  return new Intl.NumberFormat('en-NG', {
    style: 'currency',
    currency: 'NGN',
    maximumFractionDigits: 0,
  }).format(amount)
}

function formatFileSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function PublicCollectionFooter({
  siteSlug,
  siteName,
  showBackToSite,
}: {
  siteSlug: string
  siteName?: string
  showBackToSite: boolean
}) {
  return (
    <footer className="mt-auto px-4 py-6 text-center" aria-label="Collection footer">
      <div className="mx-auto flex max-w-xl flex-wrap items-center justify-center gap-x-4 gap-y-2 text-xs text-neutral-500">
        {showBackToSite && siteSlug && (
          <>
            <Link
              to={`/${siteSlug}`}
              className="inline-flex items-center gap-1 font-medium text-neutral-700 transition-colors hover:text-neutral-950 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900"
            >
              <ArrowLeft size={13} aria-hidden="true" />
              Back to {siteName || 'organization page'}
            </Link>
            <span aria-hidden="true" className="text-neutral-300">·</span>
          </>
        )}
        <Link
          to="/my-collections"
          className="font-medium text-neutral-700 transition-colors hover:text-neutral-950 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900"
        >
          Track payments & receipts
        </Link>
        <span aria-hidden="true" className="text-neutral-300">·</span>
        <a
          href="https://veil.xyz"
          className="text-neutral-500 transition-colors hover:text-neutral-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900"
        >
          Powered by Veil
        </a>
      </div>
    </footer>
  )
}

export default function PublicCollectionPage() {
  const { siteSlug = '', collectionSlug = '' } = useParams()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const resubmitId = searchParams.get('resubmit')
  const inviteToken = searchParams.get('invite')
  const accessToken = searchParams.get('access')

  const [collection, setCollection] = useState<PublicCollection | null>(null)
  const [values, setValues] = useState<Record<string, FormValue>>({})
  const [mode, setMode] = useState<'online' | 'historical'>(resubmitId ? 'historical' : 'online')
  const [loading, setLoading] = useState(true)
  const [notFound, setNotFound] = useState(false)
  const [accessDenied, setAccessDenied] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)
  const [pendingCheckout, setPendingCheckout] = useState<PendingCollectionCheckout | null>(null)

  // Historical teller backfill state (shown only when collection.historical_teller_enabled is true)
  const [tellerFile, setTellerFile] = useState<File | null>(null)
  const [payerName, setPayerName] = useState('')
  const [payerEmail, setPayerEmail] = useState('')
  const [payerReference, setPayerReference] = useState('')
  const [claimedBankName, setClaimedBankName] = useState('')
  const [claimedReference, setClaimedReference] = useState('')
  const [claimedPaidAt, setClaimedPaidAt] = useState('')
  const [tellerSubmitted, setTellerSubmitted] = useState<HistoricalTellerItem | null>(null)
  const [tellerSubmitting, setTellerSubmitting] = useState(false)
  const [tellerError, setTellerError] = useState<string | null>(null)
  const [copiedWa, setCopiedWa] = useState(false)

  useEffect(() => {
    setPendingCheckout(readPendingCollectionCheckout(siteSlug, collectionSlug))
  }, [siteSlug, collectionSlug])

  useEffect(() => {
    let active = true
    const previousTitle = document.title
    setLoading(true)
    setNotFound(false)
    setAccessDenied(false)
    setError(null)
    void getPublicCollection(siteSlug, collectionSlug, {
      invite: inviteToken,
      access: accessToken,
    })
      .then((result) => {
        if (!active) return
        setCollection(result)
        if (!result.online_checkout_ready && result.historical_teller_enabled) {
          setMode('historical')
        } else if (!resubmitId && result.online_checkout_ready) {
          setMode('online')
        }
        document.title = `${result.name} · ${result.site_name}`
      })
      .catch((err: unknown) => {
        if (!active) return
        if (err instanceof ApiError && err.status === 403) {
          setAccessDenied(true)
          setError(err.message || 'This is a private collection. Open your personal invite link or sign in with an invited account.')
        } else if (err instanceof ApiError && err.status === 404) {
          setNotFound(true)
          setError('This collection isn’t accepting public submissions right now. It may be unpublished, paused, or the link may have changed.')
        } else {
          setError(err instanceof Error ? err.message : 'Could not load this collection.')
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
      document.title = previousTitle
    }
  }, [siteSlug, collectionSlug, reloadKey, resubmitId, inviteToken, accessToken])

  function setFieldValue(field: CollectionFormField, value: FormValue) {
    setValues((current) => ({ ...current, [field.id]: value }))
  }

  function handleTellerFileChange(file: File | null) {
    setTellerError(null)
    if (!file) {
      setTellerFile(null)
      return
    }
    if (file.type && !ACCEPTED_TELLER_TYPES.has(file.type)) {
      setTellerFile(null)
      setTellerError('Please upload a PNG, JPEG, WEBP image, or PDF bank teller.')
      return
    }
    if (file.size > 2 * 1024 * 1024) {
      setTellerFile(null)
      setTellerError('Teller file cannot exceed 2 MB.')
      return
    }
    setTellerFile(file)
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!collection) return
    setSubmitting(true)
    setError(null)
    try {
      const result = await submitPublicCollection(siteSlug, collectionSlug, values, {
        invite: inviteToken,
        access: accessToken,
      })
      savePendingCollectionCheckout(siteSlug, collectionSlug, {
        paymentIntentId: result.payment_intent_id,
        checkoutUrl: result.checkout_url,
        collectionName: collection.name,
        amountNgn: collection.amount_ngn,
      })
      if (result.checkout_url.startsWith('/')) {
        navigate(result.checkout_url)
      } else {
        window.location.assign(result.checkout_url)
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Could not start checkout. Please try again.')
    } finally {
      setSubmitting(false)
    }
  }

  async function handleHistoricalSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!tellerFile) {
      setTellerError('Please select your bank teller image or PDF (max 2 MB).')
      return
    }
    if (tellerFile.size > 2 * 1024 * 1024) {
      setTellerError('Teller file cannot exceed 2 MB.')
      return
    }
    setTellerSubmitting(true)
    setTellerError(null)
    try {
      const fd = new FormData()
      fd.append('file', tellerFile)
      if (payerName.trim()) fd.append('payer_name', payerName.trim())
      if (payerEmail.trim()) fd.append('payer_email', payerEmail.trim())
      if (payerReference.trim()) fd.append('payer_reference', payerReference.trim())
      if (claimedBankName.trim()) fd.append('claimed_bank_name', claimedBankName.trim())
      if (claimedReference.trim()) fd.append('claimed_reference', claimedReference.trim())
      if (claimedPaidAt) fd.append('claimed_paid_at', new Date(claimedPaidAt).toISOString())
      if (resubmitId) fd.append('parent_submission_id', resubmitId)
      fd.append('response_data_json', JSON.stringify(values))
      const created = await submitPublicHistoricalTeller(siteSlug, collectionSlug, fd, {
        invite: inviteToken,
        access: accessToken,
      })
      setTellerSubmitted(created)
      setTellerFile(null)
    } catch (err: unknown) {
      setTellerError(err instanceof Error ? err.message : 'Could not upload historical teller.')
    } finally {
      setTellerSubmitting(false)
    }
  }

  async function copyWhatsAppCommand() {
    const cmd = `pay ${siteSlug}/${collectionSlug}`
    try {
      await navigator.clipboard.writeText(cmd)
      setCopiedWa(true)
      window.setTimeout(() => setCopiedWa(false), 2000)
    } catch {
      // Clipboard blocked in restricted browser contexts
    }
  }

  function dismissPendingCheckout() {
    clearPendingCollectionCheckout(siteSlug, collectionSlug)
    setPendingCheckout(null)
  }

  if (loading) {
    return (
      <div className="flex min-h-screen flex-col bg-neutral-50 px-4 py-10 text-neutral-900 sm:py-16">
        <main
          className="mx-auto w-full max-w-xl rounded-xl bg-white p-6 shadow-sm sm:p-9"
          role="status"
          aria-busy="true"
          aria-label="Loading collection"
        >
          <div className="flex items-center justify-between gap-3">
            <div className="h-5 w-32 animate-pulse rounded bg-neutral-200" />
            <div className="h-4 w-36 animate-pulse rounded bg-neutral-100" />
          </div>
          <div className="mt-5 h-8 w-3/4 animate-pulse rounded bg-neutral-200" />
          <div className="mt-3 h-4 w-full animate-pulse rounded bg-neutral-100" />
          <div className="mt-6 h-20 animate-pulse rounded-lg bg-neutral-100" />
          <div className="mt-6 space-y-4">
            <div className="h-11 animate-pulse rounded-md bg-neutral-100" />
            <div className="h-11 animate-pulse rounded-md bg-neutral-100" />
            <div className="h-12 animate-pulse rounded-md bg-neutral-200" />
          </div>
          <span className="sr-only">Loading collection…</span>
        </main>
        <PublicCollectionFooter siteSlug={siteSlug} showBackToSite={Boolean(siteSlug)} />
      </div>
    )
  }

  if (error && !collection) {
    return (
      <div className="flex min-h-screen flex-col bg-neutral-50 px-4 py-10 text-neutral-900 sm:py-16">
        <main className="mx-auto flex w-full max-w-xl flex-1 items-center">
          <section className="w-full rounded-xl bg-white p-6 text-center shadow-sm sm:p-9">
            {accessDenied && (
              <div className="mx-auto mb-3 grid size-12 place-items-center rounded-full bg-violet-100 text-violet-900">
                <Lock size={22} weight="fill" aria-hidden="true" />
              </div>
            )}
            <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
              {accessDenied
                ? 'You need access to this private collection'
                : notFound
                  ? 'This collection isn’t available'
                  : 'Could not load this collection'}
            </h1>
            <p role="alert" className="mt-3 text-sm leading-relaxed text-neutral-600">
              {error}
            </p>
            <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
              {!notFound && !accessDenied && (
                <button
                  type="button"
                  onClick={() => setReloadKey((current) => current + 1)}
                  className="inline-flex h-10 items-center gap-2 rounded-md bg-neutral-900 px-4 text-sm font-medium text-white transition-colors hover:bg-neutral-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900"
                >
                  <ArrowClockwise size={16} /> Try again
                </button>
              )}
              {accessDenied && (
                <Link
                  to="/my-collections"
                  className="inline-flex h-10 items-center gap-2 rounded-md bg-neutral-900 px-4 text-sm font-medium text-white transition-colors hover:bg-neutral-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900"
                >
                  <Lock size={16} /> Sign in to check my invites
                </Link>
              )}
              {siteSlug && (
                <Link
                  to={`/${siteSlug}`}
                  className={`inline-flex h-10 items-center gap-2 rounded-md px-4 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900 ${
                    notFound
                      ? 'bg-neutral-900 text-white hover:bg-neutral-700'
                      : 'border border-neutral-300 text-neutral-800 hover:bg-neutral-50'
                  }`}
                >
                  <ArrowLeft size={16} /> Visit organization page
                </Link>
              )}
              {!accessDenied && (
                <Link
                  to="/my-collections"
                  className="inline-flex h-10 items-center gap-2 rounded-md border border-neutral-300 px-4 text-sm font-medium text-neutral-800 transition-colors hover:bg-neutral-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900"
                >
                  <Receipt size={16} /> Track your receipts
                </Link>
              )}
            </div>
          </section>
        </main>
        <PublicCollectionFooter siteSlug={siteSlug} showBackToSite={Boolean(siteSlug)} />
      </div>
    )
  }

  if (!collection) return null

  const sitePublished = collection.site_status === 'published'
  const hasForm = collection.form_fields.length > 0
  const hasRequiredFields = collection.form_fields.some((field) => field.required)
  const feeNote =
    collection.fee_bearer === 'customer'
      ? 'Checkout fee is added to the payer total at bank transfer checkout.'
      : 'Checkout fee is covered by the organization (no extra checkout fee added).'

  return (
    <div className="flex min-h-screen flex-col bg-neutral-50 px-4 py-8 text-neutral-900 sm:py-14">
      <main className="mx-auto w-full max-w-xl flex-1">
        <div className="rounded-xl bg-white p-6 shadow-sm sm:p-9">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-neutral-100 pb-4">
            <nav aria-label="Breadcrumb" className="min-w-0">
              <ol className="flex flex-wrap items-center gap-1.5 text-xs text-neutral-500">
                <li className="inline-flex items-center">
                  {sitePublished ? (
                    <Link
                      to={`/${collection.site_slug}`}
                      className="inline-flex min-h-8 items-center gap-2 text-sm font-medium text-neutral-700 transition-colors hover:text-neutral-950 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900"
                    >
                      {collection.site_logo_url ? (
                        <img src={collection.site_logo_url} alt="" className="max-h-7 max-w-24 object-contain" />
                      ) : (
                        <ArrowLeft size={15} aria-hidden="true" />
                      )}
                      <span>{collection.site_name}</span>
                    </Link>
                  ) : (
                    <span className="inline-flex min-h-8 items-center gap-2 text-sm font-medium text-neutral-700">
                      {collection.site_logo_url && (
                        <img src={collection.site_logo_url} alt="" className="max-h-7 max-w-24 object-contain" />
                      )}
                      <span>{collection.site_name}</span>
                    </span>
                  )}
                </li>
                <li aria-hidden="true" className="text-neutral-300">/</li>
                <li>Collections</li>
                <li aria-hidden="true" className="text-neutral-300">/</li>
                <li aria-current="page" className="truncate font-medium text-neutral-800">
                  {collection.name}
                </li>
              </ol>
            </nav>

            <Link
              to="/my-collections"
              className="inline-flex items-center gap-1 text-xs font-medium text-neutral-600 underline decoration-neutral-300 underline-offset-4 transition-colors hover:text-neutral-950 hover:decoration-neutral-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900"
            >
              <Receipt size={14} aria-hidden="true" />
              Track payments & receipts
            </Link>
          </div>

          {(collection.visibility === 'private' || collection.category_name) && (
            <div className="mt-4 flex flex-wrap items-center gap-2">
              {collection.visibility === 'private' && (
                <span className="inline-flex items-center gap-1 rounded-full bg-violet-100 px-2.5 py-0.5 text-[11px] font-semibold text-violet-900">
                  {collection.access_via === 'share_link' ? (
                    <><LinkSimple size={12} /> Private collection · Shared link</>
                  ) : (
                    <><Lock size={12} weight="fill" /> Private collection · Invited access</>
                  )}
                </span>
              )}
              {collection.category_name && (
                <span className="inline-flex items-center gap-1 rounded-full bg-sky-100 px-2.5 py-0.5 text-[11px] font-semibold text-sky-900">
                  <Tag size={12} /> {collection.category_name}
                </span>
              )}
            </div>
          )}

          <h1 className="mt-4 text-2xl font-semibold tracking-tight sm:text-3xl">{collection.name}</h1>
          {collection.description && (
            <p className="mt-3 whitespace-pre-wrap text-sm leading-relaxed text-neutral-600">
              {collection.description}
            </p>
          )}

          <div className="mt-6 rounded-lg border border-neutral-200/80 bg-neutral-50 p-4 text-sm">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <p className="text-neutral-600">
                Amount due{' '}
                <strong className="ml-1.5 text-xl tabular-nums text-neutral-950">
                  {formatNgn(collection.amount_ngn)}
                </strong>
              </p>
              <span
                className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
                  hasForm
                    ? 'bg-amber-100/80 text-amber-900'
                    : 'bg-emerald-100/80 text-emerald-900'
                }`}
              >
                {!hasForm && <Lightning size={12} weight="fill" aria-hidden="true" />}
                {hasForm
                  ? `${collection.form_fields.length} ${collection.form_fields.length === 1 ? 'form field' : 'form fields'}`
                  : 'Direct checkout · no form'}
              </span>
            </div>
            <p className="mt-1.5 text-xs text-neutral-600">{feeNote}</p>
          </div>

          {pendingCheckout && collection.online_checkout_ready && mode === 'online' && (
            <div
              role="region"
              aria-label="Resume interrupted payment"
              className="mt-5 rounded-lg border border-sky-200 bg-sky-50 p-4 text-xs text-sky-950"
            >
              <div className="flex items-start gap-2.5">
                <ClockCounterClockwise size={18} className="mt-0.5 shrink-0 text-sky-700" aria-hidden="true" />
                <div className="min-w-0 flex-1">
                  <p className="font-semibold">Continue your recent payment?</p>
                  <p className="mt-1 leading-relaxed text-sky-900/85">
                    You started a checkout for this collection recently. Resume it to use your existing bank transfer account or verify status, or dismiss to start fresh.
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <Link
                      to={pendingCheckout.checkoutUrl}
                      className="inline-flex h-8 items-center rounded-md bg-sky-900 px-3 text-xs font-semibold text-white transition-colors hover:bg-sky-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-900"
                    >
                      Resume payment
                    </Link>
                    <button
                      type="button"
                      onClick={dismissPendingCheckout}
                      className="inline-flex h-8 items-center rounded-md border border-sky-300 bg-white px-3 text-xs font-medium text-sky-900 transition-colors hover:bg-sky-100/60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-900"
                    >
                      Start a new payment
                    </button>
                  </div>
                </div>
              </div>
            </div>
          )}

          {!collection.online_checkout_ready && collection.historical_teller_enabled && (
            <div
              role="status"
              className="mt-5 flex items-start gap-2.5 rounded-lg border border-neutral-200 bg-neutral-50 p-3.5 text-xs leading-relaxed text-neutral-700"
            >
              <Info size={18} className="mt-0.5 shrink-0 text-neutral-500" aria-hidden="true" />
              <p>
                <strong>Online checkout is not open yet</strong> for {collection.site_name} while their payment wallet is being set up. If you already paid offline earlier, you can submit your historical bank teller below for review.
              </p>
            </div>
          )}

          {!collection.online_checkout_ready && !collection.historical_teller_enabled && (
            <div className="mt-6 rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">
              <p className="font-semibold">Payments aren’t open yet</p>
              <p className="mt-1 text-xs leading-relaxed text-amber-900">
                {collection.site_name} hasn’t finished enabling checkout for this collection. Check back shortly or return to their page.
              </p>
            </div>
          )}

          {collection.historical_teller_enabled && collection.online_checkout_ready && (
            <div className="mt-5 flex flex-wrap gap-2 border-b border-neutral-200 pb-3" role="tablist" aria-label="Submission mode">
              <button
                type="button"
                role="tab"
                aria-selected={mode === 'online'}
                onClick={() => setMode('online')}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900 ${
                  mode === 'online'
                    ? 'bg-neutral-900 text-white'
                    : 'bg-neutral-100 text-neutral-600 hover:text-neutral-900'
                }`}
              >
                Pay now (Online checkout)
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mode === 'historical'}
                onClick={() => setMode('historical')}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900 ${
                  mode === 'historical'
                    ? 'bg-neutral-900 text-white'
                    : 'bg-neutral-100 text-neutral-600 hover:text-neutral-900'
                }`}
              >
                Paid earlier? Submit historical teller
              </button>
            </div>
          )}

          {mode === 'online' && collection.online_checkout_ready && (
            <>
              <form onSubmit={(event) => void handleSubmit(event)} className="mt-6 space-y-4">
                {!hasForm ? (
                  <div className="rounded-lg border border-emerald-200/80 bg-emerald-50/70 px-4 py-3 text-xs leading-relaxed text-emerald-950">
                    <p className="font-semibold">Quick checkout — no form required</p>
                    <p className="mt-0.5 text-emerald-900/85">
                      Continue below to generate a dedicated Naira bank transfer account or pay with a Solana wallet.
                    </p>
                  </div>
                ) : (
                  <>
                    {hasRequiredFields && (
                      <p className="text-xs text-neutral-500">
                        Fields marked with <span className="font-semibold text-neutral-800">*</span> are required.
                      </p>
                    )}
                    {collection.form_fields.map((field) => (
                      <FormInput
                        key={field.id}
                        idPrefix="online"
                        field={field}
                        value={values[field.id] ?? (field.type === 'checkbox' ? false : '')}
                        onChange={(value) => setFieldValue(field, value)}
                      />
                    ))}
                  </>
                )}

                {error && <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}

                <div
                  className={
                    hasForm
                      ? 'sticky bottom-0 -mx-6 border-t border-neutral-200 bg-white/95 px-6 py-4 backdrop-blur-xs sm:static sm:mx-0 sm:border-0 sm:bg-transparent sm:p-0'
                      : ''
                  }
                >
                  {hasForm && (
                    <div className="mb-2.5 flex items-center justify-between text-xs text-neutral-600 sm:hidden">
                      <span>Amount due</span>
                      <strong className="text-sm font-semibold tabular-nums text-neutral-950">
                        {formatNgn(collection.amount_ngn)}
                      </strong>
                    </div>
                  )}
                  <button
                    type="submit"
                    disabled={submitting}
                    className="inline-flex h-12 w-full items-center justify-center rounded-md bg-neutral-900 px-4 text-sm font-semibold text-white transition-colors hover:bg-neutral-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900 disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    {submitting ? 'Starting checkout…' : `Continue to pay ${formatNgn(collection.amount_ngn)}`}
                  </button>
                </div>
              </form>

              <div className="mt-5 rounded-lg border border-neutral-200 bg-neutral-50/70 p-3.5 text-xs text-neutral-600">
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 font-semibold text-neutral-800">
                    <ChatCircle size={15} aria-hidden="true" /> Prefer WhatsApp checkout?
                  </span>
                  <button
                    type="button"
                    onClick={() => void copyWhatsAppCommand()}
                    className="font-medium text-neutral-800 underline hover:text-neutral-950 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900"
                  >
                    {copiedWa ? 'Copied!' : 'Copy command'}
                  </button>
                </div>
                <p className="mt-1 leading-relaxed">
                  Send <code className="rounded bg-neutral-200/70 px-1.5 py-0.5 font-mono text-neutral-900">pay {siteSlug}/{collectionSlug}</code> to Veil on WhatsApp to complete this {hasForm ? 'form' : 'payment'} and receive a bank transfer account directly in chat.
                </p>
              </div>
            </>
          )}

          {mode === 'historical' && collection.historical_teller_enabled && (
            <div className="mt-6 space-y-4">
              <div className="rounded-lg border border-amber-200 bg-amber-50 p-3.5 text-xs leading-relaxed text-amber-950">
                <strong>Historical backfill only:</strong> Use this only if you paid before {collection.site_name} launched online payments on Veil. A human reviewer from the organization will verify your teller before issuing a receipt. Uploading a teller here does not confirm a new online payment.
              </div>

              {resubmitId && (
                <div role="status" className="rounded-lg border border-sky-200 bg-sky-50 p-3 text-xs text-sky-950">
                  Submitting a replacement teller linked to previous submission <span className="font-mono">{resubmitId.slice(0, 8)}…</span>.
                </div>
              )}

              {tellerSubmitted ? (
                <div className="space-y-3 rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-950">
                  <p className="flex items-center gap-2 font-semibold">
                    <CheckCircle size={18} weight="fill" aria-hidden="true" /> Historical teller uploaded for review
                  </p>
                  <p className="text-xs">
                    Submission ID: <span className="font-mono">{tellerSubmitted.id}</span> · Current status:{' '}
                    <strong className="uppercase">{tellerSubmitted.status.replaceAll('_', ' ')}</strong>.
                  </p>
                  <p className="text-xs leading-relaxed">
                    An organization reviewer will inspect your teller and issue your official receipt once approved.
                  </p>
                  <div className="flex flex-wrap gap-2 pt-1">
                    <Link
                      to="/my-collections"
                      className="inline-flex h-9 items-center gap-1.5 rounded-md bg-emerald-900 px-3 text-xs font-semibold text-white hover:bg-emerald-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-900"
                    >
                      <Receipt size={14} aria-hidden="true" /> Track status & receipt
                    </Link>
                    <button
                      type="button"
                      onClick={() => {
                        setTellerSubmitted(null)
                        setTellerError(null)
                      }}
                      className="inline-flex h-9 items-center rounded-md border border-emerald-300 bg-white px-3 text-xs font-medium text-emerald-900 hover:bg-emerald-100/60"
                    >
                      Submit another teller
                    </button>
                  </div>
                </div>
              ) : (
                <form onSubmit={(event) => void handleHistoricalSubmit(event)} className="space-y-4">
                  <label className="block text-sm font-medium">
                    Upload teller / bank receipt (PNG, JPEG, WEBP, or PDF — max 2 MB) <span aria-hidden="true">*</span>
                    <div className="mt-1.5 flex items-center gap-3 rounded-md border border-dashed border-neutral-300 bg-neutral-50 px-3 py-3">
                      <FileArrowUp size={20} className="shrink-0 text-neutral-500" aria-hidden="true" />
                      <input
                        required
                        type="file"
                        accept="image/png,image/jpeg,image/webp,application/pdf"
                        onChange={(e) => handleTellerFileChange(e.target.files?.[0] ?? null)}
                        className="w-full text-xs file:mr-3 file:rounded file:border-0 file:bg-neutral-900 file:px-2.5 file:py-1 file:text-xs file:font-medium file:text-white"
                      />
                    </div>
                    {tellerFile && (
                      <span className="mt-1.5 block text-xs font-normal text-neutral-600">
                        Selected: <strong>{tellerFile.name}</strong> ({formatFileSize(tellerFile.size)})
                      </span>
                    )}
                  </label>

                  <div className="grid gap-3 sm:grid-cols-2">
                    <label className="block text-sm font-medium">
                      Your name <span aria-hidden="true">*</span>
                      <input
                        required
                        autoComplete="name"
                        value={payerName}
                        onChange={(e) => setPayerName(e.target.value)}
                        placeholder="Adaeze Okafor"
                        className="mt-1.5 h-10 w-full rounded-md border border-neutral-200 bg-white px-3 text-sm outline-none focus:border-neutral-700 focus-visible:ring-2 focus-visible:ring-neutral-900/10"
                      />
                    </label>
                    <label className="block text-sm font-medium">
                      Email address <span className="text-xs font-normal text-neutral-500">(for receipt matching)</span>
                      <input
                        type="email"
                        autoComplete="email"
                        value={payerEmail}
                        onChange={(e) => setPayerEmail(e.target.value)}
                        placeholder="adaeze@example.com"
                        className="mt-1.5 h-10 w-full rounded-md border border-neutral-200 bg-white px-3 text-sm outline-none focus:border-neutral-700 focus-visible:ring-2 focus-visible:ring-neutral-900/10"
                      />
                    </label>
                    <label className="block text-sm font-medium">
                      Student / member ID <span className="text-xs font-normal text-neutral-500">(optional)</span>
                      <input
                        value={payerReference}
                        onChange={(e) => setPayerReference(e.target.value)}
                        placeholder="CSC/2023/041"
                        className="mt-1.5 h-10 w-full rounded-md border border-neutral-200 bg-white px-3 text-sm outline-none focus:border-neutral-700 focus-visible:ring-2 focus-visible:ring-neutral-900/10"
                      />
                    </label>
                    <label className="block text-sm font-medium">
                      Bank name on teller <span className="text-xs font-normal text-neutral-500">(optional)</span>
                      <input
                        value={claimedBankName}
                        onChange={(e) => setClaimedBankName(e.target.value)}
                        placeholder="GTBank / Access / UBA"
                        className="mt-1.5 h-10 w-full rounded-md border border-neutral-200 bg-white px-3 text-sm outline-none focus:border-neutral-700 focus-visible:ring-2 focus-visible:ring-neutral-900/10"
                      />
                    </label>
                    <label className="block text-sm font-medium">
                      Teller / session reference <span className="text-xs font-normal text-neutral-500">(optional)</span>
                      <input
                        value={claimedReference}
                        onChange={(e) => setClaimedReference(e.target.value)}
                        placeholder="Bank reference number"
                        className="mt-1.5 h-10 w-full rounded-md border border-neutral-200 bg-white px-3 text-sm outline-none focus:border-neutral-700 focus-visible:ring-2 focus-visible:ring-neutral-900/10"
                      />
                    </label>
                    <label className="block text-sm font-medium">
                      Original payment date <span className="text-xs font-normal text-neutral-500">(optional)</span>
                      <input
                        type="date"
                        value={claimedPaidAt}
                        onChange={(e) => setClaimedPaidAt(e.target.value)}
                        className="mt-1.5 h-10 w-full rounded-md border border-neutral-200 bg-white px-3 text-sm outline-none focus:border-neutral-700 focus-visible:ring-2 focus-visible:ring-neutral-900/10"
                      />
                    </label>
                  </div>

                  {collection.form_fields.map((field) => (
                    <FormInput
                      key={`hist-${field.id}`}
                      idPrefix="hist"
                      field={field}
                      value={values[field.id] ?? (field.type === 'checkbox' ? false : '')}
                      onChange={(value) => setFieldValue(field, value)}
                    />
                  ))}

                  {tellerError && <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{tellerError}</p>}
                  <button
                    type="submit"
                    disabled={tellerSubmitting}
                    className="inline-flex h-11 w-full items-center justify-center rounded-md bg-neutral-900 px-4 text-sm font-semibold text-white transition-colors hover:bg-neutral-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900 disabled:opacity-60"
                  >
                    {tellerSubmitting ? 'Uploading safely…' : 'Submit historical teller for review'}
                  </button>
                </form>
              )}
            </div>
          )}
        </div>
      </main>

      <PublicCollectionFooter
        siteSlug={collection.site_slug}
        siteName={collection.site_name}
        showBackToSite={sitePublished}
      />
    </div>
  )
}

function FormInput({
  idPrefix,
  field,
  value,
  onChange,
}: {
  idPrefix: string
  field: CollectionFormField
  value: FormValue
  onChange: (value: FormValue) => void
}) {
  const inputId = `${idPrefix}-${field.id}`
  const autocomplete = inferFieldAutocomplete(field)
  const label = (
    <span className="mb-1.5 flex items-baseline justify-between gap-2 text-sm font-medium text-neutral-900">
      <span>
        {field.label}
        {field.required && (
          <>
            <span aria-hidden="true" className="text-neutral-700"> *</span>
            <span className="sr-only"> (required)</span>
          </>
        )}
      </span>
      {!field.required && <span className="text-xs font-normal text-neutral-500">Optional</span>}
    </span>
  )
  const inputClass =
    'h-11 w-full rounded-md border border-neutral-200 bg-white px-3 text-sm outline-none transition focus:border-neutral-700 focus-visible:ring-2 focus-visible:ring-neutral-900/10'

  if (field.type === 'checkbox') {
    return (
      <label htmlFor={inputId} className="flex items-start gap-2.5 text-sm text-neutral-800">
        <input
          id={inputId}
          type="checkbox"
          checked={value === true}
          required={field.required}
          aria-required={field.required}
          onChange={(event) => onChange(event.target.checked)}
          className="mt-0.5 size-4 rounded border-neutral-300"
        />
        <span>
          {field.label}
          {field.required && (
            <>
              <span aria-hidden="true"> *</span>
              <span className="sr-only"> (required)</span>
            </>
          )}
        </span>
      </label>
    )
  }

  if (field.type === 'select') {
    return (
      <label htmlFor={inputId} className="block">
        {label}
        <select
          id={inputId}
          required={field.required}
          aria-required={field.required}
          value={typeof value === 'string' ? value : ''}
          onChange={(event) => onChange(event.target.value)}
          className={inputClass}
        >
          <option value="">Choose an option</option>
          {field.options.map((option) => <option key={option} value={option}>{option}</option>)}
        </select>
      </label>
    )
  }

  return (
    <label htmlFor={inputId} className="block">
      {label}
      <input
        id={inputId}
        type={field.type === 'number' ? 'number' : field.type}
        inputMode={field.type === 'number' ? 'decimal' : undefined}
        autoComplete={autocomplete}
        required={field.required}
        aria-required={field.required}
        value={typeof value === 'string' ? value : ''}
        onChange={(event) => onChange(event.target.value)}
        className={inputClass}
      />
    </label>
  )
}
