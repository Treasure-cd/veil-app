import type { SitePageData } from '../components/sites/builder/config'
import { api } from './api'

export interface SiteSummary {
  id: string
  name: string
  slug: string
  status: 'draft' | 'published'
  logo_url?: string | null
  logo_upload_configured?: boolean
  my_role?: 'owner' | 'site_admin'
  created_at: string
  updated_at: string
  published_at: string | null
}

export interface Site extends SiteSummary {
  draft_data: SitePageData
}

export interface SiteTemplate {
  id: string
  name: string
  description: string
  tone: string
  font_label?: string
  palette?: string[]
}

export interface PublicSite {
  name: string
  slug: string
  data: SitePageData
  published_at: string | null
  collections: PublicSiteCollection[]
}

export interface PublicSiteCollection {
  name: string
  slug: string
  description: string | null
  amount_ngn: number
  fee_bearer?: 'customer' | 'merchant'
  has_form?: boolean
  form_field_count?: number
  historical_teller_enabled?: boolean
  online_checkout_ready?: boolean
  published_at?: string | null
}

export const listSites = () => api<SiteSummary[]>('/v1/sites')

export const listSiteTemplates = () => api<SiteTemplate[]>('/v1/site-templates')

export const getSiteTemplate = (templateId: string) =>
  api<{ id: string; data: SitePageData }>(`/v1/site-templates/${encodeURIComponent(templateId)}`)

export const createSite = (name: string, slug: string, templateId = 'community') =>
  api<Site>('/v1/sites', {
    method: 'POST',
    body: JSON.stringify({ name, slug, template_id: templateId }),
  })

export const uploadSiteLogo = async (siteId: string, file: File) => {
  const form = new FormData()
  form.append('file', file)
  return api<{ logo_url: string }>(`/v1/sites/${siteId}/logo`, { method: 'POST', body: form })
}

export const getSite = (siteId: string) => api<Site>(`/v1/sites/${siteId}`)

export const saveSiteDraft = (siteId: string, data: SitePageData) =>
  api<Site>(`/v1/sites/${siteId}/draft`, {
    method: 'PUT',
    body: JSON.stringify({ data }),
  })

export const publishSite = (siteId: string) =>
  api<Site>(`/v1/sites/${siteId}/publish`, { method: 'POST' })

export const unpublishSite = (siteId: string) =>
  api<Site>(`/v1/sites/${siteId}/unpublish`, { method: 'POST' })

export const getPublicSite = (slug: string) =>
  api<PublicSite>(`/v1/public/sites/${encodeURIComponent(slug)}`)

export interface SiteSubscriptionStatus {
  site_id: string
  site_slug: string
  subscribed: boolean
  subscriber_count: number
}

export interface MySiteSubscription {
  id: string
  site_id: string
  site_name: string
  site_slug: string
  site_status: string
  channel: 'whatsapp' | 'email' | 'both' | string
  subscribed_at: string
}

export const getSiteSubscriptionStatus = (slug: string) =>
  api<SiteSubscriptionStatus>(`/v1/public/sites/${encodeURIComponent(slug)}/subscription-status`)

export const subscribeToSite = (
  slug: string,
  payload?: { email?: string; phone_e164?: string; channel?: 'whatsapp' | 'email' | 'both' },
) =>
  api<{
    id: string
    site_id: string
    site_slug: string
    subscribed: boolean
    already_subscribed: boolean
    channel: string
    subscriber_count: number
  }>(`/v1/public/sites/${encodeURIComponent(slug)}/subscribe`, {
    method: 'POST',
    body: JSON.stringify(payload ?? {}),
  })

export const unsubscribeFromSite = (
  slug: string,
  payload?: { email?: string; phone_e164?: string },
) =>
  api<{
    site_id: string
    site_slug: string
    subscribed: boolean
    unsubscribed: boolean
    subscriber_count: number
  }>(`/v1/public/sites/${encodeURIComponent(slug)}/unsubscribe`, {
    method: 'POST',
    body: JSON.stringify(payload ?? {}),
  })

export const listMySiteSubscriptions = () =>
  api<MySiteSubscription[]>('/v1/me/subscriptions')
