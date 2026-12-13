import { beforeEach, describe, expect, it } from 'vitest'
import {
  buildWhatsAppCollectionShareUrl,
  clearPendingCollectionCheckout,
  inferFieldAutocomplete,
  readPendingCollectionCheckout,
  safeSiteLinkUrl,
  savePendingCollectionCheckout,
} from './publicCollectionUx'

function installMemorySessionStorage() {
  const store = new Map<string, string>()
  const storage = {
    getItem: (key: string) => store.get(key) ?? null,
    setItem: (key: string, value: string) => {
      store.set(key, value)
    },
    removeItem: (key: string) => {
      store.delete(key)
    },
    clear: () => {
      store.clear()
    },
  }
  Object.defineProperty(globalThis, 'window', {
    value: { sessionStorage: storage },
    configurable: true,
    writable: true,
  })
}

describe('safeSiteLinkUrl', () => {
  it('accepts safe in-page fragment anchors for internal section jumps', () => {
    expect(safeSiteLinkUrl('#collections-heading')).toEqual({
      href: '#collections-heading',
      external: false,
    })
    expect(safeSiteLinkUrl('  #collections  ')).toEqual({
      href: '#collections',
      external: false,
    })
  })

  it('accepts http and https external URLs', () => {
    expect(safeSiteLinkUrl('https://yourveil.xyz/docs')).toEqual({
      href: 'https://yourveil.xyz/docs',
      external: true,
    })
  })

  it('rejects javascript, data, and malformed links', () => {
    expect(safeSiteLinkUrl('javascript:alert(1)')).toBeNull()
    expect(safeSiteLinkUrl('data:text/html,<h1>x</h1>')).toBeNull()
    expect(safeSiteLinkUrl('#bad anchor')).toBeNull()
    expect(safeSiteLinkUrl('')).toBeNull()
  })
})

describe('inferFieldAutocomplete', () => {
  it('infers semantic autocomplete values for common payer fields', () => {
    expect(inferFieldAutocomplete({ id: 'email', label: 'Email address', type: 'email' })).toBe('email')
    expect(inferFieldAutocomplete({ id: 'full_name', label: 'Full name', type: 'text' })).toBe('name')
    expect(inferFieldAutocomplete({ id: 'phone_number', label: 'Mobile number', type: 'text' })).toBe('tel')
    expect(inferFieldAutocomplete({ id: 'department', label: 'Department', type: 'text' })).toBe('organization')
    expect(inferFieldAutocomplete({ id: 'matric_no', label: 'Matric number', type: 'text' })).toBeUndefined()
  })
})

describe('buildWhatsAppCollectionShareUrl', () => {
  it('builds a wa.me share link with amount, URL, and WhatsApp command', () => {
    const url = buildWhatsAppCollectionShareUrl({
      siteName: 'Faculty of Science',
      collectionName: '2026 Dues',
      amountNgn: 5000,
      publicUrl: 'https://yourveil.xyz/science/collections/dues-2026',
      siteSlug: 'science',
      collectionSlug: 'dues-2026',
    })
    expect(url.startsWith('https://wa.me/?text=')).toBe(true)
    const decoded = decodeURIComponent(url.replace('https://wa.me/?text=', ''))
    expect(decoded).toContain('Faculty of Science — 2026 Dues')
    expect(decoded).toContain('https://yourveil.xyz/science/collections/dues-2026')
    expect(decoded).toContain('pay science/dues-2026')
  })
})

describe('pending collection checkout recovery', () => {
  beforeEach(() => {
    installMemorySessionStorage()
  })

  it('saves, reads within TTL, expires after 30 minutes, and clears cleanly', () => {
    const start = 1_700_000_000_000
    savePendingCollectionCheckout(
      'science',
      'dues-2026',
      {
        paymentIntentId: 'intent-1',
        checkoutUrl: '/pay/intent-1',
        collectionName: '2026 Dues',
        amountNgn: 5000,
      },
      start,
    )

    expect(readPendingCollectionCheckout('science', 'dues-2026', start + 60_000)).toEqual({
      paymentIntentId: 'intent-1',
      checkoutUrl: '/pay/intent-1',
      collectionName: '2026 Dues',
      amountNgn: 5000,
      createdAt: start,
    })

    // Expired after 31 minutes
    expect(readPendingCollectionCheckout('science', 'dues-2026', start + 31 * 60 * 1000)).toBeNull()

    // Re-save and clear explicitly
    savePendingCollectionCheckout(
      'science',
      'dues-2026',
      {
        paymentIntentId: 'intent-2',
        checkoutUrl: '/pay/intent-2',
        collectionName: '2026 Dues',
        amountNgn: 5000,
      },
      start,
    )
    clearPendingCollectionCheckout('science', 'dues-2026')
    expect(readPendingCollectionCheckout('science', 'dues-2026', start + 1_000)).toBeNull()
  })
})
