import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  ArrowsClockwise,
  ArrowSquareOut,
  Bank,
  CheckCircle,
  Key,
  Prohibit,
  Swap,
  Trash,
  UserPlus,
  X,
} from '@phosphor-icons/react'
import { QRCodeSVG } from 'qrcode.react'
import { useAdminAuth } from '../auth/AdminAuthProvider'
import { Button } from './ui/Button'
import { SiteAccountingModal } from './SiteAccountingModal'
import { formatDateTime, formatNgn, solanaExplorerTxUrl, truncateAddress } from '../lib/format'
import {
  adminConfirmTotp,
  adminDisableTotp,
  adminSettleMerchantPending,
  adminSetupTotp,
  createTeamAdmin,
  getAdminMasterWalletAudit,
  listAdminAuditLogs,
  listAdminMerchants,
  listAdminPayroll,
  listAdminSessions,
  listAdminSites,
  listAdminSiteCollections,
  listAdminTeam,
  listAdminWebhooks,
  listProviderApiLogs,
  listUnlinkedFiat,
  listWhatsAppOutbound,
  reassignAdminSite,
  retryWhatsAppOutbound,
  revokeAdminSession,
  suspendAdminMerchant,
  unpublishAdminSite,
  updateAdminCollectionFeeBearer,
  updateAdminMerchantEmail,
  updateTeamAdmin,
  type AdminCollectionItem,
  type AdminAuditLogItem,
  type AdminMasterWalletAudit,
  type AdminMerchantItem,
  type AdminPayrollItem,
  type AdminRole,
  type AdminSessionItem,
  type AdminSiteItem,
  type AdminUser,
  type FiatPaymentItem,
  type PajWebhookEventItem,
  type ProviderApiLogItem,
} from '../services/admin'

export function MerchantsView({ adminRole }: { adminRole: AdminRole }) {
  const [query, setQuery] = useState('')
  const [items, setItems] = useState<AdminMerchantItem[]>([])
  const [error, setError] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)
  const canOps = adminRole === 'ops_admin' || adminRole === 'super_admin'

  const load = useCallback(async () => {
    setError(null)
    try {
      const res = await listAdminMerchants(query)
      setItems(res.items)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load merchants.')
    }
  }, [query])

  useEffect(() => {
    void load()
  }, [load])

  async function toggleSuspend(m: AdminMerchantItem) {
    const next = !m.isSuspended
    const reason = next ? window.prompt('Suspension reason (shown in audit log):', 'Compliance review') : undefined
    if (next && !reason) return
    setBusyId(m.id)
    setError(null)
    try {
      await suspendAdminMerchant(m.id, next, reason || undefined)
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update merchant.')
    } finally {
      setBusyId(null)
    }
  }

  async function handleEditEmail(m: AdminMerchantItem) {
    const next = window.prompt('Merchant account email (leave blank to clear):', m.email ?? '')
    if (next === null) return
    setBusyId(m.id)
    setError(null)
    try {
      await updateAdminMerchantEmail(m.id, next.trim() || null)
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update merchant email.')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search email, wallet address, merchant ID, or phone..."
          className="h-9 w-full max-w-sm rounded-card border border-primary/15 bg-surface px-3 text-xs outline-none focus:border-primary/40"
        />
        <Button size="sm" variant="secondary" leftIcon={<ArrowsClockwise size={14} />} onClick={() => void load()}>
          Refresh
        </Button>
      </div>
      {error && <p className="text-xs text-red-600">{error}</p>}
      <section className="overflow-hidden rounded-panel border border-primary/10 bg-surface">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[680px] text-left text-xs">
            <thead className="border-b border-primary/10 bg-primary/[0.03] uppercase text-foreground/55">
              <tr>
                <th className="px-4 py-3">Account</th>
                <th className="px-4 py-3">WhatsApp</th>
                <th className="px-4 py-3">Banks</th>
                <th className="px-4 py-3">Intents</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3 text-right">Control</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-primary/5">
              {items.map((m) => (
                <tr key={m.id}>
                  <td className="px-4 py-3">
                    <p className="font-medium text-foreground">{m.email ?? <span className="text-foreground/45">No email</span>}</p>
                    <p className="font-mono text-[11px] text-foreground/60">{m.address}</p>
                  </td>
                  <td className="px-4 py-3">{m.phoneMasked ?? '—'}</td>
                  <td className="px-4 py-3">{m.bankAccountCount}</td>
                  <td className="px-4 py-3">{m.intentCount}</td>
                  <td className="px-4 py-3">
                    {m.isSuspended ? (
                      <span className="rounded-pill bg-red-100 px-2 py-0.5 font-semibold text-red-700 dark:bg-red-500/15 dark:text-red-300">
                        Suspended
                      </span>
                    ) : (
                      <span className="rounded-pill bg-emerald-100 px-2 py-0.5 font-semibold text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300">
                        Active
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-3 text-right">
                    {canOps && (
                      <div className="flex justify-end gap-1.5">
                        <Button
                          size="sm"
                          variant="secondary"
                          disabled={busyId === m.id}
                          onClick={() => void handleEditEmail(m)}
                        >
                          {m.email ? 'Edit Email' : 'Set Email'}
                        </Button>
                        <Button
                          size="sm"
                          variant={m.isSuspended ? 'secondary' : 'danger'}
                          loading={busyId === m.id}
                          leftIcon={<Prohibit size={13} />}
                          onClick={() => void toggleSuspend(m)}
                        >
                          {m.isSuspended ? 'Unsuspend' : 'Suspend'}
                        </Button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
              {items.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-4 py-10 text-center text-foreground/50">No merchants found.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}

export function SitesView({ adminRole }: { adminRole: AdminRole }) {
  const [items, setItems] = useState<AdminSiteItem[]>([])
  const [busyId, setBusyId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [feedback, setFeedback] = useState<string | null>(null)

  const [reassignTarget, setReassignTarget] = useState<AdminSiteItem | null>(null)
  const [ownerSearch, setOwnerSearch] = useState('')
  const [ownerResults, setOwnerResults] = useState<AdminMerchantItem[]>([])
  const [ownerSearchLoading, setOwnerSearchLoading] = useState(false)
  const [newOwnerInput, setNewOwnerInput] = useState('')
  const [reassignReason, setReassignReason] = useState('')
  const [reassignBusy, setReassignBusy] = useState(false)
  const [feeTarget, setFeeTarget] = useState<AdminSiteItem | null>(null)
  const [siteCollections, setSiteCollections] = useState<AdminCollectionItem[]>([])
  const [feeBusyId, setFeeBusyId] = useState<string | null>(null)
  const [accountingSite, setAccountingSite] = useState<AdminSiteItem | null>(null)

  const canOps = adminRole === 'ops_admin' || adminRole === 'super_admin'

  const load = useCallback(async () => {
    setError(null)
    try {
      const sitesRes = await listAdminSites()
      setItems(sitesRes.items)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load sites.')
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  useEffect(() => {
    if (!reassignTarget) return
    let active = true
    const timer = window.setTimeout(() => {
      setOwnerSearchLoading(true)
      void listAdminMerchants(ownerSearch.trim() || undefined)
        .then((res) => {
          if (active) setOwnerResults(res.items)
        })
        .catch(() => {
          if (active) setOwnerResults([])
        })
        .finally(() => {
          if (active) setOwnerSearchLoading(false)
        })
    }, 150)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [reassignTarget, ownerSearch])

  async function handleUnpublish(site: AdminSiteItem) {
    const note = window.prompt(`Reason for unpublishing /${site.slug}:`, 'Policy takedown')
    if (note === null) return
    setBusyId(site.id)
    setError(null)
    setFeedback(null)
    try {
      await unpublishAdminSite(site.id, note || undefined)
      setFeedback(`Unpublished site /${site.slug}.`)
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not unpublish site.')
    } finally {
      setBusyId(null)
    }
  }

  async function handleReassignSubmit(e: FormEvent) {
    e.preventDefault()
    if (!reassignTarget || !newOwnerInput.trim()) return
    setReassignBusy(true)
    setError(null)
    setFeedback(null)
    try {
      const raw = newOwnerInput.trim()
      const isUuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(raw)
      const isEmail = raw.includes('@')
      const res = await reassignAdminSite(reassignTarget.id, {
        ...(isUuid ? { ownerId: raw } : isEmail ? { ownerEmail: raw } : { ownerAddress: raw }),
        ...(reassignReason.trim() ? { reason: reassignReason.trim() } : {}),
      })
      setFeedback(`Reassigned /${res.slug} to ${res.ownerEmail ?? res.ownerAddress ?? res.ownerId}.`)
      setReassignTarget(null)
      setOwnerSearch('')
      setNewOwnerInput('')
      setReassignReason('')
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not reassign site.')
    } finally {
      setReassignBusy(false)
    }
  }

  return (
    <div className="space-y-4">
      {error && (
        <p role="alert" className="rounded-card border border-red-200 bg-red-50 px-4 py-2.5 text-xs text-red-700 dark:border-red-500/30 dark:bg-red-950/40 dark:text-red-300">
          {error}
        </p>
      )}
      {feedback && (
        <p role="status" className="rounded-card border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-950/40 dark:text-emerald-300">
          {feedback}
        </p>
      )}

      <section className="overflow-hidden rounded-panel border border-primary/10 bg-surface">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[740px] text-left text-xs">
            <thead className="border-b border-primary/10 bg-primary/[0.03] uppercase text-foreground/55">
              <tr>
                <th className="px-4 py-3">Site</th>
                <th className="px-4 py-3">Owner</th>
                <th className="px-4 py-3">Collections</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Published</th>
                <th className="px-4 py-3 text-right">Controls</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-primary/5">
              {items.map((s) => (
                <tr key={s.id}>
                  <td className="px-4 py-3">
                    <p className="font-semibold text-foreground">{s.name}</p>
                    <p className="font-mono text-foreground/55">/{s.slug}</p>
                  </td>
                  <td className="px-4 py-3">
                    {s.ownerEmail && (
                      <p className="font-medium text-foreground">{s.ownerEmail}</p>
                    )}
                    <p className="font-mono text-foreground/75">{s.ownerAddress ? truncateAddress(s.ownerAddress, 6) : s.ownerId}</p>
                    {s.ownerPhoneMasked && (
                      <p className="text-[11px] text-foreground/55">{s.ownerPhoneMasked}</p>
                    )}
                  </td>
                  <td className="px-4 py-3">{s.collectionCount}</td>
                  <td className="px-4 py-3 capitalize">
                    {s.status}
                    {s.fossapaySetupStatus && s.fossapaySetupStatus !== 'not_configured' && (
                      <span className="mt-0.5 block font-mono text-[10px] text-foreground/55">
                        FP: {s.fossapaySetupStatus}
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-3">{formatDateTime(s.publishedAt)}</td>
                  <td className="px-4 py-3">
                    <div className="flex flex-wrap justify-end gap-1.5">
                      <Button
                        size="sm"
                        variant="secondary"
                        leftIcon={<Bank size={13} />}
                        onClick={() => setAccountingSite(s)}
                      >
                        Accounting
                      </Button>
                      {canOps && (
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => {
                            setFeeTarget(s)
                            setError(null)
                            void listAdminSiteCollections(s.id)
                              .then((res) => setSiteCollections(res.items))
                              .catch((err) => setError(err instanceof Error ? err.message : 'Failed loading site collections.'))
                          }}
                        >
                          Collection Fees
                        </Button>
                      )}
                      {canOps && (
                        <Button
                          size="sm"
                          variant="secondary"
                          leftIcon={<Swap size={13} />}
                          onClick={() => {
                            setReassignTarget(s)
                            setOwnerSearch('')
                            setNewOwnerInput('')
                            setReassignReason('')
                            setError(null)
                          }}
                        >
                          Reassign Owner
                        </Button>
                      )}
                      {canOps && s.status === 'published' && (
                        <Button
                          size="sm"
                          variant="danger"
                          loading={busyId === s.id}
                          onClick={() => void handleUnpublish(s)}
                        >
                          Unpublish
                        </Button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
              {items.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-4 py-10 text-center text-foreground/50">No sites created yet.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {accountingSite && (
        <SiteAccountingModal
          siteId={accountingSite.id}
          siteName={accountingSite.name}
          onClose={() => setAccountingSite(null)}
        />
      )}

      {feeTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs">
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="fee-modal-title"
            className="w-full max-w-lg rounded-panel border border-primary/15 bg-surface p-6 shadow-veil-lg"
          >
            <div className="flex items-center justify-between border-b border-primary/10 pb-3">
              <div>
                <h3 id="fee-modal-title" className="text-base font-semibold text-primary">
                  Collection Fee Settings · {feeTarget.name}
                </h3>
                <p className="text-xs text-foreground/55">Applies to newly created checkouts only.</p>
              </div>
              <button
                type="button"
                aria-label="Close fee settings modal"
                onClick={() => setFeeTarget(null)}
                className="rounded-card p-1.5 text-foreground/60 hover:bg-primary/10 hover:text-primary"
              >
                <X size={16} />
              </button>
            </div>
            <div className="mt-4 space-y-2.5">
              {siteCollections.length === 0 ? (
                <p className="py-6 text-center text-xs text-foreground/55">No collections created on this site yet.</p>
              ) : (
                siteCollections.map((c) => (
                  <div key={c.id} className="flex items-center justify-between gap-3 rounded-card border border-primary/10 bg-background px-3 py-2.5 text-xs">
                    <div className="min-w-0">
                      <p className="truncate font-semibold text-primary">{c.name}</p>
                      <p className="text-foreground/55">/{c.slug} · ₦{c.amountNgn.toLocaleString()}</p>
                    </div>
                    <select
                      aria-label={`Fee bearer for ${c.name}`}
                      disabled={feeBusyId === c.id}
                      value={c.feeBearer}
                      onChange={(e) => {
                        const next = e.target.value as 'customer' | 'merchant'
                        setFeeBusyId(c.id)
                        void updateAdminCollectionFeeBearer(c.id, next, 'Platform admin adjustment')
                          .then(() => {
                            setSiteCollections((prev) =>
                              prev.map((item) => (item.id === c.id ? { ...item, feeBearer: next } : item)),
                            )
                            setFeedback(`Updated fee bearer for ${c.name} to ${next}.`)
                          })
                          .catch((err) => setError(err instanceof Error ? err.message : 'Failed to update fee bearer.'))
                          .finally(() => setFeeBusyId(null))
                      }}
                      className="h-8 rounded-card border border-primary/15 bg-surface px-2 text-xs"
                    >
                      <option value="customer">Payer pays (customer)</option>
                      <option value="merchant">Organisation pays (merchant)</option>
                    </select>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {reassignTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs">
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="reassign-site-title"
            className="w-full max-w-md rounded-panel border border-primary/15 bg-surface p-6 shadow-veil-lg"
          >
            <div className="flex items-center justify-between border-b border-primary/10 pb-3">
              <div>
                <h3 id="reassign-site-title" className="text-base font-semibold text-primary">
                  Reassign Site Owner
                </h3>
                <p className="font-mono text-xs text-foreground/55">
                  /{reassignTarget.slug} · current owner {reassignTarget.ownerEmail || (reassignTarget.ownerAddress ? truncateAddress(reassignTarget.ownerAddress, 6) : reassignTarget.ownerId)}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setReassignTarget(null)}
                aria-label="Close reassign modal"
                className="rounded-card p-1.5 text-foreground/60 hover:bg-primary/10 hover:text-primary"
              >
                <X size={16} />
              </button>
            </div>

            <form onSubmit={(e) => void handleReassignSubmit(e)} className="mt-4 space-y-3.5">
              <div>
                <label className="mb-1 block text-xs font-medium text-foreground/75">
                  Search user by email, wallet, or phone
                </label>
                <input
                  type="search"
                  value={ownerSearch}
                  onChange={(e) => setOwnerSearch(e.target.value)}
                  placeholder="Type email (e.g. alice@shop.com) or wallet..."
                  className="h-9 w-full rounded-card border border-primary/15 bg-background px-3 text-xs outline-none focus:border-primary/40"
                />
                <div className="mt-2 max-h-40 space-y-1 overflow-y-auto rounded-card border border-primary/10 bg-background/60 p-1.5">
                  {ownerSearchLoading ? (
                    <p className="px-2 py-2 text-[11px] text-foreground/50">Searching users...</p>
                  ) : ownerResults.filter((m) => m.id !== reassignTarget.ownerId && !m.isSuspended).length === 0 ? (
                    <p className="px-2 py-2 text-[11px] text-foreground/50">No matching active users found.</p>
                  ) : (
                    ownerResults
                      .filter((m) => m.id !== reassignTarget.ownerId && !m.isSuspended)
                      .slice(0, 12)
                      .map((m) => {
                        const targetValue = m.email || m.id
                        const selected = newOwnerInput.trim() === targetValue || newOwnerInput.trim() === m.id
                        return (
                          <button
                            key={m.id}
                            type="button"
                            onClick={() => setNewOwnerInput(targetValue)}
                            className={`flex w-full items-center justify-between gap-2 rounded-card px-2.5 py-1.5 text-left text-xs transition-colors ${
                              selected
                                ? 'bg-primary text-white'
                                : 'hover:bg-primary/10 text-foreground'
                            }`}
                          >
                            <div className="min-w-0">
                              <p className="truncate font-medium">
                                {m.email ?? 'No email set'}
                              </p>
                              <p className={`truncate font-mono text-[11px] ${selected ? 'text-white/80' : 'text-foreground/55'}`}>
                                {truncateAddress(m.address, 6)}{m.phoneMasked ? ` · ${m.phoneMasked}` : ''}
                              </p>
                            </div>
                            <span className={`shrink-0 text-[10px] font-semibold ${selected ? 'text-white' : 'text-primary'}`}>
                              {selected ? 'Selected' : 'Select'}
                            </span>
                          </button>
                        )
                      })
                  )}
                </div>
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-foreground/75">
                  New owner email, wallet address, or merchant ID
                </label>
                <input
                  type="text"
                  required
                  value={newOwnerInput}
                  onChange={(e) => setNewOwnerInput(e.target.value)}
                  placeholder="user@domain.com, Solana wallet, or UUID"
                  className="h-10 w-full rounded-card border border-primary/15 bg-background px-3 font-mono text-xs outline-none focus:border-primary/40"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-foreground/75">
                  Audit reason (optional)
                </label>
                <input
                  type="text"
                  value={reassignReason}
                  onChange={(e) => setReassignReason(e.target.value)}
                  placeholder="e.g. Merchant transferred store ownership"
                  className="h-10 w-full rounded-card border border-primary/15 bg-background px-3 text-xs outline-none focus:border-primary/40"
                />
              </div>

              {reassignTarget.fossapaySetupStatus &&
                reassignTarget.fossapaySetupStatus !== 'not_configured' && (
                  <p className="rounded-card border border-amber-200 bg-amber-50 p-2.5 text-[11px] text-amber-900 dark:border-amber-500/30 dark:bg-amber-950/35 dark:text-amber-200">
                    Note: this site has a FossaPay wallet configuration ({reassignTarget.fossapaySetupStatus}). Existing bank routing stays on the site unless the new owner updates it.
                  </p>
                )}

              <div className="flex justify-end gap-2 pt-1">
                <Button type="button" variant="secondary" onClick={() => setReassignTarget(null)}>
                  Cancel
                </Button>
                <Button type="submit" loading={reassignBusy} disabled={!newOwnerInput.trim()}>
                  Confirm Reassignment
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  )
}

export function PayrollAndFiatView({ adminRole }: { adminRole: AdminRole }) {
  const [payroll, setPayroll] = useState<AdminPayrollItem[]>([])
  const [unlinked, setUnlinked] = useState<(FiatPaymentItem & { userAddress: string | null })[]>([])
  const [masterAudit, setMasterAudit] = useState<AdminMasterWalletAudit | null>(null)
  const [settleBusyId, setSettleBusyId] = useState<string | null>(null)
  const [auditNotice, setAuditNotice] = useState<string | null>(null)
  const [auditError, setAuditError] = useState<string | null>(null)
  const canOps = adminRole === 'ops_admin' || adminRole === 'super_admin'

  const loadData = useCallback(async () => {
    try {
      const [p, u, m] = await Promise.all([
        listAdminPayroll(),
        listUnlinkedFiat(),
        getAdminMasterWalletAudit(),
      ])
      setPayroll(p.items)
      setUnlinked(u.items)
      setMasterAudit(m)
      setAuditError(null)
    } catch (err) {
      setAuditError(err instanceof Error ? err.message : 'Failed to load fiat audit.')
    }
  }, [])

  useEffect(() => {
    void loadData()
  }, [loadData])

  return (
    <div className="space-y-6">
      {masterAudit && (
        <section className="overflow-hidden rounded-panel border border-primary/10 bg-surface">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-primary/10 px-5 py-3.5">
            <div>
              <h2 className="text-sm font-semibold text-primary">Master Wallet Audit & Settlement Ledger</h2>
              <p className="text-xs text-foreground/55">
                Reconciles collections routed into Veil’s master wallet against settled payouts, refunds, and merchant pending liability.
              </p>
            </div>
            <Button size="sm" variant="secondary" leftIcon={<ArrowsClockwise size={13} />} onClick={() => void loadData()}>
              Refresh audit
            </Button>
          </div>

          <div className="grid gap-3 border-b border-primary/10 p-4 sm:grid-cols-2 lg:grid-cols-5 text-xs">
            <div className="rounded-card border border-primary/10 bg-background p-3">
              <p className="text-[11px] text-foreground/55">Live Master Balance</p>
              <p className="mt-1 font-mono text-base font-semibold text-primary">
                {masterAudit.masterWallet.liveAvailableBalance !== null
                  ? formatNgn(masterAudit.masterWallet.liveAvailableBalance)
                  : 'Unavailable'}
              </p>
              {masterAudit.masterWallet.liveBalanceError && (
                <p className="mt-0.5 truncate text-[10px] text-foreground/45" title={masterAudit.masterWallet.liveBalanceError}>
                  {masterAudit.masterWallet.liveBalanceError}
                </p>
              )}
            </div>
            <div className="rounded-card border border-primary/10 bg-background p-3">
              <p className="text-[11px] text-foreground/55">Master Collected (Gross)</p>
              <p className="mt-1 font-mono text-base font-semibold text-primary">
                {formatNgn(masterAudit.masterWallet.collectedGrossNgn)}
              </p>
              <p className="mt-0.5 text-[10px] text-foreground/50">
                Checkout fees: {formatNgn(masterAudit.masterWallet.checkoutFeesNgn)}
              </p>
            </div>
            <div className="rounded-card border border-primary/10 bg-background p-3">
              <p className="text-[11px] text-foreground/55">Master Settled Out</p>
              <p className="mt-1 font-mono text-base font-semibold text-emerald-700 dark:text-emerald-400">
                {formatNgn(masterAudit.masterWallet.settledOutNgn)}
              </p>
              <p className="mt-0.5 text-[10px] text-foreground/50">
                Processing: {formatNgn(masterAudit.masterWallet.processingOutNgn)}
              </p>
            </div>
            <div className="rounded-card border border-primary/10 bg-background p-3">
              <p className="text-[11px] text-foreground/55">Expected Liability (Owed)</p>
              <p className="mt-1 font-mono text-base font-semibold text-amber-700 dark:text-amber-300">
                {formatNgn(masterAudit.masterWallet.expectedLiabilityNgn)}
              </p>
              <p className="mt-0.5 text-[10px] text-foreground/50">
                Variance: {masterAudit.masterWallet.liveMinusLiabilityNgn !== null ? formatNgn(masterAudit.masterWallet.liveMinusLiabilityNgn) : '—'}
              </p>
            </div>
            <div className="rounded-card border border-primary/10 bg-background p-3">
              <p className="text-[11px] text-foreground/55">Procured Split Wallets</p>
              <p className="mt-1 font-mono text-base font-semibold text-primary">
                {formatNgn(masterAudit.procuredWallets.collectedGrossNgn)}
              </p>
              <p className="mt-0.5 text-[10px] text-foreground/50">
                Bypassed master via splitCode
              </p>
            </div>
          </div>

          {auditNotice && <p role="status" className="border-b border-primary/10 bg-emerald-50 px-5 py-2 text-xs text-emerald-800">{auditNotice}</p>}
          {auditError && <p role="alert" className="border-b border-primary/10 bg-red-50 px-5 py-2 text-xs text-red-700">{auditError}</p>}

          <div className="overflow-x-auto">
            <table className="w-full min-w-[780px] text-left text-xs">
              <thead className="border-b border-primary/10 bg-primary/[0.03] uppercase text-foreground/55">
                <tr>
                  <th className="px-4 py-2.5">Merchant</th>
                  <th className="px-4 py-2.5">Payout & Custody</th>
                  <th className="px-4 py-2.5">Master Collected</th>
                  <th className="px-4 py-2.5">Settled Out</th>
                  <th className="px-4 py-2.5">Master Liability</th>
                  <th className="px-4 py-2.5">Procured Wallet</th>
                  <th className="px-4 py-2.5 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-primary/5">
                {masterAudit.merchants.map((m) => (
                  <tr key={m.userId}>
                    <td className="px-4 py-3">
                      <p className="font-medium text-foreground">{m.email ?? '—'}</p>
                      <p className="font-mono text-[11px] text-foreground/55">
                        {m.address ? truncateAddress(m.address, 6) : m.userId}
                      </p>
                    </td>
                    <td className="px-4 py-3">
                      <p className="capitalize font-medium text-primary">
                        {m.payoutMode}{m.payoutSchedule ? ` · ${m.payoutSchedule}` : ''}
                      </p>
                      <p className="text-[11px] text-foreground/55">
                        {m.hasProcuredWallet ? `Procured (${m.procuredWalletId})` : 'Master wallet custody'}
                      </p>
                    </td>
                    <td className="px-4 py-3 font-mono">{formatNgn(m.masterCollectedGrossNgn)}</td>
                    <td className="px-4 py-3 font-mono text-emerald-700 dark:text-emerald-400">{formatNgn(m.masterSettledNgn)}</td>
                    <td className="px-4 py-3 font-mono font-semibold text-amber-700 dark:text-amber-300">
                      {formatNgn(m.masterPendingLiabilityNgn)}
                    </td>
                    <td className="px-4 py-3 font-mono">{formatNgn(m.procuredCollectedGrossNgn)}</td>
                    <td className="px-4 py-3 text-right">
                      {canOps && Number(m.masterPendingLiabilityNgn) > 0 && (
                        <Button
                          size="sm"
                          variant="secondary"
                          loading={settleBusyId === m.userId}
                          onClick={() => {
                            setSettleBusyId(m.userId)
                            void adminSettleMerchantPending(m.userId, 'Admin master-wallet audit settlement')
                              .then((res) => {
                                setAuditNotice(`Settled ${res.settledIntentCount} collection(s) (${formatNgn(res.totalSettledNgn)}).`)
                                return loadData()
                              })
                              .catch((err) => setAuditError(err instanceof Error ? err.message : 'Settlement failed.'))
                              .finally(() => setSettleBusyId(null))
                          }}
                        >
                          Settle Pending
                        </Button>
                      )}
                    </td>
                  </tr>
                ))}
                {masterAudit.merchants.length === 0 && (
                  <tr>
                    <td colSpan={7} className="px-4 py-8 text-center text-foreground/50">No fiat collection ledger entries yet.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}
      <section className="overflow-hidden rounded-panel border border-primary/10 bg-surface">
        <div className="border-b border-primary/10 px-5 py-3.5">
          <h2 className="text-sm font-semibold text-primary">Payroll Vaults ({payroll.length})</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[680px] text-left text-xs">
            <thead className="border-b border-primary/10 bg-primary/[0.03] uppercase text-foreground/55">
              <tr>
                <th className="px-4 py-2.5">Group</th>
                <th className="px-4 py-2.5">Employer</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">Recipients</th>
                <th className="px-4 py-2.5">Total</th>
                <th className="px-4 py-2.5">Signatures</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-primary/5">
              {payroll.map((g) => (
                <tr key={g.id}>
                  <td className="px-4 py-3">
                    <p className="font-semibold text-foreground">{g.title}</p>
                    <p className="font-mono text-foreground/50">{g.employerRef}</p>
                  </td>
                  <td className="px-4 py-3 font-mono">{g.employerAddress ? truncateAddress(g.employerAddress) : '—'}</td>
                  <td className="px-4 py-3 capitalize">{g.status}</td>
                  <td className="px-4 py-3">{g.recipientCount}</td>
                  <td className="px-4 py-3 font-mono font-semibold text-primary">
                    {formatNgn(g.totalAmountNgn)} · {g.totalAmountToken} {g.token}
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex gap-2">
                      {g.vaultSignature && (
                        <a href={solanaExplorerTxUrl(g.vaultSignature)} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">
                          Vault <ArrowSquareOut size={12} />
                        </a>
                      )}
                      {g.releaseSignature && (
                        <a href={solanaExplorerTxUrl(g.releaseSignature)} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-emerald-600 hover:underline">
                          Release <ArrowSquareOut size={12} />
                        </a>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
              {payroll.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-foreground/50">No payroll vaults recorded.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section className="overflow-hidden rounded-panel border border-primary/10 bg-surface">
        <div className="border-b border-primary/10 px-5 py-3.5">
          <h2 className="text-sm font-semibold text-primary">Standalone Fiat Records ({unlinked.length})</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[680px] text-left text-xs">
            <thead className="border-b border-primary/10 bg-primary/[0.03] uppercase text-foreground/55">
              <tr>
                <th className="px-4 py-2.5">Flow</th>
                <th className="px-4 py-2.5">Reference</th>
                <th className="px-4 py-2.5">Merchant</th>
                <th className="px-4 py-2.5">Bank</th>
                <th className="px-4 py-2.5">Amount</th>
                <th className="px-4 py-2.5">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-primary/5">
              {unlinked.map((f) => (
                <tr key={f.id}>
                  <td className="px-4 py-3 capitalize font-medium">{f.flow}</td>
                  <td className="px-4 py-3 font-mono">{f.reference}</td>
                  <td className="px-4 py-3 font-mono">{f.userAddress ? truncateAddress(f.userAddress) : '—'}</td>
                  <td className="px-4 py-3">{f.bankName ?? '—'} {f.accountNumber ? `· ${f.accountNumber}` : ''}</td>
                  <td className="px-4 py-3 font-mono font-semibold text-primary">{formatNgn(f.amount)}</td>
                  <td className="px-4 py-3 capitalize">{f.status}</td>
                </tr>
              ))}
              {unlinked.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-foreground/50">No standalone fiat records.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}

export function WebhooksAndWhatsAppView({ adminRole }: { adminRole: AdminRole }) {
  const [fpWebhooks, setFpWebhooks] = useState<{ eventId: string; eventType: string; reference: string | null; receivedAt: string | null }[]>([])
  const [pajWebhooks, setPajWebhooks] = useState<PajWebhookEventItem[]>([])
  const [providerLogs, setProviderLogs] = useState<ProviderApiLogItem[]>([])
  const [outbound, setOutbound] = useState<{ id: string; recipientPhone: string; messageType: string; status: string; errorJson: string | null; createdAt: string | null }[]>([])
  const [busyId, setBusyId] = useState<string | null>(null)
  const canSupport = adminRole !== 'readonly'

  const load = useCallback(async () => {
    const [wh, logs, wa] = await Promise.all([
      listAdminWebhooks(),
      listProviderApiLogs('all', false),
      listWhatsAppOutbound(),
    ])
    setFpWebhooks(wh.fossapay)
    setPajWebhooks(wh.pajcash)
    setProviderLogs(logs.items)
    setOutbound(wa.items)
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  return (
    <div className="space-y-6">
      <div className="grid gap-6 lg:grid-cols-2">
        <section className="overflow-hidden rounded-panel border border-primary/10 bg-surface">
          <div className="border-b border-primary/10 px-5 py-3.5">
            <h2 className="text-sm font-semibold text-primary">FossaPay Webhooks ({fpWebhooks.length})</h2>
          </div>
          <div className="max-h-80 overflow-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-primary/10 bg-primary/[0.03] uppercase text-foreground/55">
                <tr>
                  <th className="px-4 py-2">Event</th>
                  <th className="px-4 py-2">Reference</th>
                  <th className="px-4 py-2">Received</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-primary/5">
                {fpWebhooks.map((w) => (
                  <tr key={w.eventId}>
                    <td className="px-4 py-2 font-mono">{w.eventType}</td>
                    <td className="px-4 py-2 font-mono">{w.reference ?? '—'}</td>
                    <td className="px-4 py-2">{formatDateTime(w.receivedAt)}</td>
                  </tr>
                ))}
                {fpWebhooks.length === 0 && (
                  <tr><td colSpan={3} className="px-4 py-6 text-center text-foreground/50">No events.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </section>

        <section className="overflow-hidden rounded-panel border border-primary/10 bg-surface">
          <div className="border-b border-primary/10 px-5 py-3.5">
            <h2 className="text-sm font-semibold text-primary">Paj Cash Webhooks ({pajWebhooks.length})</h2>
          </div>
          <div className="max-h-80 overflow-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-primary/10 bg-primary/[0.03] uppercase text-foreground/55">
                <tr>
                  <th className="px-4 py-2">Order</th>
                  <th className="px-4 py-2">Status</th>
                  <th className="px-4 py-2">HMAC</th>
                  <th className="px-4 py-2">Received</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-primary/5">
                {pajWebhooks.map((w) => (
                  <tr key={w.id}>
                    <td className="px-4 py-2 font-mono">{w.pajOrderId ?? '—'}</td>
                    <td className="px-4 py-2">{w.statusReported ?? '—'}</td>
                    <td className={`px-4 py-2 font-semibold ${w.signatureValid ? 'text-emerald-600' : 'text-red-600'}`}>
                      {w.signatureValid ? 'Valid' : 'Invalid'}
                    </td>
                    <td className="px-4 py-2">{formatDateTime(w.receivedAt)}</td>
                  </tr>
                ))}
                {pajWebhooks.length === 0 && (
                  <tr><td colSpan={4} className="px-4 py-6 text-center text-foreground/50">No events.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      <section className="overflow-hidden rounded-panel border border-primary/10 bg-surface">
        <div className="border-b border-primary/10 px-5 py-3.5">
          <h2 className="text-sm font-semibold text-primary">Outbound Provider API Calls ({providerLogs.length})</h2>
        </div>
        <div className="max-h-80 overflow-auto">
          <table className="w-full min-w-[680px] text-left text-xs">
            <thead className="border-b border-primary/10 bg-primary/[0.03] uppercase text-foreground/55">
              <tr>
                <th className="px-4 py-2">Provider</th>
                <th className="px-4 py-2">Endpoint</th>
                <th className="px-4 py-2">Status</th>
                <th className="px-4 py-2">Latency</th>
                <th className="px-4 py-2">Time</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-primary/5">
              {providerLogs.map((l) => (
                <tr key={l.id}>
                  <td className="px-4 py-2 font-semibold uppercase">{l.provider}</td>
                  <td className="px-4 py-2 font-mono">{l.method} {l.path}</td>
                  <td className={`px-4 py-2 font-mono font-semibold ${l.success ? 'text-emerald-600' : 'text-red-600'}`}>
                    {l.httpStatus ?? 'ERR'}
                  </td>
                  <td className="px-4 py-2 font-mono">{l.latencyMs}ms</td>
                  <td className="px-4 py-2">{formatDateTime(l.createdAt)}</td>
                </tr>
              ))}
              {providerLogs.length === 0 && (
                <tr><td colSpan={5} className="px-4 py-6 text-center text-foreground/50">No API calls logged yet.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section className="overflow-hidden rounded-panel border border-primary/10 bg-surface">
        <div className="border-b border-primary/10 px-5 py-3.5">
          <h2 className="text-sm font-semibold text-primary">WhatsApp Outbound Deliveries ({outbound.length})</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[680px] text-left text-xs">
            <thead className="border-b border-primary/10 bg-primary/[0.03] uppercase text-foreground/55">
              <tr>
                <th className="px-4 py-2">Recipient</th>
                <th className="px-4 py-2">Type</th>
                <th className="px-4 py-2">Status</th>
                <th className="px-4 py-2">Error</th>
                <th className="px-4 py-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-primary/5">
              {outbound.map((m) => (
                <tr key={m.id}>
                  <td className="px-4 py-2 font-mono">{m.recipientPhone}</td>
                  <td className="px-4 py-2">{m.messageType}</td>
                  <td className="px-4 py-2 capitalize">{m.status}</td>
                  <td className="px-4 py-2 text-red-600">{m.errorJson ? m.errorJson.slice(0, 80) : '—'}</td>
                  <td className="px-4 py-2 text-right">
                    {canSupport && m.status === 'failed' && (
                      <Button
                        size="sm"
                        variant="secondary"
                        loading={busyId === m.id}
                        onClick={async () => {
                          setBusyId(m.id)
                          try {
                            await retryWhatsAppOutbound(m.id)
                            await load()
                          } finally {
                            setBusyId(null)
                          }
                        }}
                      >
                        Retry
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
              {outbound.length === 0 && (
                <tr><td colSpan={5} className="px-4 py-6 text-center text-foreground/50">No outbound WhatsApp deliveries.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}

export function TeamAndAuditView() {
  const { admin: currentAdmin, refreshProfile } = useAdminAuth()
  const [team, setTeam] = useState<AdminUser[]>([])
  const [sessions, setSessions] = useState<AdminSessionItem[]>([])
  const [audits, setAudits] = useState<AdminAuditLogItem[]>([])
  const [error, setError] = useState<string | null>(null)
  const [feedback, setFeedback] = useState<string | null>(null)

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fullName, setFullName] = useState('')
  const [walletAddress, setWalletAddress] = useState('')
  const [role, setRole] = useState<AdminRole>('support')
  const [busy, setBusy] = useState<string | null>(null)

  // Self 2FA management
  const [totpEnroll, setTotpEnroll] = useState<{ secret: string; otpauthUrl: string } | null>(null)
  const [totpCode, setTotpCode] = useState('')

  const isSuper = currentAdmin?.role === 'super_admin'

  const load = useCallback(async () => {
    setError(null)
    try {
      const [t, a] = await Promise.all([listAdminTeam(), listAdminAuditLogs()])
      setTeam(t.items)
      setAudits(a.items)
      if (isSuper) {
        const s = await listAdminSessions()
        setSessions(s.items)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load team & audit data.')
    }
  }, [isSuper])

  useEffect(() => {
    void load()
  }, [load])

  async function handleCreateAdmin(e: FormEvent) {
    e.preventDefault()
    setBusy('create')
    setError(null)
    setFeedback(null)
    try {
      await createTeamAdmin({
        email: email.trim() || undefined,
        password: password || undefined,
        fullName: fullName.trim() || undefined,
        walletAddress: walletAddress.trim() || undefined,
        role,
      })
      setEmail('')
      setPassword('')
      setFullName('')
      setWalletAddress('')
      setFeedback('Admin operator saved.')
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create admin.')
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="space-y-6">
      {error && <p className="rounded-card border border-red-200 bg-red-50 px-4 py-2.5 text-xs text-red-700">{error}</p>}
      {feedback && <p className="rounded-card border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-800">{feedback}</p>}

      {/* Self 2FA Security Card */}
      {currentAdmin && (
        <section className="rounded-panel border border-primary/10 bg-surface p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold text-primary">Your Account Security (2FA Authenticator)</h2>
              <p className="mt-0.5 text-xs text-foreground/60">
                Signed in as <span className="font-mono text-foreground">{currentAdmin.email ?? currentAdmin.walletAddress}</span> · Role:{' '}
                <span className="font-semibold text-primary">{currentAdmin.role}</span>
              </p>
            </div>
            {currentAdmin.totpEnabled ? (
              <Button
                size="sm"
                variant="secondary"
                leftIcon={<Key size={14} />}
                onClick={async () => {
                  const code = window.prompt('Enter current 6-digit 2FA code to disable 2FA:')
                  if (!code) return
                  await adminDisableTotp({ code })
                  await refreshProfile()
                  setFeedback('2FA disabled.')
                }}
              >
                Disable 2FA
              </Button>
            ) : !totpEnroll ? (
              <Button
                size="sm"
                leftIcon={<Key size={14} />}
                onClick={async () => {
                  const res = await adminSetupTotp()
                  setTotpEnroll(res)
                }}
              >
                Enable 2FA
              </Button>
            ) : null}
          </div>
          {totpEnroll && (
            <form
              onSubmit={async (e) => {
                e.preventDefault()
                await adminConfirmTotp(totpCode.trim())
                setTotpEnroll(null)
                setTotpCode('')
                await refreshProfile()
                setFeedback('2FA enabled on your account.')
              }}
              className="mt-4 flex flex-wrap items-center gap-4 border-t border-primary/10 pt-4"
            >
              <div className="rounded-card bg-white p-2">
                <QRCodeSVG value={totpEnroll.otpauthUrl} size={112} />
              </div>
              <div className="space-y-2 text-xs">
                <p className="font-mono font-semibold text-primary">{totpEnroll.secret}</p>
                <div className="flex gap-2">
                  <input
                    type="text"
                    required
                    value={totpCode}
                    onChange={(e) => setTotpCode(e.target.value)}
                    placeholder="6-digit code"
                    className="h-9 rounded-card border border-primary/15 bg-background px-3 font-mono text-xs"
                  />
                  <Button type="submit" size="sm">Verify &amp; Activate</Button>
                </div>
              </div>
            </form>
          )}
        </section>
      )}

      {isSuper && (
        <div className="grid gap-6 lg:grid-cols-[0.85fr_1.15fr] lg:items-start">
          <form onSubmit={(e) => void handleCreateAdmin(e)} className="space-y-3 rounded-panel border border-primary/10 bg-surface p-5">
            <h2 className="text-base font-semibold text-primary">Add or Update Admin Operator</h2>
            <input
              type="text"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Full name (optional)"
              className="h-9 w-full rounded-card border border-primary/15 bg-background px-3 text-xs"
            />
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="Email (optional if wallet provided)"
              className="h-9 w-full rounded-card border border-primary/15 bg-background px-3 text-xs"
            />
            <input
              type="password"
              minLength={10}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Initial password (min 10 chars, optional for wallet invite)"
              className="h-9 w-full rounded-card border border-primary/15 bg-background px-3 text-xs"
            />
            <input
              type="text"
              value={walletAddress}
              onChange={(e) => setWalletAddress(e.target.value)}
              placeholder="Solana wallet address (optional)"
              className="h-9 w-full rounded-card border border-primary/15 bg-background px-3 font-mono text-xs"
            />
            <select
              value={role}
              onChange={(e) => setRole(e.target.value as AdminRole)}
              className="h-9 w-full rounded-card border border-primary/15 bg-background px-3 text-xs font-medium"
            >
              <option value="readonly">readonly</option>
              <option value="support">support</option>
              <option value="ops_admin">ops_admin</option>
              <option value="super_admin">super_admin</option>
            </select>
            <Button type="submit" size="sm" loading={busy === 'create'} leftIcon={<UserPlus size={14} />}>
              Save Operator
            </Button>
          </form>

          <section className="rounded-panel border border-primary/10 bg-surface">
            <div className="border-b border-primary/10 px-5 py-3.5">
              <h2 className="text-sm font-semibold text-primary">Admin Operators ({team.length})</h2>
            </div>
            <ul className="divide-y divide-primary/5">
              {team.map((a) => (
                <li key={a.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3 text-xs">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-foreground">{a.email ?? truncateAddress(a.walletAddress || a.id, 6)}</span>
                      <span className="rounded-pill bg-primary/10 px-2 py-0.5 font-mono text-[11px] font-semibold text-primary">
                        {a.role}
                      </span>
                      {a.totpEnabled && (
                        <span className="inline-flex items-center gap-1 rounded-pill bg-emerald-100 px-2 py-0.5 text-[10px] font-semibold text-emerald-800">
                          <CheckCircle size={11} weight="fill" /> 2FA
                        </span>
                      )}
                      {!a.isActive && (
                        <span className="rounded-pill bg-red-100 px-2 py-0.5 text-[10px] font-semibold text-red-700">Disabled</span>
                      )}
                    </div>
                    {a.walletAddress && (
                      <p className="mt-0.5 font-mono text-[11px] text-foreground/55">Wallet: {a.walletAddress}</p>
                    )}
                  </div>
                  {a.id !== currentAdmin?.id && (
                    <div className="flex items-center gap-2">
                      <select
                        value={a.role}
                        onChange={async (e) => {
                          await updateTeamAdmin(a.id, { role: e.target.value as AdminRole })
                          await load()
                        }}
                        className="h-8 rounded-card border border-primary/15 bg-background px-2 text-xs"
                      >
                        <option value="readonly">readonly</option>
                        <option value="support">support</option>
                        <option value="ops_admin">ops_admin</option>
                        <option value="super_admin">super_admin</option>
                      </select>
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={async () => {
                          await updateTeamAdmin(a.id, { isActive: !a.isActive })
                          await load()
                        }}
                      >
                        {a.isActive ? 'Disable' : 'Enable'}
                      </Button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}

      {isSuper && (
        <section className="overflow-hidden rounded-panel border border-primary/10 bg-surface">
          <div className="border-b border-primary/10 px-5 py-3.5">
            <h2 className="text-sm font-semibold text-primary">Admin Sessions ({sessions.length})</h2>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[680px] text-left text-xs">
              <thead className="border-b border-primary/10 bg-primary/[0.03] uppercase text-foreground/55">
                <tr>
                  <th className="px-4 py-2">Admin</th>
                  <th className="px-4 py-2">Auth</th>
                  <th className="px-4 py-2">IP</th>
                  <th className="px-4 py-2">Status</th>
                  <th className="px-4 py-2 text-right">Revoke</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-primary/5">
                {sessions.map((s) => (
                  <tr key={s.id}>
                    <td className="px-4 py-2 font-mono">{s.adminEmail ?? s.adminWallet ?? s.adminUserId}</td>
                    <td className="px-4 py-2">{s.authMethod}{s.setupOnly ? ' (setup)' : ''}</td>
                    <td className="px-4 py-2 font-mono">{s.ipAddress ?? '—'}</td>
                    <td className="px-4 py-2">{s.revokedAt ? `Revoked ${formatDateTime(s.revokedAt)}` : 'Active'}</td>
                    <td className="px-4 py-2 text-right">
                      {!s.revokedAt && (
                        <Button
                          size="sm"
                          variant="secondary"
                          leftIcon={<Trash size={12} />}
                          onClick={async () => {
                            await revokeAdminSession(s.id)
                            await load()
                          }}
                        >
                          Revoke
                        </Button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="overflow-hidden rounded-panel border border-primary/10 bg-surface">
        <div className="border-b border-primary/10 px-5 py-3.5">
          <h2 className="text-sm font-semibold text-primary">Global Admin Audit Log ({audits.length})</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] text-left text-xs">
            <thead className="border-b border-primary/10 bg-primary/[0.03] uppercase text-foreground/55">
              <tr>
                <th className="px-4 py-2">Time</th>
                <th className="px-4 py-2">Operator</th>
                <th className="px-4 py-2">Action</th>
                <th className="px-4 py-2">Resource</th>
                <th className="px-4 py-2">Reason / Request ID</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-primary/5">
              {audits.map((a) => (
                <tr key={a.id}>
                  <td className="px-4 py-2">{formatDateTime(a.createdAt)}</td>
                  <td className="px-4 py-2 font-mono">{a.adminEmail ?? '—'} ({a.adminRole ?? '—'})</td>
                  <td className="px-4 py-2 font-mono font-semibold text-primary">{a.action}</td>
                  <td className="px-4 py-2 font-mono">{a.resourceType}:{a.resourceId ? truncateAddress(a.resourceId, 5) : '—'}</td>
                  <td className="px-4 py-2 text-foreground/65">
                    {a.reason ?? '—'} {a.requestId ? `· req:${a.requestId.slice(0, 8)}` : ''}
                  </td>
                </tr>
              ))}
              {audits.length === 0 && (
                <tr><td colSpan={5} className="px-4 py-6 text-center text-foreground/50">No audit entries recorded.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
