import { AlertTriangle, Bot, CheckCircle2, FileUp, RotateCcw, Trash2 } from 'lucide-react'
import { useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { Lines } from '../components/charts'
import { Badge, Button, ConfidenceBadge, DemoBadge, ErrorState, FindingList, KindTag, Loading, Modal, PageHeader, Panel, RefChip, Select, StatusBadge, Tabs, Triad } from '../components/ui'
import { api } from '../lib/api'
import { label, when } from '../lib/format'
import { useApi } from '../lib/hooks'
import { RestrictedPanel } from '../components/Restricted'
import { Custody, Indicators, ReporterRequests } from './IncidentExtras'
import { useApp } from '../lib/store'
import { DnaCard } from './DnaPage'

export default function IncidentDetail() {
  const { id } = useParams()
  const { data: i, error, loading, reload, restricted } = useApi<any>(`/incidents/${id}`, [id])
  const { bump, toast, setAssistantOpen } = useApp()
  const [tab, setTab] = useState('assessment')
  const [del, setDel] = useState(false)
  const [confirmId, setConfirmId] = useState('')
  const [delBusy, setDelBusy] = useState(false)
  const [busy, setBusy] = useState(false)
  const [closing, setClosing] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)
  const nav = useNavigate()
  if (loading && !i) return <Loading rows={6} />
  if (restricted) return <RestrictedPanel info={restricted} />
  if (error) return <ErrorState error={error} retry={reload} />
  const ep = i.epistemic
  const c = i.classification
  const addEvidence = async (files: FileList | null) => {
    if (!files?.length) return
    setBusy(true)
    const fd = new FormData()
    Array.from(files).forEach((f) => fd.append('files', f))
    try {
      const r = await api.form(`/incidents/${i.id}/evidence`, fd)
      toast(`Evidence added. Confidence ${label(r.before.confidence)} → ${label(r.after.confidence)}; completeness ${label(r.before.completeness)} → ${label(r.after.completeness)}.`, 'ok')
      bump()
    } catch (e: any) { toast(e.message, 'error') } finally { setBusy(false) }
  }
  const setStatus = async (s: string) => {
    setClosing(true)
    try {
      await api.patch(`/incidents/${i.id}`, { status: s })
      toast(s === 'closed' ? `${i.id} closed` : `${i.id} marked ${label(s)}`, 'ok')
      bump()
    } catch (e: any) { toast(e.message, 'error') } finally { setClosing(false) }
  }
  const hist = (i.confidence_history || []).map((h: any) => ({ at: when(h.at), score: Math.round(h.score * 100) }))
  return (
    <>
      <PageHeader title={`${i.id} · ${i.title}`} demo={i.is_synthetic} crumbs={[{ label: 'Investigation Lab', to: `/lab?inv=${i.investigation_id}` }, { label: i.investigation_id, to: `/lab?inv=${i.investigation_id}` }, { label: i.id }]}
        purpose={i.summary}
        actions={<>
          <Button variant="ai" icon={<Bot size={14} />} onClick={() => setAssistantOpen(true)}>Ask about {i.id}</Button>
          {i.writable && <><Button icon={<FileUp size={14} />} busy={busy} onClick={() => fileRef.current?.click()}>Add evidence</Button>
          <input ref={fileRef} type="file" multiple hidden accept=".png,.jpg,.jpeg,.gif,.webp,.pdf,.eml,.txt" onChange={(e) => addEvidence(e.target.files)} />
          <Select className="w-36" value={i.status} onChange={setStatus} options={['analyzed', 'under_review', 'closed'].map((s) => ({ value: s, label: label(s) }))} />
          {i.status !== 'closed' ? (
            <Button variant="subtle" busy={closing} icon={<CheckCircle2 size={14} />} onClick={() => setStatus('closed')}>Close incident</Button>
          ) : (
            <Button variant="subtle" busy={closing} icon={<RotateCcw size={14} />} onClick={() => setStatus('analyzed')}>Reopen</Button>
          )}
          <Button variant="danger" icon={<Trash2 size={14} />} onClick={() => { setConfirmId(''); setDel(true) }}>Delete</Button></>}
          {!i.writable && <Badge tone="amber">read-only access</Badge>}
        </>} />
      <Triad severity={i.severity} confidence={i.confidence_level} completeness={i.completeness_level} explain={{ severity: i.analysis.severity?.drivers?.[0], confidence: c?.conclusion, completeness: `${Math.round(i.completeness_score * 100)}% of applicable checks performed` }} />
      <div className="mt-3 text-[12.5px] text-muted flex flex-wrap items-center gap-2"><span className="label">Reporter</span>
        {i.reporter ? <span>{i.reporter.name}</span> : <span>Anonymous report (no account)</span>}
        <Badge tone={i.consent === 'contact_ok' ? 'green' : 'gray'}>{label(i.consent || 'anonymous')}</Badge>
        {i.reporter?.contactable ? <span className="text-ok">Can be asked for more evidence</span> : <span className="text-faint">Cannot be contacted</span>}</div>
      <div className="mt-4">
        <Tabs value={tab} onChange={setTab} tabs={[{ id: 'requests', label: 'Requests to reporter' }, { id: 'custody', label: 'Chain of custody' }, { id: 'indicators', label: `Indicators (${i.indicators.length})` }, { id: 'assessment', label: 'Evidence-first assessment' }, { id: 'evidence', label: `Evidence (${i.evidence.length})` }, { id: 'dna', label: 'Incident DNA' }, { id: 'links', label: `Relationships (${i.relationships.length})` }, { id: 'measures', label: 'Uncertainty detail' }]} />
      </div>
      {tab === 'assessment' && (
        <div className="grid lg:grid-cols-2 gap-4">
          <Panel title="1 · Observed evidence" subtitle="Facts read directly from the evidence"><FindingList items={ep.observed} showKind={false} /></Panel>
          <Panel title="2 · Derived observations" subtitle="Computed from observed facts by deterministic rules"><FindingList items={ep.derived} showKind={false} /></Panel>
          <Panel title="3 · Interpretations" tone="ai" subtitle={i.analysis.ai_status?.configured ? 'Rule-based and AI interpretations (AI items marked)' : 'Rule-based interpretation. AI interpretation unavailable (no provider configured).'}><FindingList items={ep.interpretations} showKind={false} /></Panel>
          <Panel title="4 · Possible hypotheses"><FindingList items={ep.hypotheses} showKind={false} /></Panel>
          <Panel title="5 · Unknown information"><FindingList items={ep.unknowns} showKind={false} empty="No unknown attributes recorded." /></Panel>
          <Panel title="6 · Contradicting evidence" tone="warn"><FindingList items={ep.contradicting} showKind={false} empty="No contradicting evidence recorded — which does not make the assessment correct." /></Panel>
          <Panel title="7 · Confidence" subtitle={ep.confidence.note}>
            <div className="flex items-center gap-2 mb-2"><span className="label">Before self-challenge</span><ConfidenceBadge level={ep.confidence.initial_level || 'very_low'} prefix={false} /><span className="text-faint">→</span><span className="label">After</span><ConfidenceBadge level={ep.confidence.level} prefix={false} /></div>
            <div className="flex flex-wrap gap-1.5">{Object.entries(ep.confidence.factors || {}).map(([k, v]: any) => <Badge key={k}>{label(k)}: {String(v)}</Badge>)}</div>
            <p className="text-[12.5px] mt-2">{c?.conclusion}</p>
          </Panel>
          <Panel title="8 · Recommended human verification"><FindingList items={ep.verification} showKind={false} empty="No open evidence gaps." />
            <div className="label mt-3 mb-1">Recommended safe actions</div><ul className="list-disc pl-4 text-[12.5px] space-y-1">{i.analysis.recommended_actions?.map((a: string) => <li key={a}>{a}</li>)}</ul></Panel>
        </div>
      )}
      {tab === 'evidence' && (
        <div className="space-y-3">
          {i.evidence.map((e: any) => (
            <Panel key={e.id} title={<span className="flex items-center gap-2"><span className="mono">{e.id}</span><Badge tone="cyan">{e.kind}</Badge>{e.filename}</span>} subtitle={`SHA-256 ${e.sha256.slice(0, 24)}… · ${(e.size / 1024).toFixed(1)} KB · ${when(e.created_at)}`}>
              <div className="grid md:grid-cols-[1fr_280px] gap-4">
                <pre className="text-[12px] font-mono whitespace-pre-wrap bg-surface border border-line rounded p-3 max-h-80 overflow-auto">{e.extracted_text || '(no text)'}</pre>
                <div className="space-y-2">
                  {e.has_file && e.mime === 'image/png' && <img src={`/api/evidence/${e.id}/file`} alt={`Evidence ${e.id}`} className="rounded border border-line max-h-64 object-contain bg-surface w-full" />}
                  {e.has_file && e.mime !== 'image/png' && <a className="link text-[12.5px]" href={`/api/evidence/${e.id}/file`}>Download original (never opened by OMNIS)</a>}
                  <div className="text-[12px] text-muted space-y-0.5">{Object.entries(e.meta).filter(([k, v]) => typeof v !== 'object' || v === null).slice(0, 10).map(([k, v]) => <div key={k}><span className="label mr-1">{label(k)}</span>{String(v)}</div>)}</div>
                </div>
              </div>
            </Panel>
          ))}
          <Panel title="Privacy record" subtitle={`${i.privacy?.detected || 0} personal items detected · ${i.privacy?.masked || 0} masked · ${i.privacy?.preserved_hashes || 0} kept as salted hashes`}>
            <div className="flex flex-wrap gap-1.5">{(i.privacy?.items || []).map((p: any) => <Badge key={p.id} tone={p.mask ? 'green' : 'amber'}>{label(p.type)}: {p.mask ? p.masked : 'kept by submitter'}</Badge>)}</div>
          </Panel>
        </div>
      )}
      {tab === 'dna' && <DnaCard d={i.dna} />}
      {tab === 'requests' && <ReporterRequests inc={i} />}
      {tab === 'custody' && <Custody incId={i.id} />}
      {tab === 'indicators' && <Indicators inc={i} onChange={reload} />}
      {tab === 'links' && (
        <Panel title="Relationships with other incidents" subtitle="Each link shows why it exists, what weakens it and how it was challenged" actions={<Link to={`/graph?focus=${i.id}`} className="link text-[12px]">Focus in graph</Link>}>
          {!i.relationships.length ? <p className="text-muted text-[12.5px]">No relationships. This incident is isolated in the graph — that is a finding, not an error.</p> : i.relationships.map((r: any) => (
            <div key={r.id} className="panel-raised p-3 mb-2">
              <div className="flex flex-wrap items-center gap-2"><Link to={`/graph?rel=${r.id}`} className="mono link">{r.id}</Link><span>{r.source_id} ↔ {r.target_id}</span><Badge tone={r.nature === 'observed' ? 'green' : 'blue'}>{r.nature}</Badge><ConfidenceBadge level={r.confidence_level} /><StatusBadge status={r.verification_status} />
                <Link className="ml-auto link text-[12px]" to={`/coincidence?a=${r.source_id}&b=${r.target_id}`}>Coincidence check</Link></div>
              <p className="text-[12.5px] mt-1.5">{r.explanation}</p>
              {r.contradicting.length > 0 && <div className="mt-1.5"><div className="label">Against</div><FindingList items={r.contradicting} showKind={false} /></div>}
            </div>
          ))}
        </Panel>
      )}
      {tab === 'measures' && (
        <div className="grid lg:grid-cols-2 gap-4">
          <Panel title="Threat severity drivers"><ul className="list-disc pl-4 text-[12.5px] space-y-1">{i.analysis.severity?.drivers?.map((d: string) => <li key={d}>{d}</li>)}</ul><p className="text-2xs text-faint mt-2">{i.analysis.severity?.note}</p></Panel>
          <Panel title="Investigation completeness checklist">
            <ul className="space-y-1">{i.analysis.completeness?.checks?.filter((c: any) => c.applicable).map((c: any) => <li key={c.key} className="flex items-center justify-between text-[12.5px]"><span>{c.label}</span><StatusBadge status={c.status === 'done' ? 'resolved' : c.status === 'partial' ? 'under_review' : c.status === 'unavailable' ? 'not_obtainable' : 'open'} /></li>)}</ul>
          </Panel>
          <Panel title="Confidence history" subtitle="Every change is recorded with its reason" className="lg:col-span-2">
            <Lines data={hist} x="at" keys={['score']} height={160} />
            <ul className="mt-2 space-y-1">{i.confidence_history.map((h: any, k: number) => <li key={k} className="text-[12px]"><span className="mono text-faint">{when(h.at)}</span> <ConfidenceBadge level={h.level} prefix={false} /> <span className="text-muted">{h.reason}</span></li>)}</ul>
            {c && <div className="mt-3"><div className="label mb-1">Classification hypothesis {c.id}</div><ul className="space-y-1">{c.history.map((x: any, k: number) => <li key={k} className="text-[12px]"><Badge>{x.stage}</Badge> <ConfidenceBadge level={x.level} prefix={false} /> <span className="text-muted">{x.conclusion}</span></li>)}</ul><RefChip r={{ type: 'hypothesis', id: c.id, label: 'Open in Self-Challenging Engine' }} /></div>}
          </Panel>
        </div>
      )}
      <Modal open={del} onClose={() => setDel(false)} title={`Delete incident ${i.id}`}>
        <div className="space-y-4">
          <div className="flex items-start gap-3 rounded-lg border border-danger/40 bg-danger/10 p-3.5">
            <AlertTriangle className="text-danger shrink-0 mt-0.5" size={18} />
            <div className="text-[12.5px]">
              <div className="font-semibold text-ink">Permanent deletion — cannot be undone</div>
              <p className="text-muted mt-1">Consider closing the incident instead if you only want to mark it resolved while preserving its audit trail.</p>
            </div>
          </div>
          <div className="panel-raised p-3 rounded border border-line space-y-1">
            <div className="flex items-center justify-between gap-2">
              <span className="mono text-cyan text-[12px]">{i.id}</span>
              <StatusBadge status={i.status} />
            </div>
            <div className="font-medium text-[13.5px]">{i.title}</div>
            <div className="text-2xs text-faint">{i.evidence.length} evidence item(s) · {i.indicators.length} indicator(s) · {i.relationships.length} relationship(s) will be removed and the investigation re-evaluated.</div>
          </div>
          <div>
            <div className="label mb-1.5">Type <span className="mono text-danger">{i.id}</span> to confirm deletion</div>
            <input className="input mono" placeholder={i.id} value={confirmId} onChange={(e) => setConfirmId(e.target.value.trim())} />
          </div>
          <div className="flex items-center justify-end gap-2 pt-1">
            <Button variant="ghost" onClick={() => setDel(false)}>Cancel</Button>
            {i.status !== 'closed' && <Button variant="subtle" icon={<CheckCircle2 size={14} />} onClick={async () => { setDel(false); await setStatus('closed') }}>Close instead</Button>}
            <Button variant="danger" icon={<Trash2 size={14} />} busy={delBusy} disabled={confirmId !== i.id} onClick={async () => {
              setDelBusy(true)
              try {
                await api.del(`/incidents/${i.id}?confirm=${i.id}`)
                bump()
                toast(`${i.id} deleted`, 'ok')
                nav(`/lab?inv=${i.investigation_id || ''}`)
              } catch (e: any) { toast(e.message, 'error') } finally { setDelBusy(false) }
            }}>Delete permanently</Button>
          </div>
        </div>
      </Modal>
      {i.is_synthetic && <div className="mt-4"><DemoBadge text="SYNTHETIC SAMPLE INCIDENT" /></div>}
    </>
  )
}
