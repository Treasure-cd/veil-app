import { ArrowsLeftRight, GearSix, Globe, Receipt, SquaresFour, UsersThree, Vault, type Icon } from '@phosphor-icons/react'
import { isOnChainTreasuryEnabled } from '../../modules/solana-contracts'

export interface NavItem {
  to: string
  label: string
  icon: Icon
}

const BASE_PRE_TREASURY: NavItem[] = [
  { to: '/app', label: 'Dashboard', icon: SquaresFour },
  { to: '/sites', label: 'Sites', icon: Globe },
  { to: '/my-collections', label: 'My Receipts', icon: Receipt },
  { to: '/payments', label: 'Payments', icon: ArrowsLeftRight },
  { to: '/transactions', label: 'Transactions', icon: Receipt },
  { to: '/payroll', label: 'Payroll', icon: UsersThree },
]

const TREASURY_ITEM: NavItem = { to: '/treasury', label: 'Treasury', icon: Vault }
const SETTINGS_ITEM: NavItem = { to: '/settings', label: 'Settings', icon: GearSix }

/**
 * Returns visible navigation items. When the on-chain Treasury module is enabled
 * without Privy embedded wallets configured, Treasury is only exposed to users
 * using a Solana wallet.
 */
export function getVisibleNavItems({
  hasWallet,
  privyEnabled,
  treasuryModuleEnabled = isOnChainTreasuryEnabled(),
}: {
  hasWallet: boolean
  privyEnabled: boolean
  treasuryModuleEnabled?: boolean
}): NavItem[] {
  const showTreasury = treasuryModuleEnabled && (hasWallet || privyEnabled)
  return [
    ...BASE_PRE_TREASURY,
    ...(showTreasury ? [TREASURY_ITEM] : []),
    SETTINGS_ITEM,
  ]
}

export const NAV_ITEMS: NavItem[] = getVisibleNavItems({
  hasWallet: true,
  privyEnabled: false,
})
