import { useEffect, useState } from 'react'
import { useParams } from 'react-router'
import { Render } from '@puckeditor/core'
import { siteConfig } from '../components/sites/builder/config'
import { ApiError } from '../services/api'
import { getPublicSite, type PublicSite } from '../services/sites'

export default function PublicSitePage() {
  const { slug = '' } = useParams()
  const [site, setSite] = useState<PublicSite | null>(null)
  const [loading, setLoading] = useState(true)
  const [notFound, setNotFound] = useState(false)
  const [error, setError] = useState<string | null>(null)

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
  }, [slug])

  if (loading) {
    return <main className="grid min-h-screen place-items-center bg-white text-neutral-500">Loading…</main>
  }

  if (error) {
    return (
      <main className="grid min-h-screen place-items-center bg-white px-6 text-center text-neutral-900">
        <div>
          <h1 className="text-3xl font-semibold">This page couldn’t load</h1>
          <p role="alert" className="mt-2 text-sm text-neutral-500">{error}</p>
        </div>
      </main>
    )
  }

  if (notFound || !site) {
    return (
      <main className="grid min-h-screen place-items-center bg-white px-6 text-center text-neutral-900">
        <div>
          <h1 className="text-3xl font-semibold">This page isn’t available</h1>
          <p className="mt-2 text-sm text-neutral-500">The site may be unpublished or the address may be incorrect.</p>
        </div>
      </main>
    )
  }

  return (
    <div className="min-h-screen">
      <Render config={siteConfig} data={site.data} />
      <footer className="px-4 py-5 text-center">
        <a
          href="https://veil.xyz"
          className="text-xs text-neutral-500/70 transition-colors hover:text-neutral-600"
        >
          Powered by Veil
        </a>
      </footer>
    </div>
  )
}
