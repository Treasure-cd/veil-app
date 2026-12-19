import { afterEach, describe, expect, it, vi } from 'vitest'
import { getVisibleNavItems } from '../../components/layout/nav'
import {
  getCachedPrivyMultisigStatus,
  resetPrivyStatusCache,
} from './treasury/privyExecClient'

describe('Privy optional fallback & wallet-only gating', () => {
  afterEach(() => {
    resetPrivyStatusCache()
    vi.restoreAllMocks()
  })

  it('hides Treasury nav for non-wallet users when Privy is not configured', () => {
    const items = getVisibleNavItems({
      hasWallet: false,
      privyEnabled: false,
      treasuryModuleEnabled: true,
    })
    expect(items.some((item) => item.to === '/treasury')).toBe(false)
  })

  it('shows Treasury nav for wallet users even when Privy is not configured', () => {
    const items = getVisibleNavItems({
      hasWallet: true,
      privyEnabled: false,
      treasuryModuleEnabled: true,
    })
    expect(items.some((item) => item.to === '/treasury')).toBe(true)
  })

  it('shows Treasury nav for non-wallet users when Privy IS configured', () => {
    const items = getVisibleNavItems({
      hasWallet: false,
      privyEnabled: true,
      treasuryModuleEnabled: true,
    })
    expect(items.some((item) => item.to === '/treasury')).toBe(true)
  })

  it('hides Treasury nav for everyone when the treasury module is unplugged', () => {
    const items = getVisibleNavItems({
      hasWallet: true,
      privyEnabled: true,
      treasuryModuleEnabled: false,
    })
    expect(items.some((item) => item.to === '/treasury')).toBe(false)
  })

  it('degrades getCachedPrivyMultisigStatus to enabled=false on HTTP error or offline backend', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValueOnce(new Error('Network offline'))
    const status = await getCachedPrivyMultisigStatus()
    expect(status.enabled).toBe(false)
    expect(status.treasuryProgramId).toBeNull()
  })

  it('caches a single status fetch when backend reports Privy disabled', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(
        JSON.stringify({ enabled: false, treasuryProgramId: null, network: 'devnet' }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    )

    const [first, second] = await Promise.all([
      getCachedPrivyMultisigStatus(),
      getCachedPrivyMultisigStatus(),
    ])
    expect(first.enabled).toBe(false)
    expect(second.enabled).toBe(false)
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })
})
