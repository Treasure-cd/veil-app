import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowDown,
  ArrowLeft,
  ArrowSquareOut,
  ArrowUp,
  CopySimple,
  Desktop,
  DeviceMobile,
  DeviceTablet,
  FloppyDisk,
  Layout,
  Palette,
  Plus,
  Sparkle,
  Stack,
  Trash,
  UploadSimple,
} from '@phosphor-icons/react'
import { Link, useParams } from 'react-router'
import { SiteRenderer } from '../components/sites/studio/SiteRenderer'
import {
  applyPaletteToPageData,
  BRAND_PALETTES,
  createSection,
  FONT_PAIRINGS,
  safeAssetUrl,
  safeColor,
  SECTION_CATALOG,
  SECTION_DEFINITION_MAP,
  starterSiteData,
  type ButtonRadiusId,
  type FontStyleId,
  type HeaderStyleId,
  type InspectorField,
  type PageWidthId,
  type SiteComponentType,
  type SitePageData,
  type SiteRootProps,
  type SiteSection,
} from '../components/sites/studio/schema'
import { Button } from '../components/ui/Button'
import { listSiteCollections, type SiteCollection } from '../services/siteCollections'
import {
  getSite,
  getSiteTemplate,
  listSiteTemplates,
  publishSite,
  saveSiteDraft,
  unpublishSite,
  uploadSiteLogo,
  type PublicSiteCollection,
  type Site,
  type SiteTemplate,
} from '../services/sites'

type StudioTab = 'sections' | 'design' | 'templates'
type ViewportMode = 'desktop' | 'tablet' | 'mobile'

function normalizeSectionIds(data: SitePageData): SitePageData {
  const content = (data.content ?? []).map((section, idx) => ({
    ...section,
    props: {
      ...(section.props ?? {}),
      id: section.props?.id || `${section.type.toLowerCase()}-${idx + 1}`,
    },
  }))
  return {
    ...data,
    root: { ...(data.root ?? {}), props: { ...(data.root?.props ?? {}) } },
    content,
  }
}

export default function SiteEditor() {
  const { siteId = '' } = useParams()
  const [site, setSite] = useState<Site | null>(null)
  const [collections, setCollections] = useState<SiteCollection[]>([])
  const [templates, setTemplates] = useState<SiteTemplate[]>([])
  const [data, setData] = useState<SitePageData | null>(null)
  const [activeTab, setActiveTab] = useState<StudioTab>('sections')
  const [selectedSectionId, setSelectedSectionId] = useState<string | null>(null)
  const [showAddPicker, setShowAddPicker] = useState(false)
  const [viewport, setViewport] = useState<ViewportMode>('desktop')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [publishing, setPublishing] = useState(false)
  const [applyingTemplate, setApplyingTemplate] = useState<string | null>(null)
  const [logoUploading, setLogoUploading] = useState(false)
  const [hasUnsavedChanges, setHasUnsavedChanges] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const dataRef = useRef<SitePageData | null>(null)
  const canvasRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    let active = true
    void Promise.all([
      getSite(siteId),
      listSiteCollections(siteId).catch(() => [] as SiteCollection[]),
      listSiteTemplates().catch(() => [] as SiteTemplate[]),
    ])
      .then(([result, siteCollections, siteTemplates]) => {
        if (!active) return
        setSite(result)
        setCollections(siteCollections)
        setTemplates(siteTemplates)
        const normalized = normalizeSectionIds(result.draft_data ?? starterSiteData)
        setData(normalized)
        dataRef.current = normalized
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

  const updatePageData = useCallback((updater: (current: SitePageData) => SitePageData) => {
    setData((current) => {
      if (!current) return current
      const next = updater(current)
      dataRef.current = next
      return next
    })
    setHasUnsavedChanges(true)
    setNotice(null)
  }, [])

  const updateRootProp = useCallback(
    <K extends keyof SiteRootProps>(key: K, value: SiteRootProps[K]) => {
      updatePageData((current) => ({
        ...current,
        root: {
          ...current.root,
          props: {
            ...current.root.props,
            [key]: value,
          },
        },
      }))
    },
    [updatePageData],
  )

  const updateSectionProp = useCallback(
    (sectionId: string, key: string, value: string) => {
      updatePageData((current) => ({
        ...current,
        content: current.content.map((section) =>
          section.props.id === sectionId
            ? { ...section, props: { ...section.props, [key]: value } }
            : section,
        ),
      }))
    },
    [updatePageData],
  )

  const handleSelectSection = useCallback((sectionId: string) => {
    setSelectedSectionId(sectionId)
    setActiveTab('sections')
    setShowAddPicker(false)
    const target = canvasRef.current?.querySelector(`[data-section-id="${CSS.escape(sectionId)}"]`)
    if (target) {
      target.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
    }
  }, [])

  const handleMoveSection = useCallback(
    (sectionId: string, direction: -1 | 1) => {
      updatePageData((current) => {
        const index = current.content.findIndex((s) => s.props.id === sectionId)
        if (index < 0) return current
        const target = index + direction
        if (target < 0 || target >= current.content.length) return current
        const next = [...current.content]
        const [moved] = next.splice(index, 1)
        next.splice(target, 0, moved)
        return { ...current, content: next }
      })
    },
    [updatePageData],
  )

  const handleDuplicateSection = useCallback(
    (sectionId: string) => {
      let duplicatedId: string | null = null
      updatePageData((current) => {
        const index = current.content.findIndex((s) => s.props.id === sectionId)
        if (index < 0) return current
        const source = current.content[index]
        duplicatedId = `${source.type.toLowerCase()}-${Math.random().toString(36).slice(2, 8)}`
        const copy: SiteSection = {
          type: source.type,
          props: { ...source.props, id: duplicatedId },
        }
        const next = [...current.content]
        next.splice(index + 1, 0, copy)
        return { ...current, content: next }
      })
      if (duplicatedId) setSelectedSectionId(duplicatedId)
    },
    [updatePageData],
  )

  const handleDeleteSection = useCallback(
    (sectionId: string) => {
      updatePageData((current) => ({
        ...current,
        content: current.content.filter((s) => s.props.id !== sectionId),
      }))
      setSelectedSectionId((current) => (current === sectionId ? null : current))
    },
    [updatePageData],
  )

  const handleAddSection = useCallback(
    (type: SiteComponentType) => {
      if (!data) return
      const created = createSection(type, data.root.props)
      updatePageData((current) => ({
        ...current,
        content: [...current.content, created],
      }))
      setSelectedSectionId(created.props.id)
      setShowAddPicker(false)
      window.setTimeout(() => {
        const target = canvasRef.current?.querySelector(
          `[data-section-id="${CSS.escape(created.props.id)}"]`,
        )
        target?.scrollIntoView({ behavior: 'smooth', block: 'center' })
      }, 60)
    },
    [data, updatePageData],
  )

  const persistDraft = useCallback(async (): Promise<Site | null> => {
    const snapshot = dataRef.current ?? data
    if (!snapshot) return null
    setSaving(true)
    setError(null)
    try {
      const updated = await saveSiteDraft(siteId, snapshot)
      setSite(updated)
      if (dataRef.current === snapshot) setHasUnsavedChanges(false)
      setNotice('Draft saved.')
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
    setNotice(null)
    try {
      if (hasUnsavedChanges) {
        const saved = await persistDraft()
        if (!saved) return
      }
      const published = await publishSite(siteId)
      setSite(published)
      setNotice('Site published live.')
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Could not publish this site.')
    } finally {
      setPublishing(false)
    }
  }

  async function handleUnpublish() {
    setPublishing(true)
    setError(null)
    setNotice(null)
    try {
      setSite(await unpublishSite(siteId))
      setNotice('Site unpublished.')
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
      updateRootProp('logoUrl', result.logo_url)
      setNotice('Logo uploaded and added to your site header.')
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Could not upload the logo.')
    } finally {
      setLogoUploading(false)
    }
  }

  async function handleApplyTemplate(templateId: string) {
    setApplyingTemplate(templateId)
    setError(null)
    setNotice(null)
    try {
      const res = await getSiteTemplate(templateId)
      const incoming = normalizeSectionIds(res.data)
      updatePageData((current) => ({
        ...incoming,
        root: {
          ...incoming.root,
          props: {
            ...incoming.root.props,
            logoUrl: current.root.props.logoUrl || incoming.root.props.logoUrl || '',
            brandName: current.root.props.brandName || '',
          },
        },
      }))
      setSelectedSectionId(null)
      setActiveTab('sections')
      setNotice('Template applied to your draft. Review and publish when ready.')
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Could not load that template.')
    } finally {
      setApplyingTemplate(null)
    }
  }

  const publishedCollections: PublicSiteCollection[] = useMemo(
    () =>
      collections
        .filter((c) => c.status === 'published')
        .map((c) => ({
          name: c.name,
          slug: c.slug,
          description: c.description,
          amount_ngn: c.amount_ngn,
          fee_bearer: c.fee_bearer,
          has_form: c.form_fields.length > 0,
          form_field_count: c.form_fields.length,
          historical_teller_enabled: c.historical_teller_enabled,
          online_checkout_ready: true,
          published_at: c.published_at,
        })),
    [collections],
  )
  const draftCollectionCount = collections.length - publishedCollections.length

  if (loading) {
    return <p role="status" className="py-12 text-center text-sm text-foreground/55">Loading Veil Site Studio…</p>
  }

  if (!site || !data) {
    return (
      <section className="mx-auto max-w-xl rounded-panel border border-primary/10 bg-surface p-8 text-center">
        <h1 className="text-xl font-semibold text-primary">Site Studio unavailable</h1>
        <p role="alert" className="mt-2 text-sm text-foreground/60">{error ?? 'This site could not be loaded.'}</p>
        <Link to="/sites" className="mt-5 inline-block text-sm font-semibold text-primary hover:underline">
          Back to sites
        </Link>
      </section>
    )
  }

  const selectedSection = selectedSectionId
    ? data.content.find((s) => s.props.id === selectedSectionId) ?? null
    : null
  const selectedIndex = selectedSection
    ? data.content.findIndex((s) => s.props.id === selectedSection.props.id)
    : -1
  const selectedDef = selectedSection ? SECTION_DEFINITION_MAP.get(selectedSection.type) : null
  const rootProps = data.root.props
  const logoPreviewSrc = safeAssetUrl(rootProps.logoUrl || site.logo_url)

  return (
    <div className="-mx-4 -my-6 flex h-[calc(100dvh-4rem)] flex-col overflow-hidden bg-background sm:-mx-6 md:-mx-8 md:-my-8 lg:-mx-10">
      {/* Top Studio Toolbar */}
      <header className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-primary/10 bg-surface px-4 py-2.5 sm:px-5">
        <div className="flex min-w-0 items-center gap-2.5">
          <Link
            to="/sites"
            aria-label="Back to sites"
            className="grid size-8 shrink-0 place-items-center rounded-sm text-foreground/60 transition-colors hover:bg-primary/5 hover:text-primary"
          >
            <ArrowLeft size={17} />
          </Link>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h1 className="truncate text-sm font-semibold text-primary">{site.name}</h1>
              <span
                className={`inline-flex items-center gap-1 rounded-pill px-2 py-0.5 text-[10px] font-semibold ${
                  site.status === 'published'
                    ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300'
                    : 'bg-foreground/10 text-foreground/65'
                }`}
              >
                <span
                  className={`size-1.5 rounded-full ${
                    site.status === 'published' ? 'bg-emerald-500' : 'bg-foreground/40'
                  }`}
                />
                {site.status === 'published' ? 'Live' : 'Draft'}
              </span>
            </div>
            <p className="truncate text-[11px] text-foreground/45">yourveil.xyz/{site.slug}</p>
          </div>
        </div>

        {/* Center Viewport Switcher */}
        <div
          className="hidden items-center gap-1 rounded-pill border border-primary/10 bg-background p-1 md:flex"
          role="group"
          aria-label="Preview viewport"
        >
          {(
            [
              { id: 'desktop', label: 'Desktop', icon: Desktop },
              { id: 'tablet', label: 'Tablet', icon: DeviceTablet },
              { id: 'mobile', label: 'Mobile', icon: DeviceMobile },
            ] as const
          ).map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              aria-pressed={viewport === id}
              onClick={() => setViewport(id)}
              className={`inline-flex h-7 items-center gap-1.5 rounded-pill px-2.5 text-xs font-medium transition-colors ${
                viewport === id
                  ? 'bg-primary-action text-white'
                  : 'text-foreground/65 hover:text-primary'
              }`}
            >
              <Icon size={14} /> {label}
            </button>
          ))}
        </div>

        {/* Right Actions */}
        <div className="flex flex-wrap items-center gap-2">
          <Link
            to={`/sites/${site.id}/collections`}
            className="inline-flex h-8 items-center gap-1.5 rounded-sm border border-primary/20 px-2.5 text-xs font-medium text-primary hover:bg-primary/5"
          >
            <Stack size={14} /> Collections ({collections.length})
          </Link>
          {site.status === 'published' && (
            <a
              href={`/${site.slug}`}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex h-8 items-center gap-1.5 rounded-sm border border-primary/20 px-2.5 text-xs font-medium text-primary hover:bg-primary/5"
            >
              <ArrowSquareOut size={14} /> View live
            </a>
          )}
          {site.status === 'published' && (
            <Button variant="secondary" size="sm" loading={publishing} onClick={() => void handleUnpublish()}>
              Unpublish
            </Button>
          )}
          <Button
            variant="secondary"
            size="sm"
            loading={saving}
            disabled={!hasUnsavedChanges}
            leftIcon={<FloppyDisk size={15} />}
            onClick={() => void persistDraft()}
          >
            Save draft
          </Button>
          <Button size="sm" loading={publishing} onClick={() => void handlePublish()}>
            {site.status === 'published' ? 'Republish' : 'Publish'}
          </Button>
        </div>
      </header>

      {/* Status & Error Banners */}
      {error && (
        <p role="alert" className="shrink-0 border-b border-red-200 bg-red-50 px-5 py-2 text-xs text-red-700 dark:border-red-500/20 dark:bg-red-500/10 dark:text-red-300">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="shrink-0 border-b border-emerald-200 bg-emerald-50 px-5 py-2 text-xs text-emerald-800 dark:border-emerald-500/20 dark:bg-emerald-500/10 dark:text-emerald-200">
          {notice}
        </p>
      )}

      {/* Main Studio Split Workspace */}
      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        {/* Left Inspector Sidebar */}
        <aside className="flex w-full shrink-0 flex-col border-b border-primary/10 bg-surface lg:w-[23rem] lg:border-r lg:border-b-0">
          {/* Sidebar Mode Tabs */}
          <div className="grid grid-cols-3 border-b border-primary/10 p-1.5" role="tablist" aria-label="Site Studio panels">
            {(
              [
                { id: 'sections', label: 'Sections', icon: Layout },
                { id: 'design', label: 'Design', icon: Palette },
                { id: 'templates', label: 'Templates', icon: Sparkle },
              ] as const
            ).map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={activeTab === id}
                onClick={() => {
                  setActiveTab(id)
                  if (id !== 'sections') setShowAddPicker(false)
                }}
                className={`flex h-9 items-center justify-center gap-1.5 rounded-sm text-xs font-semibold transition-colors ${
                  activeTab === id
                    ? 'bg-primary/10 text-primary'
                    : 'text-foreground/60 hover:text-primary'
                }`}
              >
                <Icon size={14} weight={activeTab === id ? 'fill' : 'regular'} />
                {label}
              </button>
            ))}
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto p-4">
            {/* SECTIONS TAB */}
            {activeTab === 'sections' && (
              <>
                {selectedSection && selectedDef ? (
                  <div className="space-y-4">
                    <div className="flex items-center justify-between gap-2 border-b border-primary/10 pb-3">
                      <button
                        type="button"
                        onClick={() => setSelectedSectionId(null)}
                        className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"
                      >
                        <ArrowLeft size={13} /> All sections
                      </button>
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          aria-label="Move section up"
                          disabled={selectedIndex <= 0}
                          onClick={() => handleMoveSection(selectedSection.props.id, -1)}
                          className="grid size-7 place-items-center rounded-sm border border-primary/15 text-foreground/70 hover:text-primary disabled:opacity-30"
                        >
                          <ArrowUp size={13} />
                        </button>
                        <button
                          type="button"
                          aria-label="Move section down"
                          disabled={selectedIndex >= data.content.length - 1}
                          onClick={() => handleMoveSection(selectedSection.props.id, 1)}
                          className="grid size-7 place-items-center rounded-sm border border-primary/15 text-foreground/70 hover:text-primary disabled:opacity-30"
                        >
                          <ArrowDown size={13} />
                        </button>
                        <button
                          type="button"
                          aria-label="Duplicate section"
                          onClick={() => handleDuplicateSection(selectedSection.props.id)}
                          className="grid size-7 place-items-center rounded-sm border border-primary/15 text-foreground/70 hover:text-primary"
                        >
                          <CopySimple size={13} />
                        </button>
                        <button
                          type="button"
                          aria-label="Delete section"
                          onClick={() => handleDeleteSection(selectedSection.props.id)}
                          className="grid size-7 place-items-center rounded-sm border border-red-200 text-red-600 hover:bg-red-50 dark:border-red-500/30 dark:hover:bg-red-950/30"
                        >
                          <Trash size={13} />
                        </button>
                      </div>
                    </div>

                    <div>
                      <h2 className="text-sm font-semibold text-primary">{selectedDef.label}</h2>
                      <p className="mt-0.5 text-xs text-foreground/55">{selectedDef.description}</p>
                    </div>

                    <div className="space-y-3.5 pb-6">
                      {selectedDef.fields.map((field) => (
                        <StudioFieldControl
                          key={field.key}
                          field={field}
                          value={selectedSection.props[field.key] ?? ''}
                          onChange={(val) => updateSectionProp(selectedSection.props.id, field.key, val)}
                        />
                      ))}
                    </div>
                  </div>
                ) : showAddPicker ? (
                  <div className="space-y-4">
                    <div className="flex items-center justify-between border-b border-primary/10 pb-3">
                      <h2 className="text-sm font-semibold text-primary">Add a section</h2>
                      <button
                        type="button"
                        onClick={() => setShowAddPicker(false)}
                        className="text-xs font-medium text-foreground/60 hover:text-primary"
                      >
                        Cancel
                      </button>
                    </div>
                    {(['Signature', 'Content', 'Layout'] as const).map((category) => (
                      <div key={category} className="space-y-2">
                        <p className="text-[11px] font-semibold uppercase tracking-wider text-foreground/45">
                          {category}
                        </p>
                        <div className="space-y-2">
                          {SECTION_CATALOG.filter((def) => def.category === category).map((def) => (
                            <button
                              key={def.type}
                              type="button"
                              onClick={() => handleAddSection(def.type)}
                              className="w-full rounded-card border border-primary/10 bg-background p-3 text-left transition hover:border-primary/40 hover:bg-primary/5"
                            >
                              <p className="text-xs font-semibold text-primary">{def.label}</p>
                              <p className="mt-0.5 text-[11px] leading-relaxed text-foreground/60">
                                {def.description}
                              </p>
                            </button>
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="space-y-3">
                    <div className="flex items-center justify-between">
                      <div>
                        <h2 className="text-sm font-semibold text-primary">Page sections</h2>
                        <p className="text-[11px] text-foreground/55">Click any section to edit or click directly on the preview.</p>
                      </div>
                      <Button
                        size="sm"
                        leftIcon={<Plus size={14} />}
                        onClick={() => setShowAddPicker(true)}
                      >
                        Add
                      </Button>
                    </div>

                    <ul className="space-y-2">
                      {data.content.map((section, idx) => {
                        const def = SECTION_DEFINITION_MAP.get(section.type)
                        const snippet =
                          section.props.title ||
                          section.props.eyebrow ||
                          section.props.leftTitle ||
                          section.props.stat1Value ||
                          section.props.label ||
                          def?.label ||
                          section.type
                        return (
                          <li
                            key={section.props.id}
                            className="flex items-center gap-2 rounded-card border border-primary/10 bg-background p-2.5 transition hover:border-primary/35"
                          >
                            <button
                              type="button"
                              onClick={() => handleSelectSection(section.props.id)}
                              className="min-w-0 flex-1 text-left"
                            >
                              <p className="text-[10px] font-semibold uppercase tracking-wider text-foreground/45">
                                {def?.label ?? section.type}
                              </p>
                              <p className="truncate text-xs font-semibold text-primary">{snippet}</p>
                            </button>
                            <div className="flex shrink-0 items-center gap-0.5">
                              <button
                                type="button"
                                aria-label={`Move ${def?.label ?? section.type} up`}
                                disabled={idx === 0}
                                onClick={() => handleMoveSection(section.props.id, -1)}
                                className="grid size-7 place-items-center rounded-sm text-foreground/50 hover:bg-primary/5 hover:text-primary disabled:opacity-25"
                              >
                                <ArrowUp size={13} />
                              </button>
                              <button
                                type="button"
                                aria-label={`Move ${def?.label ?? section.type} down`}
                                disabled={idx === data.content.length - 1}
                                onClick={() => handleMoveSection(section.props.id, 1)}
                                className="grid size-7 place-items-center rounded-sm text-foreground/50 hover:bg-primary/5 hover:text-primary disabled:opacity-25"
                              >
                                <ArrowDown size={13} />
                              </button>
                              <button
                                type="button"
                                aria-label={`Remove ${def?.label ?? section.type}`}
                                onClick={() => handleDeleteSection(section.props.id)}
                                className="grid size-7 place-items-center rounded-sm text-foreground/45 hover:bg-red-50 hover:text-red-600"
                              >
                                <Trash size={13} />
                              </button>
                            </div>
                          </li>
                        )
                      })}
                    </ul>

                    <div className="rounded-card border border-dashed border-primary/20 bg-primary/[0.03] p-3 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-primary">Collections Directory</span>
                        <span className="text-[11px] text-foreground/60">
                          {publishedCollections.length} live
                          {draftCollectionCount > 0 ? ` · ${draftCollectionCount} draft` : ''}
                        </span>
                      </div>
                      <p className="mt-1 text-[11px] leading-relaxed text-foreground/60">
                        Rendered automatically at the bottom of your public site using your brand palette.
                      </p>
                      <Link
                        to={`/sites/${site.id}/collections`}
                        className="mt-2 inline-block text-xs font-semibold text-primary underline underline-offset-2"
                      >
                        Manage collections →
                      </Link>
                    </div>
                  </div>
                )}
              </>
            )}

            {/* DESIGN & BRAND TAB */}
            {activeTab === 'design' && (
              <div className="space-y-6 pb-8">
                {/* Brand Identity & Logo */}
                <section className="space-y-3">
                  <h2 className="text-xs font-semibold uppercase tracking-wider text-foreground/50">
                    Brand Identity &amp; Crest
                  </h2>
                  <div className="flex items-center gap-3 rounded-card border border-primary/10 bg-background p-3">
                    {logoPreviewSrc ? (
                      <img
                        src={logoPreviewSrc}
                        alt="Site logo preview"
                        className="size-12 shrink-0 rounded-sm border border-primary/10 bg-white object-contain p-1"
                      />
                    ) : (
                      <div className="grid size-12 shrink-0 place-items-center rounded-sm border border-dashed border-primary/20 text-[10px] text-foreground/45">
                        No logo
                      </div>
                    )}
                    <div className="min-w-0 flex-1 space-y-1.5">
                      {site.logo_upload_configured === false ? (
                        <p className="text-[11px] leading-snug text-amber-800 dark:text-amber-300">
                          Direct upload off (configure Cloudinary env vars). Paste an HTTPS or local logo URL below.
                        </p>
                      ) : (
                        <label className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-sm border border-primary/20 bg-surface px-2.5 text-xs font-medium text-primary hover:bg-primary/5">
                          <UploadSimple size={14} />
                          {logoUploading ? 'Uploading…' : logoPreviewSrc ? 'Replace logo' : 'Upload logo'}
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
                      {rootProps.logoUrl && (
                        <button
                          type="button"
                          onClick={() => updateRootProp('logoUrl', '')}
                          className="block text-[11px] text-foreground/55 hover:text-red-600"
                        >
                          Remove logo URL
                        </button>
                      )}
                    </div>
                  </div>

                  <label className="block text-xs font-medium text-foreground/75">
                    Logo / Crest URL
                    <input
                      value={rootProps.logoUrl ?? ''}
                      onChange={(e) => updateRootProp('logoUrl', e.target.value)}
                      placeholder="https://... or /brands/uniuyo-csc-crest.svg"
                      className="mt-1 h-9 w-full rounded-sm border border-primary/15 bg-background px-2.5 text-xs outline-none focus:border-primary"
                    />
                  </label>
                  <label className="block text-xs font-medium text-foreground/75">
                    Header brand title (optional)
                    <input
                      value={rootProps.brandName ?? ''}
                      onChange={(e) => updateRootProp('brandName', e.target.value)}
                      placeholder={site.name}
                      className="mt-1 h-9 w-full rounded-sm border border-primary/15 bg-background px-2.5 text-xs outline-none focus:border-primary"
                    />
                  </label>
                  <label className="block text-xs font-medium text-foreground/75">
                    Tagline / institution subtitle
                    <input
                      value={rootProps.brandTagline ?? ''}
                      onChange={(e) => updateRootProp('brandTagline', e.target.value)}
                      placeholder="University of Uyo · Faculty of Computing"
                      className="mt-1 h-9 w-full rounded-sm border border-primary/15 bg-background px-2.5 text-xs outline-none focus:border-primary"
                    />
                  </label>
                  <label className="block text-xs font-medium text-foreground/75">
                    Top announcement bar
                    <input
                      value={rootProps.announcementText ?? ''}
                      onChange={(e) => updateRootProp('announcementText', e.target.value)}
                      placeholder="2025/2026 Dues & Socials Now Open"
                      className="mt-1 h-9 w-full rounded-sm border border-primary/15 bg-background px-2.5 text-xs outline-none focus:border-primary"
                    />
                  </label>
                  <div className="grid grid-cols-2 gap-2">
                    <label className="block text-xs font-medium text-foreground/75">
                      Header CTA label
                      <input
                        value={rootProps.navCtaLabel ?? ''}
                        onChange={(e) => updateRootProp('navCtaLabel', e.target.value)}
                        placeholder="Pay Dues"
                        className="mt-1 h-9 w-full rounded-sm border border-primary/15 bg-background px-2.5 text-xs outline-none focus:border-primary"
                      />
                    </label>
                    <label className="block text-xs font-medium text-foreground/75">
                      Header CTA link
                      <input
                        value={rootProps.navCtaUrl ?? ''}
                        onChange={(e) => updateRootProp('navCtaUrl', e.target.value)}
                        placeholder="#collections-heading"
                        className="mt-1 h-9 w-full rounded-sm border border-primary/15 bg-background px-2.5 text-xs outline-none focus:border-primary"
                      />
                    </label>
                  </div>
                </section>

                {/* Curated Color Palettes */}
                <section className="space-y-2.5 border-t border-primary/10 pt-5">
                  <h2 className="text-xs font-semibold uppercase tracking-wider text-foreground/50">
                    One-Click Brand Palettes
                  </h2>
                  <div className="grid gap-2">
                    {BRAND_PALETTES.map((palette) => {
                      const active =
                        rootProps.primaryColor?.toLowerCase() === palette.primaryColor.toLowerCase() &&
                        rootProps.accentColor?.toLowerCase() === palette.accentColor.toLowerCase()
                      return (
                        <button
                          key={palette.id}
                          type="button"
                          onClick={() => updatePageData((cur) => applyPaletteToPageData(cur, palette))}
                          className={`flex items-center justify-between gap-3 rounded-card border p-2.5 text-left transition ${
                            active
                              ? 'border-primary bg-primary/5 ring-1 ring-primary'
                              : 'border-primary/10 bg-background hover:border-primary/35'
                          }`}
                        >
                          <div className="min-w-0">
                            <p className="text-xs font-semibold text-primary">{palette.name}</p>
                            <p className="truncate text-[11px] text-foreground/55">{palette.description}</p>
                          </div>
                          <div className="flex shrink-0 -space-x-1">
                            {[palette.primaryColor, palette.accentColor, palette.backgroundColor, palette.textColor].map(
                              (swatch, i) => (
                                <span
                                  key={i}
                                  className="size-4 rounded-full border border-black/15"
                                  style={{ backgroundColor: swatch }}
                                />
                              ),
                            )}
                          </div>
                        </button>
                      )
                    })}
                  </div>
                </section>

                {/* Custom Brand Colors */}
                <section className="space-y-3 border-t border-primary/10 pt-5">
                  <h2 className="text-xs font-semibold uppercase tracking-wider text-foreground/50">
                    Custom Brand Colors
                  </h2>
                  <div className="grid grid-cols-2 gap-3">
                    {(
                      [
                        { key: 'primaryColor', label: 'Primary brand', fallback: '#0B4F32' },
                        { key: 'accentColor', label: 'Accent / Gold', fallback: '#D4A017' },
                        { key: 'backgroundColor', label: 'Page canvas', fallback: '#F7FAF8' },
                        { key: 'surfaceColor', label: 'Card surface', fallback: '#FFFFFF' },
                        { key: 'textColor', label: 'Text ink', fallback: '#0C1F16' },
                      ] as const
                    ).map(({ key, label, fallback }) => (
                      <ColorSwatchInput
                        key={key}
                        label={label}
                        value={safeColor(rootProps[key], fallback)}
                        onChange={(val) => updateRootProp(key, val)}
                      />
                    ))}
                  </div>
                </section>

                {/* Typography Pairing */}
                <section className="space-y-2.5 border-t border-primary/10 pt-5">
                  <h2 className="text-xs font-semibold uppercase tracking-wider text-foreground/50">
                    Typography Pairing
                  </h2>
                  <div className="grid gap-2">
                    {FONT_PAIRINGS.map((pairing) => {
                      const active = rootProps.fontFamily === pairing.id
                      return (
                        <button
                          key={pairing.id}
                          type="button"
                          onClick={() => updateRootProp('fontFamily', pairing.id as FontStyleId)}
                          className={`rounded-card border p-3 text-left transition ${
                            active
                              ? 'border-primary bg-primary/5 ring-1 ring-primary'
                              : 'border-primary/10 bg-background hover:border-primary/35'
                          }`}
                        >
                          <p
                            className="text-base font-semibold text-primary"
                            style={{ fontFamily: pairing.headingFont }}
                          >
                            {pairing.name}
                          </p>
                          <p className="mt-0.5 text-[11px] text-foreground/55">{pairing.subtitle}</p>
                        </button>
                      )
                    })}
                  </div>
                </section>

                {/* Layout & Shape Controls */}
                <section className="space-y-3 border-t border-primary/10 pt-5">
                  <h2 className="text-xs font-semibold uppercase tracking-wider text-foreground/50">
                    Layout &amp; Shape
                  </h2>
                  <div className="grid grid-cols-3 gap-2">
                    <label className="block text-[11px] font-medium text-foreground/70">
                      Header
                      <select
                        value={rootProps.headerStyle || 'glass'}
                        onChange={(e) => updateRootProp('headerStyle', e.target.value as HeaderStyleId)}
                        className="mt-1 h-8 w-full rounded-sm border border-primary/15 bg-background px-1.5 text-xs"
                      >
                        <option value="glass">Glass</option>
                        <option value="solid">Solid</option>
                        <option value="minimal">Minimal</option>
                      </select>
                    </label>
                    <label className="block text-[11px] font-medium text-foreground/70">
                      Buttons
                      <select
                        value={rootProps.buttonRadius || 'rounded'}
                        onChange={(e) => updateRootProp('buttonRadius', e.target.value as ButtonRadiusId)}
                        className="mt-1 h-8 w-full rounded-sm border border-primary/15 bg-background px-1.5 text-xs"
                      >
                        <option value="sharp">Sharp</option>
                        <option value="rounded">Rounded</option>
                        <option value="pill">Pill</option>
                      </select>
                    </label>
                    <label className="block text-[11px] font-medium text-foreground/70">
                      Width
                      <select
                        value={rootProps.pageWidth || 'wide'}
                        onChange={(e) => updateRootProp('pageWidth', e.target.value as PageWidthId)}
                        className="mt-1 h-8 w-full rounded-sm border border-primary/15 bg-background px-1.5 text-xs"
                      >
                        <option value="narrow">Narrow</option>
                        <option value="standard">Standard</option>
                        <option value="wide">Wide</option>
                      </select>
                    </label>
                  </div>
                </section>
              </div>
            )}

            {/* TEMPLATES TAB */}
            {activeTab === 'templates' && (
              <div className="space-y-3 pb-6">
                <div>
                  <h2 className="text-sm font-semibold text-primary">Starter templates</h2>
                  <p className="mt-0.5 text-[11px] leading-relaxed text-foreground/55">
                    Switch your entire design system and layout in one click. Your logo and published collections stay intact.
                  </p>
                </div>
                <div className="space-y-2.5">
                  {templates.map((tpl) => (
                    <div
                      key={tpl.id}
                      className="rounded-card border border-primary/10 bg-background p-3.5"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <p className="text-xs font-semibold text-primary">{tpl.name}</p>
                          <p className="mt-0.5 text-[10px] font-medium uppercase tracking-wider text-foreground/45">
                            {tpl.tone}
                          </p>
                        </div>
                        {tpl.palette && (
                          <div className="flex shrink-0 -space-x-1">
                            {tpl.palette.map((colorHex, idx) => (
                              <span
                                key={idx}
                                className="size-4 rounded-full border border-black/15"
                                style={{ backgroundColor: colorHex }}
                              />
                            ))}
                          </div>
                        )}
                      </div>
                      <p className="mt-2 text-[11px] leading-relaxed text-foreground/65">{tpl.description}</p>
                      {tpl.font_label && (
                        <p className="mt-1.5 text-[10px] text-foreground/45">Fonts: {tpl.font_label}</p>
                      )}
                      <Button
                        size="sm"
                        variant="secondary"
                        className="mt-3 w-full"
                        loading={applyingTemplate === tpl.id}
                        onClick={() => void handleApplyTemplate(tpl.id)}
                      >
                        Apply template
                      </Button>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </aside>

        {/* Right Live Interactive Canvas */}
        <section
          ref={canvasRef}
          aria-label="Live site preview canvas"
          className="min-h-0 flex-1 overflow-y-auto bg-foreground/[0.04] p-3 sm:p-6"
        >
          <div
            className={`mx-auto overflow-hidden rounded-2xl border border-primary/15 bg-white shadow-veil-lg transition-[max-width] duration-300 ${
              viewport === 'mobile'
                ? 'max-w-[390px]'
                : viewport === 'tablet'
                  ? 'max-w-[768px]'
                  : 'max-w-full'
            }`}
          >
            {/* Subtle Browser Chrome Header */}
            <div className="flex items-center justify-between gap-3 border-b border-black/10 bg-neutral-100 px-4 py-2 text-[11px] text-neutral-500">
              <div className="flex items-center gap-1.5" aria-hidden="true">
                <span className="size-2.5 rounded-full bg-neutral-300" />
                <span className="size-2.5 rounded-full bg-neutral-300" />
                <span className="size-2.5 rounded-full bg-neutral-300" />
              </div>
              <span className="truncate rounded-full bg-white px-3 py-0.5 font-mono text-[11px] text-neutral-600 shadow-2xs">
                yourveil.xyz/{site.slug}
              </span>
              <span className="text-[10px] font-medium uppercase tracking-wider text-neutral-400">
                {viewport}
              </span>
            </div>

            <SiteRenderer
              siteName={site.name}
              siteSlug={site.slug}
              data={data}
              collections={publishedCollections}
              publishedAt={site.published_at}
              draftCollectionCount={draftCollectionCount}
              interactivePreview
              selectedSectionId={selectedSectionId}
              onSelectSection={handleSelectSection}
            />
          </div>
        </section>
      </div>
    </div>
  )
}

function ColorSwatchInput({
  label,
  value,
  onChange,
}: {
  label: string
  value: string
  onChange: (next: string) => void
}) {
  const safeHex = /^#[\da-f]{6}$/i.test(value) ? value : '#0B4F32'
  return (
    <label className="block text-[11px] font-medium text-foreground/75">
      {label}
      <div className="mt-1 flex h-9 items-center gap-2 rounded-sm border border-primary/15 bg-background px-2">
        <input
          type="color"
          aria-label={`${label} color picker`}
          value={safeHex}
          onChange={(e) => onChange(e.target.value)}
          className="size-5 shrink-0 cursor-pointer rounded border-0 bg-transparent p-0"
        />
        <input
          type="text"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="min-w-0 flex-1 bg-transparent font-mono text-xs outline-none"
        />
      </div>
    </label>
  )
}

function StudioFieldControl({
  field,
  value,
  onChange,
}: {
  field: InspectorField
  value: string
  onChange: (next: string) => void
}) {
  if (field.kind === 'color') {
    return (
      <ColorSwatchInput
        label={field.label}
        value={safeColor(value, '#0B4F32')}
        onChange={onChange}
      />
    )
  }

  if (field.kind === 'select') {
    return (
      <label className="block text-xs font-medium text-foreground/75">
        {field.label}
        <select
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="mt-1 h-9 w-full rounded-sm border border-primary/15 bg-background px-2 text-xs outline-none focus:border-primary"
        >
          {(field.options ?? []).map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
      </label>
    )
  }

  if (field.kind === 'textarea') {
    return (
      <label className="block text-xs font-medium text-foreground/75">
        {field.label}
        <textarea
          rows={3}
          value={value}
          placeholder={field.placeholder}
          onChange={(e) => onChange(e.target.value)}
          className="mt-1 w-full rounded-sm border border-primary/15 bg-background px-2.5 py-2 text-xs leading-relaxed outline-none focus:border-primary"
        />
      </label>
    )
  }

  return (
    <label className="block text-xs font-medium text-foreground/75">
      {field.label}
      <input
        type="text"
        value={value}
        placeholder={field.placeholder}
        onChange={(e) => onChange(e.target.value)}
        className="mt-1 h-9 w-full rounded-sm border border-primary/15 bg-background px-2.5 text-xs outline-none focus:border-primary"
      />
    </label>
  )
}
