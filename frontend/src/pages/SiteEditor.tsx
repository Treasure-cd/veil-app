import { useCallback, useEffect, useRef, useState } from 'react'
import { Puck } from '@puckeditor/core'
import '@puckeditor/core/puck.css'
import { ArrowLeft, ArrowSquareOut, Eye, FloppyDisk, Globe, Stack } from '@phosphor-icons/react'
import { Link, useParams } from 'react-router'
import { Button } from '../components/ui/Button'
import { siteConfig, starterSiteData, type SitePageData } from '../components/sites/builder/config'
import { listSiteCollections, type SiteCollection } from '../services/siteCollections'
import {
  getSite,
  publishSite,
  saveSiteDraft,
  uploadSiteLogo,
  unpublishSite,
  type Site,
} from '../services/sites'

function formatNgn(amount: number) {
  return new Intl.NumberFormat('en-NG', {
    style: 'currency',
    currency: 'NGN',
    maximumFractionDigits: 0,
  }).format(amount)
}

export default function SiteEditor() {
  const { siteId = '' } = useParams()
  const [site, setSite] = useState<Site | null>(null)
  const [collections, setCollections] = useState<SiteCollection[]>([])
  const [showDirectoryPreview, setShowDirectoryPreview] = useState(false)
  const [data, setData] = useState<SitePageData | null>(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [publishing, setPublishing] = useState(false)
  const [logoUploading, setLogoUploading] = useState(false)
  const [hasUnsavedChanges, setHasUnsavedChanges] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const dataRef = useRef<SitePageData | null>(null)

  useEffect(() => {
    let active = true
    void Promise.all([
      getSite(siteId),
      listSiteCollections(siteId).catch(() => [] as SiteCollection[]),
    ])
      .then(([result, siteCollections]) => {
        if (!active) return
        setSite(result)
        setCollections(siteCollections)
        const draft = result.draft_data ?? starterSiteData
        setData(draft)
        dataRef.current = draft
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : 'Could not load this site.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [siteId])

  const persistDraft = useCallback(async (): Promise<Site | null> => {
    if (!data) return null
    setSaving(true)
    setError(null)
    const snapshot = data
    try {
      const updated = await saveSiteDraft(siteId, snapshot)
      setSite(updated)
      if (dataRef.current === snapshot) setHasUnsavedChanges(false)
      return updated
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Could not save your draft.')
      return null
    } finally {
      setSaving(false)
    }
  }, [data, siteId])

  async function handlePublish() {
    setPublishing(true)
    setError(null)
    try {
      if (hasUnsavedChanges) {
        const saved = await persistDraft()
        if (!saved) return
      }
      setSite(await publishSite(siteId))
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Could not publish this site.')
    } finally {
      setPublishing(false)
    }
  }

  async function handleUnpublish() {
    setPublishing(true)
    setError(null)
    try {
      setSite(await unpublishSite(siteId))
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Could not unpublish this site.')
    } finally {
      setPublishing(false)
    }
  }

  async function handleLogoUpload(file: File) {
    setLogoUploading(true)
    setNotice(null)
    setError(null)
    try {
      const result = await uploadSiteLogo(siteId, file)
      setSite((current) => (current ? { ...current, logo_url: result.logo_url } : current))
      setData((current) => {
        if (!current) return current
        const next = {
          ...current,
          root: { ...current.root, props: { ...current.root.props, logoUrl: result.logo_url } },
        } as SitePageData
        dataRef.current = next
        return next
      })
      setNotice('Logo uploaded and added to your site header.')
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Could not upload the logo.')
    } finally {
      setLogoUploading(false)
    }
  }

  if (loading) {
    return <p role="status" className="py-12 text-center text-sm text-foreground/55">Loading editor…</p>
  }

  if (!site || !data) {
    return (
      <section className="mx-auto max-w-xl rounded-panel border border-primary/10 bg-surface p-8 text-center">
        <h1 className="text-xl font-semibold text-primary">Editor unavailable</h1>
        <p role="alert" className="mt-2 text-sm text-foreground/60">{error ?? 'This site could not be loaded.'}</p>
        <Link to="/sites" className="mt-5 inline-block text-sm font-semibold text-primary hover:underline">
          Back to sites
        </Link>
      </section>
    )
  }

  return (
    <div className="-mx-4 -my-6 flex min-h-[calc(100dvh-4rem)] flex-col sm:-mx-6 md:-mx-8 md:-my-8 lg:-mx-10">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-primary/10 bg-surface px-4 py-3 sm:px-6">
        <div className="flex min-w-0 items-center gap-3">
          <Link
            to="/sites"
            aria-label="Back to sites"
            className="grid size-9 shrink-0 place-items-center rounded-sm text-foreground/60 hover:bg-primary/5 hover:text-primary"
          >
            <ArrowLeft size={18} />
          </Link>
          <div className="min-w-0">
            <h1 className="truncate text-sm font-semibold text-primary">{site.name}</h1>
            <p className="truncate text-xs text-foreground/45">veil.xyz/{site.slug}</p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link
            to={`/sites/${site.id}/collections`}
            className="inline-flex h-9 items-center gap-1.5 rounded-sm border border-primary/20 px-3 text-xs font-medium text-primary hover:bg-primary/5"
          >
            <Stack size={15} /> Collections ({collections.length})
          </Link>
          <button
            type="button"
            aria-expanded={showDirectoryPreview}
            onClick={() => setShowDirectoryPreview((current) => !current)}
            className={`inline-flex h-9 items-center gap-1.5 rounded-sm border px-3 text-xs font-medium transition-colors ${
              showDirectoryPreview
                ? 'border-primary bg-primary/10 text-primary'
                : 'border-primary/20 text-primary hover:bg-primary/5'
            }`}
          >
            <Eye size={15} /> {showDirectoryPreview ? 'Hide directory preview' : 'Preview directory'}
          </button>
          {site.status === 'published' ? (
            <a
              href={`/${site.slug}`}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex h-9 items-center gap-2 rounded-sm border border-primary/20 px-3 text-xs font-medium text-primary hover:bg-primary/5"
            >
              <ArrowSquareOut size={15} /> View live
            </a>
          ) : (
            <span className="hidden items-center gap-1.5 text-xs text-foreground/45 sm:inline-flex">
              <Globe size={15} /> Draft · only you can see it
            </span>
          )}
          {site.status === 'published' && (
            <Button
              variant="secondary"
              size="sm"
              loading={publishing}
              onClick={() => void handleUnpublish()}
            >
              Unpublish
            </Button>
          )}
          <Button
            variant="secondary"
            size="sm"
            loading={saving}
            disabled={!hasUnsavedChanges}
            leftIcon={<FloppyDisk size={16} />}
            onClick={() => void persistDraft()}
          >
            Save draft
          </Button>
          <Button size="sm" loading={publishing} onClick={() => void handlePublish()}>
            {site.status === 'published' ? 'Republish' : 'Publish'}
          </Button>
          {site.logo_upload_configured === false ? (
            <span
              title="Set CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, and CLOUDINARY_API_SECRET on the backend, or paste a Logo URL in Page settings."
              className="inline-flex h-9 cursor-not-allowed items-center rounded-sm border border-primary/15 px-3 text-xs font-medium text-foreground/45"
            >
              Logo upload off
            </span>
          ) : (
            <label className="inline-flex h-9 cursor-pointer items-center rounded-sm border border-primary/20 px-3 text-xs font-medium text-primary hover:bg-primary/5">
              {logoUploading ? 'Uploading logo…' : site.logo_url || data.root?.props?.logoUrl ? 'Replace logo' : 'Upload logo'}
              <input
                type="file"
                accept="image/png,image/jpeg,image/webp,image/svg+xml"
                className="sr-only"
                disabled={logoUploading}
                onChange={(event) => {
                  const file = event.target.files?.[0]
                  event.target.value = ''
                  if (file) void handleLogoUpload(file)
                }}
              />
            </label>
          )}
        </div>
      </header>

      {notice && (
        <p role="status" className="border-b border-emerald-200 bg-emerald-50 px-5 py-2 text-xs text-emerald-800 dark:border-emerald-500/20 dark:bg-emerald-500/10 dark:text-emerald-200">
          {notice}
        </p>
      )}
      {site.logo_upload_configured === false && (
        <p role="status" className="border-b border-amber-200 bg-amber-50 px-5 py-2 text-xs text-amber-900 dark:border-amber-500/20 dark:bg-amber-500/10 dark:text-amber-200">
          Cloudinary logo upload is not configured in this environment. You can still set a logo by pasting an HTTPS image URL into the <strong>Logo URL</strong> field in the right-hand Page panel.
        </p>
      )}
      {error && (
        <p role="alert" className="border-b border-red-200 bg-red-50 px-5 py-2 text-sm text-red-700 dark:border-red-500/20 dark:bg-red-500/10 dark:text-red-300">
          {error}
        </p>
      )}
      {hasUnsavedChanges && (
        <p role="status" className="border-b border-amber-200 bg-amber-50 px-5 py-2 text-xs text-amber-800 dark:border-amber-500/20 dark:bg-amber-500/10 dark:text-amber-200">
          Unsaved changes
        </p>
      )}

      {showDirectoryPreview && (
        <section
          aria-label="Public collection directory preview"
          className="border-b border-primary/15 bg-neutral-50 px-5 py-6 text-neutral-900 sm:px-8"
        >
          <div className="mx-auto max-w-5xl">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-neutral-500">
                  Public directory preview · appears below your page sections
                </p>
                <h2 className="mt-1 text-lg font-semibold text-neutral-900">
                  Collections ({collections.filter((c) => c.status === 'published').length} published
                  {collections.filter((c) => c.status !== 'published').length > 0
                    ? `, ${collections.filter((c) => c.status !== 'published').length} draft hidden`
                    : ''})
                </h2>
              </div>
              <Link
                to={`/sites/${site.id}/collections`}
                className="inline-flex h-8 items-center rounded-sm border border-neutral-300 bg-white px-3 text-xs font-medium text-neutral-800 hover:bg-neutral-100"
              >
                Manage collections →
              </Link>
            </div>
            {collections.filter((c) => c.status === 'published').length > 0 ? (
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {collections
                  .filter((c) => c.status === 'published')
                  .map((collection) => (
                    <div
                      key={collection.id}
                      className="rounded-xl border border-neutral-200 bg-white p-4"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <h3 className="text-sm font-semibold text-neutral-900">{collection.name}</h3>
                        <span className="shrink-0 rounded-full bg-neutral-100 px-2 py-0.5 text-xs font-semibold tabular-nums text-neutral-800">
                          {formatNgn(collection.amount_ngn)}
                        </span>
                      </div>
                      <p className="mt-2 text-[11px] font-medium text-neutral-600">
                        {collection.form_fields.length > 0
                          ? `Short form · ${collection.form_fields.length} ${collection.form_fields.length === 1 ? 'field' : 'fields'}`
                          : 'Direct checkout · no form'}
                      </p>
                      {collection.description && (
                        <p className="mt-2 line-clamp-2 text-xs text-neutral-600">{collection.description}</p>
                      )}
                    </div>
                  ))}
              </div>
            ) : (
              <div className="rounded-xl border border-dashed border-neutral-300 bg-white px-5 py-6 text-center text-xs text-neutral-600">
                No published collections yet. Visitors will see “New collections will appear here when they are published.” until you publish a collection.
              </div>
            )}
          </div>
        </section>
      )}

      <div className="min-h-[70vh] flex-1">
        <Puck
          config={siteConfig}
          data={data}
          onChange={(next) => {
            setData(next)
            dataRef.current = next
            setHasUnsavedChanges(true)
          }}
          headerTitle="Page editor"
          height="100%"
        />
      </div>
    </div>
  )
}
