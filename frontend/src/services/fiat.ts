import { api } from './api'

export type FiatPaymentFlow = 'checkout' | 'payout'
export type FiatPaymentStatus =
  | 'pending'
  | 'processing'
  | 'completed'
  | 'failed'
  | 'expired'
  | 'reversed'
export type FeeBearer = 'customer' | 'merchant'

export interface FiatPayment {
  id: string
  paymentIntentId: string | null
  flow: FiatPaymentFlow
  reference: string
  currency: string
  amount: string
  fee: string | null
  amountPayable: string | null
  feeBearer: FeeBearer | null
  accountType: string | null
  bankName: string | null
  accountName: string | null
  accountNumber: string | null
  status: FiatPaymentStatus
  paymentOutcome: string | null
  receivedAmount: string | null
  description: string | null
  expiresAt: string | null
  completedAt: string | null
  failedAt: string | null
  reversedAt: string | null
  createdAt: string | null
  userId?: string
  fossapayId?: string | null
  transactionId?: string | null
  providerReference?: string | null
  settlementAmount?: string | null
  totalDebited?: string | null
  route?: string | null
  splitCode?: string | null
  sourceWalletId?: string | null
  bankCode?: string | null
  failureReason?: string | null
  updatedAt?: string | null
}

export interface UserFiatSummary {
  grossCollectedNgn: string
  totalSettledNgn: string
  checkoutFeesNgn: string
  payoutFeesNgn: string
  masterWallet: {
    collectedGrossNgn: string
    checkoutFeesNgn: string
    netReceivableNgn: string
    settledNgn: string
    processingNgn: string
    refundedNgn: string
    pendingBalanceNgn: string
    pendingIntentCount: number
  }
  procuredWallet: {
    collectedGrossNgn: string
    checkoutFeesNgn: string
    netReceivableNgn: string
    settledNgn: string
    heldBalanceNgn: string
    pendingIntentCount: number
  }
  pajSettledNgn: string
}

export interface PayoutPreferences {
  payout_mode: 'immediate' | 'scheduled'
  payout_schedule: 'daily' | 'weekly' | null
  payout_min_ngn: number
  last_scheduled_payout_at: string | null
  has_procured_wallet: boolean
}

export interface UserFossaPayWallet {
  status: string
  wallet_id: string | null
  split_code: string | null
  bank_name: string | null
  bank_code: string | null
  account_number: string | null
  payout_mode: 'immediate' | 'scheduled'
  payout_schedule: 'daily' | 'weekly' | null
}

export interface UserWalletBalance {
  wallet_id: string
  balance: string | null
  currency: string
  as_of: string
}

export interface SupportedBank {
  bankname: string
  bankcode: string
}

export interface BankNameEnquiryResult {
  accountNumber: string
  accountName: string
  sessionId?: string | null
}

export interface FiatFeeQuote {
  amount: number
  currency: string
  feeAmount: number
  total: number
}

export interface CreateFiatPayoutInput {
  amountNgn: number
  bankCode: string
  bankName: string
  accountNumber: string
  accountName: string
  remarks?: string
  paymentIntentId?: string
  idempotencyKey?: string
}

export function listFiatPayments(flow?: FiatPaymentFlow) {
  const query = flow ? `?flow=${encodeURIComponent(flow)}` : ''
  return api<FiatPayment[]>(`/v1/payments/fiat${query}`)
}

export function listFiatBanks() {
  return api<SupportedBank[]>('/v1/payments/fiat/banks')
}

export function verifyBankAccount(bankCode: string, accountNumber: string) {
  return api<BankNameEnquiryResult>('/v1/payments/fiat/bank-name-enquiry', {
    method: 'POST',
    body: JSON.stringify({ bankCode, accountNumber }),
  })
}

export function getFiatTransferFee(amount: number) {
  return api<FiatFeeQuote>(`/v1/payments/fiat/fee?amount=${encodeURIComponent(String(amount))}`)
}

export function createFiatPayout(payload: CreateFiatPayoutInput) {
  return api<FiatPayment>('/v1/payments/fiat/payouts', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function reconcileFiatPayment(fiatId: string) {
  return api<FiatPayment>(`/v1/payments/fiat/${encodeURIComponent(fiatId)}/reconcile`, {
    method: 'POST',
  })
}

export function expireFiatPayment(fiatId: string) {
  return api<FiatPayment>(`/v1/payments/fiat/${encodeURIComponent(fiatId)}/expire`, {
    method: 'POST',
  })
}

export function createIntentFiatCheckout(intentId: string) {
  return api<FiatPayment>(`/v1/payments/intents/${encodeURIComponent(intentId)}/fiat-checkout`, {
    method: 'POST',
  })
}

export function reconcileIntentFiatCheckout(intentId: string) {
  return api<FiatPayment>(
    `/v1/payments/intents/${encodeURIComponent(intentId)}/fiat-checkout/reconcile`,
    { method: 'POST' },
  )
}

export function getUserFiatSummary() {
  return api<UserFiatSummary>('/v1/payments/fiat/summary')
}

export function settlePendingFiat(includeProcuredWallet = false) {
  return api<{ payoutsCreated: unknown[]; settledIntentCount: number; totalSettledNgn: string }>(
    '/v1/payments/fiat/settle-pending',
    {
      method: 'POST',
      body: JSON.stringify({ includeProcuredWallet }),
    },
  )
}

export function getPayoutPreferences() {
  return api<PayoutPreferences>('/v1/settings/payout-preferences')
}

export function updatePayoutPreferences(payload: {
  payout_mode: 'immediate' | 'scheduled'
  payout_schedule?: 'daily' | 'weekly' | null
  payout_min_ngn?: number
}) {
  return api<PayoutPreferences>('/v1/settings/payout-preferences', {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function getUserFossaPayWallet() {
  return api<UserFossaPayWallet>('/v1/settings/fossapay-wallet')
}

export function procureUserFossaPayWallet(profile: {
  firstName: string
  lastName: string
  middleName?: string
  emailAddress: string
  mobileNumber: string
  dateOfBirth: string
  address: string
  city: string
  country: string
  consent: boolean
}) {
  return api<UserFossaPayWallet>('/v1/settings/fossapay-wallet', {
    method: 'POST',
    body: JSON.stringify(profile),
  })
}

export function getUserFossaPayWalletBalance() {
  return api<UserWalletBalance>('/v1/settings/fossapay-wallet/balance')
}

export function getFiatStatusPresentation(
  status: FiatPaymentStatus,
  outcome?: string | null,
): { label: string; className: string } {
  if (outcome === 'paid_via_paj') {
    return { label: 'Paid via Paj (crypto)', className: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300' }
  }
  if (outcome === 'paid_via_crypto') {
    return { label: 'Paid on-chain', className: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300' }
  }

  switch (status) {
    case 'completed':
      return { label: 'Completed', className: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300' }
    case 'processing':
      return { label: 'Processing', className: 'bg-primary/10 text-primary' }
    case 'pending':
      return { label: 'Awaiting transfer', className: 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300' }
    case 'expired':
      return { label: 'Expired', className: 'bg-foreground/10 text-foreground/70' }
    case 'reversed':
      return { label: 'Reversed', className: 'bg-amber-100 text-amber-900 dark:bg-amber-500/15 dark:text-amber-200' }
    case 'failed':
      return {
        label: outcome === 'underpaid'
          ? 'Underpaid'
          : outcome === 'overpaid'
            ? 'Overpaid'
            : 'Failed',
        className: 'bg-red-100 text-red-700 dark:bg-red-500/15 dark:text-red-300',
      }
  }
}
