import { useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router'
import { Render } from '@puckeditor/core'
import { ArrowClockwise, ArrowRight, Receipt } from '@phosphor-icons/react'
import { siteConfig } from '../components/sites/builder/config'
import { ApiError } from '../services/api'
import { getPublicSite, type PublicSite, type PublicSiteCollection } from '../services/sites'

function formatNgn(amount: number) {
  return new Intl.NumberFormat('en-NG', {
    style: 'currency',
    currency: 'NGN',
    maximumFractionDigits: 0,
  }).format(amount)
}

function formatShortDate(iso: string | null | undefined): string | null {
  if (!iso) return null
  const parsed = new Date(iso)
  if (Number.isNaN(parsed.getTime())) return null
  return new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  }).format(parsed)
}

function directoryMaxWidthClass(pageWidth: string | undefined): string {
  if (pageWidth === 'narrow') return 'max-w-3xl'
  if (pageWidth === 'wide') return 'max-w-7xl'
  return 'max-w-5xl'
}

function directoryFontFamily(fontFamily: string | undefined): string {
  if (fontFamily === 'serif') return 'Georgia, serif'
  if (fontFamily === 'mono') return 'monospace'
  return 'system-ui, sans-serif'
}

function collectionActionLabel(collection: PublicSiteCollection): string {
  if (collection.online_checkout_ready === false && collection.historical_teller_enabled) {
    return 'Submit historical teller'
  }
  if (collection.has_form === false) {
    return 'Pay now'
  }
  return 'Complete form & pay'
}

function VeilFooter() {
  return (
    <footer className="border-t border-black/10 bg-white px-4 py-6 text-center" aria-label="Veil attribution">
      <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-center gap-x-5 gap-y-2 text-xs text-neutral-500">
        <a
          href="https://veil.xyz"
          className="font-medium text-neutral-600 transition-colors hover:text-neutral-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900"
        >
          Powered by Veil
        </a>
        <span aria-hidden="true" className="text-neutral-300">·</span>
        <Link
          to="/my-collections"
          className="font-medium text-neutral-600 transition-colors hover:text-neutral-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900"
        >
          Track payments & receipts
        </Link>
      </div>
    </footer>
  )
}

export default function PublicSitePage() {
  const { slug = '' } = useParams()
  const [site, setSite] = useState<PublicSite | null>(null)
  const [loading, setLoading] = useState(true)
  const [notFound, setNotFound] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    let active = true
    const previousTitle = document.title
    setLoading(true)
    setNotFound(false)
    setError(null)
    void getPublicSite(slug)
      .then((result) => {
        if (!active) return
        setSite(result)
        document.title = result.name
      })
      .catch((err: unknown) => {
        if (!active) return
        if (err instanceof ApiError && err.status === 404) {
          setNotFound(true)
        } else {
          setError(err instanceof Error ? err.message : 'Could not load this page.')
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
      document.title = previousTitle
    }
  }, [slug, reloadKey])

  const lastUpdatedLabel = useMemo(() => {
    if (!site) return null
    const timestamps = [
      site.published_at,
      ...site.collections.map((collection) => collection.published_at),
    ]
      .filter((value): value is string => Boolean(value))
      .map((value) => new Date(value).getTime())
      .filter((ms) => !Number.isNaN(ms))
    if (timestamps.length === 0) return null
    return formatShortDate(new Date(Math.max(...timestamps)).toISOString())
  }, [site])

  if (loading) {
    return (
      <div className="flex min-h-screen flex-col bg-white text-neutral-900">
        <main
          className="mx-auto w-full max-w-5xl flex-1 px-5 py-12 sm:px-8"
          role="status"
          aria-busy="true"
          aria-label="Loading public site"
        >
          <div className="h-52 animate-pulse rounded-2xl bg-neutral-100" />
          <div className="mt-10 flex items-center justify-between gap-4">
            <div className="space-y-2">
              <div className="h-3 w-20 animate-pulse rounded bg-neutral-200" />
              <div className="h-7 w-40 animate-pulse rounded bg-neutral-200" />
            </div>
            <div className="h-4 w-48 animate-pulse rounded bg-neutral-100" />
          </div>
          <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {[0, 1, 2].map((item) => (
              <div key={item} className="space-y-3 rounded-xl border border-neutral-200 p-5">
                <div className="flex justify-between gap-3">
                  <div className="h-5 w-32 animate-pulse rounded bg-neutral-200" />
                  <div className="h-5 w-16 animate-pulse rounded bg-neutral-200" />
                </div>
                <div className="h-4 w-full animate-pulse rounded bg-neutral-100" />
                <div className="h-4 w-2/3 animate-pulse rounded bg-neutral-100" />
                <div className="h-4 w-28 animate-pulse rounded bg-neutral-200 pt-2" />
              </div>
            ))}
          </div>
          <span className="sr-only">Loading public site…</span>
        </main>
        <VeilFooter />
      </div>
    )
  }

  if (error) {
    return (
      <div className="flex min-h-screen flex-col bg-white text-neutral-900">
        <main className="grid flex-1 place-items-center px-6 py-16 text-center">
          <div className="max-w-md space-y-4">
            <h1 className="text-3xl font-semibold tracking-tight">This page couldn’t load</h1>
            <p role="alert" className="text-sm leading-relaxed text-neutral-600">{error}</p>
            <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
              <button
                type="button"
                onClick={() => setReloadKey((current) => current + 1)}
                className="inline-flex h-10 items-center gap-2 rounded-md bg-neutral-900 px-4 text-sm font-medium text-white transition-colors hover:bg-neutral-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900"
              >
                <ArrowClockwise size={16} /> Try again
              </button>
              <a
                href="https://veil.xyz"
                className="inline-flex h-10 items-center rounded-md border border-neutral-300 px-4 text-sm font-medium text-neutral-800 transition-colors hover:bg-neutral-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900"
              >
                Go to Veil
              </a>
            </div>
          </div>
        </main>
        <VeilFooter />
      </div>
    )
  }

  if (notFound || !site) {
    return (
      <div className="flex min-h-screen flex-col bg-white text-neutral-900">
        <main className="grid flex-1 place-items-center px-6 py-16 text-center">
          <div className="max-w-md space-y-4">
            <h1 className="text-3xl font-semibold tracking-tight">This page isn’t available</h1>
            <p className="text-sm leading-relaxed text-neutral-600">
              The site may be unpublished or the web address may be incorrect. Double-check the link you received or check your past receipts.
            </p>
            <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
              <Link
                to="/my-collections"
                className="inline-flex h-10 items-center gap-2 rounded-md bg-neutral-900 px-4 text-sm font-medium text-white transition-colors hover:bg-neutral-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900"
              >
                <Receipt size={16} /> View my receipts
              </Link>
              <a
                href="https://veil.xyz"
                className="inline-flex h-10 items-center rounded-md border border-neutral-300 px-4 text-sm font-medium text-neutral-800 transition-colors hover:bg-neutral-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900"
              >
                Learn about Veil
              </a>
            </div>
          </div>
        </main>
        <VeilFooter />
      </div>
    )
  }

  const rootProps = site.data?.root?.props
  const maxWidthClass = directoryMaxWidthClass(rootProps?.pageWidth)
  const fontFamily = directoryFontFamily(rootProps?.fontFamily)
  const collectionCount = site.collections.length

  return (
    <div className="flex min-h-screen flex-col">
      <div className="flex-1">
        <Render config={siteConfig} data={site.data} />
        <section
          id="collections"
          className="border-t border-black/10 bg-neutral-50 px-5 py-12 text-neutral-900 sm:px-8 sm:py-16"
          style={{ fontFamily }}
          aria-labelledby="collections-heading"
        >
          <div className={`mx-auto w-full ${maxWidthClass}`}>
            <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
              <div>
                <div className="flex flex-wrap items-center gap-2 text-xs font-semibold uppercase tracking-[0.14em] text-neutral-500">
                  <span>Open now</span>
                  <span aria-hidden="true">·</span>
                  <span>
                    {collectionCount} {collectionCount === 1 ? 'collection' : 'collections'}
                  </span>
                  {lastUpdatedLabel && (
                    <>
                      <span aria-hidden="true">·</span>
                      <span>Updated {lastUpdatedLabel}</span>
                    </>
                  )}
                </div>
                <h2 id="collections-heading" className="mt-2 scroll-mt-8 text-2xl font-semibold tracking-tight text-neutral-900 sm:text-3xl">
                  Collections
                </h2>
              </div>
              <div className="flex flex-col items-start gap-1.5 sm:items-end">
                <p className="max-w-sm text-sm text-neutral-600 sm:text-right">
                  Choose a collection below to review the amount and complete your payment.
                </p>
                <Link
                  to="/my-collections"
                  className="inline-flex items-center gap-1.5 text-xs font-semibold text-neutral-700 underline decoration-neutral-300 underline-offset-4 transition-colors hover:text-neutral-950 hover:decoration-neutral-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900"
                >
                  <Receipt size={14} /> Already paid? View your receipts
                </Link>
              </div>
            </div>

            {collectionCount > 0 ? (
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {site.collections.map((collection) => {
                  const hasForm = collection.has_form ?? false
                  const fieldCount = collection.form_field_count ?? 0
                  const ctaLabel = collectionActionLabel(collection)
                  return (
                    <Link
                      key={collection.slug}
                      to={`/${site.slug}/collections/${collection.slug}`}
                      className="group flex flex-col justify-between rounded-xl border border-neutral-200 bg-white p-5 transition hover:-translate-y-0.5 hover:border-neutral-400 hover:shadow-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900"
                    >
                      <div>
                        <div className="flex items-start justify-between gap-3">
                          <h3 className="text-base font-semibold text-neutral-900">{collection.name}</h3>
                          <span className="shrink-0 rounded-full bg-neutral-100 px-2.5 py-0.5 text-sm font-semibold tabular-nums text-neutral-900">
                            {formatNgn(collection.amount_ngn)}
                          </span>
                        </div>

                        <div className="mt-3 flex flex-wrap gap-1.5">
                          <span
                            className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
                              hasForm
                                ? 'bg-amber-50 text-amber-900 ring-1 ring-inset ring-amber-200/80'
                                : 'bg-emerald-50 text-emerald-900 ring-1 ring-inset ring-emerald-200/80'
                            }`}
                          >
                            {hasForm
                              ? `Short form · ${fieldCount} ${fieldCount === 1 ? 'field' : 'fields'}`
                              : 'Direct checkout · no form'}
                          </span>
                          {collection.fee_bearer === 'merchant' && (
                            <span className="inline-flex items-center rounded-full bg-neutral-100 px-2.5 py-0.5 text-[11px] font-medium text-neutral-700">
                              No checkout fee
                            </span>
                          )}
                          {collection.historical_teller_enabled && (
                            <span className="inline-flex items-center rounded-full bg-sky-50 px-2.5 py-0.5 text-[11px] font-medium text-sky-900 ring-1 ring-inset ring-sky-200/80">
                              Historical teller
                            </span>
                          )}
                        </div>

                        {collection.description && (
                          <p className="mt-3 line-clamp-3 text-sm leading-relaxed text-neutral-600">
                            {collection.description}
                          </p>
                        )}
                      </div>

                      <span className="mt-5 inline-flex items-center gap-1.5 text-sm font-semibold text-neutral-900 underline decoration-neutral-300 underline-offset-4 transition-colors group-hover:decoration-neutral-900">
                        {ctaLabel} <ArrowRight size={15} aria-hidden="true" />
                      </span>
                    </Link>
                  )
                })}
              </div>
            ) : (
              <div className="rounded-xl border border-dashed border-neutral-300 bg-white px-6 py-12 text-center">
                <p className="text-sm font-medium text-neutral-800">No open collections right now</p>
                <p className="mt-1 text-sm text-neutral-500">
                  New collections will appear here when they are published.
                </p>
              </div>
            )}
          </div>
        </section>
      </div>
      <VeilFooter />
    </div>
  )
}
