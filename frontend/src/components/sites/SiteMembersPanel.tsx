import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Trash, UserPlus } from '@phosphor-icons/react'
import { Button } from '../ui/Button'
import {
  inviteSiteMember,
  listSiteMembers,
  removeSiteMember,
  type SiteMember,
} from '../../services/siteCollections'

export function SiteMembersPanel({
  siteId,
  isOwner,
}: {
  siteId: string
  isOwner: boolean
}) {
  const [members, setMembers] = useState<SiteMember[]>([])
  const [identifier, setIdentifier] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const load = useCallback(async () => {
    setError(null)
    try {
      setMembers(await listSiteMembers(siteId))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load site administrators.')
    }
  }, [siteId])

  useEffect(() => {
    void load()
  }, [load])

  async function handleInvite(e: FormEvent) {
    e.preventDefault()
    if (!identifier.trim()) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      await inviteSiteMember(siteId, identifier.trim())
      setIdentifier('')
      setNotice('Site admin invited for this site.')
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not invite site admin.')
    } finally {
      setBusy(false)
    }
  }

  async function handleRemove(m: SiteMember) {
    if (!m.id) return
    if (!window.confirm(`Remove ${m.email || m.address} as a site admin for this site?`)) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      await removeSiteMember(siteId, m.id)
      setNotice('Removed site admin access.')
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not remove site admin.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="rounded-panel border border-primary/10 bg-surface p-5 sm:p-6 space-y-5">
      <div>
        <h2 className="font-semibold text-primary">Site administrators</h2>
        <p className="mt-1 text-xs text-foreground/55">
          Delegated site admins can manage this site’s content, collections, receipt templates, tellers, and reports, without access to your other sites or FossaPay wallet setup.
        </p>
      </div>

      {isOwner ? (
        <form onSubmit={(e) => void handleInvite(e)} className="flex flex-wrap items-end gap-3">
          <label className="min-w-64 flex-1 text-xs font-medium">
            User email or Solana wallet address
            <input
              required
              value={identifier}
              onChange={(e) => setIdentifier(e.target.value)}
              placeholder="treasurer@doccosa.org or wallet address"
              className="mt-1 h-10 w-full rounded-card border border-primary/15 bg-background px-3 text-sm"
            />
          </label>
          <Button type="submit" loading={busy} leftIcon={<UserPlus size={15} />}>
            Add site admin
          </Button>
        </form>
      ) : (
        <p className="rounded-card bg-primary/5 px-3 py-2 text-xs text-foreground/65">
          Only the site owner can invite or remove site administrators.
        </p>
      )}

      {notice && <p role="status" className="text-xs text-emerald-700">{notice}</p>}
      {error && <p role="alert" className="text-xs text-red-700">{error}</p>}

      <ul className="divide-y divide-primary/5 rounded-card border border-primary/10">
        {members.map((m) => (
          <li key={`${m.user_id}-${m.role}`} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-xs">
            <div className="min-w-0">
              <p className="font-medium text-primary">{m.email || m.address}</p>
              {m.email && <p className="font-mono text-[11px] text-foreground/55">{m.address}</p>}
            </div>
            <div className="flex items-center gap-3">
              <span className="rounded-pill bg-primary/10 px-2.5 py-0.5 text-[11px] font-semibold uppercase text-primary">
                {m.role.replace('_', ' ')}
              </span>
              {isOwner && m.role !== 'owner' && m.id && (
                <Button
                  size="sm"
                  variant="secondary"
                  loading={busy}
                  className="border-red-200 text-red-700 hover:bg-red-50"
                  leftIcon={<Trash size={13} />}
                  onClick={() => void handleRemove(m)}
                >
                  Remove
                </Button>
              )}
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}
