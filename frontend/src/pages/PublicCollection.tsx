import { useEffect, useState, type FormEvent } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { ChatCircle, CheckCircle, FileArrowUp } from '@phosphor-icons/react'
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

function formatNgn(amount: number) {
  return new Intl.NumberFormat('en-NG', {
    style: 'currency',
    currency: 'NGN',
    maximumFractionDigits: 0,
  }).format(amount)
}

export default function PublicCollectionPage() {
  const { siteSlug = '', collectionSlug = '' } = useParams()
  const [searchParams] = useSearchParams()
  const resubmitId = searchParams.get('resubmit')

  const [collection, setCollection] = useState<PublicCollection | null>(null)
  const [values, setValues] = useState<Record<string, FormValue>>({})
  const [mode, setMode] = useState<'online' | 'historical'>(resubmitId ? 'historical' : 'online')
  const [loading, setLoading] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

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
    let active = true
    setLoading(true)
    setError(null)
    void getPublicCollection(siteSlug, collectionSlug)
      .then((result) => {
        if (!active) return
        setCollection(result)
        if (!result.online_checkout_ready && result.historical_teller_enabled) {
          setMode('historical')
        }
        document.title = `${result.name} · ${result.site_name}`
      })
      .catch((err: unknown) => {
        if (!active) return
        setError(
          err instanceof ApiError && err.status === 404
            ? 'This collection is unavailable or has not been published.'
            : err instanceof Error
              ? err.message
              : 'Could not load this collection.',
        )
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [siteSlug, collectionSlug])

  function setFieldValue(field: CollectionFormField, value: FormValue) {
    setValues((current) => ({ ...current, [field.id]: value }))
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSubmitting(true)
    setError(null)
    try {
      const result = await submitPublicCollection(siteSlug, collectionSlug, values)
      window.location.assign(result.checkout_url)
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
      const created = await submitPublicHistoricalTeller(siteSlug, collectionSlug, fd)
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

  if (loading) {
    return <main className="grid min-h-screen place-items-center bg-white text-neutral-500">Loading…</main>
  }

  if (error && !collection) {
    return (
      <main className="grid min-h-screen place-items-center bg-white px-6 text-center text-neutral-900">
        <div>
          <h1 className="text-3xl font-semibold">This collection isn’t available</h1>
          <p role="alert" className="mt-2 text-sm text-neutral-500">{error}</p>
        </div>
      </main>
    )
  }

  if (!collection) return null

  return (
    <main className="min-h-screen bg-neutral-50 px-4 py-10 text-neutral-900 sm:py-16">
      <div className="mx-auto max-w-xl rounded-xl bg-white p-6 shadow-sm sm:p-9">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm text-neutral-500">{collection.site_name}</p>
          <Link to="/my-collections" className="text-xs font-medium text-neutral-600 underline hover:text-neutral-900">
            Track your payments & receipts
          </Link>
        </div>

        <h1 className="mt-2 text-3xl font-semibold tracking-tight">{collection.name}</h1>
        {collection.description && (
          <p className="mt-3 whitespace-pre-wrap text-sm leading-relaxed text-neutral-600">
            {collection.description}
          </p>
        )}

        <div className="mt-6 rounded-lg bg-neutral-50 p-4 text-sm">
          <p>
            Amount due <strong className="ml-2 text-lg">{formatNgn(collection.amount_ngn)}</strong>
          </p>
          <p className="mt-1 text-xs text-neutral-500">
            {collection.fee_bearer === 'customer'
              ? 'Checkout fee is added to the payer total at bank transfer checkout.'
              : 'Checkout fee is covered by the organization (no extra checkout fee added).'}
          </p>
        </div>

        {collection.historical_teller_enabled && (
          <div className="mt-5 flex gap-2 border-b border-neutral-200 pb-3" role="tablist" aria-label="Submission mode">
            {collection.online_checkout_ready && (
              <button
                type="button"
                role="tab"
                aria-selected={mode === 'online'}
                onClick={() => setMode('online')}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold ${
                  mode === 'online'
                    ? 'bg-neutral-900 text-white'
                    : 'bg-neutral-100 text-neutral-600 hover:text-neutral-900'
                }`}
              >
                Pay now (Online checkout)
              </button>
            )}
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'historical'}
              onClick={() => setMode('historical')}
              className={`rounded-md px-3 py-1.5 text-xs font-semibold ${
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
              {collection.form_fields.map((field) => (
                <FormInput
                  key={field.id}
                  field={field}
                  value={values[field.id] ?? (field.type === 'checkbox' ? false : '')}
                  onChange={(value) => setFieldValue(field, value)}
                />
              ))}
              {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
              <button
                type="submit"
                disabled={submitting}
                className="inline-flex h-12 w-full items-center justify-center rounded-md bg-neutral-900 px-4 text-sm font-medium text-white transition-colors hover:bg-neutral-700 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {submitting ? 'Starting checkout…' : `Continue to pay ${formatNgn(collection.amount_ngn)}`}
              </button>
            </form>

            <div className="mt-5 rounded-lg border border-neutral-200 bg-neutral-50/70 p-3.5 text-xs text-neutral-600">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 font-semibold text-neutral-800">
                  <ChatCircle size={15} /> Prefer WhatsApp checkout?
                </span>
                <button
                  type="button"
                  onClick={() => void copyWhatsAppCommand()}
                  className="font-medium text-neutral-800 underline hover:text-neutral-950"
                >
                  {copiedWa ? 'Copied!' : 'Copy command'}
                </button>
              </div>
              <p className="mt-1">
                Send <code className="rounded bg-neutral-200/70 px-1.5 py-0.5 font-mono">pay {siteSlug}/{collectionSlug}</code> to Veil on WhatsApp to complete this form and receive a bank transfer account directly in chat.
              </p>
            </div>
          </>
        )}

        {mode === 'historical' && collection.historical_teller_enabled && (
          <div className="mt-6 space-y-4">
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3.5 text-xs leading-relaxed text-amber-900">
              <strong>Historical backfill only:</strong> Use this only if you paid before {collection.site_name} launched online payments on Veil. A human reviewer from the organization will verify your teller before issuing a receipt. Uploading a teller here does not confirm a new online payment.
            </div>

            {tellerSubmitted ? (
              <div className="space-y-2 rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">
                <p className="flex items-center gap-2 font-semibold">
                  <CheckCircle size={18} weight="fill" /> Historical teller uploaded for review
                </p>
                <p className="text-xs">
                  Submission ID: <span className="font-mono">{tellerSubmitted.id}</span> · Current status:{' '}
                  <strong className="uppercase">{tellerSubmitted.status.replaceAll('_', ' ')}</strong>.
                </p>
                <p className="text-xs">
                  An organization reviewer will inspect your teller and issue your receipt once approved.
                </p>
              </div>
            ) : (
              <form onSubmit={(event) => void handleHistoricalSubmit(event)} className="space-y-4">
                <label className="block text-sm font-medium">
                  Upload teller / bank receipt (PNG, JPEG, WEBP, or PDF — max 2 MB) *
                  <div className="mt-1.5 flex items-center gap-3 rounded-md border border-dashed border-neutral-300 bg-neutral-50 px-3 py-3">
                    <FileArrowUp size={20} className="shrink-0 text-neutral-500" />
                    <input
                      required
                      type="file"
                      accept="image/png,image/jpeg,image/webp,application/pdf"
                      onChange={(e) => setTellerFile(e.target.files?.[0] ?? null)}
                      className="w-full text-xs file:mr-3 file:rounded file:border-0 file:bg-neutral-900 file:px-2.5 file:py-1 file:text-xs file:font-medium file:text-white"
                    />
                  </div>
                </label>

                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="block text-sm font-medium">
                    Your name *
                    <input
                      required
                      value={payerName}
                      onChange={(e) => setPayerName(e.target.value)}
                      placeholder="Adaeze Okafor"
                      className="mt-1.5 h-10 w-full rounded-md border border-neutral-200 bg-white px-3 text-sm"
                    />
                  </label>
                  <label className="block text-sm font-medium">
                    Email address (for receipt matching)
                    <input
                      type="email"
                      value={payerEmail}
                      onChange={(e) => setPayerEmail(e.target.value)}
                      placeholder="adaeze@example.com"
                      className="mt-1.5 h-10 w-full rounded-md border border-neutral-200 bg-white px-3 text-sm"
                    />
                  </label>
                  <label className="block text-sm font-medium">
                    Student / member ID or ref
                    <input
                      value={payerReference}
                      onChange={(e) => setPayerReference(e.target.value)}
                      placeholder="CSC/2023/041"
                      className="mt-1.5 h-10 w-full rounded-md border border-neutral-200 bg-white px-3 text-sm"
                    />
                  </label>
                  <label className="block text-sm font-medium">
                    Bank name on teller
                    <input
                      value={claimedBankName}
                      onChange={(e) => setClaimedBankName(e.target.value)}
                      placeholder="GTBank / Access / UBA"
                      className="mt-1.5 h-10 w-full rounded-md border border-neutral-200 bg-white px-3 text-sm"
                    />
                  </label>
                  <label className="block text-sm font-medium">
                    Teller / session reference
                    <input
                      value={claimedReference}
                      onChange={(e) => setClaimedReference(e.target.value)}
                      placeholder="Bank reference number"
                      className="mt-1.5 h-10 w-full rounded-md border border-neutral-200 bg-white px-3 text-sm"
                    />
                  </label>
                  <label className="block text-sm font-medium">
                    Original payment date
                    <input
                      type="date"
                      value={claimedPaidAt}
                      onChange={(e) => setClaimedPaidAt(e.target.value)}
                      className="mt-1.5 h-10 w-full rounded-md border border-neutral-200 bg-white px-3 text-sm"
                    />
                  </label>
                </div>

                {collection.form_fields.map((field) => (
                  <FormInput
                    key={`hist-${field.id}`}
                    field={field}
                    value={values[field.id] ?? (field.type === 'checkbox' ? false : '')}
                    onChange={(value) => setFieldValue(field, value)}
                  />
                ))}

                {tellerError && <p role="alert" className="text-sm text-red-700">{tellerError}</p>}
                <button
                  type="submit"
                  disabled={tellerSubmitting}
                  className="inline-flex h-11 w-full items-center justify-center rounded-md bg-neutral-900 px-4 text-sm font-medium text-white hover:bg-neutral-700 disabled:opacity-60"
                >
                  {tellerSubmitting ? 'Uploading safely…' : 'Submit historical teller for review'}
                </button>
              </form>
            )}
          </div>
        )}
      </div>
      <footer className="px-4 py-5 text-center">
        <a
          href="https://veil.xyz"
          className="text-xs text-neutral-500/70 transition-colors hover:text-neutral-600"
        >
          Powered by Veil
        </a>
      </footer>
    </main>
  )
}

function FormInput({
  field,
  value,
  onChange,
}: {
  field: CollectionFormField
  value: FormValue
  onChange: (value: FormValue) => void
}) {
  const label = (
    <span className="mb-1.5 block text-sm font-medium">
      {field.label}{field.required && <span aria-hidden="true"> *</span>}
    </span>
  )
  const inputClass =
    'h-11 w-full rounded-md border border-neutral-200 bg-white px-3 text-sm outline-none focus:border-neutral-700'

  if (field.type === 'checkbox') {
    return (
      <label className="flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          checked={value === true}
          required={field.required}
          onChange={(event) => onChange(event.target.checked)}
          className="mt-0.5"
        />
        <span>{field.label}{field.required && <span aria-hidden="true"> *</span>}</span>
      </label>
    )
  }

  if (field.type === 'select') {
    return (
      <label className="block">
        {label}
        <select
          required={field.required}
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
    <label className="block">
      {label}
      <input
        type={field.type === 'number' ? 'number' : field.type}
        required={field.required}
        value={typeof value === 'string' ? value : ''}
        onChange={(event) => onChange(event.target.value)}
        className={inputClass}
      />
    </label>
  )
}
