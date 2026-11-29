import { api } from './api'

export type EscrowStatus =
  | 'draft'
  | 'initialized'
  | 'funded'
  | 'locked'
  | 'released'
  | 'cancelled'
  | 'refunded'

export interface EscrowRecipient {
  name: string
  walletAddress: string
  amountAtomic: string
}

export interface EscrowAgreement {
  id: string
  escrowId: string
  depositor: string
  title: string
  token: string
  mint: string
  totalAmountAtomic: string
  releasedAmountAtomic: string
  releasedBitmap: string
  releaseAt: string
  recipients: EscrowRecipient[]
  agreementHash: string
  status: EscrowStatus
  onChainState: string | null
  escrowAddress: string | null
  vaultAddress: string | null
  programId: string | null
  initSignature: string | null
  fundSignature: string | null
  lockSignature: string | null
  releaseSignature: string | null
  releaseSignatures: string[]
  cancelSignature: string | null
  refundSignature: string | null
  lastSyncedAt: string | null
  failureReason: string | null
  createdAt: string
  updatedAt: string
}

export interface EscrowEvent {
  id: string
  eventType: string
  signature: string | null
  details: Record<string, unknown> | null
  createdAt: string
}

export interface CreateEscrowAgreementInput {
  title: string
  token: string
  releaseAt: string
  recipients: EscrowRecipient[]
}

export const createEscrowAgreement = (input: CreateEscrowAgreementInput) =>
  api<EscrowAgreement>('/v1/escrow/agreements', {
    method: 'POST',
    body: JSON.stringify(input),
  })

export const listEscrowAgreements = () => api<EscrowAgreement[]>('/v1/escrow/agreements')

export const getEscrowAgreement = (id: string) =>
  api<EscrowAgreement>(`/v1/escrow/agreements/${id}`)

export const confirmEscrowInitialized = (id: string, signature: string) =>
  api<EscrowAgreement>(`/v1/escrow/agreements/${id}/confirm-initialized`, {
    method: 'POST',
    body: JSON.stringify({ signature }),
  })

export const confirmEscrowFunded = (id: string, signature: string) =>
  api<EscrowAgreement>(`/v1/escrow/agreements/${id}/confirm-funded`, {
    method: 'POST',
    body: JSON.stringify({ signature }),
  })

export const confirmEscrowLocked = (id: string, signature: string) =>
  api<EscrowAgreement>(`/v1/escrow/agreements/${id}/confirm-locked`, {
    method: 'POST',
    body: JSON.stringify({ signature }),
  })

export const confirmEscrowRelease = (id: string, signatures: string[]) =>
  api<EscrowAgreement>(`/v1/escrow/agreements/${id}/confirm-release`, {
    method: 'POST',
    body: JSON.stringify({ signatures }),
  })

export const confirmEscrowCancelled = (id: string, signature: string) =>
  api<EscrowAgreement>(`/v1/escrow/agreements/${id}/confirm-cancel`, {
    method: 'POST',
    body: JSON.stringify({ signature }),
  })

export const confirmEscrowRefunded = (id: string, signature: string) =>
  api<EscrowAgreement>(`/v1/escrow/agreements/${id}/confirm-refund`, {
    method: 'POST',
    body: JSON.stringify({ signature }),
  })

export const syncEscrowAgreement = (id: string) =>
  api<EscrowAgreement>(`/v1/escrow/agreements/${id}/sync`, { method: 'POST' })

export const cancelEscrowDraft = (id: string) =>
  api<EscrowAgreement>(`/v1/escrow/agreements/${id}/cancel-draft`, { method: 'POST' })

export const listEscrowEvents = (id: string) =>
  api<EscrowEvent[]>(`/v1/escrow/agreements/${id}/events`)
