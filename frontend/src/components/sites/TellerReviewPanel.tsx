import { useCallback, useEffect, useState } from 'react'
import { CheckCircle, Eye, FileMagnifyingGlass, Warning } from '@phosphor-icons/react'
import { Button } from '../ui/Button'
import {
  fetchHistoricalTellerEvidenceBlob,
  getHistoricalTellerDetail,
  listHistoricalTellers,
  reviewHistoricalTeller,
  type HistoricalTellerItem,
  type SiteCollection,
} from '../../services/siteCollections'

function formatNgn(amount: number | null) {
  if (amount == null) return '—'
  return new Intl.NumberFormat('en-NG', {
    style: 'currency',
    currency: 'NGN',
    maximumFractionDigits: 0,
  }).format(amount)
}

export function TellerReviewPanel({
  siteId,
  collections,
}: {
  siteId: string
  collections: SiteCollection[]
}) {
  const [items, setItems] = useState<HistoricalTellerItem[]>([])
  const [statusFilter, setStatusFilter] = useState('all')
  const [selected, setSelected] = useState<HistoricalTellerItem | null>(null)
  const [evidenceUrl, setEvidenceUrl] = useState<string | null>(null)
  const [evidenceMime, setEvidenceMime] = useState<string>('')
  const [evidenceLoading, setEvidenceLoading] = useState(false)

  const [reason, setReason] = useState('')
  const [correctedAmount, setCorrectedAmount] = useState('')
  const [correctedRef, setCorrectedRef] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const collectionMap = new Map(collections.map((c) => [c.id, c.name]))

  const load = useCallback(async () => {
    setError(null)
    try {
      setItems(await listHistoricalTellers(siteId, statusFilter))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load historical teller queue.')
    }
  }, [siteId, statusFilter])

  useEffect(() => {
    void load()
  }, [load])

  useEffect(() => {
    return () => {
      if (evidenceUrl) URL.revokeObjectURL(evidenceUrl)
    }
  }, [evidenceUrl])

  async function inspectItem(id: string, preserveNotice = false) {
    setError(null)
    if (!preserveNotice) setNotice(null)
    if (evidenceUrl) {
      URL.revokeObjectURL(evidenceUrl)
      setEvidenceUrl(null)
    }
    try {
      const detail = await getHistoricalTellerDetail(siteId, id)
      setSelected(detail)
      setCorrectedAmount(detail.claimed_amount_ngn ? String(detail.claimed_amount_ngn) : '')
      setCorrectedRef(detail.payer_reference || '')
      setReason('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load teller details.')
    }
  }

  async function loadPrivateEvidence(tellerId: string) {
    setEvidenceLoading(true)
    setError(null)
    try {
      const blob = await fetchHistoricalTellerEvidenceBlob(siteId, tellerId)
      if (evidenceUrl) URL.revokeObjectURL(evidenceUrl)
      setEvidenceMime(blob.type)
      setEvidenceUrl(URL.createObjectURL(blob))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load private teller file.')
    } finally {
      setEvidenceLoading(false)
    }
  }

  async function submitDecision(decision: 'approve' | 'reject' | 'request_resubmission') {
    if (!selected) return
    if (decision !== 'approve' && !reason.trim()) {
      setError('Enter a clear reason before rejecting or requesting resubmission.')
      return
    }
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const correctedFields: Record<string, unknown> = {}
      if (correctedAmount.trim() && Number(correctedAmount) >= 1) {
        correctedFields.claimed_amount_ngn = Number(correctedAmount)
      }
      if (correctedRef.trim()) {
        correctedFields.claimed_reference = correctedRef.trim()
      }
      const res = await reviewHistoricalTeller(siteId, selected.id, {
        decision,
        ...(reason.trim() ? { reason: reason.trim() } : {}),
        ...(Object.keys(correctedFields).length ? { corrected_fields: correctedFields } : {}),
      })
      setNotice(
        decision === 'approve'
          ? `Approved teller and issued receipt.${res.receipt_id ? ` Receipt ID: ${res.receipt_id}` : ''}`
          : `Updated teller status to ${res.teller.status.replaceAll('_', ' ')}.`,
      )
      await load()
      await inspectItem(selected.id, true)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not apply review decision.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="grid gap-6 xl:grid-cols-[0.95fr_1.05fr] xl:items-start">
      <section className="rounded-panel border border-primary/10 bg-surface">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-primary/10 p-4">
          <div>
            <h2 className="font-semibold text-primary">Historical teller review queue</h2>
            <p className="text-xs text-foreground/55">
              OCR results are advisory only; a human reviewer approves or rejects each backfill submission.
            </p>
          </div>
          <select
            aria-label="Filter tellers by status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="h-9 rounded-card border border-primary/15 bg-background px-2.5 text-xs"
          >
            <option value="all">All statuses</option>
            <option value="pending_review">Pending review</option>
            <option value="submitted">Submitted</option>
            <option value="processing">Processing</option>
            <option value="receipt_issued">Receipt issued</option>
            <option value="resubmission_required">Resubmission required</option>
            <option value="rejected">Rejected</option>
          </select>
        </div>

        {items.length === 0 ? (
          <p className="px-6 py-10 text-center text-xs text-foreground/55">
            No historical teller submissions found for this filter.
          </p>
        ) : (
          <ul className="divide-y divide-primary/5">
            {items.map((item) => (
              <li key={item.id}>
                <button
                  type="button"
                  onClick={() => void inspectItem(item.id)}
                  className={`flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors ${
                    selected?.id === item.id ? 'bg-primary/[0.07]' : 'hover:bg-primary/[0.03]'
                  }`}
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold text-primary">
                      {item.payer_name || item.payer_email || 'Unknown payer'}
                    </p>
                    <p className="truncate text-xs text-foreground/55">
                      {collectionMap.get(item.collection_id) || 'Collection'} · Status: {item.status.replaceAll('_', ' ')}
                    </p>
                    {item.duplicate_flags.length > 0 && (
                      <p className="mt-0.5 text-[11px] font-medium text-amber-700">
                        {item.duplicate_flags.length} screening flag(s)
                      </p>
                    )}
                  </div>
                  <div className="text-right">
                    <p className="font-mono text-sm font-semibold text-primary">
                      {formatNgn(item.claimed_amount_ngn)}
                    </p>
                    <p className="text-[11px] text-foreground/45">
                      OCR: {item.ocr_status}
                    </p>
                  </div>
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <aside className="rounded-panel border border-primary/10 bg-surface p-5 sm:p-6">
        {!selected ? (
          <div className="py-12 text-center">
            <FileMagnifyingGlass size={32} className="mx-auto text-primary/60" />
            <h3 className="mt-3 text-sm font-semibold text-primary">Select a historical teller</h3>
            <p className="mt-1 text-xs text-foreground/55">
              Review advisory OCR extractions, duplicate screening alerts, and private evidence before issuing a receipt.
            </p>
          </div>
        ) : (
          <div className="space-y-4 text-xs">
            <div className="flex flex-wrap items-start justify-between gap-2 border-b border-primary/10 pb-3">
              <div>
                <h3 className="text-base font-semibold text-primary">
                  {selected.payer_name || selected.payer_email || selected.id}
                </h3>
                <p className="text-foreground/60">
                  Status: <strong className="uppercase">{selected.status.replaceAll('_', ' ')}</strong> ·{' '}
                  Claimed {formatNgn(selected.claimed_amount_ngn)}
                </p>
              </div>
              {selected.asset_available ? (
                <Button
                  size="sm"
                  variant="secondary"
                  loading={evidenceLoading}
                  leftIcon={<Eye size={14} />}
                  onClick={() => void loadPrivateEvidence(selected.id)}
                >
                  View private evidence
                </Button>
              ) : (
                <span className="rounded-pill bg-foreground/10 px-2.5 py-1 text-[11px] text-foreground/60">
                  Evidence cleaned up after retention
                </span>
              )}
            </div>

            {evidenceUrl && (
              <div className="rounded-card border border-primary/15 bg-background p-2">
                {evidenceMime === 'application/pdf' ? (
                  <iframe title="Teller PDF evidence" src={evidenceUrl} className="h-72 w-full rounded" />
                ) : (
                  <img src={evidenceUrl} alt="Uploaded bank teller evidence" className="max-h-72 w-full rounded object-contain" />
                )}
              </div>
            )}

            {selected.duplicate_flags.length > 0 && (
              <div className="space-y-1.5 rounded-card border border-amber-200 bg-amber-50 p-3 text-amber-900">
                <p className="flex items-center gap-1.5 font-semibold">
                  <Warning size={14} weight="fill" /> Duplicate & screening alerts
                </p>
                {selected.duplicate_flags.map((flag, i) => (
                  <p key={`${flag.code}-${i}`}>• [{flag.code}] {flag.message}</p>
                ))}
              </div>
            )}

            <div className="rounded-card border border-primary/10 bg-background p-3 space-y-1.5">
              <p className="font-semibold text-primary">Advisory OCR output ({selected.ocr_status})</p>
              {selected.ocr_confidence != null && <p>Mean confidence: {selected.ocr_confidence}%</p>}
              {selected.ocr_extracted ? (
                <div className="grid gap-1 sm:grid-cols-2">
                  <p>Bank: {selected.ocr_extracted.primary_bank || '—'}</p>
                  <p>Amount: {selected.ocr_extracted.primary_amount || '—'}</p>
                  <p>Date: {selected.ocr_extracted.primary_date || '—'}</p>
                  <p>Ref: {selected.ocr_extracted.primary_reference || '—'}</p>
                </div>
              ) : (
                <p className="text-foreground/55">{selected.ocr_error || 'No extracted fields available.'}</p>
              )}
            </div>

            {selected.status !== 'receipt_issued' && selected.status !== 'rejected' && (
              <div className="space-y-3 border-t border-primary/10 pt-3">
                <p className="font-semibold text-primary">Human reviewer decision & corrections</p>
                <div className="grid gap-2 sm:grid-cols-2">
                  <label className="block">
                    Verified amount (NGN)
                    <input
                      type="number"
                      value={correctedAmount}
                      onChange={(e) => setCorrectedAmount(e.target.value)}
                      className="mt-1 h-9 w-full rounded-card border border-primary/15 bg-background px-2.5"
                    />
                  </label>
                  <label className="block">
                    Verified teller ref / ID
                    <input
                      value={correctedRef}
                      onChange={(e) => setCorrectedRef(e.target.value)}
                      className="mt-1 h-9 w-full rounded-card border border-primary/15 bg-background px-2.5"
                    />
                  </label>
                </div>
                <label className="block">
                  Reviewer reason / note (required for reject or resubmission)
                  <input
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    placeholder="e.g. Verified against 2024 bank statement"
                    className="mt-1 h-9 w-full rounded-card border border-primary/15 bg-background px-2.5"
                  />
                </label>
                <div className="flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    loading={busy}
                    leftIcon={<CheckCircle size={14} />}
                    onClick={() => void submitDecision('approve')}
                  >
                    Approve & issue receipt
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    loading={busy}
                    onClick={() => void submitDecision('request_resubmission')}
                  >
                    Request resubmission
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    loading={busy}
                    className="border-red-200 text-red-700 hover:bg-red-50"
                    onClick={() => void submitDecision('reject')}
                  >
                    Reject
                  </Button>
                </div>
              </div>
            )}

            {notice && <p role="status" className="text-emerald-700">{notice}</p>}
            {error && <p role="alert" className="text-red-700">{error}</p>}
          </div>
        )}
      </aside>
    </div>
  )
}
