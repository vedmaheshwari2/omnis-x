import { Archive, Download } from 'lucide-react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Badge, EmptyState, ErrorState, InvestigationPicker, Loading, Modal, PageHeader, Panel, Select } from '../components/ui'
import { label, when } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useApp } from '../lib/store'

export default function Vault() {
  const [sp, setSp] = useSearchParams()
  const { investigationId } = useApp()
  const [kind, setKind] = useState('')
  const [q, setQ] = useState('')
  const { data, error, loading, reload } = useApi<any[]>(`/evidence?investigation_id=${investigationId}&kind=${kind}`, [investigationId, kind])
  const open = sp.get('ev')
  const { data: ev } = useApi<any>(open ? `/evidence/${open}` : null, [open])
  const rows = (data || []).filter((e) => !q || `${e.id} ${e.filename} ${e.incident_id} ${e.extracted_text}`.toLowerCase().includes(q.toLowerCase()))
  return (
    <>
      <PageHeader title="Evidence Vault" question={0} purpose="Every evidence item with its SHA-256 fingerprint, extracted text and the indicators taken from it. Uploads are stored inertly: images are re-encoded without metadata; other files are never opened or executed." actions={<InvestigationPicker allowAll />} />
      <div className="panel p-3 mb-3 flex gap-2 flex-wrap"><input className="input py-1.5 w-64" placeholder="Search evidence…" value={q} onChange={(e) => setQ(e.target.value)} />
        <Select className="w-44" value={kind} onChange={setKind} options={[{ value: '', label: 'All kinds' }, ...['text', 'email', 'url', 'image', 'qr', 'pdf'].map((k) => ({ value: k, label: k }))]} /></div>
      {error && <ErrorState error={error} retry={reload} />}
      {loading && !data ? <Loading rows={6} /> : !rows.length ? <div className="panel"><EmptyState icon={<Archive size={18} />} title="No evidence" body="Submitted files and text appear here." action={<Link to="/intake" className="link">Submit evidence</Link>} /></div> : (
        <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-3">
          {rows.map((e) => (
            <button key={e.id} onClick={() => setSp({ ev: e.id })} className="panel text-left p-3 hover:border-cyan/40 transition">
              <div className="flex items-center gap-2 mb-2"><span className="mono text-cyan">{e.id}</span><Badge tone="cyan">{e.kind}</Badge><span className="mono text-faint ml-auto">{e.incident_id}</span>{e.is_synthetic && <Badge tone="amber">demo</Badge>}</div>
              {e.has_file && e.mime === 'image/png' ? <img src={`/api/evidence/${e.id}/file`} alt="" className="h-28 w-full object-cover object-top rounded border border-line mb-2" /> :
                <pre className="h-28 overflow-hidden text-[11px] text-muted font-mono whitespace-pre-wrap bg-surface rounded border border-line p-2 mb-2">{e.extracted_text}</pre>}
              <div className="text-[12px] truncate">{e.filename || e.meta?.origin}</div>
              <div className="flex flex-wrap gap-1 mt-1.5">{e.indicators.slice(0, 4).map((i: any) => <Badge key={i.id}>{label(i.type)}</Badge>)}</div>
              <div className="text-2xs text-faint mt-1.5 mono">sha256 {e.sha256.slice(0, 16)}… · {when(e.created_at)}</div>
            </button>
          ))}
        </div>
      )}
      <Modal open={!!open} onClose={() => setSp({})} title={`Evidence ${open}`} wide>
        {ev && <div className="grid md:grid-cols-[1fr_300px] gap-4">
          <div><div className="label mb-1">Extracted text (privacy-masked)</div><pre className="text-[12px] font-mono whitespace-pre-wrap bg-surface border border-line rounded p-3 max-h-[50vh] overflow-auto">{ev.extracted_text || '(none)'}</pre></div>
          <div className="space-y-3">
            {ev.has_file && ev.mime === 'image/png' && <img src={`/api/evidence/${ev.id}/file`} alt="" className="rounded border border-line w-full" />}
            {ev.has_file && <a href={`/api/evidence/${ev.id}/file`} className="link text-[12.5px] flex items-center gap-1"><Download size={13} />Download stored copy</a>}
            <div><div className="label">Incident</div><Link className="mono link" to={`/incidents/${ev.incident_id}`}>{ev.incident_id}</Link></div>
            <div><div className="label">SHA-256 (original)</div><div className="mono text-[11px] break-all">{ev.sha256}</div></div>
            <div><div className="label mb-1">Indicators from this item</div>{ev.indicators.map((i: any) => <div key={i.id} className="text-[12px]"><Badge>{label(i.type)}</Badge> <span className="mono">{i.value}</span></div>)}</div>
            <div><div className="label mb-1">Metadata</div>{Object.entries(ev.meta).map(([k, v]: any) => <div key={k} className="text-[11.5px] text-muted"><span className="label mr-1">{label(k)}</span>{typeof v === 'object' ? JSON.stringify(v) : String(v)}</div>)}</div>
          </div>
        </div>}
      </Modal>
    </>
  )
}
