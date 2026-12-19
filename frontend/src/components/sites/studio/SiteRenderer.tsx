import { useMemo, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import {
  ArrowRight,
  CalendarBlank,
  CaretDown,
  Clock,
  EnvelopeSimple,
  Lightning,
  Lock,
  MagnifyingGlass,
  MapPin,
  Receipt,
  ShieldCheck,
  Sparkle,
  Star,
  Tag,
} from '@phosphor-icons/react'
import { safeSiteLinkUrl } from '../../../lib/publicCollectionUx'
import type {
  InvitedPrivateCollection,
  PublicSiteCategory,
  PublicSiteCollection,
} from '../../../services/sites'
import { PoweredByVeilFooter } from '../PoweredByVeilFooter'
import {
  buttonRadiusClass,
  containerMaxWidthClass,
  isLightColor,
  resolveFontStacks,
  safeAssetUrl,
  safeColor,
  type SitePageData,
  type SiteRootProps,
  type SiteSection,
} from './schema'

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

function initialsOf(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return 'EX'
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase()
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

export interface SiteRendererProps {
  siteName: string
  siteSlug: string
  data: SitePageData
  collections: PublicSiteCollection[]
  categories?: PublicSiteCategory[]
  myCategories?: PublicSiteCategory[]
  myPrivateInvites?: InvitedPrivateCollection[]
  publishedAt?: string | null
  draftCollectionCount?: number
  interactivePreview?: boolean
  selectedSectionId?: string | null
  onSelectSection?: (sectionId: string) => void
}

export function SiteRenderer({
  siteName,
  siteSlug,
  data,
  collections,
  categories = [],
  myCategories = [],
  myPrivateInvites = [],
  publishedAt,
  draftCollectionCount = 0,
  interactivePreview = false,
  selectedSectionId = null,
  onSelectSection,
}: SiteRendererProps) {
  const [selectedCategoryFilter, setSelectedCategoryFilter] = useState<string>('all')
  const [collectionSearch, setCollectionSearch] = useState('')

  const hasMyCategories = myCategories.length > 0
  const hasUncategorized = useMemo(
    () => collections.some((c) => !c.category_id),
    [collections],
  )
  const filteredCollections = useMemo(() => {
    const query = collectionSearch.trim().toLowerCase()
    return collections.filter((col) => {
      if (selectedCategoryFilter === 'my_categories') {
        if (!col.in_my_category) return false
      } else if (selectedCategoryFilter === 'general') {
        if (col.category_id) return false
      } else if (selectedCategoryFilter !== 'all') {
        if (col.category_id !== selectedCategoryFilter) return false
      }
      if (!query) return true
      return (
        col.name.toLowerCase().includes(query) ||
        (col.description ?? '').toLowerCase().includes(query) ||
        (col.category_name ?? '').toLowerCase().includes(query)
      )
    })
  }, [collections, selectedCategoryFilter, collectionSearch])
  const root: SiteRootProps = data?.root?.props ?? {}
  const pageBg = safeColor(root.backgroundColor, '#F7FAF8')
  const surfaceBg = safeColor(root.surfaceColor, '#FFFFFF')
  const pageText = safeColor(root.textColor, '#0C1F16')
  const primaryColor = safeColor(root.primaryColor, '#0B4F32')
  const accentColor = safeColor(root.accentColor, '#D4A017')
  const primaryOnDark = isLightColor(primaryColor) ? '#0F172A' : '#FFFFFF'
  const accentInk = isLightColor(accentColor) ? '#111827' : '#FFFFFF'
  const { headingFont, bodyFont } = resolveFontStacks(root.fontFamily)
  const containerWidth = containerMaxWidthClass(root.pageWidth)
  const btnRadius = buttonRadiusClass(root.buttonRadius)
  const logoSrc = safeAssetUrl(root.logoUrl)
  const displayName = root.brandName?.trim() || siteName
  const tagline = root.brandTagline?.trim() || ''
  const navCtaLabel = root.navCtaLabel?.trim() || 'Collections'
  const navCtaLink = safeSiteLinkUrl(root.navCtaUrl || '#collections-heading')
  const announcementText = root.announcementText?.trim() || ''
  const announcementLink = safeSiteLinkUrl(root.announcementHref || '#collections-heading')

  const sections = Array.isArray(data?.content) ? data.content : []
  const hasSchedule = sections.some((section) => section.type === 'ScheduleBlock')
  const hasTeam = sections.some((section) => section.type === 'TeamBlock')
  const hasFaq = sections.some((section) => section.type === 'FaqBlock')
  const hasContact = sections.some((section) => section.type === 'ContactBanner')

  const timestamps = [
    publishedAt,
    ...collections.map((collection) => collection.published_at),
  ]
    .filter((value): value is string => Boolean(value))
    .map((value) => new Date(value).getTime())
    .filter((ms) => !Number.isNaN(ms))
  const lastUpdatedLabel =
    timestamps.length > 0 ? formatShortDate(new Date(Math.max(...timestamps)).toISOString()) : null

  const headerStyle = root.headerStyle || 'glass'
  const headerClasses =
    headerStyle === 'minimal'
      ? 'border-b border-black/8 bg-transparent'
      : headerStyle === 'solid'
        ? 'border-b border-black/10'
        : 'sticky top-0 z-30 border-b border-black/10 backdrop-blur-md'

  return (
    <div
      className="min-h-full w-full antialiased"
      style={{
        backgroundColor: pageBg,
        color: pageText,
        fontFamily: bodyFont,
      }}
    >
      {/* Top Announcement Ribbon */}
      {announcementText && (
        <div
          className="px-4 py-2.5 text-center text-xs font-medium tracking-wide"
          style={{
            backgroundColor: primaryColor,
            color: primaryOnDark,
          }}
        >
          <div className={`mx-auto flex ${containerWidth} flex-wrap items-center justify-center gap-2`}>
            <span
              className="inline-block size-1.5 rounded-full"
              style={{ backgroundColor: accentColor }}
              aria-hidden="true"
            />
            <span>{announcementText}</span>
            {announcementLink && !interactivePreview && (
              <a
                href={announcementLink.href}
                target={announcementLink.external ? '_blank' : undefined}
                rel={announcementLink.external ? 'noopener noreferrer' : undefined}
                className="inline-flex items-center gap-1 font-semibold underline decoration-current/40 underline-offset-4 hover:decoration-current"
                style={{ color: isLightColor(primaryColor) ? primaryOnDark : accentColor }}
              >
                Explore <ArrowRight size={12} aria-hidden="true" />
              </a>
            )}
          </div>
        </div>
      )}

      {/* Brand Navigation Header */}
      <header
        className={headerClasses}
        style={{
          backgroundColor:
            headerStyle === 'minimal'
              ? 'transparent'
              : headerStyle === 'solid'
                ? surfaceBg
                : `${surfaceBg}E6`,
        }}
      >
        <div className={`mx-auto flex ${containerWidth} items-center justify-between gap-4 px-5 py-3.5 sm:px-8`}>
          <div className="flex min-w-0 items-center gap-3">
            {logoSrc ? (
              <img
                src={logoSrc}
                alt={`${displayName} crest`}
                className="size-11 shrink-0 object-contain sm:size-12"
              />
            ) : (
              <span
                aria-hidden="true"
                className="grid size-10 shrink-0 place-items-center rounded-xl text-sm font-bold tracking-tight shadow-xs"
                style={{ backgroundColor: primaryColor, color: primaryOnDark }}
              >
                {initialsOf(displayName)}
              </span>
            )}
            <div className="min-w-0">
              <p
                className="truncate text-sm font-semibold tracking-tight sm:text-base"
                style={{ fontFamily: headingFont }}
              >
                {displayName}
              </p>
              {tagline && (
                <p className="truncate text-[11px] opacity-65 sm:text-xs">{tagline}</p>
              )}
            </div>
          </div>

          <nav aria-label="Site navigation" className="hidden items-center gap-6 text-xs font-medium opacity-80 lg:flex">
            {hasSchedule && (
              <a href="#schedule" className="transition-opacity hover:opacity-100">
                Schedule
              </a>
            )}
            {hasTeam && (
              <a href="#team" className="transition-opacity hover:opacity-100">
                Leadership
              </a>
            )}
            {hasFaq && (
              <a href="#faq" className="transition-opacity hover:opacity-100">
                FAQ
              </a>
            )}
            <a href="#collections-heading" className="transition-opacity hover:opacity-100">
              Collections
            </a>
            {hasContact && (
              <a href="#contact" className="transition-opacity hover:opacity-100">
                Contact
              </a>
            )}
          </nav>

          <div className="flex shrink-0 items-center gap-2.5">
            {!interactivePreview && (
              <Link
                to="/my-collections"
                className="hidden items-center gap-1.5 px-2.5 py-2 text-xs font-medium opacity-75 transition-opacity hover:opacity-100 sm:inline-flex"
              >
                <Receipt size={14} aria-hidden="true" />
                Receipts
              </Link>
            )}
            {navCtaLink && (
              <a
                href={interactivePreview ? undefined : navCtaLink.href}
                target={!interactivePreview && navCtaLink.external ? '_blank' : undefined}
                rel={!interactivePreview && navCtaLink.external ? 'noopener noreferrer' : undefined}
                onClick={interactivePreview ? (e) => e.preventDefault() : undefined}
                className={`inline-flex h-9 items-center gap-1.5 px-4 text-xs font-semibold shadow-xs transition-transform hover:-translate-y-px sm:h-10 sm:px-5 sm:text-sm ${btnRadius}`}
                style={{ backgroundColor: primaryColor, color: primaryOnDark }}
              >
                {navCtaLabel}
                <ArrowRight size={14} aria-hidden="true" />
              </a>
            )}
          </div>
        </div>
      </header>

      {/* Main Content Sections */}
      <main>
        {sections.map((section, index) => {
          const sectionId = section.props?.id || `section-${index}`
          const isSelected = interactivePreview && selectedSectionId === sectionId
          const content = renderSection(section, {
            headingFont,
            bodyFont,
            containerWidth,
            btnRadius,
            pageBg,
            surfaceBg,
            pageText,
            primaryColor,
            accentColor,
            primaryOnDark,
            accentInk,
            displayName,
            collectionsCount: collections.length,
            interactivePreview,
          })

          if (!interactivePreview) {
            return <div key={sectionId}>{content}</div>
          }

          return (
            <div
              key={sectionId}
              data-section-id={sectionId}
              onClick={() => onSelectSection?.(sectionId)}
              className={`group relative cursor-pointer transition-shadow ${
                isSelected
                  ? 'ring-2 ring-inset ring-sky-500'
                  : 'hover:ring-2 hover:ring-inset hover:ring-sky-400/50'
              }`}
            >
              <span
                className={`pointer-events-none absolute top-2 right-3 z-20 rounded-full px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider shadow-xs transition-opacity ${
                  isSelected
                    ? 'bg-sky-600 text-white opacity-100'
                    : 'bg-neutral-900/80 text-white opacity-0 group-hover:opacity-100'
                }`}
              >
                {section.type}
              </span>
              {content}
            </div>
          )
        })}

        {/* Branded Collections Directory Section */}
        <section
          id="collections"
          aria-labelledby="collections-heading"
          className="border-t border-black/10 px-5 py-16 sm:px-8 sm:py-24"
          style={{ backgroundColor: pageBg, color: pageText }}
        >
          <div className={`mx-auto w-full ${containerWidth}`}>
            <div className="mb-10 flex flex-wrap items-end justify-between gap-6">
              <div className="max-w-2xl">
                <div className="flex flex-wrap items-center gap-2 text-xs font-semibold uppercase tracking-[0.16em]">
                  <span
                    className="inline-flex items-center gap-1.5 rounded-full px-3 py-1"
                    style={{
                      backgroundColor: `${primaryColor}14`,
                      color: primaryColor,
                    }}
                  >
                    <Sparkle size={12} weight="fill" aria-hidden="true" />
                    Open now
                  </span>
                  <span className="opacity-65">
                    {collections.length} {collections.length === 1 ? 'collection' : 'collections'}
                  </span>
                  {interactivePreview && draftCollectionCount > 0 && (
                    <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-[11px] font-medium normal-case tracking-normal text-amber-900">
                      {draftCollectionCount} draft hidden publicly
                    </span>
                  )}
                  {lastUpdatedLabel && (
                    <>
                      <span aria-hidden="true" className="opacity-35">·</span>
                      <span className="opacity-65">Updated {lastUpdatedLabel}</span>
                    </>
                  )}
                </div>
                <h2
                  id="collections-heading"
                  className="mt-4 scroll-mt-24 text-3xl font-semibold tracking-tight sm:text-5xl"
                  style={{ fontFamily: headingFont }}
                >
                  Open Collections &amp; Payments
                </h2>
                <p className="mt-3 text-sm leading-relaxed opacity-75 sm:text-base">
                  Choose a collection below to review the amount, complete any required details, and receive an instant verified receipt.
                </p>
              </div>
              {!interactivePreview && (
                <Link
                  to="/my-collections"
                  className={`inline-flex h-10 items-center gap-2 border border-black/15 px-4 text-xs font-semibold transition-colors hover:bg-black/5 ${btnRadius}`}
                  style={{ backgroundColor: surfaceBg }}
                >
                  <Receipt size={15} aria-hidden="true" />
                  Already paid? View your receipts
                </Link>
              )}
            </div>

            {/* Invited Private Collections for Signed-in Users */}
            {!interactivePreview && myPrivateInvites.length > 0 && (
              <div
                aria-label="Private collections you were invited to"
                className="mb-10 rounded-2xl border border-violet-200 bg-violet-50/70 p-5 sm:p-6"
              >
                <div className="flex flex-wrap items-center gap-2 text-xs font-semibold uppercase tracking-[0.14em] text-violet-900">
                  <Lock size={14} weight="fill" aria-hidden="true" />
                  <span>Invited private collections</span>
                  <span className="rounded-full bg-violet-200/70 px-2 py-0.5 text-[11px] normal-case tracking-normal">
                    {myPrivateInvites.length}
                  </span>
                </div>
                <p className="mt-1.5 text-xs text-violet-950/75">
                  Only visible to you because the site admin invited your account.
                </p>
                <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                  {myPrivateInvites.map((inv) => (
                    <Link
                      key={inv.invite_id}
                      to={inv.pay_path}
                      className="group flex flex-col justify-between rounded-xl border border-violet-200/80 bg-white p-5 shadow-xs transition hover:-translate-y-0.5 hover:border-violet-400 hover:shadow-sm"
                    >
                      <div>
                        <div className="flex items-start justify-between gap-2">
                          <h3 className="text-base font-semibold text-neutral-900">{inv.name}</h3>
                          <span className="shrink-0 rounded-full bg-violet-100 px-2.5 py-0.5 text-xs font-bold tabular-nums text-violet-900">
                            {formatNgn(inv.amount_ngn)}
                          </span>
                        </div>
                        <div className="mt-2 flex flex-wrap gap-1.5">
                          <span className="inline-flex items-center gap-1 rounded-full bg-violet-100 px-2 py-0.5 text-[10px] font-semibold text-violet-900">
                            <Lock size={10} weight="fill" /> Private invite
                          </span>
                          {inv.category_name && (
                            <span className="inline-flex items-center gap-1 rounded-full bg-neutral-100 px-2 py-0.5 text-[10px] font-medium text-neutral-700">
                              <Tag size={10} /> {inv.category_name}
                            </span>
                          )}
                          {inv.invite_status === 'paid' && (
                            <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-semibold text-emerald-800">
                              Paid
                            </span>
                          )}
                        </div>
                        {inv.description && (
                          <p className="mt-2.5 line-clamp-2 text-xs text-neutral-600">{inv.description}</p>
                        )}
                      </div>
                      <span className="mt-4 inline-flex items-center gap-1.5 text-xs font-semibold text-violet-900 group-hover:underline">
                        {inv.has_form ? 'Fill form & pay' : 'Pay now'}
                        <ArrowRight size={13} />
                      </span>
                    </Link>
                  ))}
                </div>
              </div>
            )}

            {/* Category filter bar & search (personalized category-first for signed-in subscribers) */}
            {collections.length > 0 && !interactivePreview && (categories.length > 0 || collections.length > 1) && (
              <div className="mb-8 space-y-3">
                {hasMyCategories && (
                  <div className="flex flex-wrap items-center gap-2 rounded-xl border border-black/10 px-4 py-2.5 text-xs" style={{ backgroundColor: surfaceBg }}>
                    <Star size={14} weight="fill" style={{ color: primaryColor }} aria-hidden="true" />
                    <span>
                      Showing your subscribed {myCategories.length === 1 ? 'category' : 'categories'} first:{' '}
                      <strong>{myCategories.map((c) => c.name).join(', ')}</strong>. You can switch categories or search all collections below.
                    </span>
                  </div>
                )}
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-wrap items-center gap-2" role="tablist" aria-label="Filter collections by category">
                    {hasMyCategories && (
                      <button
                        type="button"
                        role="tab"
                        aria-selected={selectedCategoryFilter === 'my_categories'}
                        onClick={() => setSelectedCategoryFilter('my_categories')}
                        className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                          selectedCategoryFilter === 'my_categories'
                            ? 'shadow-xs'
                            : 'border border-black/12 hover:bg-black/5'
                        }`}
                        style={
                          selectedCategoryFilter === 'my_categories'
                            ? { backgroundColor: primaryColor, color: primaryOnDark }
                            : { backgroundColor: surfaceBg }
                        }
                      >
                        <Star size={12} weight="fill" />
                        My category ({myCategories.map((c) => c.name).join(', ')})
                      </button>
                    )}
                    <button
                      type="button"
                      role="tab"
                      aria-selected={selectedCategoryFilter === 'all'}
                      onClick={() => setSelectedCategoryFilter('all')}
                      className={`rounded-full px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                        selectedCategoryFilter === 'all'
                          ? 'shadow-xs'
                          : 'border border-black/12 hover:bg-black/5'
                      }`}
                      style={
                        selectedCategoryFilter === 'all'
                          ? { backgroundColor: primaryColor, color: primaryOnDark }
                          : { backgroundColor: surfaceBg }
                      }
                    >
                      All collections ({collections.length})
                    </button>
                    {categories.map((cat) => (
                      <button
                        key={cat.id}
                        type="button"
                        role="tab"
                        aria-selected={selectedCategoryFilter === cat.id}
                        onClick={() => setSelectedCategoryFilter(cat.id)}
                        className={`inline-flex items-center gap-1 rounded-full px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                          selectedCategoryFilter === cat.id
                            ? 'shadow-xs'
                            : 'border border-black/12 hover:bg-black/5'
                        }`}
                        style={
                          selectedCategoryFilter === cat.id
                            ? { backgroundColor: primaryColor, color: primaryOnDark }
                            : { backgroundColor: surfaceBg }
                        }
                      >
                        <Tag size={11} />
                        {cat.name}
                        {typeof cat.collection_count === 'number' && (
                          <span className="opacity-70">({cat.collection_count})</span>
                        )}
                      </button>
                    ))}
                    {hasUncategorized && categories.length > 0 && (
                      <button
                        type="button"
                        role="tab"
                        aria-selected={selectedCategoryFilter === 'general'}
                        onClick={() => setSelectedCategoryFilter('general')}
                        className={`rounded-full px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                          selectedCategoryFilter === 'general'
                            ? 'shadow-xs'
                            : 'border border-black/12 hover:bg-black/5'
                        }`}
                        style={
                          selectedCategoryFilter === 'general'
                            ? { backgroundColor: primaryColor, color: primaryOnDark }
                            : { backgroundColor: surfaceBg }
                        }
                      >
                        General
                      </button>
                    )}
                  </div>

                  <label className="relative flex min-w-52 items-center">
                    <MagnifyingGlass size={14} className="pointer-events-none absolute left-3 opacity-55" aria-hidden="true" />
                    <input
                      type="search"
                      aria-label="Find collections"
                      value={collectionSearch}
                      onChange={(e) => setCollectionSearch(e.target.value)}
                      placeholder="Find a collection…"
                      className="h-9 w-full rounded-full border border-black/15 pl-8 pr-3 text-xs outline-none focus:border-black/40"
                      style={{ backgroundColor: surfaceBg }}
                    />
                  </label>
                </div>
              </div>
            )}

            {filteredCollections.length > 0 ? (
              <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
                {filteredCollections.map((collection) => {
                  const hasForm = collection.has_form ?? false
                  const fieldCount = collection.form_field_count ?? 0
                  const ctaLabel = collectionActionLabel(collection)
                  const cardInner = (
                    <>
                      <div>
                        <div className="flex items-start justify-between gap-3">
                          <h3
                            className="text-lg font-semibold leading-snug tracking-tight"
                            style={{ fontFamily: headingFont }}
                          >
                            {collection.name}
                          </h3>
                          <span
                            className="shrink-0 rounded-full px-3 py-1 text-sm font-bold tabular-nums"
                            style={{
                              backgroundColor: `${primaryColor}14`,
                              color: primaryColor,
                            }}
                          >
                            {formatNgn(collection.amount_ngn)}
                          </span>
                        </div>

                        <div className="mt-3.5 flex flex-wrap gap-1.5">
                          {collection.in_my_category && (
                            <span
                              className="inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-semibold"
                              style={{ backgroundColor: primaryColor, color: primaryOnDark }}
                            >
                              <Star size={10} weight="fill" aria-hidden="true" />
                              Your category
                            </span>
                          )}
                          {collection.category_name && (
                            <span className="inline-flex items-center gap-1 rounded-full bg-sky-50 px-2.5 py-0.5 text-[11px] font-semibold text-sky-900 ring-1 ring-inset ring-sky-200/80">
                              <Tag size={10} aria-hidden="true" />
                              {collection.category_name}
                            </span>
                          )}
                          <span
                            className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                              hasForm
                                ? 'bg-amber-50 text-amber-900 ring-1 ring-inset ring-amber-200/80'
                                : 'bg-emerald-50 text-emerald-900 ring-1 ring-inset ring-emerald-200/80'
                            }`}
                          >
                            {!hasForm && <Lightning size={11} weight="fill" aria-hidden="true" />}
                            {hasForm
                              ? `Short form · ${fieldCount} ${fieldCount === 1 ? 'field' : 'fields'}`
                              : 'Direct checkout · no form'}
                          </span>
                          {collection.fee_bearer === 'merchant' && (
                            <span className="inline-flex items-center rounded-full bg-black/5 px-2.5 py-0.5 text-[11px] font-medium opacity-80">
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
                          <p className="mt-4 line-clamp-3 text-sm leading-relaxed opacity-75">
                            {collection.description}
                          </p>
                        )}
                      </div>

                      <div className="mt-6 border-t border-black/8 pt-4">
                        <span
                          className={`inline-flex w-full items-center justify-center gap-2 px-4 py-2.5 text-sm font-semibold transition-transform group-hover:translate-x-0.5 ${btnRadius}`}
                          style={{ backgroundColor: primaryColor, color: primaryOnDark }}
                        >
                          {ctaLabel}
                          <ArrowRight size={15} aria-hidden="true" />
                        </span>
                      </div>
                    </>
                  )

                  if (interactivePreview) {
                    return (
                      <div
                        key={collection.slug}
                        className="group flex flex-col justify-between rounded-2xl border border-black/10 p-6 shadow-xs"
                        style={{ backgroundColor: surfaceBg }}
                      >
                        {cardInner}
                      </div>
                    )
                  }

                  return (
                    <Link
                      key={collection.slug}
                      to={`/${siteSlug}/collections/${collection.slug}`}
                      className="group flex flex-col justify-between rounded-2xl border border-black/10 p-6 shadow-xs transition duration-200 hover:-translate-y-1 hover:border-black/25 hover:shadow-md focus-visible:outline-2 focus-visible:outline-offset-2"
                      style={{ backgroundColor: surfaceBg }}
                    >
                      {cardInner}
                    </Link>
                  )
                })}
              </div>
            ) : collections.length > 0 ? (
              <div
                className="rounded-2xl border border-dashed border-black/15 px-6 py-12 text-center"
                style={{ backgroundColor: surfaceBg }}
              >
                <p className="text-base font-semibold">No matching collections</p>
                <p className="mt-1.5 text-sm opacity-65">
                  Try another category or clear your search to see all {collections.length} public collections.
                </p>
                <button
                  type="button"
                  onClick={() => {
                    setSelectedCategoryFilter('all')
                    setCollectionSearch('')
                  }}
                  className={`mt-4 inline-flex h-9 items-center px-4 text-xs font-semibold ${btnRadius}`}
                  style={{ backgroundColor: primaryColor, color: primaryOnDark }}
                >
                  Show all collections
                </button>
              </div>
            ) : (
              <div
                className="rounded-2xl border border-dashed border-black/15 px-6 py-14 text-center"
                style={{ backgroundColor: surfaceBg }}
              >
                <p className="text-base font-semibold">No open collections right now</p>
                <p className="mt-1.5 text-sm opacity-65">
                  New collections will appear here when they are published.
                </p>
              </div>
            )}
          </div>
        </section>
      </main>
      {interactivePreview && (
        <PoweredByVeilFooter interactivePreview surfaceBg={surfaceBg} />
      )}
    </div>
  )
}

interface RenderCtx {
  headingFont: string
  bodyFont: string
  containerWidth: string
  btnRadius: string
  pageBg: string
  surfaceBg: string
  pageText: string
  primaryColor: string
  accentColor: string
  primaryOnDark: string
  accentInk: string
  displayName: string
  collectionsCount: number
  interactivePreview: boolean
}

function renderSection(section: SiteSection, ctx: RenderCtx): ReactNode {
  const props = section.props ?? {}

  switch (section.type) {
    case 'Hero':
      return <HeroSection props={props} ctx={ctx} />
    case 'StatsStrip':
      return <StatsStripSection props={props} ctx={ctx} />
    case 'FeatureGrid':
      return <FeatureGridSection props={props} ctx={ctx} />
    case 'ScheduleBlock':
      return <ScheduleSection props={props} ctx={ctx} />
    case 'TeamBlock':
      return <TeamSection props={props} ctx={ctx} />
    case 'FaqBlock':
      return <FaqSection props={props} ctx={ctx} />
    case 'ContactBanner':
      return <ContactBannerSection props={props} ctx={ctx} />
    case 'ColumnsBlock':
      return <ColumnsSection props={props} ctx={ctx} />
    case 'TextBlock':
      return <TextSection props={props} ctx={ctx} />
    case 'ImageBlock':
      return <ImageSection props={props} ctx={ctx} />
    case 'ButtonBlock':
      return <ButtonSection props={props} ctx={ctx} />
    case 'SpacerBlock':
      return <SpacerSection props={props} />
    default:
      return null
  }
}

function HeroSection({ props, ctx }: { props: Record<string, string>; ctx: RenderCtx }) {
  const bg = safeColor(props.backgroundColor, ctx.primaryColor)
  const fg = safeColor(props.textColor, isLightColor(bg) ? ctx.pageText : '#F8FAF8')
  const accent = safeColor(props.accentColor, ctx.accentColor)
  const accentText = isLightColor(accent) ? '#0C1F16' : '#FFFFFF'
  const layout = props.layout || 'split'
  const surfaceStyle = props.surfaceStyle || 'grid'
  const spacingClass =
    props.spacing === 'compact'
      ? 'py-12 sm:py-16'
      : props.spacing === 'comfortable'
        ? 'py-16 sm:py-22'
        : 'py-20 sm:py-28'
  const headingScale =
    props.headingSize === 'small'
      ? 'text-3xl sm:text-5xl'
      : props.headingSize === 'medium'
        ? 'text-4xl sm:text-5xl lg:text-6xl'
        : 'text-4xl sm:text-6xl lg:text-[4.25rem]'
  const imgSrc = safeAssetUrl(props.imageUrl)
  const primaryLink = safeSiteLinkUrl(props.primaryCtaUrl)
  const secondaryLink = safeSiteLinkUrl(props.secondaryCtaUrl)
  const centered = layout === 'centered' || props.alignment === 'center'
  const isDark = !isLightColor(bg)

  const gridOverlayStyle =
    surfaceStyle === 'grid'
      ? {
          backgroundImage: isDark
            ? 'linear-gradient(to right, rgba(255,255,255,0.06) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.06) 1px, transparent 1px)'
            : 'linear-gradient(to right, rgba(0,0,0,0.045) 1px, transparent 1px), linear-gradient(to bottom, rgba(0,0,0,0.045) 1px, transparent 1px)',
          backgroundSize: '42px 42px',
        }
      : surfaceStyle === 'gradient'
        ? {
            backgroundImage: `radial-gradient(circle at 82% 20%, ${accent}30 0%, transparent 48%)`,
          }
        : undefined

  return (
    <section
      className={`relative overflow-hidden px-5 sm:px-8 ${spacingClass}`}
      style={{ backgroundColor: bg, color: fg }}
    >
      {gridOverlayStyle && (
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0"
          style={gridOverlayStyle}
        />
      )}
      {isDark && (
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -top-24 right-0 h-80 w-80 rounded-full opacity-25 blur-3xl"
          style={{ backgroundColor: accent }}
        />
      )}

      <div className={`relative mx-auto w-full ${ctx.containerWidth}`}>
        <div
          className={
            layout === 'split'
              ? 'grid items-center gap-12 lg:grid-cols-[1.2fr_0.8fr]'
              : centered
                ? 'mx-auto max-w-3xl text-center'
                : 'max-w-3xl'
          }
        >
          <div>
            {props.eyebrow && (
              <p
                className={`inline-flex items-center gap-2 rounded-full px-3.5 py-1 text-xs font-semibold uppercase tracking-[0.16em] ${
                  centered ? 'mx-auto' : ''
                }`}
                style={{
                  backgroundColor: isDark ? 'rgba(255,255,255,0.1)' : `${accent}22`,
                  color: isDark ? accent : fg,
                  border: `1px solid ${isDark ? 'rgba(255,255,255,0.16)' : `${accent}44`}`,
                }}
              >
                <span
                  className="size-1.5 rounded-full"
                  style={{ backgroundColor: accent }}
                  aria-hidden="true"
                />
                {props.eyebrow}
              </p>
            )}

            <h1
              className={`mt-5 font-semibold leading-[1.06] tracking-tight ${headingScale}`}
              style={{ fontFamily: ctx.headingFont }}
            >
              {props.title}
            </h1>

            {props.subtitle && (
              <p
                className={`mt-5 text-base leading-relaxed opacity-85 sm:text-lg ${
                  centered ? 'mx-auto max-w-2xl' : 'max-w-2xl'
                }`}
              >
                {props.subtitle}
              </p>
            )}

            {(props.primaryCtaLabel || props.secondaryCtaLabel) && (
              <div
                className={`mt-8 flex flex-wrap items-center gap-3 ${
                  centered ? 'justify-center' : ''
                }`}
              >
                {props.primaryCtaLabel && (
                  <a
                    href={ctx.interactivePreview ? undefined : primaryLink?.href || '#collections-heading'}
                    target={!ctx.interactivePreview && primaryLink?.external ? '_blank' : undefined}
                    rel={!ctx.interactivePreview && primaryLink?.external ? 'noopener noreferrer' : undefined}
                    onClick={ctx.interactivePreview ? (e) => e.preventDefault() : undefined}
                    className={`inline-flex min-h-12 items-center gap-2 px-6 py-3 text-sm font-semibold shadow-sm transition-transform hover:-translate-y-0.5 ${ctx.btnRadius}`}
                    style={{
                      backgroundColor: accent,
                      color: accentText,
                    }}
                  >
                    {props.primaryCtaLabel}
                    <ArrowRight size={16} aria-hidden="true" />
                  </a>
                )}
                {props.secondaryCtaLabel && (
                  <a
                    href={ctx.interactivePreview ? undefined : secondaryLink?.href || '#schedule'}
                    target={!ctx.interactivePreview && secondaryLink?.external ? '_blank' : undefined}
                    rel={!ctx.interactivePreview && secondaryLink?.external ? 'noopener noreferrer' : undefined}
                    onClick={ctx.interactivePreview ? (e) => e.preventDefault() : undefined}
                    className={`inline-flex min-h-12 items-center gap-2 border px-5 py-3 text-sm font-semibold transition-colors ${ctx.btnRadius}`}
                    style={{
                      borderColor: isDark ? 'rgba(255,255,255,0.28)' : 'rgba(0,0,0,0.2)',
                      color: fg,
                    }}
                  >
                    {props.secondaryCtaLabel}
                  </a>
                )}
              </div>
            )}

            {props.badgeText && (
              <p
                className={`mt-7 inline-flex items-center gap-2 text-xs font-medium opacity-80 ${
                  centered ? 'justify-center' : ''
                }`}
              >
                <ShieldCheck size={16} weight="fill" style={{ color: accent }} aria-hidden="true" />
                {props.badgeText}
              </p>
            )}
          </div>

          {layout === 'split' && (
            <div>
              {imgSrc ? (
                <div className="overflow-hidden rounded-2xl border border-white/15 shadow-2xl">
                  <img
                    src={imgSrc}
                    alt={props.title || ctx.displayName}
                    className="aspect-[4/3] w-full object-cover"
                  />
                </div>
              ) : (
                <div
                  className="rounded-2xl border p-6 shadow-2xl backdrop-blur-sm sm:p-7"
                  style={{
                    backgroundColor: isDark ? 'rgba(255,255,255,0.07)' : 'rgba(255,255,255,0.85)',
                    borderColor: isDark ? 'rgba(255,255,255,0.16)' : 'rgba(0,0,0,0.08)',
                  }}
                >
                  <div className="flex items-center justify-between gap-2 border-b pb-4" style={{ borderColor: isDark ? 'rgba(255,255,255,0.12)' : 'rgba(0,0,0,0.08)' }}>
                    <span className="text-xs font-semibold uppercase tracking-[0.16em] opacity-75">
                      Verified Portal Status
                    </span>
                    <span
                      className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-semibold"
                      style={{ backgroundColor: accent, color: accentText }}
                    >
                      Live
                    </span>
                  </div>

                  <div className="mt-5 space-y-4">
                    <div className="flex items-start justify-between gap-4">
                      <div>
                        <p className="text-xs opacity-65">Active collections</p>
                        <p className="mt-1 text-2xl font-bold tabular-nums" style={{ fontFamily: ctx.headingFont }}>
                          {ctx.collectionsCount > 0 ? `${ctx.collectionsCount} Open` : 'Ready'}
                        </p>
                      </div>
                      <div className="text-right">
                        <p className="text-xs opacity-65">Payment rails</p>
                        <p className="mt-1 text-sm font-semibold">NGN Bank · WhatsApp</p>
                      </div>
                    </div>

                    <div
                      className="space-y-2 rounded-xl p-4 text-xs leading-relaxed"
                      style={{
                        backgroundColor: isDark ? 'rgba(0,0,0,0.22)' : 'rgba(0,0,0,0.04)',
                      }}
                    >
                      <p className="font-semibold">What happens when you pay</p>
                      <p className="opacity-80">
                        1. Select an open collection &amp; complete the short form.
                      </p>
                      <p className="opacity-80">
                        2. Transfer to your dedicated Naira bank account.
                      </p>
                      <p className="opacity-80">
                        3. Download your numbered official PDF receipt immediately.
                      </p>
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </section>
  )
}

function StatsStripSection({ props, ctx }: { props: Record<string, string>; ctx: RenderCtx }) {
  const bg = safeColor(props.backgroundColor, ctx.surfaceBg)
  const fg = safeColor(props.textColor, ctx.pageText)
  const accent = safeColor(props.accentColor, ctx.primaryColor)
  const items = [1, 2, 3, 4]
    .map((n) => ({ value: props[`stat${n}Value`]?.trim(), label: props[`stat${n}Label`]?.trim() }))
    .filter((item) => item.value || item.label)
  if (items.length === 0) return null

  const gridColsClass =
    items.length === 1
      ? 'lg:grid-cols-1'
      : items.length === 2
        ? 'lg:grid-cols-2'
        : items.length === 3
          ? 'lg:grid-cols-3'
          : 'lg:grid-cols-4'

  return (
    <section
      className="border-y border-black/8 px-5 py-8 sm:px-8 sm:py-10"
      style={{ backgroundColor: bg, color: fg }}
    >
      <div className={`mx-auto grid w-full ${ctx.containerWidth} grid-cols-2 gap-6 ${gridColsClass}`}>
        {items.map((item, idx) => (
          <div
            key={idx}
            className="flex flex-col border-l-2 pl-4"
            style={{ borderColor: accent }}
          >
            <span
              className="text-2xl font-bold tracking-tight tabular-nums sm:text-3xl"
              style={{ color: accent, fontFamily: ctx.headingFont }}
            >
              {item.value}
            </span>
            <span className="mt-1 text-xs font-medium uppercase tracking-[0.12em] opacity-65">
              {item.label}
            </span>
          </div>
        ))}
      </div>
    </section>
  )
}

function FeatureGridSection({ props, ctx }: { props: Record<string, string>; ctx: RenderCtx }) {
  const bg = safeColor(props.backgroundColor, ctx.pageBg)
  const fg = safeColor(props.textColor, ctx.pageText)
  const accent = safeColor(props.accentColor, ctx.primaryColor)
  const isDark = !isLightColor(bg)
  const cards = [1, 2, 3]
    .map((n) => ({
      tag: props[`card${n}Tag`]?.trim(),
      title: props[`card${n}Title`]?.trim(),
      body: props[`card${n}Body`]?.trim(),
    }))
    .filter((card) => card.title || card.body)

  return (
    <section
      id="features"
      className="px-5 py-16 sm:px-8 sm:py-22"
      style={{ backgroundColor: bg, color: fg }}
    >
      <div className={`mx-auto w-full ${ctx.containerWidth}`}>
        <div className="max-w-2xl">
          {props.eyebrow && (
            <p
              className="text-xs font-semibold uppercase tracking-[0.16em]"
              style={{ color: accent }}
            >
              {props.eyebrow}
            </p>
          )}
          {props.title && (
            <h2
              className="mt-3 text-3xl font-semibold tracking-tight sm:text-4xl"
              style={{ fontFamily: ctx.headingFont }}
            >
              {props.title}
            </h2>
          )}
          {props.subtitle && (
            <p className="mt-3 text-sm leading-relaxed opacity-75 sm:text-base">{props.subtitle}</p>
          )}
        </div>

        <div className="mt-10 grid gap-5 md:grid-cols-3">
          {cards.map((card, idx) => (
            <article
              key={idx}
              className="flex flex-col rounded-2xl border p-6 shadow-xs transition-shadow hover:shadow-md"
              style={{
                backgroundColor: isDark ? 'rgba(255,255,255,0.05)' : ctx.surfaceBg,
                borderColor: isDark ? 'rgba(255,255,255,0.12)' : 'rgba(0,0,0,0.08)',
              }}
            >
              <div
                className="mb-4 h-1 w-10 rounded-full"
                style={{ backgroundColor: accent }}
                aria-hidden="true"
              />
              {card.tag && (
                <span className="font-mono text-[11px] font-semibold uppercase tracking-wider opacity-60">
                  {card.tag}
                </span>
              )}
              <h3
                className="mt-2 text-xl font-semibold tracking-tight"
                style={{ fontFamily: ctx.headingFont }}
              >
                {card.title}
              </h3>
              <p className="mt-3 text-sm leading-relaxed opacity-75">{card.body}</p>
            </article>
          ))}
        </div>
      </div>
    </section>
  )
}

function ScheduleSection({ props, ctx }: { props: Record<string, string>; ctx: RenderCtx }) {
  const bg = safeColor(props.backgroundColor, ctx.surfaceBg)
  const fg = safeColor(props.textColor, ctx.pageText)
  const accent = safeColor(props.accentColor, ctx.accentColor)
  const accentText = isLightColor(accent) ? '#111827' : '#FFFFFF'
  const isDark = !isLightColor(bg)
  const events = [1, 2, 3, 4]
    .map((n) => ({
      date: props[`event${n}Date`]?.trim(),
      title: props[`event${n}Title`]?.trim(),
      meta: props[`event${n}Meta`]?.trim(),
      body: props[`event${n}Body`]?.trim(),
    }))
    .filter((ev) => ev.title || ev.date)
  if (events.length === 0) return null

  return (
    <section
      id="schedule"
      className="scroll-mt-20 border-t border-black/8 px-5 py-16 sm:px-8 sm:py-22"
      style={{ backgroundColor: bg, color: fg }}
    >
      <div className={`mx-auto w-full ${ctx.containerWidth}`}>
        <div className="max-w-2xl">
          {props.eyebrow && (
            <p
              className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-[0.16em]"
              style={{ color: ctx.primaryColor }}
            >
              <CalendarBlank size={14} weight="bold" aria-hidden="true" />
              {props.eyebrow}
            </p>
          )}
          {props.title && (
            <h2
              className="mt-3 text-3xl font-semibold tracking-tight sm:text-4xl"
              style={{ fontFamily: ctx.headingFont }}
            >
              {props.title}
            </h2>
          )}
          {props.subtitle && (
            <p className="mt-3 text-sm leading-relaxed opacity-75 sm:text-base">{props.subtitle}</p>
          )}
        </div>

        <div className="mt-10 grid gap-4 md:grid-cols-2">
          {events.map((ev, idx) => (
            <article
              key={idx}
              className="flex gap-4 rounded-2xl border p-5 sm:p-6"
              style={{
                backgroundColor: isDark ? 'rgba(255,255,255,0.05)' : ctx.pageBg,
                borderColor: isDark ? 'rgba(255,255,255,0.12)' : 'rgba(0,0,0,0.08)',
              }}
            >
              {ev.date && (
                <div
                  className="flex h-fit shrink-0 flex-col items-center justify-center rounded-xl px-3 py-2 text-center font-mono text-xs font-bold uppercase tracking-wider"
                  style={{ backgroundColor: accent, color: accentText }}
                >
                  {ev.date}
                </div>
              )}
              <div className="min-w-0">
                <h3
                  className="text-lg font-semibold leading-snug tracking-tight"
                  style={{ fontFamily: ctx.headingFont }}
                >
                  {ev.title}
                </h3>
                {ev.meta && (
                  <p className="mt-1 text-xs font-medium opacity-65">{ev.meta}</p>
                )}
                {ev.body && (
                  <p className="mt-2.5 text-sm leading-relaxed opacity-80">{ev.body}</p>
                )}
              </div>
            </article>
          ))}
        </div>
      </div>
    </section>
  )
}

function TeamSection({ props, ctx }: { props: Record<string, string>; ctx: RenderCtx }) {
  const bg = safeColor(props.backgroundColor, ctx.pageBg)
  const fg = safeColor(props.textColor, ctx.pageText)
  const accent = safeColor(props.accentColor, ctx.primaryColor)
  const isDark = !isLightColor(bg)
  const members = [1, 2, 3, 4]
    .map((n) => ({
      name: props[`member${n}Name`]?.trim(),
      role: props[`member${n}Role`]?.trim(),
      bio: props[`member${n}Bio`]?.trim(),
      imageUrl: safeAssetUrl(props[`member${n}ImageUrl`]),
    }))
    .filter((m) => m.name || m.role)
  if (members.length === 0) return null

  return (
    <section
      id="team"
      className="scroll-mt-20 border-t border-black/8 px-5 py-16 sm:px-8 sm:py-22"
      style={{ backgroundColor: bg, color: fg }}
    >
      <div className={`mx-auto w-full ${ctx.containerWidth}`}>
        <div className="max-w-2xl">
          {props.eyebrow && (
            <p className="text-xs font-semibold uppercase tracking-[0.16em]" style={{ color: accent }}>
              {props.eyebrow}
            </p>
          )}
          {props.title && (
            <h2
              className="mt-3 text-3xl font-semibold tracking-tight sm:text-4xl"
              style={{ fontFamily: ctx.headingFont }}
            >
              {props.title}
            </h2>
          )}
          {props.subtitle && (
            <p className="mt-3 text-sm leading-relaxed opacity-75 sm:text-base">{props.subtitle}</p>
          )}
        </div>

        <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
          {members.map((member, idx) => (
            <article
              key={idx}
              className="rounded-2xl border p-5 shadow-xs"
              style={{
                backgroundColor: isDark ? 'rgba(255,255,255,0.05)' : ctx.surfaceBg,
                borderColor: isDark ? 'rgba(255,255,255,0.12)' : 'rgba(0,0,0,0.08)',
              }}
            >
              {member.imageUrl ? (
                <img
                  src={member.imageUrl}
                  alt={member.name || 'Executive portrait'}
                  className="size-14 rounded-xl object-cover"
                />
              ) : (
                <div
                  className="grid size-12 place-items-center rounded-xl text-sm font-bold tracking-wide"
                  style={{
                    backgroundColor: `${accent}1A`,
                    color: accent,
                    border: `1px solid ${accent}33`,
                  }}
                  aria-hidden="true"
                >
                  {initialsOf(member.name || member.role || 'EX')}
                </div>
              )}
              <p className="mt-4 text-[11px] font-semibold uppercase tracking-[0.14em]" style={{ color: accent }}>
                {member.role}
              </p>
              <h3
                className="mt-1 text-lg font-semibold tracking-tight"
                style={{ fontFamily: ctx.headingFont }}
              >
                {member.name}
              </h3>
              {member.bio && <p className="mt-2 text-xs leading-relaxed opacity-75">{member.bio}</p>}
            </article>
          ))}
        </div>
      </div>
    </section>
  )
}

function FaqSection({ props, ctx }: { props: Record<string, string>; ctx: RenderCtx }) {
  const [openIndex, setOpenIndex] = useState<number | null>(0)
  const bg = safeColor(props.backgroundColor, ctx.surfaceBg)
  const fg = safeColor(props.textColor, ctx.pageText)
  const accent = safeColor(props.accentColor, ctx.primaryColor)
  const faqs = [1, 2, 3, 4]
    .map((n) => ({
      q: props[`faq${n}Question`]?.trim(),
      a: props[`faq${n}Answer`]?.trim(),
    }))
    .filter((item) => item.q && item.a)
  if (faqs.length === 0) return null

  return (
    <section
      id="faq"
      className="scroll-mt-20 border-t border-black/8 px-5 py-16 sm:px-8 sm:py-22"
      style={{ backgroundColor: bg, color: fg }}
    >
      <div className={`mx-auto grid w-full ${ctx.containerWidth} gap-10 lg:grid-cols-[0.85fr_1.15fr]`}>
        <div>
          {props.eyebrow && (
            <p className="text-xs font-semibold uppercase tracking-[0.16em]" style={{ color: accent }}>
              {props.eyebrow}
            </p>
          )}
          {props.title && (
            <h2
              className="mt-3 text-3xl font-semibold tracking-tight sm:text-4xl"
              style={{ fontFamily: ctx.headingFont }}
            >
              {props.title}
            </h2>
          )}
          {props.subtitle && (
            <p className="mt-3 text-sm leading-relaxed opacity-75 sm:text-base">{props.subtitle}</p>
          )}
        </div>

        <div className="divide-y divide-black/10 rounded-2xl border border-black/10 px-5 sm:px-6" style={{ backgroundColor: ctx.pageBg }}>
          {faqs.map((item, idx) => {
            const isOpen = openIndex === idx
            return (
              <div key={idx} className="py-4">
                <button
                  type="button"
                  aria-expanded={isOpen}
                  onClick={(e) => {
                    e.stopPropagation()
                    setOpenIndex(isOpen ? null : idx)
                  }}
                  className="flex w-full items-center justify-between gap-4 text-left text-sm font-semibold sm:text-base"
                >
                  <span>{item.q}</span>
                  <CaretDown
                    size={16}
                    className={`shrink-0 transition-transform ${isOpen ? 'rotate-180' : ''}`}
                    style={{ color: accent }}
                    aria-hidden="true"
                  />
                </button>
                {isOpen && (
                  <p className="mt-3 pr-6 text-sm leading-relaxed opacity-75">{item.a}</p>
                )}
              </div>
            )
          })}
        </div>
      </div>
    </section>
  )
}

function ContactBannerSection({ props, ctx }: { props: Record<string, string>; ctx: RenderCtx }) {
  const bg = safeColor(props.backgroundColor, ctx.primaryColor)
  const fg = safeColor(props.textColor, isLightColor(bg) ? ctx.pageText : '#F8FAF8')
  const accent = safeColor(props.accentColor, ctx.accentColor)
  const accentText = isLightColor(accent) ? '#111827' : '#FFFFFF'
  const isDark = !isLightColor(bg)
  const primaryLink = safeSiteLinkUrl(props.primaryCtaUrl)
  const secondaryLink = safeSiteLinkUrl(props.secondaryCtaUrl)

  return (
    <section
      id="contact"
      className="scroll-mt-20 px-5 py-16 sm:px-8 sm:py-22"
      style={{ backgroundColor: bg, color: fg }}
    >
      <div className={`mx-auto w-full ${ctx.containerWidth}`}>
        <div className="grid items-center gap-10 lg:grid-cols-[1.2fr_0.8fr]">
          <div>
            {props.eyebrow && (
              <p className="text-xs font-semibold uppercase tracking-[0.16em]" style={{ color: accent }}>
                {props.eyebrow}
              </p>
            )}
            <h2
              className="mt-3 text-3xl font-semibold tracking-tight sm:text-4xl"
              style={{ fontFamily: ctx.headingFont }}
            >
              {props.title}
            </h2>
            {props.subtitle && (
              <p className="mt-3 max-w-xl text-sm leading-relaxed opacity-80 sm:text-base">
                {props.subtitle}
              </p>
            )}

            {(props.primaryCtaLabel || props.secondaryCtaLabel) && (
              <div className="mt-7 flex flex-wrap gap-3">
                {props.primaryCtaLabel && (
                  <a
                    href={ctx.interactivePreview ? undefined : primaryLink?.href || '#collections-heading'}
                    target={!ctx.interactivePreview && primaryLink?.external ? '_blank' : undefined}
                    rel={!ctx.interactivePreview && primaryLink?.external ? 'noopener noreferrer' : undefined}
                    onClick={ctx.interactivePreview ? (e) => e.preventDefault() : undefined}
                    className={`inline-flex min-h-11 items-center gap-2 px-5 py-2.5 text-sm font-semibold ${ctx.btnRadius}`}
                    style={{ backgroundColor: accent, color: accentText }}
                  >
                    {props.primaryCtaLabel}
                    <ArrowRight size={15} aria-hidden="true" />
                  </a>
                )}
                {props.secondaryCtaLabel && secondaryLink && (
                  <a
                    href={ctx.interactivePreview ? undefined : secondaryLink.href}
                    target={!ctx.interactivePreview && secondaryLink.external ? '_blank' : undefined}
                    rel={!ctx.interactivePreview && secondaryLink.external ? 'noopener noreferrer' : undefined}
                    onClick={ctx.interactivePreview ? (e) => e.preventDefault() : undefined}
                    className={`inline-flex min-h-11 items-center border px-5 py-2.5 text-sm font-semibold ${ctx.btnRadius}`}
                    style={{ borderColor: isDark ? 'rgba(255,255,255,0.28)' : 'rgba(0,0,0,0.2)' }}
                  >
                    {props.secondaryCtaLabel}
                  </a>
                )}
              </div>
            )}
          </div>

          <div
            className="space-y-3.5 rounded-2xl border p-6 text-sm"
            style={{
              backgroundColor: isDark ? 'rgba(255,255,255,0.06)' : 'rgba(0,0,0,0.03)',
              borderColor: isDark ? 'rgba(255,255,255,0.14)' : 'rgba(0,0,0,0.08)',
            }}
          >
            {props.location && (
              <div className="flex items-start gap-3">
                <MapPin size={18} className="mt-0.5 shrink-0" style={{ color: accent }} aria-hidden="true" />
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-wider opacity-60">Location</p>
                  <p className="mt-0.5 font-medium">{props.location}</p>
                </div>
              </div>
            )}
            {props.email && (
              <div className="flex items-start gap-3">
                <EnvelopeSimple size={18} className="mt-0.5 shrink-0" style={{ color: accent }} aria-hidden="true" />
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-wider opacity-60">Email</p>
                  <p className="mt-0.5 font-medium">{props.email}</p>
                </div>
              </div>
            )}
            {props.hours && (
              <div className="flex items-start gap-3">
                <Clock size={18} className="mt-0.5 shrink-0" style={{ color: accent }} aria-hidden="true" />
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-wider opacity-60">Office Hours</p>
                  <p className="mt-0.5 font-medium">{props.hours}</p>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </section>
  )
}

function ColumnsSection({ props, ctx }: { props: Record<string, string>; ctx: RenderCtx }) {
  const bg = safeColor(props.backgroundColor, ctx.surfaceBg)
  const fg = safeColor(props.textColor, ctx.pageText)
  const accent = safeColor(props.accentColor, ctx.primaryColor)
  return (
    <section className="px-5 py-14 sm:px-8 sm:py-18" style={{ backgroundColor: bg, color: fg }}>
      <div className={`mx-auto w-full ${ctx.containerWidth}`}>
        {props.eyebrow && (
          <p className="mb-4 text-xs font-semibold uppercase tracking-[0.16em]" style={{ color: accent }}>
            {props.eyebrow}
          </p>
        )}
        <div className="grid gap-8 sm:grid-cols-2">
          {[
            { title: props.leftTitle, body: props.leftBody },
            { title: props.rightTitle, body: props.rightBody },
          ].map((col, idx) => (
            <article key={idx} className="rounded-2xl border border-black/10 p-6">
              <h3 className="text-xl font-semibold tracking-tight" style={{ fontFamily: ctx.headingFont }}>
                {col.title}
              </h3>
              <p className="mt-3 whitespace-pre-wrap text-sm leading-relaxed opacity-80">{col.body}</p>
            </article>
          ))}
        </div>
      </div>
    </section>
  )
}

function TextSection({ props, ctx }: { props: Record<string, string>; ctx: RenderCtx }) {
  const bg = safeColor(props.backgroundColor, ctx.pageBg)
  const fg = safeColor(props.textColor, ctx.pageText)
  const align = props.alignment === 'center' ? 'text-center mx-auto' : props.alignment === 'right' ? 'text-right ml-auto' : ''
  const spacingClass =
    props.spacing === 'compact' ? 'py-10' : props.spacing === 'spacious' ? 'py-20' : 'py-14'
  const textSize =
    props.textSize === 'small' ? 'text-sm sm:text-base' : props.textSize === 'large' ? 'text-lg sm:text-xl' : 'text-base sm:text-lg'
  return (
    <section className={`px-5 sm:px-8 ${spacingClass}`} style={{ backgroundColor: bg, color: fg }}>
      <div className={`mx-auto w-full ${ctx.containerWidth}`}>
        <div className={`max-w-3xl ${align}`}>
          {props.eyebrow && (
            <p className="text-xs font-semibold uppercase tracking-[0.16em]" style={{ color: ctx.primaryColor }}>
              {props.eyebrow}
            </p>
          )}
          <h2 className="mt-2 text-2xl font-semibold tracking-tight sm:text-4xl" style={{ fontFamily: ctx.headingFont }}>
            {props.title}
          </h2>
          <p className={`mt-4 whitespace-pre-wrap leading-relaxed opacity-80 ${textSize}`}>{props.body}</p>
        </div>
      </div>
    </section>
  )
}

function ImageSection({ props, ctx }: { props: Record<string, string>; ctx: RenderCtx }) {
  const src = safeAssetUrl(props.imageUrl)
  if (!src) return null
  const maxW = props.width === 'small' ? 'max-w-lg' : props.width === 'medium' ? 'max-w-3xl' : ctx.containerWidth
  return (
    <figure className={`mx-auto w-full px-5 py-8 sm:px-8 ${maxW}`}>
      <div className="overflow-hidden rounded-2xl border border-black/10 shadow-sm">
        <img src={src} alt={props.alt || 'Featured image'} className="w-full object-cover" />
      </div>
      {props.caption && <figcaption className="mt-3 text-center text-xs opacity-65">{props.caption}</figcaption>}
    </figure>
  )
}

function ButtonSection({ props, ctx }: { props: Record<string, string>; ctx: RenderCtx }) {
  const link = safeSiteLinkUrl(props.url)
  const bg = safeColor(props.backgroundColor, ctx.primaryColor)
  const fg = safeColor(props.textColor, isLightColor(bg) ? '#111827' : '#FFFFFF')
  const justify =
    props.alignment === 'center' ? 'justify-center' : props.alignment === 'right' ? 'justify-end' : 'justify-start'
  const cls = `inline-flex min-h-12 items-center gap-2 px-6 py-3 text-sm font-semibold shadow-xs transition-transform hover:-translate-y-0.5 ${ctx.btnRadius}`

  return (
    <div className={`mx-auto flex w-full px-5 py-6 sm:px-8 ${ctx.containerWidth} ${justify}`}>
      {link ? (
        <a
          href={ctx.interactivePreview ? undefined : link.href}
          target={!ctx.interactivePreview && link.external ? '_blank' : undefined}
          rel={!ctx.interactivePreview && link.external ? 'noopener noreferrer' : undefined}
          onClick={ctx.interactivePreview ? (e) => e.preventDefault() : undefined}
          className={cls}
          style={{ backgroundColor: bg, color: fg }}
        >
          {props.label || 'Learn more'}
          <ArrowRight size={15} aria-hidden="true" />
        </a>
      ) : (
        <span className={cls} style={{ backgroundColor: bg, color: fg }}>
          {props.label || 'Learn more'}
        </span>
      )}
    </div>
  )
}

function SpacerSection({ props }: { props: Record<string, string> }) {
  const height = props.size === 'compact' ? '2rem' : props.size === 'spacious' ? '6rem' : '3.5rem'
  return <div aria-hidden="true" style={{ height }} />
}
