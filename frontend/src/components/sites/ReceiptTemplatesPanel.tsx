import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Check, DownloadSimple, Eye, Prohibit } from '@phosphor-icons/react'
import { Button } from '../ui/Button'
import {
  approveReceiptTemplate,
  createReceiptTemplate,
  downloadSiteReceiptPdf,
  getSiteReceiptDetail,
  listReceiptTemplates,
  listSiteReceipts,
  previewReceiptTemplate,
  revokeSiteReceipt,
  type ReceiptSummary,
  type ReceiptTemplate,
  type SiteCollection,
} from '../../services/siteCollections'

export function ReceiptTemplatesPanel({
  siteId,
  collections,
}: {
  siteId: string
  collections: SiteCollection[]
}) {
  const [placeholders, setPlaceholders] = useState<string[]>([])
  const [templates, setTemplates] = useState<ReceiptTemplate[]>([])
  const [receipts, setReceipts] = useState<ReceiptSummary[]>([])

  const [tplName, setTplName] = useState('Official Dues Receipt')
  const [tplCollectionId, setTplCollectionId] = useState<string>('')
  const [tplHtml, setTplHtml] = useState('')
  const [previewHtml, setPreviewHtml] = useState<string | null>(null)
  const [inspectReceipt, setInspectReceipt] = useState<ReceiptSummary | null>(null)

  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const load = useCallback(async () => {
    setError(null)
    try {
      const [tplRes, recRes] = await Promise.all([
        listReceiptTemplates(siteId),
        listSiteReceipts(siteId),
      ])
      setPlaceholders(tplRes.placeholders)
      setTemplates(tplRes.items)
      setReceipts(recRes)
      if (tplRes.default_template) {
        setTplHtml((prev) => prev || tplRes.default_template)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load templates and receipts.')
    }
  }, [siteId])

  useEffect(() => {
    void load()
  }, [load])

  async function handlePreview() {
    setBusy(true)
    setError(null)
    try {
      const res = await previewReceiptTemplate(siteId, { html_template: tplHtml })
      setPreviewHtml(res.rendered_html)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Invalid receipt template.')
    } finally {
      setBusy(false)
    }
  }

  async function handleSaveDraft(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const created = await createReceiptTemplate(siteId, {
        name: tplName.trim(),
        html_template: tplHtml,
        collection_id: tplCollectionId || null,
      })
      setNotice(`Saved draft template "${created.name}". Approve it below to activate it for future receipts.`)
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save template.')
    } finally {
      setBusy(false)
    }
  }

  async function handleApprove(templateId: string) {
    setBusy(true)
    setError(null)
    try {
      await approveReceiptTemplate(siteId, templateId)
      setNotice('Template approved and active for new receipts.')
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not approve template.')
    } finally {
      setBusy(false)
    }
  }

  async function handleRevoke(receipt: ReceiptSummary) {
    const reason = window.prompt(`Reason for revoking receipt #${receipt.receipt_number}:`, 'Duplicate or reversed payment')
    if (!reason || !reason.trim()) return
    setBusy(true)
    setError(null)
    try {
      await revokeSiteReceipt(siteId, receipt.id, reason.trim())
      setNotice(`Revoked receipt #${receipt.receipt_number}.`)
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not revoke receipt.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-8">
      <section className="rounded-panel border border-primary/10 bg-surface p-5 sm:p-6 space-y-4">
        <div>
          <h2 className="font-semibold text-primary">Customizable receipt template</h2>
          <p className="mt-1 text-xs text-foreground/55">
            Supports safe HTML tags and inline styles only. Scripts, event handlers, and external URLs are rejected; all payer fields are escaped cleanly.
          </p>
        </div>

        <form onSubmit={(e) => void handleSaveDraft(e)} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block text-xs font-medium">
              Template name
              <input
                required
                value={tplName}
                onChange={(e) => setTplName(e.target.value)}
                className="mt-1 h-9 w-full rounded-card border border-primary/15 bg-background px-3 text-sm"
              />
            </label>
            <label className="block text-xs font-medium">
              Scope (Site default or single collection)
              <select
                value={tplCollectionId}
                onChange={(e) => setTplCollectionId(e.target.value)}
                className="mt-1 h-9 w-full rounded-card border border-primary/15 bg-background px-2.5 text-sm"
              >
                <option value="">All site collections (default)</option>
                {collections.map((c) => (
                  <option key={c.id} value={c.id}>{c.name}</option>
                ))}
              </select>
            </label>
          </div>

          <div className="flex flex-wrap gap-1.5">
            {placeholders.map((ph) => (
              <button
                key={ph}
                type="button"
                onClick={() => setTplHtml((prev) => `${prev}{{${ph}}}`)}
                className="rounded-pill border border-primary/15 bg-background px-2.5 py-0.5 font-mono text-[11px] text-primary hover:bg-primary/5"
              >
                {`{{${ph}}}`}
              </button>
            ))}
          </div>

          <label className="block text-xs font-medium">
            Receipt HTML template
            <textarea
              required
              rows={9}
              value={tplHtml}
              onChange={(e) => setTplHtml(e.target.value)}
              className="mt-1 w-full rounded-card border border-primary/15 bg-background p-3 font-mono text-xs"
            />
          </label>

          <div className="flex flex-wrap gap-2">
            <Button type="button" variant="secondary" loading={busy} leftIcon={<Eye size={14} />} onClick={() => void handlePreview()}>
              Preview safely
            </Button>
            <Button type="submit" loading={busy}>
              Save draft template
            </Button>
          </div>
          {notice && <p role="status" className="text-sm text-emerald-700">{notice}</p>}
          {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
        </form>

        {previewHtml && (
          <div className="space-y-2 border-t border-primary/10 pt-4">
            <p className="text-xs font-semibold text-primary">Sandboxed receipt preview (sample data)</p>
            <iframe
              title="Receipt template preview"
              sandbox=""
              srcDoc={previewHtml}
              className="h-72 w-full rounded-card border border-primary/15 bg-white"
            />
          </div>
        )}

        {templates.length > 0 && (
          <div className="space-y-2 border-t border-primary/10 pt-4">
            <p className="text-xs font-semibold text-primary">Saved templates</p>
            <ul className="divide-y divide-primary/5 rounded-card border border-primary/10">
              {templates.map((t) => (
                <li key={t.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-xs">
                  <div>
                    <p className="font-semibold text-primary">{t.name}</p>
                    <p className="text-foreground/55">
                      Status: <strong className="uppercase">{t.status}</strong> · Updated {new Date(t.updated_at).toLocaleString()}
                    </p>
                  </div>
                  <div className="flex gap-2">
                    <Button size="sm" variant="secondary" onClick={() => setTplHtml(t.html_template)}>
                      Load
                    </Button>
                    {t.status !== 'approved' && (
                      <Button size="sm" leftIcon={<Check size={14} />} loading={busy} onClick={() => void handleApprove(t.id)}>
                        Approve & publish
                      </Button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>

      <section className="overflow-hidden rounded-panel border border-primary/10 bg-surface">
        <div className="border-b border-primary/10 p-5">
          <h2 className="font-semibold text-primary">Issued receipts</h2>
          <p className="text-xs text-foreground/55">Generated automatically after verified online checkout or explicit historical teller approval.</p>
        </div>
        {receipts.length === 0 ? (
          <p className="p-8 text-center text-xs text-foreground/55">No receipts issued yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[680px] text-left text-xs">
              <thead className="bg-primary/5 uppercase text-foreground/50">
                <tr>
                  <th className="px-4 py-3">Receipt #</th>
                  <th className="px-4 py-3">Payer</th>
                  <th className="px-4 py-3">Source</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-primary/5">
                {receipts.map((r) => (
                  <tr key={r.id}>
                    <td className="px-4 py-3 font-mono font-semibold text-primary">{r.receipt_number}</td>
                    <td className="px-4 py-3">{r.payer_name || r.payer_reference || 'Verified payer'}</td>
                    <td className="px-4 py-3">{r.source_type.replaceAll('_', ' ')}</td>
                    <td className="px-4 py-3 capitalize">{r.status}</td>
                    <td className="px-4 py-3 text-right">
                      <div className="flex justify-end gap-2">
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => void getSiteReceiptDetail(siteId, r.id).then(setInspectReceipt)}
                        >
                          View
                        </Button>
                        <Button
                          size="sm"
                          variant="secondary"
                          leftIcon={<DownloadSimple size={13} />}
                          onClick={() => void downloadSiteReceiptPdf(siteId, r.id, `${r.receipt_number}.pdf`)}
                        >
                          PDF
                        </Button>
                        {r.status !== 'revoked' && (
                          <Button
                            size="sm"
                            variant="secondary"
                            className="border-red-200 text-red-700 hover:bg-red-50"
                            leftIcon={<Prohibit size={13} />}
                            onClick={() => void handleRevoke(r)}
                          >
                            Revoke
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {inspectReceipt && (
        <div className="rounded-panel border border-primary/15 bg-surface p-5">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-primary">Receipt #{inspectReceipt.receipt_number}</h3>
            <Button size="sm" variant="secondary" onClick={() => setInspectReceipt(null)}>Close</Button>
          </div>
          <iframe
            title={`Receipt ${inspectReceipt.receipt_number}`}
            sandbox=""
            srcDoc={inspectReceipt.rendered_html || ''}
            className="mt-3 h-72 w-full rounded-card border border-primary/10 bg-white"
          />
        </div>
      )}
    </div>
  )
}
