export interface SafeSiteLink {
  href: string
  external: boolean
}

const FRAGMENT_LINK_RE = /^#[a-zA-Z][a-zA-Z0-9_-]{0,63}$/

export function safeSiteLinkUrl(value: unknown): SafeSiteLink | null {
  if (typeof value !== 'string') return null
  const candidate = value.trim()
  if (!candidate) return null
  if (FRAGMENT_LINK_RE.test(candidate)) {
    return { href: candidate, external: false }
  }
  try {
    const url = new URL(candidate)
    if (url.protocol === 'https:' || url.protocol === 'http:') {
      return { href: url.href, external: true }
    }
    return null
  } catch {
    return null
  }
}

export function inferFieldAutocomplete(field: {
  id: string
  label: string
  type: string
}): string | undefined {
  if (field.type === 'email') return 'email'
  const text = `${field.id} ${field.label}`.toLowerCase()
  if (/\b(phone|mobile|whatsapp|tel)\b/.test(text)) return 'tel'
  if (/\b(full[_\s-]?name|student[_\s-]?name|your[_\s-]?name|payer[_\s-]?name|^name$)\b/.test(text)) {
    return 'name'
  }
  if (/\b(first[_\s-]?name)\b/.test(text)) return 'given-name'
  if (/\b(last[_\s-]?name|surname)\b/.test(text)) return 'family-name'
  if (/\b(organization|department|company|school)\b/.test(text)) return 'organization'
  return undefined
}

export function buildWhatsAppCollectionShareUrl(params: {
  siteName: string
  collectionName: string
  amountNgn: number
  publicUrl: string
  siteSlug: string
  collectionSlug: string
}): string {
  const formattedAmount = new Intl.NumberFormat('en-NG', {
    style: 'currency',
    currency: 'NGN',
    maximumFractionDigits: 0,
  }).format(params.amountNgn)
  const lines = [
    `${params.siteName} — ${params.collectionName} (${formattedAmount})`,
    `Pay online: ${params.publicUrl}`,
    `Or reply to Veil on WhatsApp with: pay ${params.siteSlug}/${params.collectionSlug}`,
  ]
  return `https://wa.me/?text=${encodeURIComponent(lines.join('\n'))}`
}

export interface PendingCollectionCheckout {
  paymentIntentId: string
  checkoutUrl: string
  collectionName: string
  amountNgn: number
  createdAt: number
}

const PENDING_CHECKOUT_TTL_MS = 30 * 60 * 1000

function pendingCheckoutStorageKey(siteSlug: string, collectionSlug: string): string {
  return `veil:pending-collection:${siteSlug}:${collectionSlug}`
}

export function savePendingCollectionCheckout(
  siteSlug: string,
  collectionSlug: string,
  entry: Omit<PendingCollectionCheckout, 'createdAt'>,
  now = Date.now(),
): void {
  try {
    const payload: PendingCollectionCheckout = { ...entry, createdAt: now }
    window.sessionStorage.setItem(
      pendingCheckoutStorageKey(siteSlug, collectionSlug),
      JSON.stringify(payload),
    )
  } catch {
    // Ignore storage errors in restricted browser contexts.
  }
}

export function readPendingCollectionCheckout(
  siteSlug: string,
  collectionSlug: string,
  now = Date.now(),
): PendingCollectionCheckout | null {
  try {
    const raw = window.sessionStorage.getItem(pendingCheckoutStorageKey(siteSlug, collectionSlug))
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<PendingCollectionCheckout>
    if (
      typeof parsed.paymentIntentId !== 'string' ||
      typeof parsed.checkoutUrl !== 'string' ||
      typeof parsed.createdAt !== 'number'
    ) {
      return null
    }
    if (now - parsed.createdAt > PENDING_CHECKOUT_TTL_MS) {
      window.sessionStorage.removeItem(pendingCheckoutStorageKey(siteSlug, collectionSlug))
      return null
    }
    return {
      paymentIntentId: parsed.paymentIntentId,
      checkoutUrl: parsed.checkoutUrl,
      collectionName: typeof parsed.collectionName === 'string' ? parsed.collectionName : '',
      amountNgn: typeof parsed.amountNgn === 'number' ? parsed.amountNgn : 0,
      createdAt: parsed.createdAt,
    }
  } catch {
    return null
  }
}

export function clearPendingCollectionCheckout(siteSlug: string, collectionSlug: string): void {
  try {
    window.sessionStorage.removeItem(pendingCheckoutStorageKey(siteSlug, collectionSlug))
  } catch {
    // Ignore storage errors in restricted browser contexts.
  }
}
