import { useCallback, useEffect, useRef, useState } from 'react'
import { Puck } from '@puckeditor/core'
import '@puckeditor/core/puck.css'
import { ArrowLeft, ArrowSquareOut, Globe, FloppyDisk } from '@phosphor-icons/react'
import { Link, useParams } from 'react-router'
import { Button } from '../components/ui/Button'
import { siteConfig, starterSiteData, type SitePageData } from '../components/sites/builder/config'
import {
  getSite,
  publishSite,
  saveSiteDraft,
  uploadSiteLogo,
  unpublishSite,
  type Site,
} from '../services/sites'

export default function SiteEditor() {
  const { siteId = '' } = useParams()
  const [site, setSite] = useState<Site | null>(null)
  const [data, setData] = useState<SitePageData | null>(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [publishing, setPublishing] = useState(false)
  const [logoUploading, setLogoUploading] = useState(false)
  const [hasUnsavedChanges, setHasUnsavedChanges] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const dataRef = useRef<SitePageData | null>(null)

  useEffect(() => {
    let active = true
    void getSite(siteId)
      .then((result) => {
        if (!active) return
        setSite(result)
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
    setError(null)
    try {
      const result = await uploadSiteLogo(siteId, file)
      setData((current) => {
        if (!current) return current
        return {
          ...current,
          root: { ...current.root, props: { ...current.root.props, logoUrl: result.logo_url } },
        } as SitePageData
      })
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
          <label className="inline-flex h-9 cursor-pointer items-center rounded-sm border border-primary/20 px-3 text-xs font-medium text-primary hover:bg-primary/5">
            {logoUploading ? 'Uploading logo…' : 'Upload logo'}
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
        </div>
      </header>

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
