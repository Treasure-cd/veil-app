import { adminApi } from './api'

export type AdminRole = 'readonly' | 'support' | 'ops_admin' | 'super_admin'

export interface AdminUser {
  id: string
  email: string | null
  fullName: string | null
  walletAddress: string | null
  role: AdminRole
  totpEnabled: boolean
  isActive: boolean
  mustCompleteSetup: boolean
  lastLoginAt: string | null
  createdAt: string
  updatedAt: string
}

export interface AdminLoginResponse {
  mfaRequired: boolean
  mfaToken?: string
  setupOnly: boolean
  accessToken?: string
  refreshToken?: string
  admin?: AdminUser
}

export interface FlowAnomaly {
  code: string
  severity: 'critical' | 'high' | 'medium' | 'low' | string
  message: string
}

export interface PaymentTraceEvent {
  id: string
  paymentIntentId: string | null
  fiatPaymentId: string | null
  pajOrderId: string | null
  payrollGroupId: string | null
  bankAccountId: string | null
  refundId: string | null
  siteId: string | null
  source: string
  eventType: string
  status: 'info' | 'ok' | 'warn' | 'error' | string
  summary: string
  details: Record<string, unknown> | null
  actorAddress: string | null
  actorType: string | null
  actorId: string | null
  requestId: string | null
  createdAt: string | null
}

export interface FiatPaymentItem {
  id: string
  paymentIntentId: string | null
  flow: 'checkout' | 'payout'
  reference: string
  fossapayId?: string | null
  amount: string
  fee?: string | null
  receivedAmount?: string | null
  bankName?: string | null
  accountNumber?: string | null
  accountName?: string | null
  status: string
  failureReason?: string | null
  createdAt: string | null
}

export interface PajOfframpOrder {
  id: string
  paymentIntentId: string | null
  pajOrderId?: string | null
  chain: string
  mint: string
  tokenSymbol: string
  tokenDecimals: number
  depositAddress: string
  tokenAmount: string | null
  fiatAmount: string | null
  currency: string
  rate: string | null
  feeUsdc: string | null
  bankCode?: string
  bankName?: string | null
  accountNumber?: string
  accountName?: string | null
  status: 'INIT' | 'PROCESSING' | 'COMPLETED' | 'ERROR'
  txSignature: string | null
  failureReason?: string | null
  merchantAddress?: string | null
  merchantEmail?: string | null
  expiresAt: string | null
  createdAt: string | null
  updatedAt?: string | null
}

export interface MerchantBankAccount {
  id: string
  pajAccountId?: string
  bankCode?: string
  bankName: string
  accountNumber?: string
  accountName?: string
  solanaAddress?: string
  evmAddress?: string | null
  isDefault: boolean
  merchantAddress?: string | null
  createdAt?: string | null
}

export interface RefundSiteAccountingSummary {
  siteId: string
  siteName: string
  siteSlug: string
  fossapaySetupStatus: string
  fossapayWalletId: string | null
  liveAvailableBalanceNgn: string | null
  liveBalanceError: string | null
  balanceSource: 'live_fossapay_wallet' | 'ledger_estimate'
  collectedGrossNgn: string
  netCollectedNgn: string
  payoutsCompletedNgn: string
  payoutsInFlightNgn: string
  refundsCompletedNgn: string
  refundsPendingNgn: string
  ledgerAvailableNgn: string
  effectiveAvailableNgn: string
  otherPendingRefundsNgn: string
  canAffordRefund: boolean
  canAffordAllPending: boolean
  shortfallNgn: string
  shortfallWithPendingNgn: string
  affordabilityStatus: 'sufficient' | 'tight_with_pending' | 'insufficient'
}

export interface RefundItem {
  id: string
  paymentIntentId: string | null
  fiatPaymentId: string | null
  pajOrderId: string | null
  payoutFiatPaymentId: string | null
  rail: 'fossapay_payout' | 'onchain_verified' | 'external_manual'
  reasonCode: string
  reasonNote: string
  amountNgn: string | null
  amountAtomic: string | null
  tokenSymbol: string | null
  destinationBankCode: string | null
  destinationBankName: string | null
  destinationAccountNumber: string | null
  destinationAccountName: string | null
  destinationWalletAddress: string | null
  txSignature: string | null
  externalReference: string | null
  requiresDualApproval: boolean
  status: 'requested' | 'approved' | 'processing' | 'completed' | 'failed' | 'rejected'
  failureReason: string | null
  requestedByAdminId: string | null
  requestedByUserId?: string | null
  siteId?: string | null
  collectionSubmissionId?: string | null
  siteName?: string | null
  siteSlug?: string | null
  collectionName?: string | null
  siteAccounting?: RefundSiteAccountingSummary | null
  approvedByAdminId: string | null
  executedByAdminId: string | null
  rejectedByAdminId: string | null
  approvedAt: string | null
  executedAt: string | null
  completedAt: string | null
  rejectedAt: string | null
  createdAt: string | null
  updatedAt: string | null
}

export interface PajWebhookEventItem {
  id: string
  pajOrderId: string | null
  localOrderId: string | null
  statusReported: string | null
  txSignature: string | null
  signatureValid: boolean
  matched: boolean
  headerTimestamp: string | null
  payload: Record<string, unknown> | null
  errorReason: string | null
  requestId: string | null
  receivedAt: string | null
}

export interface ProviderApiLogItem {
  id: string
  provider: 'pajcash' | 'fossapay' | string
  method: string
  path: string
  httpStatus: number | null
  latencyMs: number
  success: boolean
  errorMessage: string | null
  requestId: string | null
  paymentIntentId: string | null
  pajOrderId: string | null
  fiatPaymentId: string | null
  bankAccountId: string | null
  createdAt: string | null
}

export interface AdminOverview {
  network: string
  totalIntents: number
  totalVolumeNgn: string
  settledVolumeNgn: string
  inFlightVolumeNgn: string
  refundedVolumeNgn: string
  pendingRefundCount: number
  dualApprovalThresholdNgn: number
  statusCounts: Record<string, number>
  railCounts: Record<string, number>
  pajOrderCount: number
  pajStatusCounts: Record<string, number>
  anomalousIntentCount: number
  anomalyBreakdown: Record<string, number>
  unlinkedFiatCount: number
  payrollGroupCount: number
  merchantCount: number
  adminCount: number
  traceEventCount: number
}

export interface ProviderHealthResponse {
  fossapay: {
    ok: boolean
    latencyMs?: number
    masterWallet?: Record<string, unknown>
    error?: string
  }
  pajcash: {
    ok: boolean
    configured: boolean
    latencyMs?: number
    rates?: Record<string, unknown>
    error?: string
  }
  solana: {
    ok: boolean
    network: string
    slot?: number
    latencyMs?: number
    error?: string
  }
}

export interface AdminFlowSummary {
  id: string
  merchantRef: string
  memo: string | null
  merchantAddress: string | null
  merchantEmail?: string | null
  recipientAddress: string
  channel: string
  receiveMode: 'private' | 'public'
  settlementTarget: 'crypto' | 'fiat'
  allowFiatCheckout: boolean
  intentStatus: string
  failureReason: string | null
  paidVia: string | null
  settlementStatus: 'settled' | 'settling' | 'awaiting_claim' | 'pending' | 'expired' | 'failed'
  refundStatus: string
  refundedAmountNgn: string
  amountNgn: string | null
  token: string
  tokenAmount: string
  rateNgnPerToken: string | null
  fundSignature: string | null
  claimSignature: string | null
  bankAccount: MerchantBankAccount | null
  latestCheckout: FiatPaymentItem | null
  latestPayout: FiatPaymentItem | null
  primaryPaj: PajOfframpOrder | null
  anomalies: FlowAnomaly[]
  recommendedAction: string | null
  traceCount: number
  latestTrace: PaymentTraceEvent | null
  createdAt: string | null
  updatedAt: string | null
  expiresAt: string | null
}

export interface AdminDecisionRecord {
  id: string
  paymentIntentId: string
  messageSha256: string
  messageTextStored: boolean
  messageText: string | null
  parserSource: string
  parserModel: string | null
  parsed: {
    intent?: string | null
    amountNgn?: string | null
    memo?: string | null
    receiveMode?: string | null
    cryptoOnly?: boolean
    amountError?: string | null
  }
  rateNgnPerToken: string | null
  signature: string
  signingKeyId: string
  signatureStatus: string
  createdAt: string | null
}

export interface AdminFlowDetail extends AdminFlowSummary {
  decisionRecord: AdminDecisionRecord | null
  checkouts: FiatPaymentItem[]
  payouts: FiatPaymentItem[]
  pajOrders: PajOfframpOrder[]
  refunds: RefundItem[]
  webhookEvents: {
    eventId: string
    eventType: string
    reference: string | null
    receivedAt: string | null
  }[]
  pajWebhooks: PajWebhookEventItem[]
  providerLogs: ProviderApiLogItem[]
  traces: PaymentTraceEvent[]
}

export interface PajOrderDetailResponse {
  order: PajOfframpOrder
  bankAccount: MerchantBankAccount | null
  traces: PaymentTraceEvent[]
  webhooks: PajWebhookEventItem[]
  apiLogs: ProviderApiLogItem[]
  refunds: RefundItem[]
}

export interface PajScanDepositResponse {
  orderId: string
  expectedMint: string
  expectedAtomic: string
  scannedAddresses: string[]
  candidates: { signature: string; address: string; matchedAmountAndMint: boolean }[]
  matchedSignature: string | null
  applied: boolean
}

export interface VerifySignatureRecoveryResponse {
  dryRun: boolean
  applied: boolean
  matchedWithMemo: boolean
  matchedWithoutMemo: boolean
  duplicateIntentId: string | null
  targetAddress: string
  targetMint: string
  targetAtomic: string
  flow: AdminFlowDetail
}

export interface AdminMerchantItem {
  id: string
  address: string
  email?: string | null
  hasWallet: boolean
  phoneMasked: string | null
  defaultSettlementTarget: string | null
  isSuspended: boolean
  suspendedReason: string | null
  bankAccountCount: number
  intentCount: number
  createdAt: string | null
}

export interface AdminSiteItem {
  id: string
  name: string
  slug: string
  status: string
  ownerId: string
  ownerAddress: string | null
  ownerEmail?: string | null
  ownerPhoneMasked?: string | null
  fossapaySetupStatus?: string
  collectionCount: number
  publishedAt: string | null
  createdAt: string | null
}

export interface AdminPayrollItem {
  id: string
  employerAddress: string | null
  employerRef: string
  title: string
  token: string
  status: string
  recipientCount: number
  totalAmountNgn: string
  totalAmountToken: string
  vaultSignature: string | null
  releaseSignature: string | null
  failureReason: string | null
  releaseAt: string | null
  createdAt: string | null
}

export interface AdminSessionItem {
  id: string
  adminUserId: string
  adminEmail: string | null
  adminWallet: string | null
  authMethod: string
  setupOnly: boolean
  ipAddress: string | null
  userAgent: string | null
  expiresAt: string | null
  revokedAt: string | null
  createdAt: string | null
}

export interface AdminAuditLogItem {
  id: string
  adminUserId: string | null
  adminEmail: string | null
  adminRole: string | null
  action: string
  resourceType: string
  resourceId: string | null
  reason: string | null
  requestId: string | null
  ipAddress: string | null
  before: Record<string, unknown> | null
  after: Record<string, unknown> | null
  status: string
  createdAt: string | null
}

// --- Auth API ---
export const adminPasswordLogin = (email: string, password: string) =>
  adminApi<AdminLoginResponse>('/v1/admin/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  })

export const adminWalletChallenge = (address: string) =>
  adminApi<{ nonce: string; message: string }>('/v1/admin/auth/wallet/challenge', {
    method: 'POST',
    body: JSON.stringify({ address }),
  })

export const adminWalletLogin = (address: string, signature: string, message: string) =>
  adminApi<AdminLoginResponse>('/v1/admin/auth/wallet/login', {
    method: 'POST',
    body: JSON.stringify({ address, signature, message }),
  })

export const adminVerifyTotp = (mfaToken: string, code: string) =>
  adminApi<AdminLoginResponse>('/v1/admin/auth/totp/verify', {
    method: 'POST',
    body: JSON.stringify({ mfaToken, code }),
  })

export const adminSetupCredentials = (email: string, password: string, fullName?: string) =>
  adminApi<{ setupOnly: boolean; accessToken: string; admin: AdminUser }>(
    '/v1/admin/auth/setup-credentials',
    {
      method: 'POST',
      body: JSON.stringify({ email, password, ...(fullName?.trim() ? { fullName: fullName.trim() } : {}) }),
    },
  )

export const adminSetupTotp = () =>
  adminApi<{ secret: string; otpauthUrl: string }>('/v1/admin/auth/totp/setup', {
    method: 'POST',
  })

export const adminConfirmTotp = (code: string) =>
  adminApi<{ admin: AdminUser }>('/v1/admin/auth/totp/confirm', {
    method: 'POST',
    body: JSON.stringify({ code }),
  })

export const adminDisableTotp = (payload: { password?: string; code?: string }) =>
  adminApi<{ admin: AdminUser }>('/v1/admin/auth/totp/disable', {
    method: 'POST',
    body: JSON.stringify(payload),
  })

export const adminMe = () =>
  adminApi<{ admin: AdminUser; session: { id: string; authMethod: string; setupOnly: boolean } }>(
    '/v1/admin/auth/me',
  )

export const adminLogout = () =>
  adminApi<{ ok: boolean }>('/v1/admin/auth/logout', { method: 'POST' })

// --- Overview & Health ---
export const getAdminOverview = () => adminApi<AdminOverview>('/v1/admin/overview')
export const getProviderHealth = () => adminApi<ProviderHealthResponse>('/v1/admin/health/providers')

// --- Flows & Interventions ---
export const listAdminFlows = (params: {
  status?: string
  rail?: string
  q?: string
  limit?: number
  offset?: number
} = {}) => {
  const qs = new URLSearchParams()
  if (params.status && params.status !== 'all') qs.set('status', params.status)
  if (params.rail && params.rail !== 'all') qs.set('rail', params.rail)
  if (params.q?.trim()) qs.set('q', params.q.trim())
  if (params.limit) qs.set('limit', String(params.limit))
  if (params.offset) qs.set('offset', String(params.offset))
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return adminApi<{ total: number; limit: number; offset: number; items: AdminFlowSummary[] }>(
    `/v1/admin/flows${suffix}`,
  )
}

export const getAdminFlowDetail = (intentId: string) =>
  adminApi<AdminFlowDetail>(`/v1/admin/flows/${intentId}`)

export const reconcileAdminFlow = (intentId: string, note?: string) =>
  adminApi<AdminFlowDetail>(`/v1/admin/flows/${intentId}/reconcile`, {
    method: 'POST',
    body: JSON.stringify(note ? { note } : {}),
  })

export const retryAdminPayout = (intentId: string, note?: string) =>
  adminApi<AdminFlowDetail>(`/v1/admin/flows/${intentId}/retry-payout`, {
    method: 'POST',
    body: JSON.stringify(note ? { note } : {}),
  })

export const expireAdminFlowCheckout = (intentId: string, note?: string) =>
  adminApi<AdminFlowDetail>(`/v1/admin/flows/${intentId}/expire-checkout`, {
    method: 'POST',
    body: JSON.stringify(note ? { note } : {}),
  })

export const resolveAdminAnomaly = (intentId: string, note: string, anomalyCode?: string) =>
  adminApi<AdminFlowDetail>(`/v1/admin/flows/${intentId}/resolve-anomaly`, {
    method: 'POST',
    body: JSON.stringify({ note, ...(anomalyCode ? { anomalyCode } : {}) }),
  })

export const notifyAdminMerchant = (intentId: string, note?: string) =>
  adminApi<AdminFlowDetail>(`/v1/admin/flows/${intentId}/notify-merchant`, {
    method: 'POST',
    body: JSON.stringify(note ? { note } : {}),
  })

export const verifySignatureRecovery = (
  intentId: string,
  payload: {
    signature: string
    rail: 'direct' | 'paj' | 'umbra'
    pajOfframpOrderId?: string
    dryRun: boolean
    ignoreExpiryWindow?: boolean
    note?: string
  },
) =>
  adminApi<VerifySignatureRecoveryResponse>(`/v1/admin/flows/${intentId}/verify-signature`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })

// --- Paj Cash Trace Layer ---
export const listPajOrders = (params: { status?: string; q?: string } = {}) => {
  const qs = new URLSearchParams()
  if (params.status && params.status !== 'all') qs.set('status', params.status)
  if (params.q?.trim()) qs.set('q', params.q.trim())
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return adminApi<{ total: number; items: PajOfframpOrder[] }>(`/v1/admin/paj/orders${suffix}`)
}

export const getPajOrderDetail = (orderId: string) =>
  adminApi<PajOrderDetailResponse>(`/v1/admin/paj/orders/${orderId}`)

export const reconcilePajOrderAdmin = (orderId: string) =>
  adminApi<PajOrderDetailResponse>(`/v1/admin/paj/orders/${orderId}/reconcile`, {
    method: 'POST',
  })

export const scanPajOrderDeposit = (orderId: string, applyIfMatched = false) =>
  adminApi<PajScanDepositResponse>(
    `/v1/admin/paj/orders/${orderId}/scan-deposit?applyIfMatched=${String(applyIfMatched)}`,
    { method: 'POST' },
  )

export const listPajBankAccounts = () =>
  adminApi<{ total: number; items: MerchantBankAccount[] }>('/v1/admin/paj/bank-accounts')

export const listPajWebhooks = (onlyInvalid = false) =>
  adminApi<{ total: number; items: PajWebhookEventItem[] }>(
    `/v1/admin/paj/webhooks?onlyInvalid=${String(onlyInvalid)}`,
  )

export const listProviderApiLogs = (provider = 'all', onlyErrors = false) =>
  adminApi<{ total: number; items: ProviderApiLogItem[] }>(
    `/v1/admin/provider-logs?provider=${encodeURIComponent(provider)}&onlyErrors=${String(onlyErrors)}`,
  )

// --- Refunds ---
export const listAdminRefunds = (status = 'all') =>
  adminApi<{ total: number; items: RefundItem[] }>(`/v1/admin/refunds?status=${encodeURIComponent(status)}`)

export const refundBankEnquiry = (bankCode: string, accountNumber: string, amountNgn?: number) =>
  adminApi<{
    account: { bankCode: string; bankName?: string; accountName: string; accountNumber: string }
    fee: { fee?: number | string; total?: number | string } | null
    masterWallet: Record<string, unknown> | null
    requiresDualApproval: boolean
    dualApprovalThresholdNgn: number
  }>('/v1/admin/refunds/bank-enquiry', {
    method: 'POST',
    body: JSON.stringify({ bankCode, accountNumber, ...(amountNgn ? { amountNgn } : {}) }),
  })

export const listFossaPayBanks = () =>
  adminApi<{ code: string; name: string }[]>('/v1/payments/fiat/banks').catch(() => [])

export const createAdminRefund = (payload: {
  paymentIntentId?: string
  fiatPaymentId?: string
  pajOrderId?: string
  rail: 'fossapay_payout' | 'onchain_verified' | 'external_manual'
  reasonCode: string
  reasonNote: string
  amountNgn?: number
  amountAtomic?: string
  tokenSymbol?: string
  destinationBankCode?: string
  destinationBankName?: string
  destinationAccountNumber?: string
  destinationAccountName?: string
  destinationWalletAddress?: string
  txSignature?: string
  externalReference?: string
  autoExecute?: boolean
}) =>
  adminApi<RefundItem>('/v1/admin/refunds', {
    method: 'POST',
    body: JSON.stringify(payload),
  })

export const approveAdminRefund = (refundId: string, note?: string) =>
  adminApi<RefundItem>(`/v1/admin/refunds/${refundId}/approve`, {
    method: 'POST',
    body: JSON.stringify(note ? { note } : {}),
  })

export const rejectAdminRefund = (refundId: string, reason: string) =>
  adminApi<RefundItem>(`/v1/admin/refunds/${refundId}/reject`, {
    method: 'POST',
    body: JSON.stringify({ reason }),
  })

export const executeAdminRefund = (
  refundId: string,
  payload: { txSignature?: string; externalReference?: string; note?: string } = {},
) =>
  adminApi<RefundItem>(`/v1/admin/refunds/${refundId}/execute`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })

export const reconcileAdminRefund = (refundId: string) =>
  adminApi<RefundItem>(`/v1/admin/refunds/${refundId}/reconcile`, {
    method: 'POST',
  })

// --- Platform Entities & Governance ---
export const listAdminMerchants = (q?: string) =>
  adminApi<{ total: number; items: AdminMerchantItem[] }>(
    `/v1/admin/merchants${q?.trim() ? `?q=${encodeURIComponent(q.trim())}` : ''}`,
  )

export const suspendAdminMerchant = (userId: string, suspended: boolean, reason?: string) =>
  adminApi<{ id: string; isSuspended: boolean; suspendedReason: string | null }>(
    `/v1/admin/merchants/${userId}/suspend`,
    {
      method: 'POST',
      body: JSON.stringify({ suspended, ...(reason ? { reason } : {}) }),
    },
  )

export const listAdminSites = () =>
  adminApi<{ total: number; items: AdminSiteItem[] }>('/v1/admin/sites')

export const unpublishAdminSite = (siteId: string, note?: string) =>
  adminApi<{ id: string; slug: string; status: string }>(`/v1/admin/sites/${siteId}/unpublish`, {
    method: 'POST',
    body: JSON.stringify(note ? { note } : {}),
  })

export const updateAdminMerchantEmail = (userId: string, email: string | null) =>
  adminApi<{ id: string; address: string; email: string | null }>(`/v1/admin/merchants/${userId}`, {
    method: 'PATCH',
    body: JSON.stringify({ email }),
  })

export interface AdminCollectionItem {
  id: string
  siteId: string
  name: string
  slug: string
  amountNgn: number
  feeBearer: 'customer' | 'merchant'
  historicalTellerEnabled: boolean
  status: string
}

export const listAdminSiteCollections = (siteId: string) =>
  adminApi<{ items: AdminCollectionItem[] }>(`/v1/admin/sites/${siteId}/collections`)

export const updateAdminCollectionFeeBearer = (
  collectionId: string,
  feeBearer: 'customer' | 'merchant',
  reason?: string,
) =>
  adminApi<{
    id: string
    siteId: string
    feeBearer: 'customer' | 'merchant'
    historicalTellerEnabled: boolean
  }>(`/v1/admin/sites/collections/${collectionId}/fee-bearer`, {
    method: 'PATCH',
    body: JSON.stringify({ feeBearer, ...(reason ? { reason } : {}) }),
  })

export const reassignAdminSite = (
  siteId: string,
  payload: { ownerId?: string; ownerEmail?: string; ownerAddress?: string; reason?: string },
) =>
  adminApi<{
    id: string
    name: string
    slug: string
    status: string
    ownerId: string
    ownerAddress: string | null
    ownerEmail?: string | null
    ownerPhoneMasked?: string | null
    fossapaySetupStatus: string
    previousOwnerId: string
    previousOwnerAddress: string | null
    previousOwnerEmail?: string | null
  }>(`/v1/admin/sites/${siteId}/reassign`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })

export const listAdminPayroll = () =>
  adminApi<{ total: number; items: AdminPayrollItem[] }>('/v1/admin/payroll')

export const listUnlinkedFiat = () =>
  adminApi<{ total: number; items: (FiatPaymentItem & { userAddress: string | null })[] }>(
    '/v1/admin/unlinked-fiat',
  )

export const listAdminWebhooks = () =>
  adminApi<{
    fossapay: { eventId: string; eventType: string; reference: string | null; receivedAt: string | null }[]
    pajcash: PajWebhookEventItem[]
  }>('/v1/admin/webhooks')

export const listWhatsAppOutbound = () =>
  adminApi<{
    total: number
    items: {
      id: string
      recipientPhone: string
      messageType: string
      providerMessageId: string | null
      status: string
      errorJson: string | null
      createdAt: string | null
    }[]
  }>('/v1/admin/whatsapp/outbound')

export const retryWhatsAppOutbound = (msgId: string) =>
  adminApi<{ ok: boolean }>(`/v1/admin/whatsapp/outbound/${msgId}/retry`, { method: 'POST' })

export const listAdminTeam = () =>
  adminApi<{ items: AdminUser[] }>('/v1/admin/team')

export const createTeamAdmin = (payload: {
  email?: string
  password?: string
  fullName?: string
  walletAddress?: string
  role: AdminRole
}) =>
  adminApi<AdminUser>('/v1/admin/team', {
    method: 'POST',
    body: JSON.stringify(payload),
  })

export const updateTeamAdmin = (
  adminId: string,
  payload: { role?: AdminRole; isActive?: boolean; resetTotp?: boolean },
) =>
  adminApi<AdminUser>(`/v1/admin/team/${adminId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })

export const listAdminSessions = () =>
  adminApi<{ items: AdminSessionItem[] }>('/v1/admin/sessions')

export const revokeAdminSession = (sessionId: string) =>
  adminApi<{ ok: boolean }>(`/v1/admin/sessions/${sessionId}`, { method: 'DELETE' })

export const listAdminAuditLogs = (action = 'all') =>
  adminApi<{ total: number; items: AdminAuditLogItem[] }>(
    `/v1/admin/audit-logs?action=${encodeURIComponent(action)}`,
  )

export interface AdminMasterWalletAudit {
  masterWallet: {
    liveAvailableBalance: string | null
    currency: string
    liveBalanceError: string | null
    collectedGrossNgn: string
    checkoutFeesNgn: string
    netReceivableNgn: string
    settledOutNgn: string
    processingOutNgn: string
    refundedNgn: string
    expectedLiabilityNgn: string
    liveMinusLiabilityNgn: string | null
  }
  procuredWallets: {
    collectedGrossNgn: string
    settledOutNgn: string
  }
  merchants: {
    userId: string
    address: string | null
    email: string | null
    payoutMode: string
    payoutSchedule: string | null
    hasProcuredWallet: boolean
    procuredWalletId: string | null
    masterCollectedGrossNgn: string
    masterCheckoutFeesNgn: string
    masterNetReceivableNgn: string
    masterSettledNgn: string
    masterProcessingNgn: string
    masterRefundedNgn: string
    masterPendingLiabilityNgn: string
    procuredCollectedGrossNgn: string
    procuredSettledNgn: string
    checkoutCount: number
    payoutCount: number
  }[]
}

export interface AdminSiteAccounting {
  site: {
    id: string
    name: string
    slug: string
    status: string
    ownerId: string
  }
  wallet: {
    setupStatus: string
    walletId: string | null
    splitCode: string | null
    bankName: string | null
    accountNumber: string | null
    currency: string
    liveAvailableBalanceNgn: string | null
    liveBalanceError: string | null
  }
  summary: {
    paidOnlineCount: number
    collectedGrossNgn: string
    checkoutFeesNgn: string
    netCollectedNgn: string
    siteWalletNetCollectedNgn: string
    masterWalletNetCollectedNgn: string
    cryptoCollectedNgn: string
    payoutsCompletedNgn: string
    payoutsInFlightNgn: string
    refundsCompletedNgn: string
    fossapayRefundsCompletedNgn: string
    manualOrOnchainRefundsCompletedNgn: string
    refundsPendingNgn: string
    completedRefundCount: number
    pendingRefundCount: number
    ledgerAvailableNgn: string
    ledgerAfterPendingRefundsNgn: string
    effectiveAvailableNgn: string
    effectiveAfterPendingRefundsNgn: string
    liveMinusLedgerNgn: string | null
    balanceSource: 'live_fossapay_wallet' | 'ledger_estimate'
  }
  collections: {
    collectionId: string
    name: string
    slug: string
    status: string
    amountNgn: number
    paidCount: number
    collectedGrossNgn: string
    checkoutFeesNgn: string
    netCollectedNgn: string
    refundedCompletedNgn: string
    refundsPendingNgn: string
  }[]
}

export const getAdminSiteAccounting = (siteId: string) =>
  adminApi<AdminSiteAccounting>(`/v1/admin/sites/${siteId}/accounting`)

export const getAdminMasterWalletAudit = () =>
  adminApi<AdminMasterWalletAudit>('/v1/admin/fiat/master-audit')

export const adminSettleMerchantPending = (userId: string, note?: string) =>
  adminApi<{ payoutsCreated: unknown[]; settledIntentCount: number; totalSettledNgn: string }>(
    `/v1/admin/fiat/settle-merchant/${userId}`,
    {
      method: 'POST',
      body: JSON.stringify(note ? { note } : {}),
    },
  )

// --- Custom Message Broadcasts ---
export type AdminBroadcastAudience = 'all' | 'selected' | 'single' | 'site_subscribers'
export type AdminBroadcastChannelMode = 'user_preference' | 'whatsapp' | 'email' | 'both'

export interface AdminBroadcastPreview {
  audienceType: AdminBroadcastAudience
  channelMode: AdminBroadcastChannelMode
  totalRecipients: number
  whatsappTargets: number
  emailTargets: number
  unreachableCount: number
  whatsappConfigured: boolean
  emailConfigured: boolean
  siteName: string | null
}

export interface AdminBroadcastItem {
  id: string
  adminUserId: string
  adminEmail: string | null
  audienceType: AdminBroadcastAudience
  channelMode: AdminBroadcastChannelMode
  subject: string | null
  body: string
  targetSiteId: string | null
  targetUserIds: string[]
  totalRecipients: number
  whatsappSent: number
  emailSent: number
  failedCount: number
  status: string
  createdAt: string | null
}

export const previewAdminBroadcast = (payload: {
  audience_type: AdminBroadcastAudience
  channel_mode: AdminBroadcastChannelMode
  user_ids?: string[]
  site_id?: string | null
}) =>
  adminApi<AdminBroadcastPreview>('/v1/admin/broadcasts/preview', {
    method: 'POST',
    body: JSON.stringify(payload),
  })

export const sendAdminBroadcast = (payload: {
  audience_type: AdminBroadcastAudience
  channel_mode: AdminBroadcastChannelMode
  subject?: string | null
  body: string
  user_ids?: string[]
  site_id?: string | null
}) =>
  adminApi<AdminBroadcastItem>('/v1/admin/broadcasts', {
    method: 'POST',
    body: JSON.stringify(payload),
  })

export const listAdminBroadcasts = (limit = 50) =>
  adminApi<{ total: number; items: AdminBroadcastItem[] }>(`/v1/admin/broadcasts?limit=${limit}`)
