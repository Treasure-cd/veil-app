import { ArrowsLeftRight, GearSix, Globe, Receipt, SquaresFour, UsersThree, type Icon } from '@phosphor-icons/react'

export interface NavItem {
  to: string
  label: string
  icon: Icon
}

export const NAV_ITEMS: NavItem[] = [
  { to: '/app', label: 'Dashboard', icon: SquaresFour },
  { to: '/sites', label: 'Sites', icon: Globe },
  { to: '/my-collections', label: 'My Receipts', icon: Receipt },
  { to: '/payments', label: 'Payments', icon: ArrowsLeftRight },
  { to: '/transactions', label: 'Transactions', icon: Receipt },
  { to: '/payroll', label: 'Payroll', icon: UsersThree },
  { to: '/settings', label: 'Settings', icon: GearSix },
]
