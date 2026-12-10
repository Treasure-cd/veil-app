import { useCallback, useEffect, useState } from 'react'
import {
  CheckCircle,
  MagnifyingGlass,
  MegaphoneSimple,
  PaperPlaneTilt,
  UsersThree,
  X,
} from '@phosphor-icons/react'
import { Button } from './ui/Button'
import { formatDateTime, truncateAddress } from '../lib/format'
import {
  listAdminBroadcasts,
  listAdminMerchants,
  listAdminSites,
  previewAdminBroadcast,
  sendAdminBroadcast,
  type AdminBroadcastAudience,
  type AdminBroadcastChannelMode,
  type AdminBroadcastItem,
  type AdminBroadcastPreview,
  type AdminMerchantItem,
  type AdminRole,
  type AdminSiteItem,
} from '../services/admin'

const AUDIENCE_OPTIONS: { key: AdminBroadcastAudience; label: string; hint: string }[] = [
  { key: 'all', label: 'All users', hint: 'Every active (non-suspended) Veil user' },
  { key: 'selected', label: 'Selected users', hint: 'Pick multiple specific users' },
  { key: 'single', label: 'Single user', hint: 'Message one particular user' },
  { key: 'site_subscribers', label: 'Site subscribers', hint: 'Followers of a specific Veil site' },
]

const CHANNEL_OPTIONS: { key: AdminBroadcastChannelMode; label: string }[] = [
  { key: 'user_preference', label: 'User preference (WhatsApp default)' },
  { key: 'whatsapp', label: 'WhatsApp only' },
  { key: 'email', label: 'Email only' },
  { key: 'both', label: 'Both WhatsApp & Email' },
]

const STATUS_BADGE: Record<string, string> = {
  sent: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300',
  partial: 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300',
  no_reachable_recipients: 'bg-foreground/10 text-foreground/70',
  failed: 'bg-red-100 text-red-700 dark:bg-red-500/15 dark:text-red-300',
}

export function BroadcastsView({ adminRole }: { adminRole: AdminRole }) {
  const canSend = adminRole === 'ops_admin' || adminRole === 'super_admin'

  const [audienceType, setAudienceType] = useState<AdminBroadcastAudience>('all')
  const [channelMode, setChannelMode] = useState<AdminBroadcastChannelMode>('user_preference')
  const [subject, setSubject] = useState('')
  const [body, setBody] = useState('')

  const [userSearch, setUserSearch] = useState('')
  const [userResults, setUserResults] = useState<AdminMerchantItem[]>([])
  const [userSearching, setUserSearching] = useState(false)
  const [selectedUsers, setSelectedUsers] = useState<AdminMerchantItem[]>([])

  const [sites, setSites] = useState<AdminSiteItem[]>([])
  const [selectedSiteId, setSelectedSiteId] = useState('')

  const [preview, setPreview] = useState<AdminBroadcastPreview | null>(null)
  const [previewing, setPreviewing] = useState(false)
  const [sending, setSending] = useState(false)
  const [confirmReady, setConfirmReady] = useState(false)

  const [history, setHistory] = useState<AdminBroadcastItem[]>([])
  const [historyLoading, setHistoryLoading] = useState(true)
  const [feedback, setFeedback] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const loadHistory = useCallback(async () => {
    setHistoryLoading(true)
    try {
      const res = await listAdminBroadcasts(50)
      setHistory(res.items)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load broadcast history.')
    } finally {
      setHistoryLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadHistory()
    listAdminSites()
      .then((res) => setSites(res.items))
      .catch(() => {})
  }, [loadHistory])

  useEffect(() => {
    if (audienceType !== 'selected' && audienceType !== 'single') return
    let cancelled = false
    const handle = window.setTimeout(() => {
      setUserSearching(true)
      listAdminMerchants(userSearch.trim() || undefined)
        .then((res) => {
          if (!cancelled) setUserResults(res.items.slice(0, 20))
        })
        .catch(() => {})
        .finally(() => {
          if (!cancelled) setUserSearching(false)
        })
    }, 200)
    return () => {
      cancelled = true
      window.clearTimeout(handle)
    }
  }, [audienceType, userSearch])

  // Clear preview / confirm when targeting changes
  useEffect(() => {
    setPreview(null)
    setConfirmReady(false)
  }, [audienceType, channelMode, selectedUsers, selectedSiteId])

  function toggleUserSelection(merchant: AdminMerchantItem) {
    if (audienceType === 'single') {
      setSelectedUsers([merchant])
      return
    }
    setSelectedUsers((prev) =>
      prev.some((item) => item.id === merchant.id)
        ? prev.filter((item) => item.id !== merchant.id)
        : [...prev, merchant],
    )
  }

  function removeSelectedUser(id: string) {
    setSelectedUsers((prev) => prev.filter((item) => item.id !== id))
  }

  function validateTarget(): string | null {
    if (audienceType === 'single' && selectedUsers.length !== 1) {
      return 'Pick one user to send a direct message.'
    }
    if (audienceType === 'selected' && selectedUsers.length === 0) {
      return 'Select at least one user.'
    }
    if (audienceType === 'site_subscribers' && !selectedSiteId) {
      return 'Choose a site whose subscribers should receive this message.'
    }
    return null
  }

  async function handlePreview() {
    const validationErr = validateTarget()
    if (validationErr) {
      setError(validationErr)
      return
    }
    setPreviewing(true)
    setError(null)
    setFeedback(null)
    try {
      const res = await previewAdminBroadcast({
        audience_type: audienceType,
        channel_mode: channelMode,
        user_ids: selectedUsers.map((u) => u.id),
        site_id: audienceType === 'site_subscribers' ? selectedSiteId : undefined,
      })
      setPreview(res)
      setConfirmReady(true)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not preview recipients.')
    } finally {
      setPreviewing(false)
    }
  }

  async function handleSend() {
    const validationErr = validateTarget()
    if (validationErr) {
      setError(validationErr)
      return
    }
    if (!body.trim()) {
      setError('Enter a message body before sending.')
      return
    }
    setSending(true)
    setError(null)
    setFeedback(null)
    try {
      const sent = await sendAdminBroadcast({
        audience_type: audienceType,
        channel_mode: channelMode,
        subject: subject.trim() || undefined,
        body: body.trim(),
        user_ids: selectedUsers.map((u) => u.id),
        site_id: audienceType === 'site_subscribers' ? selectedSiteId : undefined,
      })
      setFeedback(
        `Broadcast sent (${sent.status}): ${sent.whatsappSent} WhatsApp, ${sent.emailSent} email` +
          (sent.failedCount > 0 ? `, ${sent.failedCount} failed` : '') +
          '.',
      )
      setBody('')
      setSubject('')
      setPreview(null)
      setConfirmReady(false)
      await loadHistory()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not send broadcast.')
    } finally {
      setSending(false)
    }
  }

  return (
    <div className="grid gap-6 xl:grid-cols-[1.05fr_0.95fr] xl:items-start">
      {/* Composer */}
      <section className="space-y-5 rounded-panel border border-primary/10 bg-surface p-5 sm:p-6">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <span className="flex size-10 shrink-0 items-center justify-center rounded-card bg-primary/10 text-primary">
              <MegaphoneSimple size={20} weight="duotone" />
            </span>
            <div>
              <h2 className="text-base font-semibold text-primary">Custom Message Broadcast</h2>
              <p className="mt-0.5 text-xs text-foreground/60">
                Send announcements or targeted messages to all users, selected users, a single user, or subscribers of a site.
              </p>
            </div>
          </div>
          {!canSend && (
            <span className="rounded-pill bg-amber-100 px-2.5 py-1 text-[11px] font-semibold text-amber-800 dark:bg-amber-500/15 dark:text-amber-300">
              Ops Admin required to send
            </span>
          )}
        </div>

        {error && (
          <p role="alert" className="rounded-card border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-700 dark:border-red-500/30 dark:bg-red-950/40 dark:text-red-300">
            {error}
          </p>
        )}
        {feedback && (
          <p role="status" className="flex items-center gap-2 rounded-card border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-950/40 dark:text-emerald-300">
            <CheckCircle size={15} weight="fill" /> {feedback}
          </p>
        )}

        {/* Audience selector */}
        <div className="space-y-2">
          <p className="text-xs font-semibold uppercase tracking-wide text-foreground/55">1. Audience</p>
          <div className="grid gap-2 sm:grid-cols-2">
            {AUDIENCE_OPTIONS.map((opt) => (
              <button
                key={opt.key}
                type="button"
                disabled={!canSend}
                onClick={() => {
                  setAudienceType(opt.key)
                  if (opt.key === 'single' && selectedUsers.length > 1) {
                    setSelectedUsers(selectedUsers.slice(0, 1))
                  }
                }}
                className={`rounded-card border p-3 text-left transition-colors disabled:opacity-60 ${
                  audienceType === opt.key
                    ? 'border-primary-action bg-primary/5'
                    : 'border-primary/10 hover:border-primary/30'
                }`}
              >
                <p className="text-xs font-semibold text-primary">{opt.label}</p>
                <p className="mt-0.5 text-[11px] text-foreground/60">{opt.hint}</p>
              </button>
            ))}
          </div>
        </div>

        {/* User picker for selected/single */}
        {(audienceType === 'selected' || audienceType === 'single') && (
          <div className="space-y-2.5 rounded-card border border-primary/10 bg-background/60 p-3.5">
            <div className="relative">
              <MagnifyingGlass size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-foreground/40" />
              <input
                type="search"
                value={userSearch}
                onChange={(e) => setUserSearch(e.target.value)}
                placeholder="Search users by email, wallet address, or phone..."
                className="h-9 w-full rounded-card border border-primary/15 bg-surface pl-8 pr-3 text-xs outline-none focus:border-primary/40"
              />
            </div>

            {selectedUsers.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {selectedUsers.map((u) => (
                  <span
                    key={u.id}
                    className="inline-flex items-center gap-1.5 rounded-pill bg-primary/10 px-2.5 py-1 text-[11px] font-medium text-primary"
                  >
                    {u.email || u.phoneMasked || truncateAddress(u.address)}
                    <button
                      type="button"
                      aria-label="Remove user"
                      onClick={() => removeSelectedUser(u.id)}
                      className="rounded-full p-0.5 hover:bg-primary/15"
                    >
                      <X size={11} />
                    </button>
                  </span>
                ))}
              </div>
            )}

            <div className="max-h-44 overflow-y-auto divide-y divide-primary/5 rounded-card border border-primary/10 bg-surface">
              {userSearching ? (
                <p className="p-3 text-xs text-foreground/50">Searching users…</p>
              ) : userResults.length === 0 ? (
                <p className="p-3 text-xs text-foreground/50">No matching users found.</p>
              ) : (
                userResults.map((m) => {
                  const picked = selectedUsers.some((s) => s.id === m.id)
                  return (
                    <button
                      key={m.id}
                      type="button"
                      onClick={() => toggleUserSelection(m)}
                      className={`flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs transition-colors hover:bg-primary/5 ${
                        picked ? 'bg-primary/10' : ''
                      }`}
                    >
                      <div className="min-w-0">
                        <p className="truncate font-medium text-primary">
                          {m.email || truncateAddress(m.address)}
                        </p>
                        <p className="truncate font-mono text-[11px] text-foreground/55">
                          {m.phoneMasked ? `WA ${m.phoneMasked}` : 'No WhatsApp'}
                          {m.email ? ` · ${truncateAddress(m.address)}` : ''}
                        </p>
                      </div>
                      <span
                        className={`shrink-0 rounded-pill px-2 py-0.5 text-[10px] font-semibold ${
                          picked ? 'bg-primary text-white' : 'bg-primary/10 text-primary'
                        }`}
                      >
                        {picked ? 'Selected' : 'Select'}
                      </span>
                    </button>
                  )
                })
              )}
            </div>
          </div>
        )}

        {/* Site picker for site_subscribers */}
        {audienceType === 'site_subscribers' && (
          <div className="space-y-1.5">
            <label htmlFor="broadcast-site-select" className="block text-xs font-medium text-foreground/70">
              Target Site
            </label>
            <select
              id="broadcast-site-select"
              value={selectedSiteId}
              onChange={(e) => setSelectedSiteId(e.target.value)}
              className="h-10 w-full rounded-card border border-primary/15 bg-background px-3 text-xs font-medium outline-none focus:border-primary/40"
            >
              <option value="">Choose a site…</option>
              {sites.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name} (/{s.slug}) — {s.status}
                </option>
              ))}
            </select>
          </div>
        )}

        {/* Delivery channel */}
        <div className="space-y-1.5">
          <label htmlFor="broadcast-channel" className="block text-xs font-semibold uppercase tracking-wide text-foreground/55">
            2. Delivery Channel
          </label>
          <select
            id="broadcast-channel"
            value={channelMode}
            disabled={!canSend}
            onChange={(e) => setChannelMode(e.target.value as AdminBroadcastChannelMode)}
            className="h-10 w-full rounded-card border border-primary/15 bg-background px-3 text-xs font-medium outline-none focus:border-primary/40"
          >
            {CHANNEL_OPTIONS.map((opt) => (
              <option key={opt.key} value={opt.key}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        {/* Subject & Message */}
        <div className="space-y-3">
          <p className="text-xs font-semibold uppercase tracking-wide text-foreground/55">3. Message</p>
          <input
            type="text"
            value={subject}
            disabled={!canSend}
            maxLength={160}
            onChange={(e) => setSubject(e.target.value)}
            placeholder="Subject / Heading (optional — used for email subject & bold WhatsApp header)"
            className="h-10 w-full rounded-card border border-primary/15 bg-background px-3 text-sm outline-none focus:border-primary/40"
          />
          <div>
            <textarea
              rows={5}
              value={body}
              disabled={!canSend}
              maxLength={3000}
              onChange={(e) => setBody(e.target.value)}
              placeholder="Write your custom message here..."
              className="w-full rounded-card border border-primary/15 bg-background p-3 text-sm outline-none focus:border-primary/40"
            />
            <p className="mt-1 text-right text-[11px] text-foreground/45">{body.length} / 3000</p>
          </div>
        </div>

        {/* Preview Summary */}
        {preview && (
          <div className="rounded-card border border-primary/15 bg-primary/5 p-4 text-xs">
            <div className="flex items-center gap-2 font-semibold text-primary">
              <UsersThree size={16} weight="duotone" />
              Reach Preview
              {preview.siteName ? ` · ${preview.siteName}` : ''}
            </div>
            <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
              <div>
                <p className="text-foreground/55">Recipients</p>
                <p className="font-mono text-sm font-semibold text-primary">{preview.totalRecipients}</p>
              </div>
              <div>
                <p className="text-foreground/55">WhatsApp</p>
                <p className="font-mono text-sm font-semibold text-emerald-700 dark:text-emerald-400">
                  {preview.whatsappTargets}
                </p>
              </div>
              <div>
                <p className="text-foreground/55">Email</p>
                <p className="font-mono text-sm font-semibold text-primary">{preview.emailTargets}</p>
              </div>
              <div>
                <p className="text-foreground/55">Unreachable</p>
                <p className="font-mono text-sm font-semibold text-foreground/65">{preview.unreachableCount}</p>
              </div>
            </div>
            {preview.emailTargets > 0 && !preview.emailConfigured && (
              <p className="mt-2 text-[11px] text-amber-700 dark:text-amber-300">
                Warning: RESEND_API_KEY is not configured on the API server, so email deliveries will fail.
              </p>
            )}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2.5">
          <Button
            variant="secondary"
            size="sm"
            disabled={!canSend}
            loading={previewing}
            onClick={() => void handlePreview()}
          >
            Preview reach
          </Button>
          {confirmReady && (
            <Button
              size="sm"
              disabled={!canSend || !body.trim()}
              loading={sending}
              leftIcon={<PaperPlaneTilt size={14} weight="fill" />}
              onClick={() => void handleSend()}
            >
              Confirm &amp; Send Broadcast
            </Button>
          )}
        </div>
      </section>

      {/* Broadcast History */}
      <section className="rounded-panel border border-primary/10 bg-surface p-5 sm:p-6">
        <div className="flex items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-primary">Recent Broadcasts</h2>
            <p className="mt-0.5 text-xs text-foreground/60">
              Audited log of every custom admin message blast.
            </p>
          </div>
          <Button size="sm" variant="secondary" loading={historyLoading} onClick={() => void loadHistory()}>
            Refresh
          </Button>
        </div>

        {historyLoading ? (
          <p className="mt-4 text-xs text-foreground/55">Loading broadcast history…</p>
        ) : history.length === 0 ? (
          <p className="mt-4 rounded-card border border-dashed border-primary/15 p-6 text-center text-xs text-foreground/55">
            No custom broadcasts sent yet.
          </p>
        ) : (
          <ul className="mt-4 space-y-3">
            {history.map((item) => (
              <li
                key={item.id}
                className="rounded-card border border-primary/10 bg-background/50 p-3.5 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="rounded-pill bg-primary/10 px-2 py-0.5 font-medium text-primary">
                      {item.audienceType.replace('_', ' ')}
                    </span>
                    <span className="rounded-pill border border-primary/15 px-2 py-0.5 text-[10px] text-foreground/65">
                      {item.channelMode.replace('_', ' ')}
                    </span>
                    <span
                      className={`rounded-pill px-2 py-0.5 text-[10px] font-semibold ${
                        STATUS_BADGE[item.status] ?? 'bg-foreground/10 text-foreground/70'
                      }`}
                    >
                      {item.status}
                    </span>
                  </div>
                  <span className="text-[11px] text-foreground/50">
                    {formatDateTime(item.createdAt)}
                  </span>
                </div>

                {item.subject && (
                  <p className="mt-2 font-semibold text-primary">{item.subject}</p>
                )}
                <p className="mt-1 line-clamp-3 whitespace-pre-wrap text-foreground/75">{item.body}</p>

                <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-primary/5 pt-2 text-[11px] text-foreground/55">
                  <span>By {item.adminEmail ?? truncateAddress(item.adminUserId)}</span>
                  <span className="font-mono">
                    {item.totalRecipients} total · WA {item.whatsappSent} · Email {item.emailSent}
                    {item.failedCount > 0 ? ` · Failed ${item.failedCount}` : ''}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
