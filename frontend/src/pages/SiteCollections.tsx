import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router'
import {
  ArrowSquareOut,
  ChatCircle,
  Check,
  Clipboard,
  DownloadSimple,
  GlobeHemisphereWest,
  LinkSimple,
  Lock,
  Plus,
  ShareNetwork,
  Tag,
  Trash,
} from '@phosphor-icons/react'
import { Button } from '../components/ui/Button'
import { CollectionShareModal } from '../components/sites/CollectionShareModal'
import {
  CollectionRefundModal,
  type RefundTargetSubmission,
} from '../components/sites/CollectionRefundModal'
import { ReceiptTemplatesPanel } from '../components/sites/ReceiptTemplatesPanel'
import { SiteMembersPanel } from '../components/sites/SiteMembersPanel'
import { TellerReviewPanel } from '../components/sites/TellerReviewPanel'
import { buildWhatsAppCollectionShareUrl } from '../lib/publicCollectionUx'
import { slugifySiteName } from '../lib/siteSlug'
import { getSite, type Site } from '../services/sites'
import {
  createSiteCategory,
  createSiteCollection,
  deleteSiteCategory,
  listCollectionSubmissions,
  listSiteCategories,
  listSiteCollections,
  publishSiteCollection,
  getSiteFossaPayWallet,
  setupSiteFossaPayWallet,
  unpublishSiteCollection,
  updateSiteCollection,
  type CollectionAccessMode,
  type CollectionFieldType,
  type CollectionFormField,
  type CollectionSubmission,
  type CollectionVisibility,
  type SiteCategoryItem,
  type SiteCollection,
  type SiteFossaPayProfile,
  type SiteFossaPayWallet,
} from '../services/siteCollections'

interface FormFieldDraft {
  id: string
  label: string
  type: CollectionFieldType
  required: boolean
  optionsText: string
}

const initialFields: FormFieldDraft[] = [
  { id: 'full_name', label: 'Full name', type: 'text', required: true, optionsText: '' },
  { id: 'email', label: 'Email address', type: 'email', required: true, optionsText: '' },
]

const emptyFossaPayProfile: SiteFossaPayProfile = {
  firstName: '',
  lastName: '',
  middleName: '',
  emailAddress: '',
  mobileNumber: '',
  dateOfBirth: '',
  address: '',
  city: '',
  country: 'Nigeria',
  consent: false,
}

function formatNgn(amount: number) {
  return new Intl.NumberFormat('en-NG', {
    style: 'currency',
    currency: 'NGN',
    maximumFractionDigits: 0,
  }).format(amount)
}

function csvCell(value: string | boolean | null | undefined) {
  const text = value == null ? '' : String(value)
  return `"${text.replaceAll('"', '""')}"`
}

function downloadResponses(
  collection: SiteCollection,
  submissions: CollectionSubmission[],
  includeRefunded: boolean,
) {
  const filtered = includeRefunded
    ? submissions
    : submissions.filter((submission) => submission.payment_status !== 'refunded')
  const header = [
    'Submitted at',
    'Payment status',
    'Refund status',
    'Refunded amount (NGN)',
    'Refund reason',
    'Refund reference',
    'Refunded at',
    ...collection.form_fields.map((field) => field.label),
  ]
  const rows = filtered.map((submission) => [
    submission.created_at,
    submission.payment_status,
    submission.refund_status ?? '',
    submission.refund_amount_ngn ?? '',
    submission.refund_reason_note ?? submission.refund_reason_code ?? '',
    submission.refund_reference ?? '',
    submission.refunded_at ?? '',
    ...collection.form_fields.map((field) => submission.responses[field.id] ?? ''),
  ])
  const content = [header, ...rows].map((row) => row.map(csvCell).join(',')).join('\r\n')
  const url = URL.createObjectURL(new Blob([content], { type: 'text/csv;charset=utf-8' }))
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${collection.slug}-responses${includeRefunded ? '-with-refunds' : ''}.csv`
  anchor.click()
  URL.revokeObjectURL(url)
}

export default function SiteCollections() {
  const { siteId = '' } = useParams()
  const [activeTab, setActiveTab] = useState<'collections' | 'tellers' | 'receipts' | 'admins'>('collections')
  const [site, setSite] = useState<Site | null>(null)
  const [wallet, setWallet] = useState<SiteFossaPayWallet | null>(null)
  const [walletProfile, setWalletProfile] = useState<SiteFossaPayProfile>(emptyFossaPayProfile)
  const [categories, setCategories] = useState<SiteCategoryItem[]>([])
  const [newCategoryName, setNewCategoryName] = useState('')
  const [newCategoryDesc, setNewCategoryDesc] = useState('')
  const [savingCategory, setSavingCategory] = useState(false)
  const [includeRefundedCsv, setIncludeRefundedCsv] = useState(true)
  const [refundTarget, setRefundTarget] = useState<RefundTargetSubmission | null>(null)
  const [deletingCategoryId, setDeletingCategoryId] = useState<string | null>(null)
  const [collections, setCollections] = useState<SiteCollection[]>([])
  const [name, setName] = useState('')
  const [slug, setSlug] = useState('')
  const [slugTouched, setSlugTouched] = useState(false)
  const [description, setDescription] = useState('')
  const [amount, setAmount] = useState('')
  const [categoryId, setCategoryId] = useState<string>('')
  const [visibility, setVisibility] = useState<CollectionVisibility>('public')
  const [accessMode, setAccessMode] = useState<CollectionAccessMode>('restricted')
  const [fields, setFields] = useState<FormFieldDraft[]>(initialFields)
  const [includeForm, setIncludeForm] = useState(true)
  const [feeBearer, setFeeBearer] = useState<'customer' | 'merchant'>('customer')
  const [historicalTellerEnabled, setHistoricalTellerEnabled] = useState(false)
  const [shareCollectionId, setShareCollectionId] = useState<string | null>(null)
  const [submissions, setSubmissions] = useState<Record<string, CollectionSubmission[]>>({})
  const [expandedCollection, setExpandedCollection] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [settingUpWallet, setSettingUpWallet] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [copiedCollectionId, setCopiedCollectionId] = useState<string | null>(null)
  const [copiedWaId, setCopiedWaId] = useState<string | null>(null)

  const publicBase = useMemo(() => {
    if (!site) return ''
    return `${window.location.origin}/${site.slug}/collections/`
  }, [site])

  const loadData = useCallback(async () => {
    if (!siteId) return
    setLoading(true)
    try {
      const [siteDetails, siteCollections, siteWallet, siteCategories] = await Promise.all([
        getSite(siteId),
        listSiteCollections(siteId),
        getSiteFossaPayWallet(siteId),
        listSiteCategories(siteId),
      ])
      setSite(siteDetails)
      setCollections(siteCollections)
      setWallet(siteWallet)
      setCategories(siteCategories)
      setError(null)
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Could not load collections.')
    } finally {
      setLoading(false)
    }
  }, [siteId])

  async function handleCreateCategory(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!siteId || !newCategoryName.trim()) return
    setSavingCategory(true)
    setError(null)
    setNotice(null)
    try {
      const created = await createSiteCategory(siteId, {
        name: newCategoryName.trim(),
        description: newCategoryDesc.trim() || undefined,
        sort_order: categories.length,
      })
      setCategories((current) => [...current, created])
      setNewCategoryName('')
      setNewCategoryDesc('')
      setNotice(`Category “${created.name}” created. You can now assign collections to it.`)
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Could not create category.')
    } finally {
      setSavingCategory(false)
    }
  }

  async function handleDeleteCategory(category: SiteCategoryItem) {
    if (!siteId) return
    if (!window.confirm(`Delete category “${category.name}”? Existing collections in it will become General (uncategorized).`)) {
      return
    }
    setDeletingCategoryId(category.id)
    setError(null)
    setNotice(null)
    try {
      await deleteSiteCategory(siteId, category.id)
      setCategories((current) => current.filter((c) => c.id !== category.id))
      setCollections((current) =>
        current.map((col) =>
          col.category_id === category.id
            ? { ...col, category_id: null, category_name: null, category_slug: null }
            : col,
        ),
      )
      if (categoryId === category.id) setCategoryId('')
      setNotice(`Deleted category “${category.name}”.`)
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Could not delete category.')
    } finally {
      setDeletingCategoryId(null)
    }
  }

  useEffect(() => {
    void loadData()
  }, [loadData])

  function updateField(index: number, patch: Partial<FormFieldDraft>) {
    setFields((current) =>
      current.map((field, fieldIndex) =>
        fieldIndex === index ? { ...field, ...patch } : field,
      ),
    )
  }

  function addField() {
    const id = `field_${fields.length + 1}`
    setFields((current) => [
      ...current,
      { id, label: 'New field', type: 'text', required: false, optionsText: '' },
    ])
  }

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!siteId) return
    setSaving(true)
    setError(null)
    setNotice(null)
    try {
      const formFields: CollectionFormField[] = fields.map((field) => ({
        id: field.id,
        label: field.label.trim(),
        type: field.type,
        required: field.required,
        options: field.type === 'select'
          ? field.optionsText.split(',').map((option) => option.trim()).filter(Boolean)
          : [],
      }))
      const collection = await createSiteCollection(siteId, {
        name: name.trim(),
        slug: slugifySiteName(slug),
        description: description.trim(),
        amount_ngn: Number(amount),
        form_fields: includeForm ? formFields : [],
        fee_bearer: feeBearer,
        historical_teller_enabled: historicalTellerEnabled,
        category_id: categoryId || null,
        visibility,
        access_mode: visibility === 'private' ? accessMode : 'public',
      })
      setCollections((current) => [collection, ...current])
      if (collection.category_id) {
        setCategories((current) =>
          current.map((cat) =>
            cat.id === collection.category_id
              ? { ...cat, collection_count: (cat.collection_count ?? 0) + 1 }
              : cat,
          ),
        )
      }
      setName('')
      setSlug('')
      setSlugTouched(false)
      setDescription('')
      setAmount('')
      setCategoryId('')
      setVisibility('public')
      setAccessMode('restricted')
      setFields(initialFields)
      setIncludeForm(true)
      setFeeBearer('customer')
      setHistoricalTellerEnabled(false)
      setNotice(
        collection.visibility === 'private'
          ? 'Private collection created as a draft. Invite people or copy the secret share link, then publish when ready.'
          : 'Collection created as a draft. Publish it when it is ready to accept payments.',
      )
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Could not create the collection.')
    } finally {
      setSaving(false)
    }
  }

  async function handleWalletSetup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!siteId) return
    setSettingUpWallet(true)
    setError(null)
    setNotice(null)
    try {
      const result = await setupSiteFossaPayWallet(siteId, walletProfile)
      setWallet(result)
      setWalletProfile(emptyFossaPayProfile)
      setNotice('The site FossaPay wallet is ready. FossaPay checkouts will route to this account.')
    } catch (err: unknown) {
      const setupError = err instanceof Error ? err.message : 'Could not set up the site FossaPay wallet.'
      try {
        setWallet(await getSiteFossaPayWallet(siteId))
        setError(setupError)
      } catch (refreshError: unknown) {
        const statusError = refreshError instanceof Error
          ? refreshError.message
          : 'Wallet status could not be refreshed.'
        setError(`${setupError} ${statusError}`)
      }
    } finally {
      setSettingUpWallet(false)
    }
  }

  function updateWalletProfile<K extends keyof SiteFossaPayProfile>(
    key: K,
    value: SiteFossaPayProfile[K],
  ) {
    setWalletProfile((current) => ({ ...current, [key]: value }))
  }

  async function togglePublished(collection: SiteCollection) {
    setError(null)
    try {
      const updated = collection.status === 'published'
        ? await unpublishSiteCollection(siteId, collection.id)
        : await publishSiteCollection(siteId, collection.id)
      setCollections((current) =>
        current.map((item) => item.id === updated.id ? updated : item),
      )
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Could not update collection status.')
    }
  }

  async function patchCollectionSetting(
    collection: SiteCollection,
    patch: {
      fee_bearer?: 'customer' | 'merchant'
      historical_teller_enabled?: boolean
      category_id?: string | null
      visibility?: CollectionVisibility
      access_mode?: CollectionAccessMode
    },
  ) {
    setError(null)
    setNotice(null)
    try {
      const updated = await updateSiteCollection(siteId, collection.id, patch)
      setCollections((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      )
      setNotice(`Updated settings for ${collection.name}.`)
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Could not update collection settings.')
    }
  }

  function effectiveShareUrl(collection: SiteCollection): string {
    if (collection.visibility === 'private' && collection.access_mode === 'link' && collection.share_token) {
      return `${publicBase}${collection.slug}?access=${collection.share_token}`
    }
    return `${publicBase}${collection.slug}`
  }

  async function copyLink(collection: SiteCollection) {
    try {
      await navigator.clipboard.writeText(effectiveShareUrl(collection))
      setCopiedCollectionId(collection.id)
      window.setTimeout(() => setCopiedCollectionId((current) => (current === collection.id ? null : current)), 2200)
      setNotice(
        collection.visibility === 'private'
          ? 'Private collection link copied. Use Share & Invites to manage invited people or reset link access.'
          : 'Collection link copied. Published public collections also appear automatically on your public site.',
      )
      setError(null)
    } catch {
      setError('Could not copy the collection link. Select and copy the URL shown on the card.')
    }
  }

  async function copyWhatsAppCommand(collection: SiteCollection) {
    if (!site) return
    try {
      await navigator.clipboard.writeText(`pay ${site.slug}/${collection.slug}`)
      setCopiedWaId(collection.id)
      window.setTimeout(() => setCopiedWaId((current) => (current === collection.id ? null : current)), 2200)
      setNotice(`WhatsApp command copied: pay ${site.slug}/${collection.slug}`)
      setError(null)
    } catch {
      setError('Could not copy the WhatsApp command.')
    }
  }

  async function toggleSubmissions(collection: SiteCollection) {
    if (expandedCollection === collection.id) {
      setExpandedCollection(null)
      return
    }
    setExpandedCollection(collection.id)
    if (submissions[collection.id]) return
    try {
      const rows = await listCollectionSubmissions(siteId, collection.id)
      setSubmissions((current) => ({ ...current, [collection.id]: rows }))
      setError(null)
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Could not load form responses.')
    }
  }

  return (
    <div className="flex flex-col gap-8">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link to="/sites" className="text-sm text-foreground/55 hover:text-primary">← Your sites</Link>
          {site && <Link to={`/sites/${site.id}/insights`} className="ml-4 text-sm text-foreground/55 hover:text-primary">View financial insights →</Link>}
          <h1 className="mt-3 text-3xl font-semibold tracking-tight text-primary">
            {site ? `${site.name} collections` : 'Payment collections'}
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-foreground/60">
            Publish fixed-amount dues with optional forms, fee settings, customizable receipts, delegated site admins, and opt-in historical teller review.
          </p>
        </div>
        {site && (
          <div className="flex flex-wrap gap-2">
            <a
              href="#create-collection"
              className="inline-flex h-9 items-center rounded-sm bg-primary-action px-3 text-sm font-medium text-white hover:bg-primary-action-hover"
            >
              New collection <Plus size={15} className="ml-1" />
            </a>
            <Link
              to={`/sites/${site.id}/edit`}
              className="inline-flex h-9 items-center gap-2 rounded-sm border border-primary/20 px-3 text-sm font-medium text-primary hover:bg-primary/5"
            >
              Edit site <ArrowSquareOut size={15} />
            </Link>
          </div>
        )}
      </header>

      <nav className="flex flex-wrap gap-2 border-b border-primary/10 pb-3" role="tablist" aria-label="Site collection management">
        {(
          [
            { key: 'collections', label: 'Collections & Wallet' },
            { key: 'tellers', label: 'Historical Tellers' },
            { key: 'receipts', label: 'Receipts & Templates' },
            { key: 'admins', label: 'Site Admins' },
          ] as const
        ).map((t) => (
          <button
            key={t.key}
            type="button"
            role="tab"
            aria-selected={activeTab === t.key}
            onClick={() => setActiveTab(t.key)}
            className={`rounded-pill px-4 py-1.5 text-xs font-semibold transition-colors ${
              activeTab === t.key
                ? 'bg-primary-action text-white'
                : 'bg-primary/5 text-foreground/70 hover:text-primary'
            }`}
          >
            {t.label}
          </button>
        ))}
      </nav>

      {activeTab === 'tellers' && <TellerReviewPanel siteId={siteId} collections={collections} />}
      {activeTab === 'receipts' && <ReceiptTemplatesPanel siteId={siteId} collections={collections} />}
      {activeTab === 'admins' && (
        <SiteMembersPanel siteId={siteId} isOwner={(site?.my_role ?? 'owner') === 'owner'} />
      )}

      {activeTab === 'collections' && (
      <>
      <section id="site-wallet-setup" className="order-4 scroll-mt-6 rounded-panel border border-primary/10 bg-surface p-5 sm:p-7">
        <h2 className="font-semibold text-primary">Site FossaPay wallet</h2>
        {loading ? (
          <p role="status" className="mt-3 text-sm text-foreground/55">Loading wallet status…</p>
        ) : wallet?.status === 'ready' ? (
          <div className="mt-3 flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="text-sm text-foreground/60">
                FossaPay checkouts from this site route to its dedicated wallet.
              </p>
              <p className="mt-3 font-medium text-primary">
                {wallet.bank_name} · {wallet.account_number}
              </p>
              <p className="mt-1 text-xs text-foreground/45">Bank code: {wallet.bank_code}</p>
            </div>
            <span className="rounded-pill bg-emerald-100 px-2.5 py-1 text-xs font-medium text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300">
              Ready
            </span>
          </div>
        ) : wallet && [
          'creating_customer',
          'creating_wallet',
          'creating_split',
          'configuring_split',
          'activating_split',
          'needs_reconciliation',
        ].includes(wallet.status) ? (
          <p role="alert" className="mt-3 text-sm text-amber-800 dark:text-amber-300">
            FossaPay setup may have completed remotely but needs reconciliation. Contact Veil support before retrying.
          </p>
        ) : (site?.my_role ?? 'owner') !== 'owner' ? (
          <p className="mt-3 text-sm text-foreground/60">
            Only the site owner can provision the site’s FossaPay wallet.
          </p>
        ) : (
          <>
            <p className="mt-1 max-w-3xl text-sm text-foreground/55">
              FossaPay requires an individual customer profile to provision each site wallet. Use an email not already used for another FossaPay customer. Veil sends these details to FossaPay for provisioning and does not store the submitted profile.
            </p>
            <form onSubmit={(event) => void handleWalletSetup(event)} className="mt-5 space-y-4">
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                <label className="block text-sm font-medium">
                  First name (no spaces or numbers)
                  <input required value={walletProfile.firstName} onChange={(event) => updateWalletProfile('firstName', event.target.value)} className="mt-2 h-10 w-full rounded-sm border border-primary/15 bg-background px-3 text-sm" />
                </label>
                <label className="block text-sm font-medium">
                  Last name (no spaces or numbers)
                  <input required value={walletProfile.lastName} onChange={(event) => updateWalletProfile('lastName', event.target.value)} className="mt-2 h-10 w-full rounded-sm border border-primary/15 bg-background px-3 text-sm" />
                </label>
                <label className="block text-sm font-medium">
                  Middle name (optional; no spaces or numbers)
                  <input value={walletProfile.middleName} onChange={(event) => updateWalletProfile('middleName', event.target.value)} className="mt-2 h-10 w-full rounded-sm border border-primary/15 bg-background px-3 text-sm" />
                </label>
                <label className="block text-sm font-medium">
                  Email (unique in FossaPay)
                  <input required type="email" value={walletProfile.emailAddress} onChange={(event) => updateWalletProfile('emailAddress', event.target.value)} className="mt-2 h-10 w-full rounded-sm border border-primary/15 bg-background px-3 text-sm" />
                </label>
                <label className="block text-sm font-medium">
                  Mobile number
                  <input required type="tel" value={walletProfile.mobileNumber} onChange={(event) => updateWalletProfile('mobileNumber', event.target.value)} className="mt-2 h-10 w-full rounded-sm border border-primary/15 bg-background px-3 text-sm" />
                </label>
                <label className="block text-sm font-medium">
                  Date of birth
                  <input required type="date" value={walletProfile.dateOfBirth} onChange={(event) => updateWalletProfile('dateOfBirth', event.target.value)} className="mt-2 h-10 w-full rounded-sm border border-primary/15 bg-background px-3 text-sm" />
                </label>
                <label className="block text-sm font-medium sm:col-span-2">
                  Address
                  <input required value={walletProfile.address} onChange={(event) => updateWalletProfile('address', event.target.value)} className="mt-2 h-10 w-full rounded-sm border border-primary/15 bg-background px-3 text-sm" />
                </label>
                <label className="block text-sm font-medium">
                  City
                  <input required value={walletProfile.city} onChange={(event) => updateWalletProfile('city', event.target.value)} className="mt-2 h-10 w-full rounded-sm border border-primary/15 bg-background px-3 text-sm" />
                </label>
                <label className="block text-sm font-medium">
                  Country
                  <input required value={walletProfile.country} onChange={(event) => updateWalletProfile('country', event.target.value)} className="mt-2 h-10 w-full rounded-sm border border-primary/15 bg-background px-3 text-sm" />
                </label>
              </div>
              <label className="flex max-w-3xl items-start gap-2 text-sm text-foreground/65">
                <input
                  required
                  type="checkbox"
                  checked={walletProfile.consent}
                  onChange={(event) => updateWalletProfile('consent', event.target.checked)}
                  className="mt-1"
                />
                <span>I consent to Veil sending these details to FossaPay to create this site’s customer wallet. Veil stores the FossaPay wallet and routing identifiers, not this profile.</span>
              </label>
              <Button type="submit" loading={settingUpWallet} disabled={!walletProfile.consent}>
                Set up FossaPay wallet
              </Button>
            </form>
          </>
        )}
      </section>

      <section id="site-categories" className="order-1 rounded-panel border border-primary/10 bg-surface p-5 sm:p-7">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 font-semibold text-primary">
              <Tag size={18} /> Collection categories
            </h2>
            <p className="mt-1 text-sm text-foreground/55">
              Manually create categories (for example, 100L, 200L, 300L, or Alumni). Subscribers who pick a category get notified first and see their category’s collections at the top of your site.
            </p>
          </div>
          <span className="rounded-pill bg-primary/10 px-2.5 py-0.5 text-xs font-medium text-primary">
            {categories.length} {categories.length === 1 ? 'category' : 'categories'}
          </span>
        </div>

        <form onSubmit={(e) => void handleCreateCategory(e)} className="mt-4 grid gap-3 sm:grid-cols-[14rem_1fr_auto] sm:items-end">
          <label className="block text-xs font-medium">
            Category name
            <input
              required
              maxLength={60}
              value={newCategoryName}
              onChange={(e) => setNewCategoryName(e.target.value)}
              placeholder="e.g. 200L"
              className="mt-1.5 h-10 w-full rounded-sm border border-primary/15 bg-background px-3 text-sm outline-none focus:border-primary"
            />
          </label>
          <label className="block text-xs font-medium">
            Short description <span className="font-normal text-foreground/45">(optional)</span>
            <input
              maxLength={200}
              value={newCategoryDesc}
              onChange={(e) => setNewCategoryDesc(e.target.value)}
              placeholder="e.g. 200 Level Computer Science dues and handouts"
              className="mt-1.5 h-10 w-full rounded-sm border border-primary/15 bg-background px-3 text-sm outline-none focus:border-primary"
            />
          </label>
          <Button type="submit" size="sm" loading={savingCategory} disabled={!newCategoryName.trim()} leftIcon={<Plus size={14} />}>
            Add category
          </Button>
        </form>

        {categories.length > 0 ? (
          <ul className="mt-4 flex flex-wrap gap-2">
            {categories.map((cat) => (
              <li
                key={cat.id}
                className="inline-flex items-center gap-2 rounded-pill border border-primary/15 bg-background px-3 py-1.5 text-xs"
              >
                <span className="font-semibold text-primary">{cat.name}</span>
                {typeof cat.collection_count === 'number' && (
                  <span className="text-foreground/50">
                    · {cat.collection_count}
                  </span>
                )}
                <button
                  type="button"
                  disabled={deletingCategoryId === cat.id}
                  onClick={() => void handleDeleteCategory(cat)}
                  aria-label={`Delete category ${cat.name}`}
                  className="ml-0.5 rounded-full p-0.5 text-foreground/45 hover:bg-red-50 hover:text-red-700 disabled:opacity-40"
                >
                  <Trash size={13} />
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-3 text-xs text-foreground/50">
            No categories created yet. Collections without a category appear under General / All collections.
          </p>
        )}
      </section>

      <section id="create-collection" className="order-2 rounded-panel border border-primary/10 bg-surface p-5 sm:p-7 scroll-mt-6">
        <h2 className="font-semibold text-primary">Create a collection</h2>
        <p className="mt-1 text-sm text-foreground/55">
          Add member details or custom fields. Form responses are saved with each payment for your review.
        </p>
        <form onSubmit={handleCreate} className="mt-5 space-y-5">
          <div className="grid gap-4 md:grid-cols-2">
            <label className="block text-sm font-medium">
              Collection name
              <input
                required
                maxLength={80}
                value={name}
                onChange={(event) => {
                  setName(event.target.value)
                  if (!slugTouched) setSlug(slugifySiteName(event.target.value))
                }}
                placeholder="Faculty dues"
                className="mt-2 h-11 w-full rounded-sm border border-primary/15 bg-background px-3 text-sm outline-none focus:border-primary"
              />
            </label>
            <label className="block text-sm font-medium">
              URL slug
              <div className="mt-2 flex h-11 items-center rounded-sm border border-primary/15 bg-background px-3 text-sm focus-within:border-primary">
                <span className="shrink-0 text-foreground/40">…/collections/</span>
                <input
                  required
                  maxLength={120}
                  value={slug}
                  onChange={(event) => {
                    setSlugTouched(true)
                    setSlug(slugifySiteName(event.target.value))
                  }}
                  className="min-w-0 flex-1 bg-transparent outline-none"
                  aria-label="Collection URL slug"
                />
              </div>
            </label>
          </div>
          <div className="grid gap-4 md:grid-cols-[1fr_16rem]">
            <label className="block text-sm font-medium">
              Description
              <textarea
                maxLength={500}
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                rows={3}
                placeholder="Who should pay these dues and what are they for?"
                className="mt-2 w-full rounded-sm border border-primary/15 bg-background px-3 py-2 text-sm outline-none focus:border-primary"
              />
            </label>
            <label className="block text-sm font-medium">
              Fixed amount (NGN)
              <input
                required
                type="number"
                min="1"
                step="1"
                value={amount}
                onChange={(event) => setAmount(event.target.value)}
                placeholder="5000"
                className="mt-2 h-11 w-full rounded-sm border border-primary/15 bg-background px-3 text-sm outline-none focus:border-primary"
              />
              <span className="mt-1 block text-xs text-foreground/45">Each completed form uses this amount.</span>
            </label>
          </div>

          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-sm font-semibold text-primary">Payer form</h3>
                <p className="text-xs text-foreground/50">Do not ask for card or wallet secret details here.</p>
              </div>
              <label className="flex items-center gap-2 text-xs text-foreground/65">
                <input type="checkbox" checked={includeForm} onChange={(event) => {
                  const enabled = event.target.checked
                  setIncludeForm(enabled)
                  if (enabled && fields.length === 0) setFields(initialFields)
                  if (!enabled) setFields([])
                }} />
                Collect payer details
              </label>
              {includeForm && <button
                type="button"
                onClick={addField}
                disabled={fields.length >= 20}
                className="inline-flex h-8 items-center gap-1 rounded-sm border border-primary/20 px-2.5 text-xs font-medium text-primary disabled:opacity-50"
              >
                <Plus size={14} /> Add field
              </button>}
            </div>
            {!includeForm ? <p className="rounded-sm border border-dashed border-primary/15 p-4 text-xs text-foreground/55">No custom form. Payers will go straight to the fixed-amount checkout.</p> : fields.map((field, index) => (
              <div key={field.id} className="grid gap-3 rounded-sm border border-primary/10 p-3 md:grid-cols-[1fr_10rem_auto_auto] md:items-end">
                <label className="block text-xs font-medium">
                  Field label
                  <input
                    required
                    maxLength={80}
                    value={field.label}
                    onChange={(event) => updateField(index, { label: event.target.value })}
                    className="mt-1.5 h-9 w-full rounded-sm border border-primary/15 bg-background px-2.5 text-sm outline-none focus:border-primary"
                  />
                </label>
                <label className="block text-xs font-medium">
                  Field type
                  <select
                    value={field.type}
                    onChange={(event) => updateField(index, { type: event.target.value as CollectionFieldType })}
                    className="mt-1.5 h-9 w-full rounded-sm border border-primary/15 bg-background px-2 text-sm"
                  >
                    <option value="text">Short text</option>
                    <option value="email">Email</option>
                    <option value="number">Number</option>
                    <option value="select">Dropdown</option>
                    <option value="checkbox">Checkbox</option>
                  </select>
                </label>
                <label className="flex h-9 items-center gap-2 text-xs">
                  <input
                    type="checkbox"
                    checked={field.required}
                    onChange={(event) => updateField(index, { required: event.target.checked })}
                  />
                  Required
                </label>
                <button
                  type="button"
                  aria-label={`Remove ${field.label || 'form'} field`}
                  disabled={false}
                  onClick={() => setFields((current) => current.filter((_, itemIndex) => itemIndex !== index))}
                  className="inline-flex h-9 items-center justify-center rounded-sm px-2 text-foreground/50 hover:bg-red-50 hover:text-red-700 disabled:opacity-30"
                >
                  <Trash size={16} />
                </button>
                {field.type === 'select' && (
                  <label className="block text-xs font-medium md:col-span-2">
                    Dropdown options, separated by commas
                    <input
                      required
                      value={field.optionsText}
                      onChange={(event) => updateField(index, { optionsText: event.target.value })}
                      placeholder="Year 1, Year 2, Year 3"
                      className="mt-1.5 h-9 w-full rounded-sm border border-primary/15 bg-background px-2.5 text-sm outline-none focus:border-primary"
                    />
                  </label>
                )}
              </div>
            ))}
          </div>

          <div className="grid gap-4 rounded-sm border border-primary/10 p-4 sm:grid-cols-2">
            <label className="block text-sm font-medium">
              Category
              <select
                aria-label="Collection category"
                value={categoryId}
                onChange={(event) => setCategoryId(event.target.value)}
                className="mt-2 h-10 w-full rounded-sm border border-primary/15 bg-background px-2 text-sm"
              >
                <option value="">General (All categories)</option>
                {categories.map((cat) => (
                  <option key={cat.id} value={cat.id}>
                    {cat.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="block text-sm font-medium">
              Visibility &amp; access
              <select
                aria-label="Collection visibility"
                value={visibility === 'public' ? 'public' : accessMode}
                onChange={(event) => {
                  const val = event.target.value
                  if (val === 'public') {
                    setVisibility('public')
                    setAccessMode('public')
                  } else {
                    setVisibility('private')
                    setAccessMode(val as CollectionAccessMode)
                  }
                }}
                className="mt-2 h-10 w-full rounded-sm border border-primary/15 bg-background px-2 text-sm"
              >
                <option value="public">Public — Listed on site &amp; notifies subscribers</option>
                <option value="restricted">Private (Restricted) — Only invited people can pay</option>
                <option value="link">Private (Anyone with link) — Secret link grants access</option>
              </select>
            </label>
            <label className="block text-sm font-medium">Checkout fee
              <select value={feeBearer} onChange={(event) => setFeeBearer(event.target.value as 'customer' | 'merchant')} className="mt-2 h-10 w-full rounded-sm border border-primary/15 bg-background px-2 text-sm">
                <option value="customer">Payer pays the fee</option>
                <option value="merchant">Organisation pays the fee</option>
              </select>
            </label>
            <label className="flex items-center gap-2 self-end pb-2 text-sm">
              <input type="checkbox" checked={historicalTellerEnabled} onChange={(event) => setHistoricalTellerEnabled(event.target.checked)} />
              Enable historical teller review for this collection
            </label>
          </div>

          <Button type="submit" loading={saving} disabled={!name.trim() || !slug || !amount}>
            Create draft collection
          </Button>
        </form>
      </section>

      {notice && <p role="status" className="text-sm text-emerald-700 dark:text-emerald-300">{notice}</p>}
      {error && <p role="alert" className="text-sm text-red-700 dark:text-red-300">{error}</p>}

      <section className="order-3">
        <div className="mb-4 flex items-center justify-between gap-4">
          <h2 className="text-lg font-semibold text-primary">Collections</h2>
          <span className="text-xs text-foreground/45">{collections.length} total</span>
        </div>
        {loading ? (
          <p role="status" className="rounded-panel border border-primary/10 bg-surface p-6 text-sm text-foreground/55">
            Loading collections…
          </p>
        ) : collections.length === 0 ? (
          <p className="rounded-panel border border-dashed border-primary/20 bg-surface p-8 text-center text-sm text-foreground/55">
            No collections yet. Create a draft above to get started.
          </p>
        ) : (
          <ul className="space-y-4">
            {collections.map((collection) => {
              const publicUrl = effectiveShareUrl(collection)
              const isPrivate = collection.visibility === 'private'
              const rows = submissions[collection.id]
              const onlineReady = collection.status === 'published' && wallet?.status === 'ready'
              const walletReady = wallet?.status === 'ready'
              const whatsappShareUrl = site
                ? buildWhatsAppCollectionShareUrl({
                    siteName: site.name,
                    collectionName: collection.name,
                    amountNgn: collection.amount_ngn,
                    publicUrl,
                    siteSlug: site.slug,
                    collectionSlug: collection.slug,
                  })
                : '#'
              return (
                <li key={collection.id} className="rounded-panel border border-primary/10 bg-surface p-5">
                  <div className="flex flex-wrap items-start justify-between gap-4">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <h3 className="font-semibold text-primary">{collection.name}</h3>
                        <span className={[
                          'rounded-pill px-2.5 py-0.5 text-xs font-medium',
                          collection.status === 'published'
                            ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300'
                            : 'bg-foreground/5 text-foreground/65',
                        ].join(' ')}>
                          {collection.status === 'published' ? 'Published' : 'Draft'}
                        </span>
                        {isPrivate ? (
                          <span className="inline-flex items-center gap-1 rounded-pill bg-violet-100 px-2.5 py-0.5 text-[11px] font-semibold text-violet-900 dark:bg-violet-500/15 dark:text-violet-300">
                            {collection.access_mode === 'link' ? <LinkSimple size={11} /> : <Lock size={11} />}
                            {collection.access_mode === 'link' ? 'Private · Anyone with link' : 'Private · Invite only'}
                            {typeof collection.invite_count === 'number' && collection.invite_count > 0
                              ? ` (${collection.invite_count})`
                              : ''}
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 rounded-pill bg-primary/5 px-2.5 py-0.5 text-[11px] font-medium text-foreground/70">
                            <GlobeHemisphereWest size={11} /> Public
                          </span>
                        )}
                        {collection.category_name && (
                          <span className="inline-flex items-center gap-1 rounded-pill bg-sky-100 px-2.5 py-0.5 text-[11px] font-semibold text-sky-900 dark:bg-sky-500/15 dark:text-sky-300">
                            <Tag size={11} /> {collection.category_name}
                          </span>
                        )}
                        <span className={[
                          'rounded-pill px-2.5 py-0.5 text-[11px] font-medium',
                          onlineReady
                            ? 'bg-emerald-50 text-emerald-800 ring-1 ring-inset ring-emerald-200 dark:bg-emerald-500/10 dark:text-emerald-300 dark:ring-emerald-500/30'
                            : walletReady
                              ? 'bg-amber-50 text-amber-800 ring-1 ring-inset ring-amber-200 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-500/30'
                              : 'bg-red-50 text-red-700 ring-1 ring-inset ring-red-200 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-500/30',
                        ].join(' ')}>
                          {onlineReady
                            ? 'Online checkout ready'
                            : walletReady
                              ? 'Ready to publish'
                              : 'Wallet setup needed'}
                        </span>
                        <span className="rounded-pill bg-primary/5 px-2.5 py-0.5 text-[11px] font-medium text-foreground/70">
                          {collection.form_fields.length > 0
                            ? `Custom form · ${collection.form_fields.length} ${collection.form_fields.length === 1 ? 'field' : 'fields'}`
                            : 'No form · direct checkout'}
                        </span>
                        {collection.historical_teller_enabled && (
                          <span className="rounded-pill bg-sky-100 px-2.5 py-0.5 text-[11px] font-medium text-sky-900 dark:bg-sky-500/15 dark:text-sky-300">
                            Historical teller enabled
                          </span>
                        )}
                      </div>
                      <p className="mt-1.5 text-sm text-foreground/55">{formatNgn(collection.amount_ngn)} per payer</p>
                      <p className="mt-1.5 break-all text-xs text-foreground/45">
                        {isPrivate && collection.access_mode === 'restricted'
                          ? 'Hidden from public site — send personal invite links via Share & Invites'
                          : publicUrl}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Button
                        type="button"
                        variant="secondary"
                        onClick={() => setShareCollectionId(collection.id)}
                      >
                        <ShareNetwork size={15} /> {isPrivate ? 'Share & Invites' : 'Share'}
                      </Button>
                      {(!isPrivate || collection.access_mode === 'link') && (
                        <Button type="button" variant="secondary" onClick={() => void copyLink(collection)}>
                          {copiedCollectionId === collection.id ? (
                            <><Check size={15} /> Copied!</>
                          ) : (
                            <><Clipboard size={15} /> {isPrivate ? 'Copy secret link' : 'Copy link'}</>
                          )}
                        </Button>
                      )}
                      {site && !isPrivate && (
                        <>
                          <a
                            href={whatsappShareUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex h-9 items-center gap-1.5 rounded-sm border border-primary/20 px-3 text-xs font-medium text-primary hover:bg-primary/5"
                          >
                            <ChatCircle size={15} /> Share on WhatsApp
                          </a>
                          <button
                            type="button"
                            onClick={() => void copyWhatsAppCommand(collection)}
                            className="inline-flex h-9 items-center gap-1 rounded-sm border border-primary/20 px-3 text-xs font-medium text-primary hover:bg-primary/5"
                          >
                            {copiedWaId === collection.id ? 'Cmd copied!' : 'Copy WA cmd'}
                          </button>
                        </>
                      )}
                      <Button
                        type="button"
                        disabled={collection.status !== 'published' && !walletReady}
                        onClick={() => void togglePublished(collection)}
                      >
                        {collection.status === 'published' ? 'Unpublish' : 'Publish'}
                      </Button>
                      {(collection.status === 'published' || collection.historical_teller_enabled) && (
                        <a
                          href={
                            isPrivate && collection.access_mode === 'link' && collection.share_token
                              ? `/${site?.slug}/collections/${collection.slug}?access=${collection.share_token}`
                              : `/${site?.slug}/collections/${collection.slug}`
                          }
                          target="_blank"
                          rel="noopener noreferrer"
                          aria-label={`Open ${collection.name} collection`}
                          className="inline-flex h-9 items-center rounded-sm border border-primary/20 px-3 text-primary hover:bg-primary/5"
                        >
                          <ArrowSquareOut size={16} />
                        </a>
                      )}
                    </div>
                  </div>
                  {!walletReady && collection.status !== 'published' && (
                    <p className="mt-3 rounded-sm border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:border-amber-500/30 dark:bg-amber-950/35 dark:text-amber-200">
                      Finish setting up the site FossaPay wallet before publishing for online checkout.{' '}
                      <a href="#site-wallet-setup" className="font-semibold underline underline-offset-2">
                        Go to wallet setup ↓
                      </a>
                    </p>
                  )}
                  <p className="mt-3 text-xs text-foreground/45">
                    {isPrivate
                      ? 'Private collections are hidden from your public site directory and will never blast public subscribers. Invite payers via email, WhatsApp phone, wallet, or secret link.'
                      : 'Published public collections appear on your public site and notify subscribers following this category.'}
                  </p>
                  <div className="mt-4 flex flex-wrap items-center gap-4 rounded-sm border border-primary/10 bg-background/60 px-3 py-2.5 text-xs">
                    <label className="flex items-center gap-2 font-medium text-foreground/75">
                      Category:
                      <select
                        aria-label={`Category for ${collection.name}`}
                        value={collection.category_id ?? ''}
                        onChange={(e) =>
                          void patchCollectionSetting(collection, {
                            category_id: e.target.value || null,
                          })
                        }
                        className="h-8 rounded-sm border border-primary/15 bg-surface px-2 text-xs"
                      >
                        <option value="">General</option>
                        {categories.map((cat) => (
                          <option key={cat.id} value={cat.id}>
                            {cat.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="flex items-center gap-2 font-medium text-foreground/75">
                      Access:
                      <select
                        aria-label={`Access mode for ${collection.name}`}
                        value={collection.visibility === 'public' ? 'public' : collection.access_mode}
                        onChange={(e) => {
                          const val = e.target.value
                          if (val === 'public') {
                            void patchCollectionSetting(collection, {
                              visibility: 'public',
                              access_mode: 'public',
                            })
                          } else {
                            void patchCollectionSetting(collection, {
                              visibility: 'private',
                              access_mode: val as CollectionAccessMode,
                            })
                          }
                        }}
                        className="h-8 rounded-sm border border-primary/15 bg-surface px-2 text-xs"
                      >
                        <option value="public">Public</option>
                        <option value="restricted">Private · Invite only</option>
                        <option value="link">Private · Anyone with link</option>
                      </select>
                    </label>
                    <label className="flex items-center gap-2 font-medium text-foreground/75">
                      Fee bearer:
                      <select
                        aria-label={`Fee bearer for ${collection.name}`}
                        value={collection.fee_bearer}
                        onChange={(e) =>
                          void patchCollectionSetting(collection, {
                            fee_bearer: e.target.value as 'customer' | 'merchant',
                          })
                        }
                        className="h-8 rounded-sm border border-primary/15 bg-surface px-2 text-xs"
                      >
                        <option value="customer">Payer pays fee</option>
                        <option value="merchant">Organisation pays fee</option>
                      </select>
                    </label>
                    <label className="flex items-center gap-2 font-medium text-foreground/75">
                      <input
                        type="checkbox"
                        checked={Boolean(collection.historical_teller_enabled)}
                        onChange={(e) =>
                          void patchCollectionSetting(collection, {
                            historical_teller_enabled: e.target.checked,
                          })
                        }
                      />
                      Allow historical teller backfill
                    </label>
                  </div>
                  <div className="mt-4 flex flex-wrap items-center gap-3">
                    <button
                      type="button"
                      onClick={() => void toggleSubmissions(collection)}
                      className="text-sm font-medium text-primary hover:underline"
                    >
                      {expandedCollection === collection.id ? 'Hide responses' : 'View responses'}
                    </button>
                    {rows && rows.length > 0 && (
                      <>
                        <label className="inline-flex items-center gap-1.5 text-xs font-medium text-foreground/70">
                          <input
                            type="checkbox"
                            checked={includeRefundedCsv}
                            onChange={(e) => setIncludeRefundedCsv(e.target.checked)}
                          />
                          Include refunded in CSV
                        </label>
                        <button
                          type="button"
                          onClick={() => downloadResponses(collection, rows, includeRefundedCsv)}
                          className="inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline"
                        >
                          <DownloadSimple size={15} /> Export CSV
                        </button>
                      </>
                    )}
                  </div>
                  {expandedCollection === collection.id && (
                    <div className="mt-4 overflow-x-auto border-t border-primary/10 pt-4">
                      {!rows ? (
                        <p className="text-sm text-foreground/50">Loading responses…</p>
                      ) : rows.length === 0 ? (
                        <p className="text-sm text-foreground/50">No responses yet.</p>
                      ) : (
                        <table className="w-full min-w-[36rem] text-left text-sm">
                          <thead>
                            <tr className="text-xs text-foreground/50">
                              <th className="py-2 pr-3">Submitted</th>
                              <th className="py-2 pr-3">Payment</th>
                              {collection.form_fields.map((field) => (
                                <th key={field.id} className="py-2 pr-3">{field.label}</th>
                              ))}
                              <th className="py-2 text-right">Action</th>
                            </tr>
                          </thead>
                          <tbody>
                            {rows.map((row) => {
                              const isPaid =
                                (row.payment_status === 'funded' || row.payment_status === 'claimed') &&
                                !row.refund_status
                              const isRefunded = row.payment_status === 'refunded'
                              const hasPendingRefund = Boolean(
                                row.refund_status && row.refund_status !== 'completed',
                              )
                              return (
                                <tr key={row.id} className="border-t border-primary/5">
                                  <td className="py-2 pr-3">{new Date(row.created_at).toLocaleString()}</td>
                                  <td className="py-2 pr-3">
                                    <span
                                      className={`inline-flex rounded-pill px-2 py-0.5 text-xs font-medium capitalize ${
                                        isRefunded
                                          ? 'bg-sky-100 text-sky-800 dark:bg-sky-500/15 dark:text-sky-300'
                                          : hasPendingRefund
                                            ? 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300'
                                            : row.payment_status === 'funded' || row.payment_status === 'claimed'
                                              ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300'
                                              : 'bg-foreground/10 text-foreground/70'
                                      }`}
                                    >
                                      {hasPendingRefund ? `refund ${row.refund_status}` : row.payment_status}
                                    </span>
                                    {row.refund_reason_note && (
                                      <p className="mt-0.5 text-[11px] text-foreground/55">
                                        {row.refund_reason_note}
                                      </p>
                                    )}
                                  </td>
                                  {collection.form_fields.map((field) => (
                                    <td key={field.id} className="py-2 pr-3">
                                      {String(row.responses[field.id] ?? '')}
                                    </td>
                                  ))}
                                  <td className="py-2 text-right">
                                    {isPaid && (
                                      <button
                                        type="button"
                                        onClick={() =>
                                          setRefundTarget({
                                            siteId,
                                            collectionId: collection.id,
                                            collectionName: collection.name,
                                            submissionId: row.id,
                                            payerLabel:
                                              row.payer_name ||
                                              row.payer_email ||
                                              String(Object.values(row.responses)[0] || 'Payer'),
                                            amountNgn: row.amount_ngn ?? collection.amount_ngn,
                                            paidVia: row.paid_via,
                                          })
                                        }
                                        className="text-xs font-semibold text-primary hover:underline"
                                      >
                                        Refund
                                      </button>
                                    )}
                                  </td>
                                </tr>
                              )
                            })}
                          </tbody>
                        </table>
                      )}
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </section>
      </>
      )}

      {site && shareCollectionId && (() => {
        const activeShare = collections.find((c) => c.id === shareCollectionId)
        if (!activeShare) return null
        return (
          <CollectionShareModal
            siteId={siteId}
            siteSlug={site.slug}
            collection={activeShare}
            onClose={() => setShareCollectionId(null)}
            onCollectionUpdated={(updated) =>
              setCollections((curr) => curr.map((item) => (item.id === updated.id ? updated : item)))
            }
          />
        )
      })()}
      <CollectionRefundModal
        target={refundTarget}
        onClose={() => setRefundTarget(null)}
        onCompleted={async (res) => {
          setNotice(
            res.submission_status === 'refunded'
              ? 'Refund recorded and receipt revoked.'
              : 'FossaPay refund request queued for Veil Ops review.',
          )
          if (refundTarget) {
            const refreshed = await listCollectionSubmissions(siteId, refundTarget.collectionId)
            setSubmissions((curr) => ({ ...curr, [refundTarget.collectionId]: refreshed }))
          }
        }}
      />
    </div>
  )
}
