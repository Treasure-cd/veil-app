import type { VersionedTransaction } from '@solana/web3.js'
import { api } from '../../../services/api'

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
