import { PublicKey } from '@solana/web3.js'

function parseOptionalPublicKey(raw: string | undefined): PublicKey | null {
  const value = raw?.trim()
  if (!value) return null
  try {
    return new PublicKey(value)
  } catch {
    return null
  }
}

export function getAdminTreasuryProgramId(
  env: Record<string, string | undefined> = import.meta.env as Record<string, string | undefined>,
): PublicKey | null {
  return parseOptionalPublicKey(env.VITE_VEIL_TREASURY_PROGRAM_ID)
}

export const ADMIN_TREASURY_PROGRAM_ID = getAdminTreasuryProgramId()

export function isAdminMultisigEnabled(): boolean {
  return ADMIN_TREASURY_PROGRAM_ID !== null
}
