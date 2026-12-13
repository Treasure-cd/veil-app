import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { ArrowClockwise, Receipt } from '@phosphor-icons/react'
import { SiteRenderer } from '../components/sites/studio/SiteRenderer'
import { SiteSubscribeBar } from '../components/sites/SiteSubscribeBar'
import { ApiError } from '../services/api'
import { getPublicSite, type PublicSite } from '../services/sites'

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
          Track payments &amp; receipts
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

  const refreshSiteSilently = () => {
    void getPublicSite(slug)
      .then((result) => {
        setSite(result)
      })
      .catch(() => {
        // Non-fatal background refresh after subscription change
      })
  }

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

  if (loading) {
    return (
      <div className="flex min-h-screen flex-col bg-white text-neutral-900">
        <main
          className="mx-auto w-full max-w-6xl flex-1 px-5 py-10 sm:px-8"
          role="status"
          aria-busy="true"
          aria-label="Loading public site"
        >
          <div className="h-14 animate-pulse rounded-xl bg-neutral-100" />
          <div className="mt-6 h-72 animate-pulse rounded-2xl bg-neutral-100" />
          <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {[0, 1, 2].map((item) => (
              <div key={item} className="space-y-3 rounded-2xl border border-neutral-200 p-6">
                <div className="flex justify-between gap-3">
                  <div className="h-5 w-36 animate-pulse rounded bg-neutral-200" />
                  <div className="h-5 w-16 animate-pulse rounded-full bg-neutral-200" />
                </div>
                <div className="h-4 w-full animate-pulse rounded bg-neutral-100" />
                <div className="h-4 w-2/3 animate-pulse rounded bg-neutral-100" />
                <div className="mt-4 h-10 w-full animate-pulse rounded-xl bg-neutral-200" />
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

  return (
    <div className="flex min-h-screen flex-col">
      <div className="flex-1">
        <SiteRenderer
          siteName={site.name}
          siteSlug={site.slug}
          data={site.data}
          collections={site.collections}
          categories={site.categories}
          myCategories={site.my_categories}
          myPrivateInvites={site.my_private_invites}
          publishedAt={site.published_at}
        />
      </div>
      <SiteSubscribeBar
        siteSlug={site.slug}
        siteName={site.name}
        categories={site.categories}
        onSubscriptionChanged={refreshSiteSilently}
      />
      <VeilFooter />
    </div>
  )
}
