import { useEffect, useState } from 'react'
import type { VersionedTransaction } from '@solana/web3.js'
import { api } from '../../../services/api'
import { isOnChainTreasuryEnabled } from '../config'

export interface PrivyMultisigStatus {
  enabled: boolean
  treasuryProgramId: string | null
  network: string
}

export interface PrivyExecWalletInfo {
  id: string
  privyWalletId: string
  address: string
  provider: 'privy'
}

const DISABLED_STATUS: PrivyMultisigStatus = {
  enabled: false,
  treasuryProgramId: null,
  network: '',
}

let cachedStatusPromise: Promise<PrivyMultisigStatus> | null = null

export function resetPrivyStatusCache(): void {
  cachedStatusPromise = null
}

function uint8ToBase64(bytes: Uint8Array): string {
  let binary = ''
  for (let i = 0; i < bytes.length; i += 1) {
    binary += String.fromCharCode(bytes[i])
  }
  return btoa(binary)
}

export async function getPrivyMultisigStatus(): Promise<PrivyMultisigStatus> {
  return api<PrivyMultisigStatus>('/v1/multisig/privy/status')
}

/**
 * Fetches `/v1/multisig/privy/status` once per session and gracefully degrades to
 * `{ enabled: false }` if Privy is not configured or the endpoint is unavailable.
 */
export function getCachedPrivyMultisigStatus(): Promise<PrivyMultisigStatus> {
  if (!cachedStatusPromise) {
    cachedStatusPromise = getPrivyMultisigStatus()
      .then((res) => (res && typeof res.enabled === 'boolean' ? res : DISABLED_STATUS))
      .catch(() => DISABLED_STATUS)
  }
  return cachedStatusPromise
}

export function usePrivyMultisigStatus(): { loaded: boolean; enabled: boolean } {
  const treasuryEnabled = isOnChainTreasuryEnabled()
  const [state, setState] = useState<{ loaded: boolean; enabled: boolean }>({
    loaded: !treasuryEnabled,
    enabled: false,
  })

  useEffect(() => {
    if (!treasuryEnabled) return
    let active = true
    void getCachedPrivyMultisigStatus().then((status) => {
      if (active) setState({ loaded: true, enabled: status.enabled })
    })
    return () => {
      active = false
    }
  }, [treasuryEnabled])

  return state
}

export async function getMyPrivyExecWallet(): Promise<PrivyExecWalletInfo | null> {
  const res = await api<{ wallet: PrivyExecWalletInfo | null }>('/v1/multisig/privy/wallet')
  return res.wallet
}

export async function provisionPrivyExecWallet(): Promise<PrivyExecWalletInfo> {
  const res = await api<{ wallet: PrivyExecWalletInfo; created: boolean }>(
    '/v1/multisig/privy/wallet',
    { method: 'POST' },
  )
  return res.wallet
}

export async function signAndSendWithPrivyExecWallet(
  transaction: VersionedTransaction,
): Promise<{ signature: string; signerAddress: string }> {
  const transactionBase64 = uint8ToBase64(transaction.serialize())
  return api<{ signature: string; signerAddress: string }>('/v1/multisig/privy/sign-and-send', {
    method: 'POST',
    body: JSON.stringify({ transactionBase64 }),
  })
}
