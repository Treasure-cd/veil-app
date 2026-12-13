import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { ArrowSquareOut, Globe, Plus } from '@phosphor-icons/react'
import { Button } from '../components/ui/Button'
import { slugifySiteName } from '../lib/siteSlug'
import { createSite, listSiteTemplates, listSites, uploadSiteLogo, type SiteSummary, type SiteTemplate } from '../services/sites'

export default function Sites() {
  const navigate = useNavigate()
  const [sites, setSites] = useState<SiteSummary[]>([])
  const [name, setName] = useState('')
  const [slug, setSlug] = useState('')
  const [slugTouched, setSlugTouched] = useState(false)
  const [templates, setTemplates] = useState<SiteTemplate[]>([])
  const [templateId, setTemplateId] = useState('faculty')
  const [loading, setLoading] = useState(true)
  const [creating, setCreating] = useState(false)
  const [uploadingLogoFor, setUploadingLogoFor] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const loadSites = useCallback(async () => {
    try {
      setSites(await listSites())
      setError(null)
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Could not load your sites.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadSites()
  }, [loadSites])

  useEffect(() => {
    void listSiteTemplates().then(setTemplates).catch(() => undefined)
  }, [])

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setCreating(true)
    setNotice(null)
    setError(null)
    try {
      const site = await createSite(name.trim(), slugifySiteName(slug), templateId)
      navigate(`/sites/${site.id}/edit`)
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Could not create your site.')
    } finally {
      setCreating(false)
    }
  }

  async function handleLogoUpload(siteId: string, file: File) {
    setUploadingLogoFor(siteId)
    setNotice(null)
    setError(null)
    try {
      const result = await uploadSiteLogo(siteId, file)
      setSites((current) =>
        current.map((item) =>
          item.id === siteId ? { ...item, logo_url: result.logo_url } : item,
        ),
      )
      setNotice('Logo uploaded and added to the site.')
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Could not upload the logo.')
    } finally {
      setUploadingLogoFor(null)
    }
  }

  const logoUploadUnavailable = sites.some((site) => site.logo_upload_configured === false)

  return (
    <div className="space-y-8">
      <header>
        <h1 className="text-3xl font-semibold tracking-tight text-primary">Your sites</h1>
        <p className="mt-2 max-w-2xl text-sm leading-relaxed text-foreground/60">
          Create a page that feels like yours. Choose its style, then share it at yourveil.xyz.
        </p>
        {notice && <p role="status" className="mt-3 text-sm text-emerald-700 dark:text-emerald-300">{notice}</p>}
      </header>

      <section className="rounded-panel border border-primary/10 bg-surface p-5 sm:p-7">
        <div className="mb-5 flex items-center gap-3">
          <span className="grid size-10 place-items-center rounded-card bg-primary/10 text-primary">
            <Plus size={20} weight="bold" />
          </span>
          <div>
            <h2 className="font-semibold text-primary">Create a site</h2>
            <p className="text-xs text-foreground/50">Start with a name and a shareable address.</p>
          </div>
        </div>

        <div className="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {(templates.length ? templates : [
            { id: 'faculty', name: 'University & Department', description: 'Prestige academic portal with crest header, schedule, leadership, FAQ, and verified dues directory.', tone: 'Academic & Prestigious', font_label: 'Instrument Serif + Plus Jakarta Sans', palette: ['#0B4F32', '#D4A017', '#F7FAF8', '#0C1F16'] },
            { id: 'society', name: 'Tech Society & Socials', description: 'Computing chapter, hackathon, and socials hub with event calendar and fast pass checkout.', tone: 'Modern & Energetic', font_label: 'Space Grotesk + Geist', palette: ['#0B132B', '#10B981', '#F59E0B', '#F8FAFC'] },
            { id: 'community', name: 'Community & Events', description: 'Warm editorial home for clubs, alumni networks, summits, and cultural gatherings.', tone: 'Warm & Editorial', font_label: 'Newsreader + Plus Jakarta Sans', palette: ['#2B1D19', '#C45A3B', '#FDFBF7', '#F5EFE6'] },
            { id: 'storefront', name: 'Modern Storefront', description: 'Sharp obsidian-and-alabaster product and merch showcase built for direct checkout.', tone: 'Bold & Commercial', font_label: 'Space Grotesk + Geist', palette: ['#111111', '#D97706', '#F7F7F5', '#FFFFFF'] },
            { id: 'professional', name: 'Studio & Advisory', description: 'Restrained Swiss editorial page for studios, fellowships, and advisory practices.', tone: 'Calm & Credible', font_label: 'Instrument Serif + Plus Jakarta Sans', palette: ['#1B4332', '#A3824C', '#F6F4EF', '#18181B'] },
          ]).map((template) => (
            <button
              key={template.id}
              type="button"
              aria-pressed={templateId === template.id}
              onClick={() => setTemplateId(template.id)}
              className={`flex flex-col justify-between rounded-card border p-4 text-left transition ${templateId === template.id ? 'border-primary bg-primary/5 ring-1 ring-primary' : 'border-primary/10 hover:border-primary/30'}`}
            >
              <div>
                <div className="flex items-start justify-between gap-2">
                  <span className="text-sm font-semibold text-primary">{template.name}</span>
                  {template.palette && (
                    <span className="flex shrink-0 -space-x-1" aria-hidden="true">
                      {template.palette.map((hex, i) => (
                        <span
                          key={i}
                          className="size-3.5 rounded-full border border-black/15"
                          style={{ backgroundColor: hex }}
                        />
                      ))}
                    </span>
                  )}
                </div>
                <span className="mt-1 block text-[11px] font-medium uppercase tracking-wider text-foreground/45">
                  {template.tone}
                </span>
                <span className="mt-2 block text-xs leading-relaxed text-foreground/60">
                  {template.description}
                </span>
              </div>
              {template.font_label && (
                <span className="mt-3 block border-t border-primary/10 pt-2 text-[10px] font-medium text-foreground/45">
                  {template.font_label}
                </span>
              )}
            </button>
          ))}
        </div>

        <form onSubmit={handleCreate} className="grid gap-4 md:grid-cols-[1fr_1fr_auto] md:items-end">
          <label className="block text-sm font-medium">
            Site name
            <input
              required
              maxLength={80}
              value={name}
              onChange={(event) => {
                const nextName = event.target.value
                setName(nextName)
                if (!slugTouched) setSlug(slugifySiteName(nextName))
              }}
              placeholder="Your brand or project"
              className="mt-2 h-11 w-full rounded-sm border border-primary/15 bg-background px-3 text-sm outline-none focus:border-primary"
            />
          </label>
          <label className="block text-sm font-medium">
            Site address
            <div className="mt-2 flex h-11 items-center rounded-sm border border-primary/15 bg-background px-3 text-sm focus-within:border-primary">
              <span className="shrink-0 text-foreground/40">yourveil.xyz/</span>
              <input
                required
                maxLength={120}
                value={slug}
                onChange={(event) => {
                  setSlugTouched(true)
                  setSlug(slugifySiteName(event.target.value))
                }}
                placeholder="your-brand"
                aria-label="Site URL slug"
                className="min-w-0 flex-1 bg-transparent outline-none"
              />
            </div>
          </label>
          <Button type="submit" loading={creating} disabled={!name.trim() || !slug}>
            Create site
          </Button>
        </form>

        {slug && (
          <p className="mt-3 text-xs text-foreground/45">
            Your page will be at <span className="font-medium text-foreground/70">yourveil.xyz/{slug}</span>
          </p>
        )}
        {error && <p role="alert" className="mt-4 text-sm text-red-700 dark:text-red-300">{error}</p>}
      </section>

      <section aria-labelledby="sites-heading">
        <div className="mb-4 flex items-center justify-between gap-4">
          <h2 id="sites-heading" className="text-lg font-semibold text-primary">Your pages</h2>
          <span className="text-xs text-foreground/45">{sites.length} {sites.length === 1 ? 'site' : 'sites'}</span>
        </div>

        {logoUploadUnavailable && (
          <p role="status" className="mb-4 rounded-card border border-amber-200 bg-amber-50 px-4 py-3 text-xs leading-relaxed text-amber-900 dark:border-amber-500/30 dark:bg-amber-950/35 dark:text-amber-200">
            <strong>Direct logo upload is unavailable in this environment:</strong> configure{' '}
            <code className="font-mono">CLOUDINARY_CLOUD_NAME</code>,{' '}
            <code className="font-mono">CLOUDINARY_API_KEY</code>, and{' '}
            <code className="font-mono">CLOUDINARY_API_SECRET</code> on the backend to enable uploads. You can still set a logo by pasting an HTTPS <strong>Logo URL</strong> in the Page Editor.
          </p>
        )}

        {loading ? (
          <p role="status" className="rounded-panel border border-primary/10 bg-surface p-6 text-sm text-foreground/55">
            Loading your sites…
          </p>
        ) : sites.length === 0 ? (
          <div className="rounded-panel border border-dashed border-primary/20 bg-surface px-6 py-10 text-center">
            <Globe size={28} className="mx-auto text-primary/50" />
            <p className="mt-3 font-medium text-primary">Your next page starts here</p>
            <p className="mt-1 text-sm text-foreground/55">Create a site above to design and publish your first page.</p>
          </div>
        ) : (
          <ul className="grid gap-3 lg:grid-cols-2">
            {sites.map((site) => (
              <li key={site.id} className="rounded-panel border border-primary/10 bg-surface p-5">
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div className="flex min-w-0 items-center gap-3">
                    {site.logo_url && (
                      <img
                        src={site.logo_url}
                        alt={`${site.name} logo`}
                        className="size-10 shrink-0 rounded-card border border-primary/10 bg-background object-contain p-1"
                      />
                    )}
                    <div className="min-w-0">
                      <h3 className="truncate font-semibold text-primary">{site.name}</h3>
                      <p className="mt-1 truncate text-sm text-foreground/55">yourveil.xyz/{site.slug}</p>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span
                      className={[
                        'rounded-pill px-2.5 py-1 text-xs font-medium',
                        site.status === 'published'
                          ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300'
                          : 'bg-foreground/5 text-foreground/60',
                      ].join(' ')}
                    >
                      {site.status === 'published' ? 'Published' : 'Draft'}
                    </span>
                    <span className="rounded-pill bg-primary/5 px-2.5 py-1 text-[11px] font-medium text-foreground/60">
                      {site.logo_url ? 'Logo set' : 'No logo'}
                    </span>
                  </div>
                </div>
                <div className="mt-5 flex flex-wrap gap-2">
                  <Link
                    to={`/sites/${site.id}/edit`}
                    className="inline-flex h-9 items-center rounded-sm bg-primary-action px-3 text-sm font-medium text-white hover:bg-primary-action-hover"
                  >
                    Edit page
                  </Link>
                  <Link
                    to={`/sites/${site.id}/collections`}
                    className="inline-flex h-9 items-center rounded-sm border border-primary/20 px-3 text-sm font-medium text-primary hover:bg-primary/5"
                  >
                    Collections
                  </Link>
                  <Link
                    to={`/sites/${site.id}/collections#create-collection`}
                    className="inline-flex h-9 items-center rounded-sm border border-primary/20 px-3 text-sm font-medium text-primary hover:bg-primary/5"
                  >
                    New collection
                  </Link>
                  {site.logo_upload_configured === false ? (
                    <span
                      title="Configure Cloudinary environment variables on the backend to enable direct logo uploads"
                      className="inline-flex h-9 cursor-not-allowed items-center rounded-sm border border-primary/15 px-3 text-sm font-medium text-foreground/40"
                    >
                      Logo upload off
                    </span>
                  ) : (
                    <label className="inline-flex h-9 cursor-pointer items-center rounded-sm border border-primary/20 px-3 text-sm font-medium text-primary hover:bg-primary/5">
                      {uploadingLogoFor === site.id
                        ? 'Uploading logo…'
                        : site.logo_url
                          ? 'Replace logo'
                          : 'Upload logo'}
                      <input
                        type="file"
                        accept="image/png,image/jpeg,image/webp,image/svg+xml"
                        className="sr-only"
                        disabled={uploadingLogoFor === site.id}
                        onChange={(event) => {
                          const file = event.target.files?.[0]
                          event.target.value = ''
                          if (file) void handleLogoUpload(site.id, file)
                        }}
                      />
                    </label>
                  )}
                  <Link
                    to={`/sites/${site.id}/insights`}
                    className="inline-flex h-9 items-center rounded-sm border border-primary/20 px-3 text-sm font-medium text-primary hover:bg-primary/5"
                  >
                    Insights
                  </Link>
                  {site.status === 'published' && (
                    <a
                      href={`/${site.slug}`}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex h-9 items-center gap-2 rounded-sm border border-primary/20 px-3 text-sm font-medium text-primary hover:bg-primary/5"
                    >
                      View page <ArrowSquareOut size={15} />
                    </a>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
