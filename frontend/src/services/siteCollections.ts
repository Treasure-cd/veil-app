import type { InvitedPrivateCollection } from './sites'
import { api, apiRawFetch } from './api'

export type CollectionFieldType = 'text' | 'email' | 'number' | 'select' | 'checkbox'
export type CollectionVisibility = 'public' | 'private'
export type CollectionAccessMode = 'public' | 'restricted' | 'link'

export interface SiteCategoryItem {
  id: string
  site_id: string
  name: string
  slug: string
  description: string | null
  sort_order: number
  collection_count?: number
  created_at: string
  updated_at: string
}

export interface CollectionInvite {
  id: string
  collection_id: string
  invitee_name: string | null
  invitee_email: string | null
  invitee_phone_e164: string | null
  invitee_wallet: string | null
  has_account: boolean
  invite_token: string
  invite_path: string
  status: 'invited' | 'paid' | 'revoked' | string
  payment_status: string | null
  notified_at: string | null
  paid_at: string | null
  created_at: string
}

export interface CollectionFormField {
  id: string
  label: string
  type: CollectionFieldType
  required: boolean
  options: string[]
}

export interface SiteCollection {
  id: string
  site_id: string
  category_id?: string | null
  category_name?: string | null
  category_slug?: string | null
  name: string
  slug: string
  description: string | null
  amount_ngn: number
  fee_bearer: 'customer' | 'merchant'
  historical_teller_enabled: boolean
  visibility: CollectionVisibility
  access_mode: CollectionAccessMode
  share_token?: string | null
  invite_count?: number
  form_fields: CollectionFormField[]
  status: 'draft' | 'published'
  created_at: string
  updated_at: string
  published_at: string | null
}

export interface PublicCollection {
  site_name: string
  site_slug: string
  site_logo_url?: string | null
  site_status?: string
  name: string
  slug: string
  description: string | null
  amount_ngn: number
  fee_bearer: 'customer' | 'merchant'
  category_id?: string | null
  category_name?: string | null
  category_slug?: string | null
  visibility?: CollectionVisibility
  access_mode?: CollectionAccessMode
  access_via?: 'public' | 'invite' | 'share_link' | 'site_admin' | string
  invitee_name?: string | null
  invitee_email?: string | null
  historical_teller_enabled: boolean
  online_checkout_ready: boolean
  form_fields: CollectionFormField[]
}

export interface CollectionSubmission {
  id: string
  payment_intent_id: string | null
  payment_status: string
  raw_payment_status?: string
  payer_name?: string | null
  payer_email?: string | null
  amount_ngn?: number
  paid_via?: string | null
  refund_id?: string | null
  refund_status?: string | null
  refund_rail?: string | null
  refund_amount_ngn?: string | null
  refund_reason_code?: string | null
  refund_reason_note?: string | null
  refund_reference?: string | null
  refunded_at?: string | null
  responses: Record<string, string | boolean>
  created_at: string
}

export type SiteCollectionRefundRail = 'external_manual' | 'onchain_verified' | 'fossapay_payout'

export interface SiteCollectionRefundPayload {
  rail: SiteCollectionRefundRail
  reason_code: string
  reason_note: string
  amount_ngn?: number
  destination_bank_code?: string
  destination_bank_name?: string
  destination_account_number?: string
  destination_account_name?: string
  destination_wallet_address?: string
  tx_signature?: string
  external_reference?: string
}

export interface SiteCollectionRefundResponse {
  refund: {
    id: string
    rail: string
    status: string
    amountNgn: string | null
    reasonCode: string
    reasonNote: string
    requiresDualApproval: boolean
  }
  submission_status: 'refunded' | 'refund_requested'
}

export interface SiteFossaPayWallet {
  status: string
  bank_name: string | null
  bank_code: string | null
  account_number: string | null
}

export interface SiteWalletBalance {
  site_id: string
  wallet_id: string
  balance: string | null
  currency: string
  as_of: string
}

export interface SiteFossaPayProfile {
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
}

export interface SiteFinancials {
  site_id: string
  site_name: string
  period: { start: string | null; end: string | null }
  total_received_ngn: string
  total_submissions: number
  paid_submissions: number
  highest_collection: SiteFinancialCollection | null
  collections: SiteFinancialCollection[]
}

export interface SiteFinancialCollection {
  id: string
  name: string
  slug: string
  amount_ngn: number
  has_form: boolean
  form_fields: number
  submissions: number
  paid_count: number
  received_ngn: string
  conversion_rate: number
}

export interface SiteMember {
  id: string | null
  site_id: string
  user_id: string
  email: string | null
  address: string
  role: 'owner' | 'site_admin'
  created_at: string
}

export interface HistoricalTellerDuplicateFlag {
  code: string
  severity: string
  message: string
  matchedSubmissionId?: string
  matchedIntentId?: string
}

export interface HistoricalTellerItem {
  id: string
  collection_id: string
  status: string
  payer_name: string | null
  payer_email: string | null
  payer_reference: string | null
  claimed_amount_ngn: number | null
  claimed_paid_at: string | null
  ocr_status: string
  ocr_extracted: {
    amounts?: string[]
    primary_amount?: string | null
    dates?: string[]
    primary_date?: string | null
    references?: string[]
    primary_reference?: string | null
    banks?: string[]
    primary_bank?: string | null
  } | null
  ocr_confidence: number | null
  duplicate_flags: HistoricalTellerDuplicateFlag[]
  review_reason: string | null
  reviewed_at: string | null
  created_at: string
  asset_available: boolean
  ocr_raw_text?: string | null
  ocr_error?: string | null
  claimed_bank_name?: string | null
  reviewer_corrected_fields?: Record<string, unknown> | null
  response_data?: Record<string, string | boolean>
  retention_eligible_at?: string | null
  asset_deleted_at?: string | null
  receipt_id?: string | null
  receipt_number?: string | null
}

export interface ReceiptTemplate {
  id: string
  collection_id: string | null
  name: string
  html_template: string
  status: 'draft' | 'approved'
  approved_at: string | null
  updated_at: string
}

export interface ReceiptSummary {
  id: string
  receipt_number: string
  collection_id: string
  source_type: 'online_checkout' | 'historical_teller'
  status: 'issued' | 'revoked'
  payer_name: string | null
  payer_reference: string | null
  amount_ngn: number
  paid_at: string
  issued_at: string
  revoked_reason: string | null
  rendered_html?: string
}

export interface CollectionReportRow {
  id: string
  record_type: 'online_checkout' | 'historical_teller'
  collection_id: string
  collection_name: string
  collection_slug: string
  status: string
  raw_status: string
  route: string
  source: string
  amount_ngn: number
  currency: string
  fee_bearer: 'customer' | 'merchant' | null
  fee_ngn: string | null
  amount_payable_ngn: string | null
  settlement_amount_ngn: string | null
  payer_name: string | null
  payer_email: string | null
  payer_reference: string | null
  payment_intent_id: string | null
  receipt_id: string | null
  receipt_number: string | null
  receipt_status: string | null
  refund_id?: string | null
  refund_status?: string | null
  refund_rail?: string | null
  refund_amount_ngn?: string | null
  refund_reason_code?: string | null
  refund_reason_note?: string | null
  refund_reference?: string | null
  refunded_at?: string | null
  responses: Record<string, string | boolean>
  submitted_at: string
  paid_at: string | null
  ocr_status?: string
  review_reason?: string | null
}

export interface CollectionReportResponse {
  summary: {
    paid_online_count: number
    paid_online_ngn: string
    pending_count: number
    failed_or_cancelled_count: number
    refunded_count: number
    refunded_ngn?: string
    historical_review_count: number
    historical_approved_count: number
    historical_approved_ngn: string
    historical_rejected_count: number
    total_records: number
  }
  total: number
  page: number
  page_size: number
  rows: CollectionReportRow[]
}

export interface CollectionReportFilters {
  collection_id?: string
  status_filter?: string
  route_filter?: string
  include_refunded?: boolean
  start_date?: string
  end_date?: string
  search_q?: string
  page?: number
  page_size?: number
}

export interface PayerCollectionHistoryItem {
  id: string
  kind: 'online_checkout' | 'historical_teller'
  site_id: string
  site_name: string
  site_slug: string
  collection_id: string
  collection_name: string
  collection_slug: string
  amount_ngn: number
  status: string
  status_label: string
  review_reason?: string | null
  receipt_id: string | null
  receipt_number: string | null
  receipt_status: 'issued' | 'revoked' | null
  next_action: {
    type: 'pay' | 'download_receipt' | 'resubmit' | 'restart'
    label: string
    href?: string
  } | null
  created_at: string
}

function triggerBlobDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.click()
  URL.revokeObjectURL(url)
}

function reportQueryParams(filters: CollectionReportFilters): string {
  const params = new URLSearchParams()
  if (filters.collection_id && filters.collection_id !== 'all') params.set('collection_id', filters.collection_id)
  if (filters.status_filter && filters.status_filter !== 'all') params.set('status_filter', filters.status_filter)
  if (filters.route_filter && filters.route_filter !== 'all') params.set('route_filter', filters.route_filter)
  if (filters.include_refunded !== undefined) params.set('include_refunded', String(filters.include_refunded))
  if (filters.start_date) params.set('start_date', filters.start_date)
  if (filters.end_date) params.set('end_date', filters.end_date)
  if (filters.search_q?.trim()) params.set('search_q', filters.search_q.trim())
  if (filters.page) params.set('page', String(filters.page))
  if (filters.page_size) params.set('page_size', String(filters.page_size))
  const q = params.toString()
  return q ? `?${q}` : ''
}

// --- Site Categories ---
export const listSiteCategories = (siteId: string) =>
  api<SiteCategoryItem[]>(`/v1/sites/${siteId}/categories`)

export const createSiteCategory = (
  siteId: string,
  payload: { name: string; description?: string; sort_order?: number },
) =>
  api<SiteCategoryItem>(`/v1/sites/${siteId}/categories`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })

export const updateSiteCategory = (
  siteId: string,
  categoryId: string,
  payload: { name?: string; description?: string; sort_order?: number },
) =>
  api<SiteCategoryItem>(`/v1/sites/${siteId}/categories/${categoryId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })

export const deleteSiteCategory = (siteId: string, categoryId: string) =>
  api<{ ok: boolean }>(`/v1/sites/${siteId}/categories/${categoryId}`, {
    method: 'DELETE',
  })

export const listSiteCollections = (siteId: string) =>
  api<SiteCollection[]>(`/v1/sites/${siteId}/collections`)

export const getSiteFossaPayWallet = (siteId: string) =>
  api<SiteFossaPayWallet>(`/v1/sites/${siteId}/fossapay-wallet`)

export const getSiteFossaPayBalance = (siteId: string) =>
  api<SiteWalletBalance>(`/v1/sites/${siteId}/fossapay-wallet/balance`)

export const setupSiteFossaPayWallet = (
  siteId: string,
  profile: SiteFossaPayProfile,
) =>
  api<SiteFossaPayWallet>(`/v1/sites/${siteId}/fossapay-wallet`, {
    method: 'POST',
    body: JSON.stringify(profile),
  })

export const createSiteCollection = (
  siteId: string,
  payload: {
    name: string
    slug: string
    description: string
    amount_ngn: number
    form_fields: CollectionFormField[]
    fee_bearer?: 'customer' | 'merchant'
    historical_teller_enabled?: boolean
    category_id?: string | null
    visibility?: CollectionVisibility
    access_mode?: CollectionAccessMode
  },
) =>
  api<SiteCollection>(`/v1/sites/${siteId}/collections`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })

export const updateSiteCollection = (
  siteId: string,
  collectionId: string,
  payload: Partial<{
    name: string
    description: string
    amount_ngn: number
    fee_bearer: 'customer' | 'merchant'
    historical_teller_enabled: boolean
    category_id: string | null
    visibility: CollectionVisibility
    access_mode: CollectionAccessMode
  }>,
) =>
  api<SiteCollection>(`/v1/sites/${siteId}/collections/${collectionId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })

export const rotateCollectionShareLink = (siteId: string, collectionId: string) =>
  api<SiteCollection>(`/v1/sites/${siteId}/collections/${collectionId}/rotate-share-link`, {
    method: 'POST',
  })

export const listCollectionInvites = (siteId: string, collectionId: string) =>
  api<CollectionInvite[]>(`/v1/sites/${siteId}/collections/${collectionId}/invites`)

export const createCollectionInvites = (
  siteId: string,
  collectionId: string,
  payload: {
    recipients?: string[]
    name?: string
    email?: string
    phone_e164?: string
    wallet?: string
    send_notification?: boolean
  },
) =>
  api<{
    invites: CollectionInvite[]
    notification: { total: number; whatsapp_sent: number; email_sent: number; failed: number }
  }>(`/v1/sites/${siteId}/collections/${collectionId}/invites`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })

export const resendCollectionInvite = (siteId: string, collectionId: string, inviteId: string) =>
  api<{
    invite: CollectionInvite
    notification: { total: number; whatsapp_sent: number; email_sent: number; failed: number }
  }>(`/v1/sites/${siteId}/collections/${collectionId}/invites/${inviteId}/resend`, {
    method: 'POST',
  })

export const revokeCollectionInvite = (siteId: string, collectionId: string, inviteId: string) =>
  api<CollectionInvite>(`/v1/sites/${siteId}/collections/${collectionId}/invites/${inviteId}`, {
    method: 'DELETE',
  })

export const publishSiteCollection = (siteId: string, collectionId: string) =>
  api<SiteCollection>(`/v1/sites/${siteId}/collections/${collectionId}/publish`, {
    method: 'POST',
  })

export const unpublishSiteCollection = (siteId: string, collectionId: string) =>
  api<SiteCollection>(`/v1/sites/${siteId}/collections/${collectionId}/unpublish`, {
    method: 'POST',
  })

export const listCollectionSubmissions = (siteId: string, collectionId: string) =>
  api<CollectionSubmission[]>(
    `/v1/sites/${siteId}/collections/${collectionId}/submissions`,
  )

export const getSiteFinancials = (siteId: string) =>
  api<SiteFinancials>(`/v1/sites/${siteId}/financials`)

export async function downloadSiteFinancials(siteId: string, filename: string) {
  const res = await apiRawFetch(`/v1/sites/${siteId}/financials/export.xlsx`)
  triggerBlobDownload(await res.blob(), filename)
}

export const getCollectionReport = (siteId: string, filters: CollectionReportFilters = {}) =>
  api<CollectionReportResponse>(`/v1/sites/${siteId}/reports/collections${reportQueryParams(filters)}`)

export async function downloadCollectionReportXlsx(
  siteId: string,
  filters: CollectionReportFilters,
  filename: string,
) {
  const res = await apiRawFetch(`/v1/sites/${siteId}/reports/collections.xlsx${reportQueryParams(filters)}`)
  triggerBlobDownload(await res.blob(), filename)
}

// --- Site Members ---
export const listSiteMembers = (siteId: string) =>
  api<SiteMember[]>(`/v1/sites/${siteId}/members`)

export const inviteSiteMember = (siteId: string, identifier: string) =>
  api<SiteMember>(`/v1/sites/${siteId}/members`, {
    method: 'POST',
    body: JSON.stringify({ identifier }),
  })

export const removeSiteMember = (siteId: string, membershipId: string) =>
  api<{ ok: boolean }>(`/v1/sites/${siteId}/members/${membershipId}`, {
    method: 'DELETE',
  })

// --- Historical Tellers ---
export const listHistoricalTellers = (siteId: string, statusFilter?: string) =>
  api<HistoricalTellerItem[]>(
    `/v1/sites/${siteId}/historical-tellers${statusFilter && statusFilter !== 'all' ? `?status_filter=${encodeURIComponent(statusFilter)}` : ''}`,
  )

export const getHistoricalTellerDetail = (siteId: string, tellerId: string) =>
  api<HistoricalTellerItem>(`/v1/sites/${siteId}/historical-tellers/${tellerId}`)

export async function fetchHistoricalTellerEvidenceBlob(siteId: string, tellerId: string): Promise<Blob> {
  const res = await apiRawFetch(`/v1/sites/${siteId}/historical-tellers/${tellerId}/evidence`)
  return res.blob()
}

export const reviewHistoricalTeller = (
  siteId: string,
  tellerId: string,
  payload: {
    decision: 'approve' | 'reject' | 'request_resubmission'
    reason?: string
    corrected_fields?: Record<string, unknown>
  },
) =>
  api<{ teller: HistoricalTellerItem; receipt_id: string | null }>(
    `/v1/sites/${siteId}/historical-tellers/${tellerId}/review`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )

// --- Receipt Templates & Receipts ---
export const listReceiptTemplates = (siteId: string) =>
  api<{
    placeholders: string[]
    default_template: string
    items: ReceiptTemplate[]
  }>(`/v1/sites/${siteId}/receipt-templates`)

export const previewReceiptTemplate = (
  siteId: string,
  payload: {
    html_template: string
    collection_name?: string
    payer_name?: string
    payer_reference?: string
    amount_ngn?: number
  },
) =>
  api<{ sanitized_template: string; rendered_html: string }>(
    `/v1/sites/${siteId}/receipt-templates/preview`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )

export const createReceiptTemplate = (
  siteId: string,
  payload: { name: string; html_template: string; collection_id?: string | null },
) =>
  api<ReceiptTemplate>(`/v1/sites/${siteId}/receipt-templates`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })

export const approveReceiptTemplate = (siteId: string, templateId: string) =>
  api<{ id: string; status: string; approved_at: string }>(
    `/v1/sites/${siteId}/receipt-templates/${templateId}/approve`,
    { method: 'POST' },
  )

export const listSiteReceipts = (siteId: string) =>
  api<ReceiptSummary[]>(`/v1/sites/${siteId}/receipts`)

export const getSiteReceiptDetail = (siteId: string, receiptId: string) =>
  api<ReceiptSummary>(`/v1/sites/${siteId}/receipts/${receiptId}`)

export const revokeSiteReceipt = (siteId: string, receiptId: string, reason: string) =>
  api<{ id: string; receipt_number: string; status: string; revoked_reason: string }>(
    `/v1/sites/${siteId}/receipts/${receiptId}/revoke`,
    {
      method: 'POST',
      body: JSON.stringify({ reason }),
    },
  )

export async function downloadSiteReceiptPdf(siteId: string, receiptId: string, filename: string) {
  const res = await apiRawFetch(`/v1/sites/${siteId}/receipts/${receiptId}.pdf`)
  triggerBlobDownload(await res.blob(), filename)
}

function accessQueryString(opts?: { invite?: string | null; access?: string | null }): string {
  const params = new URLSearchParams()
  if (opts?.invite) params.set('invite', opts.invite)
  if (opts?.access) params.set('access', opts.access)
  const q = params.toString()
  return q ? `?${q}` : ''
}

// --- Public / Private Collection Checkout & Historical Backfill ---
export const getPublicCollection = (
  siteSlug: string,
  collectionSlug: string,
  opts?: { invite?: string | null; access?: string | null },
) =>
  api<PublicCollection>(
    `/v1/public/sites/${encodeURIComponent(siteSlug)}/collections/${encodeURIComponent(collectionSlug)}${accessQueryString(opts)}`,
  )

export const submitPublicCollection = (
  siteSlug: string,
  collectionSlug: string,
  values: Record<string, string | boolean>,
  opts?: { invite?: string | null; access?: string | null },
) =>
  api<{ payment_intent_id: string; checkout_url: string }>(
    `/v1/public/sites/${encodeURIComponent(siteSlug)}/collections/${encodeURIComponent(collectionSlug)}/submissions${accessQueryString(opts)}`,
    {
      method: 'POST',
      body: JSON.stringify({
        values,
        ...(opts?.invite ? { invite_token: opts.invite } : {}),
        ...(opts?.access ? { access_token: opts.access } : {}),
      }),
    },
  )

export const submitPublicHistoricalTeller = (
  siteSlug: string,
  collectionSlug: string,
  formData: FormData,
  opts?: { invite?: string | null; access?: string | null },
) =>
  api<HistoricalTellerItem>(
    `/v1/public/sites/${encodeURIComponent(siteSlug)}/collections/${encodeURIComponent(collectionSlug)}/historical-tellers${accessQueryString(opts)}`,
    {
      method: 'POST',
      body: formData,
    },
  )

// --- Ordinary Payer Self-Service History & Receipts ---
export const listMyCollectionHistory = () =>
  api<{ items: PayerCollectionHistoryItem[] }>('/v1/me/collections')

export const listMyInvitedCollections = () =>
  api<InvitedPrivateCollection[]>('/v1/me/invited-collections')

export const getMyReceiptDetail = (receiptId: string) =>
  api<ReceiptSummary>(`/v1/me/receipts/${receiptId}`)

export const refundCollectionSubmission = (
  siteId: string,
  collectionId: string,
  submissionId: string,
  payload: SiteCollectionRefundPayload,
) =>
  api<SiteCollectionRefundResponse>(
    `/v1/sites/${siteId}/collections/${collectionId}/submissions/${submissionId}/refund`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )

export async function downloadMyReceiptPdf(receiptId: string, filename: string) {
  const res = await apiRawFetch(`/v1/me/receipts/${receiptId}.pdf`)
  triggerBlobDownload(await res.blob(), filename)
}
