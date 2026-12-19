import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router'
import { ArrowRight, Bell, BellSlash, DownloadSimple, Eye, Lock, Receipt, ShieldCheck, Tag, X } from '@phosphor-icons/react'
import { useAuth } from '../auth/useAuth'
import { Button } from '../components/ui/Button'
import {
  listMySiteSubscriptions,
  unsubscribeFromSite,
  type InvitedPrivateCollection,
  type MySiteSubscription,
} from '../services/sites'
import {
  downloadMyReceiptPdf,
  getMyReceiptDetail,
  listMyCollectionHistory,
  listMyInvitedCollections,
  type PayerCollectionHistoryItem,
  type ReceiptSummary,
} from '../services/siteCollections'

function formatNgn(amount: number) {
  return new Intl.NumberFormat('en-NG', {
    style: 'currency',
    currency: 'NGN',
    maximumFractionDigits: 0,
  }).format(amount)
}

function statusPillClass(item: PayerCollectionHistoryItem) {
  if (item.status === 'paid' || item.status === 'receipt_issued' || item.status === 'verified') {
    return 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300'
  }
  if (item.status === 'rejected' || item.status === 'failed' || item.status === 'cancelled' || item.status === 'expired') {
    return 'bg-red-100 text-red-700 dark:bg-red-500/15 dark:text-red-300'
  }
  return 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300'
}

export default function MyCollections() {
  const { user, status, openAuthModal } = useAuth()
  const [items, setItems] = useState<PayerCollectionHistoryItem[]>([])
  const [subscriptions, setSubscriptions] = useState<MySiteSubscription[]>([])
  const [invitedCollections, setInvitedCollections] = useState<InvitedPrivateCollection[]>([])
  const [unsubscribingSlug, setUnsubscribingSlug] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [activeReceipt, setActiveReceipt] = useState<ReceiptSummary | null>(null)
  const [downloadingId, setDownloadingId] = useState<string | null>(null)

  const load = useCallback(async () => {
    if (status !== 'authenticated' || !user) return
    setLoading(true)
    setError(null)
    try {
      const [res, subs, invites] = await Promise.all([
        listMyCollectionHistory(),
        listMySiteSubscriptions().catch(() => [] as MySiteSubscription[]),
        listMyInvitedCollections().catch(() => [] as InvitedPrivateCollection[]),
      ])
      setItems(res.items)
      setSubscriptions(subs)
      setInvitedCollections(invites)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load your collection history.')
    } finally {
      setLoading(false)
    }
  }, [status, user])

  useEffect(() => {
    void load()
  }, [load])

  async function openReceiptPreview(receiptId: string) {
    setError(null)
    try {
      const detail = await getMyReceiptDetail(receiptId)
      setActiveReceipt(detail)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load receipt preview.')
    }
  }

  async function handleDownloadPdf(receiptId: string, receiptNumber: string | null) {
    setDownloadingId(receiptId)
    setError(null)
    try {
      await downloadMyReceiptPdf(receiptId, `${receiptNumber || receiptId}.pdf`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not download receipt PDF.')
    } finally {
      setDownloadingId(null)
    }
  }

  async function handleUnsubscribe(siteSlug: string) {
    setUnsubscribingSlug(siteSlug)
    setError(null)
    try {
      await unsubscribeFromSite(siteSlug)
      setSubscriptions((prev) => prev.filter((s) => s.site_slug !== siteSlug))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not unsubscribe from site.')
    } finally {
      setUnsubscribingSlug(null)
    }
  }

  if (status !== 'authenticated' || !user) {
    return (
      <div className="mx-auto max-w-xl space-y-5 py-10">
        <div className="rounded-panel border border-primary/10 bg-surface p-7 text-center">
          <ShieldCheck size={36} weight="duotone" className="mx-auto text-primary" />
          <h1 className="mt-3 text-2xl font-semibold text-primary">Sign in to view your receipts</h1>
          <p className="mt-2 text-sm leading-relaxed text-foreground/60">
            To protect your form responses, contact details, and payment receipts, self-service history is visible only after signing in with your wallet or linked WhatsApp identity.
          </p>
          <p className="mt-2 text-xs text-foreground/50">
            New collection payments do not require signing in; simply open any public collection link to pay.
          </p>
          <div className="mt-5">
            <Button onClick={() => openAuthModal('whatsapp')}>Sign in to view history</Button>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-6 pb-10">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight text-primary">My collection payments & receipts</h1>
          <p className="mt-1 text-sm text-foreground/60">
            Track only your own online collection checkouts, historical teller reviews, and issued PDF receipts.
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={() => void load()}>
          Refresh
        </Button>
      </header>

      {error && (
        <p role="alert" className="rounded-card border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700 dark:border-red-500/30 dark:bg-red-950/40 dark:text-red-300">
          {error}
        </p>
      )}

      {loading ? (
        <p role="status" className="rounded-panel border border-primary/10 bg-surface p-8 text-sm text-foreground/55">
          Loading your collection submissions…
        </p>
      ) : items.length === 0 ? (
        <section className="rounded-panel border border-dashed border-primary/20 bg-surface p-10 text-center">
          <Receipt size={32} className="mx-auto text-primary/50" />
          <p className="mt-3 font-medium text-primary">No collection payments or teller submissions yet</p>
          <p className="mt-1 text-sm text-foreground/55">
            When you pay a Veil Site collection while signed in (or matching your verified email or WhatsApp number), your status and official receipts appear here.
          </p>
        </section>
      ) : (
        <ul className="space-y-3">
          {items.map((item) => (
            <li
              key={`${item.kind}-${item.id}`}
              className="rounded-panel border border-primary/10 bg-surface p-5"
            >
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-pill bg-primary/10 px-2.5 py-0.5 text-[11px] font-medium text-primary">
                      {item.kind === 'historical_teller' ? 'Historical teller backfill' : 'Online checkout'}
                    </span>
                    <span className={`rounded-pill px-2.5 py-0.5 text-[11px] font-semibold ${statusPillClass(item)}`}>
                      {item.status_label}
                    </span>
                    {item.receipt_status === 'revoked' && (
                      <span className="rounded-pill bg-red-100 px-2 py-0.5 text-[11px] font-semibold text-red-700">
                        Receipt revoked
                      </span>
                    )}
                  </div>
                  <h2 className="mt-2 font-semibold text-primary">
                    {item.site_name} · {item.collection_name}
                  </h2>
                  <p className="mt-1 text-xs text-foreground/55">
                    Submitted {new Date(item.created_at).toLocaleString()}
                    {item.receipt_number ? ` · Receipt #${item.receipt_number}` : ''}
                  </p>
                  {item.review_reason && (
                    <p className="mt-2 rounded-card bg-background px-3 py-2 text-xs text-foreground/75">
                      Reviewer note: {item.review_reason}
                    </p>
                  )}
                </div>

                <div className="text-right">
                  <p className="text-lg font-semibold text-primary">{formatNgn(item.amount_ngn)}</p>
                  <div className="mt-2 flex flex-wrap justify-end gap-2">
                    {item.receipt_id && (
                      <>
                        <Button
                          size="sm"
                          variant="secondary"
                          leftIcon={<Eye size={14} />}
                          onClick={() => void openReceiptPreview(item.receipt_id!)}
                        >
                          View receipt
                        </Button>
                        <Button
                          size="sm"
                          loading={downloadingId === item.receipt_id}
                          leftIcon={<DownloadSimple size={14} />}
                          onClick={() => void handleDownloadPdf(item.receipt_id!, item.receipt_number)}
                        >
                          Download PDF
                        </Button>
                      </>
                    )}
                    {item.next_action && item.next_action.type !== 'download_receipt' && item.next_action.href && (
                      <Link
                        to={item.next_action.href}
                        className="inline-flex h-8 items-center rounded-sm bg-primary-action px-3 text-xs font-medium text-white hover:opacity-95"
                      >
                        {item.next_action.label}
                      </Link>
                    )}
                  </div>
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}

      {invitedCollections.length > 0 && (
        <section aria-labelledby="invited-private-title" className="rounded-panel border border-violet-200 bg-violet-50/50 p-5 sm:p-6 dark:border-violet-500/30 dark:bg-violet-950/20">
          <div className="flex items-center gap-2">
            <Lock size={18} weight="duotone" className="text-violet-700 dark:text-violet-300" />
            <h2 id="invited-private-title" className="text-base font-semibold text-primary">
              Private collection invitations
            </h2>
            <span className="rounded-pill bg-violet-100 px-2 py-0.5 text-[11px] font-semibold text-violet-900 dark:bg-violet-500/20 dark:text-violet-200">
              {invitedCollections.length}
            </span>
          </div>
          <p className="mt-1 text-xs text-foreground/60">
            Site admins invited you directly to these private collections.
          </p>
          <ul className="mt-4 divide-y divide-primary/10">
            {invitedCollections.map((inv) => (
              <li key={inv.invite_id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-medium text-primary">
                      {inv.site_name} · {inv.name}
                    </span>
                    {inv.category_name && (
                      <span className="inline-flex items-center gap-1 rounded-pill bg-sky-100 px-2 py-0.5 text-[10px] font-semibold text-sky-900 dark:bg-sky-500/15 dark:text-sky-300">
                        <Tag size={10} /> {inv.category_name}
                      </span>
                    )}
                    <span className={`rounded-pill px-2 py-0.5 text-[10px] font-semibold uppercase ${
                      inv.invite_status === 'paid'
                        ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300'
                        : 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300'
                    }`}>
                      {inv.invite_status}
                    </span>
                  </div>
                  <p className="mt-0.5 text-xs text-foreground/55">
                    {formatNgn(inv.amount_ngn)} · {inv.has_form ? 'Form + checkout' : 'Direct checkout'}
                  </p>
                </div>
                <Link
                  to={inv.pay_path}
                  className="inline-flex h-8 items-center gap-1.5 rounded-sm bg-primary-action px-3 text-xs font-medium text-white hover:opacity-95"
                >
                  {inv.has_form ? 'Fill & pay' : 'Pay now'}
                  <ArrowRight size={13} />
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section aria-labelledby="subscribed-sites-title" className="rounded-panel border border-primary/10 bg-surface p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Bell size={18} weight="duotone" className="text-primary" />
            <h2 id="subscribed-sites-title" className="text-base font-semibold text-primary">
              Subscribed sites
            </h2>
          </div>
          <Link to="/settings" className="text-xs font-medium text-primary hover:underline">
            Notification settings
          </Link>
        </div>
        {subscriptions.length === 0 ? (
          <p className="mt-2 text-sm text-foreground/55">
            You are not subscribed to any sites yet. Visit any Veil site or message Veil on WhatsApp with{' '}
            <code className="rounded bg-primary/10 px-1.5 py-0.5 font-mono text-xs text-primary">sites</code>{' '}
            to subscribe for new collection alerts.
          </p>
        ) : (
          <ul className="mt-4 divide-y divide-primary/10">
            {subscriptions.map((sub) => (
              <li key={sub.id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                <div className="min-w-0">
                  <Link
                    to={`/${sub.site_slug}`}
                    className="font-medium text-primary hover:underline"
                  >
                    {sub.site_name}
                  </Link>
                  <p className="text-xs text-foreground/55">
                    /{sub.site_slug} · Alerts via {sub.channel}
                    {sub.categories && sub.categories.length > 0
                      ? ` · Categories: ${sub.categories.map((c) => c.name).join(', ')}`
                      : ' · All categories'}
                  </p>
                </div>
                <Button
                  size="sm"
                  variant="secondary"
                  loading={unsubscribingSlug === sub.site_slug}
                  leftIcon={<BellSlash size={14} />}
                  onClick={() => void handleUnsubscribe(sub.site_slug)}
                >
                  Unsubscribe
                </Button>
              </li>
            ))}
          </ul>
        )}
      </section>

      {activeReceipt && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs">
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="my-receipt-modal-title"
            className="w-full max-w-2xl rounded-panel border border-primary/15 bg-surface p-6 shadow-veil-lg"
          >
            <div className="flex items-center justify-between border-b border-primary/10 pb-3">
              <div>
                <h2 id="my-receipt-modal-title" className="text-base font-semibold text-primary">
                  Receipt #{activeReceipt.receipt_number}
                </h2>
                <p className="text-xs text-foreground/55">
                  Status: {activeReceipt.status} · Issued {new Date(activeReceipt.issued_at).toLocaleString()}
                </p>
              </div>
              <button
                type="button"
                aria-label="Close receipt viewer"
                onClick={() => setActiveReceipt(null)}
                className="rounded-card p-1.5 text-foreground/60 hover:bg-primary/10 hover:text-primary"
              >
                <X size={16} />
              </button>
            </div>
            <iframe
              title={`Receipt ${activeReceipt.receipt_number}`}
              sandbox=""
              srcDoc={activeReceipt.rendered_html || ''}
              className="mt-4 h-96 w-full rounded-card border border-primary/10 bg-white"
            />
            <div className="mt-4 flex justify-end gap-2">
              <Button
                size="sm"
                leftIcon={<DownloadSimple size={14} />}
                onClick={() => void handleDownloadPdf(activeReceipt.id, activeReceipt.receipt_number)}
              >
                Download PDF
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
