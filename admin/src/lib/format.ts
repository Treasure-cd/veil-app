const NETWORK = (process.env.SOLANA_NETWORK || 'mainnet-beta').toLowerCase()
export const IS_DEVNET = NETWORK === 'devnet'
export const SOLANA_RPC_URL =
  process.env.SOLANA_RPC_URL ||
  (IS_DEVNET ? 'https://api.devnet.solana.com' : 'https://api.mainnet-beta.solana.com')
export const SOLANA_WS_URL =
  process.env.SOLANA_WS_URL ||
  SOLANA_RPC_URL.replace(/^https:/, 'wss:').replace(/^http:/, 'ws:')

export function formatNgn(amount: string | number | null | undefined): string {
  if (amount === null || amount === undefined || amount === '') return '₦—'
  const value = typeof amount === 'number' ? amount : Number(amount)
  if (!Number.isFinite(value)) return '₦—'
  return new Intl.NumberFormat('en-NG', {
    style: 'currency',
    currency: 'NGN',
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  }).format(value)
}

export function formatTokenAmount(amount: string | number | null | undefined): string {
  if (amount === null || amount === undefined || amount === '') return '—'
  const value = typeof amount === 'number' ? amount : Number(amount)
  if (!Number.isFinite(value)) return '—'
  return new Intl.NumberFormat('en-US', { maximumFractionDigits: 9 }).format(value)
}

export function truncateAddress(address: string, chars = 4): string {
  if (address.length <= chars * 2 + 3) return address
  return `${address.slice(0, chars)}...${address.slice(-chars)}`
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—'
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return '—'
  return d.toLocaleString('en-NG', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function solanaExplorerTxUrl(signature: string): string {
  const cluster = IS_DEVNET ? '?cluster=devnet' : ''
  return `https://explorer.solana.com/tx/${encodeURIComponent(signature)}${cluster}`
}
