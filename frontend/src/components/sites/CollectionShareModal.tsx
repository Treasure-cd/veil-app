import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  ArrowClockwise,
  Check,
  Clipboard,
  EnvelopeSimple,
  GlobeHemisphereWest,
  LinkSimple,
  Lock,
  PaperPlaneTilt,
  Phone,
  Trash,
  UserPlus,
  Wallet,
  X,
} from '@phosphor-icons/react'
import { Button } from '../ui/Button'
import {
  createCollectionInvites,
  listCollectionInvites,
  resendCollectionInvite,
  revokeCollectionInvite,
  rotateCollectionShareLink,
  updateSiteCollection,
  type CollectionAccessMode,
  type CollectionInvite,
  type CollectionVisibility,
  type SiteCollection,
} from '../../services/siteCollections'

interface CollectionShareModalProps {
  siteId: string
  siteSlug: string
  collection: SiteCollection
  onClose: () => void
  onCollectionUpdated: (updated: SiteCollection) => void
}

type GeneralAccessChoice = 'restricted' | 'link' | 'public'

function currentAccessChoice(collection: SiteCollection): GeneralAccessChoice {
  if (collection.visibility === 'public') return 'public'
  return collection.access_mode === 'link' ? 'link' : 'restricted'
}

export function CollectionShareModal({
  siteId,
  siteSlug,
  collection,
  onClose,
  onCollectionUpdated,
}: CollectionShareModalProps) {
  const [invites, setInvites] = useState<CollectionInvite[]>([])
  const [loading, setLoading] = useState(true)
  const [recipientsText, setRecipientsText] = useState('')
  const [inviteeName, setInviteeName] = useState('')
  const [sendNotification, setSendNotification] = useState(true)
  const [busy, setBusy] = useState(false)
  const [accessBusy, setAccessBusy] = useState(false)
  const [rotating, setRotating] = useState(false)
  const [resendingId, setResendingId] = useState<string | null>(null)
  const [revokingId, setRevokingId] = useState<string | null>(null)
  const [copiedId, setCopiedId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const accessChoice = currentAccessChoice(collection)
  const origin = window.location.origin
  const shareUrl =
    collection.visibility === 'private' && collection.share_token
      ? `${origin}/${siteSlug}/collections/${collection.slug}?access=${collection.share_token}`
      : `${origin}/${siteSlug}/collections/${collection.slug}`

  const loadInvites = useCallback(async () => {
    setLoading(true)
    try {
      const rows = await listCollectionInvites(siteId, collection.id)
      setInvites(rows)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load invitations.')
    } finally {
      setLoading(false)
    }
  }, [siteId, collection.id])

  useEffect(() => {
    void loadInvites()
  }, [loadInvites])

  async function handleAddInvites(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const recipients = recipientsText
      .split(/[\n,;]+/)
      .map((s) => s.trim())
      .filter(Boolean)
    if (recipients.length === 0) {
      setError('Enter at least one email address, WhatsApp phone number, or wallet address.')
      return
    }
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const res = await createCollectionInvites(siteId, collection.id, {
        recipients,
        name: inviteeName.trim() || undefined,
        send_notification: sendNotification,
      })
      setRecipientsText('')
      setInviteeName('')
      const rows = await listCollectionInvites(siteId, collection.id)
      setInvites(rows)
      const activeCount = rows.filter((r) => r.status !== 'revoked').length
      onCollectionUpdated({ ...collection, invite_count: activeCount })

      if (collection.status !== 'published') {
        setNotice(
          `Added ${res.invites.length} ${res.invites.length === 1 ? 'person' : 'people'}. They will be notified automatically when you publish this collection.`,
        )
      } else {
        const sentCount = res.notification.whatsapp_sent + res.notification.email_sent
        setNotice(
          sentCount > 0
            ? `Invited ${res.invites.length} ${res.invites.length === 1 ? 'person' : 'people'} (${res.notification.whatsapp_sent} WhatsApp, ${res.notification.email_sent} email).`
            : `Added ${res.invites.length} ${res.invites.length === 1 ? 'person' : 'people'}. Copy their personal invite link below to share.`,
        )
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not send invitations.')
    } finally {
      setBusy(false)
    }
  }

  async function handleGeneralAccessChange(next: GeneralAccessChoice) {
    setAccessBusy(true)
    setError(null)
    setNotice(null)
    try {
      const visibility: CollectionVisibility = next === 'public' ? 'public' : 'private'
      const access_mode: CollectionAccessMode = next
      const updated = await updateSiteCollection(siteId, collection.id, {
        visibility,
        access_mode,
      })
      onCollectionUpdated(updated)
      setNotice(
        next === 'public'
          ? 'Collection is now public and visible on your site.'
          : next === 'link'
            ? 'Anyone with the secret link can now open and pay this private collection.'
            : 'Restricted to invited people only.',
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update access settings.')
    } finally {
      setAccessBusy(false)
    }
  }

  async function handleRotateLink() {
    setRotating(true)
    setError(null)
    setNotice(null)
    try {
      const updated = await rotateCollectionShareLink(siteId, collection.id)
      onCollectionUpdated(updated)
      setNotice('Share link reset. Previous share links will no longer work.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not rotate share link.')
    } finally {
      setRotating(false)
    }
  }

  async function handleResend(inviteId: string) {
    setResendingId(inviteId)
    setError(null)
    setNotice(null)
    try {
      const res = await resendCollectionInvite(siteId, collection.id, inviteId)
      setInvites((curr) => curr.map((item) => (item.id === inviteId ? res.invite : item)))
      setNotice(
        `Invitation resent (${res.notification.whatsapp_sent} WhatsApp, ${res.notification.email_sent} email).`,
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not resend invitation.')
    } finally {
      setResendingId(null)
    }
  }

  async function handleRevoke(inviteId: string) {
    setRevokingId(inviteId)
    setError(null)
    setNotice(null)
    try {
      const revoked = await revokeCollectionInvite(siteId, collection.id, inviteId)
      const next = invites.map((item) => (item.id === inviteId ? revoked : item))
      setInvites(next)
      onCollectionUpdated({
        ...collection,
        invite_count: next.filter((r) => r.status !== 'revoked').length,
      })
      setNotice('Invitation revoked. Their personal link is now disabled.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not revoke invitation.')
    } finally {
      setRevokingId(null)
    }
  }

  async function copyText(id: string, value: string, label: string) {
    try {
      await navigator.clipboard.writeText(value)
      setCopiedId(id)
      setNotice(`${label} copied to clipboard.`)
      window.setTimeout(() => setCopiedId((curr) => (curr === id ? null : curr)), 2000)
    } catch {
      setError('Could not copy to clipboard.')
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-4 backdrop-blur-xs"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="share-collection-title"
        className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-panel border border-primary/15 bg-surface p-6 shadow-veil-lg"
      >
        <div className="flex items-start justify-between gap-4 border-b border-primary/10 pb-4">
          <div>
            <h2 id="share-collection-title" className="text-lg font-semibold text-primary">
              Share “{collection.name}”
            </h2>
            <p className="mt-0.5 text-xs text-foreground/60">
              Invite specific people by email, WhatsApp phone number, or wallet — or control link access like Google Docs.
            </p>
          </div>
          <button
            type="button"
            aria-label="Close share dialog"
            onClick={onClose}
            className="rounded-card p-1.5 text-foreground/60 hover:bg-primary/10 hover:text-primary"
          >
            <X size={18} />
          </button>
        </div>

        {/* Add People Section */}
        <form onSubmit={(e) => void handleAddInvites(e)} className="mt-5 space-y-3">
          <div className="grid gap-3 sm:grid-cols-[1fr_11rem]">
            <label className="block text-xs font-medium text-foreground/80">
              Invite people (email, WhatsApp +234…, or wallet — comma or newline separated)
              <textarea
                rows={2}
                value={recipientsText}
                onChange={(e) => setRecipientsText(e.target.value)}
                placeholder="ada@school.edu, +2348012345678"
                className="mt-1.5 w-full rounded-sm border border-primary/15 bg-background px-3 py-2 text-sm outline-none focus:border-primary"
              />
            </label>
            <label className="block text-xs font-medium text-foreground/80">
              Name <span className="font-normal text-foreground/45">(optional)</span>
              <input
                maxLength={120}
                value={inviteeName}
                onChange={(e) => setInviteeName(e.target.value)}
                placeholder="Adaeze Okafor"
                className="mt-1.5 h-10 w-full rounded-sm border border-primary/15 bg-background px-3 text-sm outline-none focus:border-primary"
              />
            </label>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="flex items-center gap-2 text-xs text-foreground/65">
              <input
                type="checkbox"
                checked={sendNotification}
                onChange={(e) => setSendNotification(e.target.checked)}
              />
              Notify invitees via WhatsApp / Email with their personal pay link
            </label>
            <Button type="submit" size="sm" loading={busy} leftIcon={<UserPlus size={14} />}>
              Send invite
            </Button>
          </div>
        </form>

        {notice && (
          <p role="status" className="mt-4 rounded-sm bg-emerald-50 px-3 py-2 text-xs font-medium text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300">
            {notice}
          </p>
        )}
        {error && (
          <p role="alert" className="mt-4 rounded-sm bg-red-50 px-3 py-2 text-xs font-medium text-red-700 dark:bg-red-500/15 dark:text-red-300">
            {error}
          </p>
        )}

        {/* People with access */}
        <section className="mt-6">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-foreground/55">
              People with access ({invites.filter((i) => i.status !== 'revoked').length})
            </h3>
          </div>
          {loading ? (
            <p className="mt-2 text-xs text-foreground/55">Loading invited people…</p>
          ) : invites.length === 0 ? (
            <p className="mt-2 rounded-sm border border-dashed border-primary/15 px-3 py-4 text-center text-xs text-foreground/55">
              No direct invites yet. Add an email address, WhatsApp phone number, or wallet above.
            </p>
          ) : (
            <ul className="mt-2 divide-y divide-primary/10 rounded-sm border border-primary/10">
              {invites.map((inv) => {
                const fullInviteUrl = `${origin}${inv.invite_path}`
                const contact = inv.invitee_email || inv.invitee_phone_e164 || inv.invitee_wallet || 'Invitee'
                const statusBadge =
                  inv.status === 'paid'
                    ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300'
                    : inv.status === 'revoked'
                      ? 'bg-red-100 text-red-700 dark:bg-red-500/15 dark:text-red-300'
                      : 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300'
                return (
                  <li key={inv.id} className="flex flex-wrap items-center justify-between gap-3 px-3.5 py-2.5 text-xs">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        {inv.invitee_email && <EnvelopeSimple size={13} className="text-foreground/55" />}
                        {inv.invitee_phone_e164 && <Phone size={13} className="text-foreground/55" />}
                        {inv.invitee_wallet && !inv.invitee_email && !inv.invitee_phone_e164 && (
                          <Wallet size={13} className="text-foreground/55" />
                        )}
                        <span className="truncate font-medium text-primary">
                          {inv.invitee_name ? `${inv.invitee_name} · ${contact}` : contact}
                        </span>
                        <span className={`rounded-pill px-2 py-0.5 text-[10px] font-semibold uppercase ${statusBadge}`}>
                          {inv.status}
                        </span>
                        {inv.has_account && (
                          <span className="rounded-pill bg-primary/10 px-2 py-0.5 text-[10px] font-medium text-primary">
                            Veil account
                          </span>
                        )}
                      </div>
                      {inv.notified_at && (
                        <p className="mt-0.5 text-[11px] text-foreground/45">
                          Notified {new Date(inv.notified_at).toLocaleString()}
                        </p>
                      )}
                    </div>
                    {inv.status !== 'revoked' && (
                      <div className="flex flex-wrap items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => void copyText(inv.id, fullInviteUrl, 'Personal invite link')}
                          className="inline-flex h-7 items-center gap-1 rounded-sm border border-primary/20 px-2 text-[11px] font-medium text-primary hover:bg-primary/5"
                        >
                          {copiedId === inv.id ? <Check size={12} /> : <Clipboard size={12} />}
                          {copiedId === inv.id ? 'Copied' : 'Copy link'}
                        </button>
                        {collection.status === 'published' && (
                          <button
                            type="button"
                            disabled={resendingId === inv.id}
                            onClick={() => void handleResend(inv.id)}
                            className="inline-flex h-7 items-center gap-1 rounded-sm border border-primary/20 px-2 text-[11px] font-medium text-primary hover:bg-primary/5 disabled:opacity-50"
                          >
                            <PaperPlaneTilt size={12} />
                            {resendingId === inv.id ? 'Sending…' : 'Resend'}
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={revokingId === inv.id}
                          onClick={() => void handleRevoke(inv.id)}
                          aria-label={`Revoke access for ${contact}`}
                          className="inline-flex h-7 items-center gap-1 rounded-sm border border-red-200 px-2 text-[11px] font-medium text-red-700 hover:bg-red-50 disabled:opacity-50 dark:border-red-500/30 dark:text-red-300"
                        >
                          <Trash size={12} />
                          Revoke
                        </button>
                      </div>
                    )}
                  </li>
                )
              })}
            </ul>
          )}
        </section>

        {/* General Access Section (Google Docs Style) */}
        <section className="mt-6 rounded-sm border border-primary/15 bg-background/60 p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-foreground/55">
            General access
          </h3>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-start gap-3">
              <span className="mt-0.5 grid size-9 shrink-0 place-items-center rounded-full bg-primary/10 text-primary">
                {accessChoice === 'public' ? (
                  <GlobeHemisphereWest size={18} />
                ) : accessChoice === 'link' ? (
                  <LinkSimple size={18} />
                ) : (
                  <Lock size={18} />
                )}
              </span>
              <div>
                <select
                  aria-label="General access mode"
                  disabled={accessBusy}
                  value={accessChoice}
                  onChange={(e) => void handleGeneralAccessChange(e.target.value as GeneralAccessChoice)}
                  className="h-9 rounded-sm border border-primary/15 bg-surface px-2.5 text-sm font-medium text-primary"
                >
                  <option value="restricted">Restricted — Only invited people can open &amp; pay</option>
                  <option value="link">Anyone with the link — Hidden from site; secret link grants access</option>
                  <option value="public">Public — Listed on your public site for everyone</option>
                </select>
                <p className="mt-1 text-xs text-foreground/55">
                  {accessChoice === 'restricted'
                    ? 'Hidden from your public site. Only people invited above (by account or personal invite link) can fill & pay.'
                    : accessChoice === 'link'
                      ? 'Hidden from your public site directory, but anyone who receives the secret link below can open & pay.'
                      : 'Visible to everyone visiting your public site and included in category subscriber alerts.'}
                </p>
              </div>
            </div>
          </div>

          {accessChoice !== 'restricted' && (
            <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-primary/10 pt-3">
              <input
                readOnly
                aria-label="Shareable collection URL"
                value={shareUrl}
                className="h-9 min-w-0 flex-1 rounded-sm border border-primary/15 bg-surface px-2.5 font-mono text-xs text-foreground/75"
              />
              <Button
                type="button"
                size="sm"
                variant="secondary"
                onClick={() => void copyText('general-link', shareUrl, accessChoice === 'link' ? 'Secret share link' : 'Public link')}
                leftIcon={copiedId === 'general-link' ? <Check size={14} /> : <Clipboard size={14} />}
              >
                {copiedId === 'general-link' ? 'Copied!' : 'Copy link'}
              </Button>
              {accessChoice === 'link' && (
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  loading={rotating}
                  onClick={() => void handleRotateLink()}
                  leftIcon={<ArrowClockwise size={14} />}
                >
                  Reset link
                </Button>
              )}
            </div>
          )}
        </section>

        <div className="mt-5 flex justify-end">
          <Button type="button" onClick={onClose}>
            Done
          </Button>
        </div>
      </div>
    </div>
  )
}
