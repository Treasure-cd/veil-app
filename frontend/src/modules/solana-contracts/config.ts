import { PublicKey } from '@solana/web3.js'

export interface SolanaContractsConfig {
  checkoutProgramId: PublicKey | null
  treasuryProgramId: PublicKey | null
  feeWallet: PublicKey | null
  feeBps: number
}

function parseOptionalPublicKey(raw: string | undefined): PublicKey | null {
  const value = raw?.trim()
  if (!value) return null
  try {
    return new PublicKey(value)
  } catch {
    console.warn(`[veil/solana-contracts] Ignoring invalid PublicKey: ${value}`)
    return null
  }
}

function parseFeeBps(raw: string | undefined): number {
  const value = raw?.trim()
  if (!value) return 0
  const parsed = Number.parseInt(value, 10)
  if (!Number.isFinite(parsed) || parsed < 0 || parsed > 1_000) {
    console.warn(`[veil/solana-contracts] Ignoring out-of-range fee bps (0-1000): ${value}`)
    return 0
  }
  return parsed
}

export function readContractsConfig(
  env: Record<string, string | undefined> = import.meta.env as Record<string, string | undefined>,
): SolanaContractsConfig {
  const checkoutProgramId = parseOptionalPublicKey(env.VITE_VEIL_CHECKOUT_PROGRAM_ID)
  const treasuryProgramId = parseOptionalPublicKey(env.VITE_VEIL_TREASURY_PROGRAM_ID)
  const feeWallet = parseOptionalPublicKey(env.VITE_VEIL_FEE_WALLET)
  const feeBps = feeWallet ? parseFeeBps(env.VITE_VEIL_FEE_BPS) : 0

  return {
    checkoutProgramId,
    treasuryProgramId,
    feeWallet,
    feeBps,
  }
}

export const CONTRACTS_CONFIG: SolanaContractsConfig = readContractsConfig()

export function isOnChainCheckoutEnabled(config: SolanaContractsConfig = CONTRACTS_CONFIG): boolean {
  return config.checkoutProgramId !== null
}

export function isOnChainTreasuryEnabled(config: SolanaContractsConfig = CONTRACTS_CONFIG): boolean {
  return config.treasuryProgramId !== null
}
