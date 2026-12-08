import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { ArrowSquareOut, Globe, Plus } from '@phosphor-icons/react'
import { Button } from '../components/ui/Button'
import { slugifySiteName } from '../lib/siteSlug'
import { createSite, listSiteTemplates, listSites, type SiteSummary, type SiteTemplate } from '../services/sites'

export default function Sites() {
  const navigate = useNavigate()
  const [sites, setSites] = useState<SiteSummary[]>([])
  const [name, setName] = useState('')
  const [slug, setSlug] = useState('')
  const [slugTouched, setSlugTouched] = useState(false)
  const [templates, setTemplates] = useState<SiteTemplate[]>([])
  const [templateId, setTemplateId] = useState('community')
  const [loading, setLoading] = useState(true)
  const [creating, setCreating] = useState(false)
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

  return (
    <div className="space-y-8">
      <header>
        <h1 className="text-3xl font-semibold tracking-tight text-primary">Your sites</h1>
        <p className="mt-2 max-w-2xl text-sm leading-relaxed text-foreground/60">
          Create a page that feels like yours. Choose its style, then share it at veil.xyz.
        </p>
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

        <div className="mb-5 grid gap-3 md:grid-cols-3">
          {(templates.length ? templates : [
            { id: 'community', name: 'Community & events', description: 'Warm and welcoming.', tone: 'Warm' },
            { id: 'storefront', name: 'Storefront', description: 'Bold and practical.', tone: 'Bold' },
            { id: 'professional', name: 'Professional profile', description: 'Calm and credible.', tone: 'Calm' },
          ]).map((template) => (
            <button
              key={template.id}
              type="button"
              onClick={() => setTemplateId(template.id)}
              className={`rounded-card border p-4 text-left transition ${templateId === template.id ? 'border-primary bg-primary/5 ring-1 ring-primary' : 'border-primary/10 hover:border-primary/30'}`}
            >
              <span className="text-sm font-semibold text-primary">{template.name}</span>
              <span className="mt-1 block text-xs leading-relaxed text-foreground/55">{template.description}</span>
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
              <span className="shrink-0 text-foreground/40">veil.xyz/</span>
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
            Your page will be at <span className="font-medium text-foreground/70">veil.xyz/{slug}</span>
          </p>
        )}
        {error && <p role="alert" className="mt-4 text-sm text-red-700 dark:text-red-300">{error}</p>}
      </section>

      <section aria-labelledby="sites-heading">
        <div className="mb-4 flex items-center justify-between gap-4">
          <h2 id="sites-heading" className="text-lg font-semibold text-primary">Your pages</h2>
          <span className="text-xs text-foreground/45">{sites.length} {sites.length === 1 ? 'site' : 'sites'}</span>
        </div>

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
                  <div className="min-w-0">
                    <h3 className="truncate font-semibold text-primary">{site.name}</h3>
                    <p className="mt-1 truncate text-sm text-foreground/55">veil.xyz/{site.slug}</p>
                  </div>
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
