import { ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Bars, Lines } from '../components/charts'
import { Badge, Button, ErrorState, Field, Loading, Modal, PageHeader, Panel, Select, Stat, StatusBadge, Tabs } from '../components/ui'
import { api } from '../lib/api'
import { label, when } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useApp } from '../lib/store'

export default function Community() {
  const [tab, setTab] = useState('dashboard')
  return (
    <>
      <PageHeader title="Community Intelligence" purpose="Privacy-preserving community reporting. Reporter identity is never stored or shown; personal details are masked before storage and only analytical indicators are shared." />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: 'dashboard', label: 'Aggregated patterns' }, { id: 'report', label: 'Submit a report' }, { id: 'moderate', label: 'Moderation' }, { id: 'delete', label: 'Delete my report' }]} />
      {tab === 'dashboard' && <Dashboard />}
      {tab === 'report' && <Submit />}
      {tab === 'moderate' && <Moderate />}
      {tab === 'delete' && <DeleteMine />}
    </>
  )
}

function Dashboard() {
  const { data, error, loading, reload } = useApi<any>('/community/aggregate')
  if (loading && !data) return <Loading rows={4} />
  if (error) return <ErrorState error={error} retry={reload} />
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3"><Stat label="Reports" value={data.total} /><Stat label="Approved" value={data.approved} tone="green" /><Stat label="Pending review" value={data.pending} tone="amber" /><Stat label="Duplicates detected" value={data.duplicates} /></div>
      <div className="panel p-3 text-[12.5px] flex items-center gap-2"><ShieldCheck size={15} className="text-ok" />{data.privacy_note} {data.suppressed_indicators > 0 && <span className="text-faint">{data.suppressed_indicators} indicator(s) seen in fewer reports are withheld.</span>}</div>
      <div className="grid lg:grid-cols-3 gap-4">
        <Panel title="Reports over time"><Lines data={data.by_day.map(([d, n]: any) => ({ day: d.slice(5), reports: n }))} x="day" keys={['reports']} height={170} /></Panel>
        <Panel title="By category"><Bars data={data.by_category.map(([k, v]: any) => ({ name: label(k), value: v }))} height={170} horizontal /></Panel>
        <Panel title="By claimed organisation"><Bars data={data.by_org.map(([k, v]: any) => ({ name: k, value: v }))} height={170} horizontal color="amber" /></Panel>
      </div>
      <Panel title="Indicators shared by multiple independent reports">
        {!data.shared_indicators.length ? <p className="text-muted text-[12.5px]">No indicator yet meets the k-anonymity threshold of {data.k_threshold} approved reports.</p> : (
          <table className="w-full text-[12.5px]"><thead><tr>{['Type', 'Indicator', 'Reports', 'Matches incident'].map((h) => <th key={h} className="label text-left py-1">{h}</th>)}</tr></thead>
            <tbody>{data.shared_indicators.map((i: any) => <tr key={i.value} className="border-t border-line/50"><td className="py-1.5"><Badge>{label(i.type)}</Badge></td><td className="mono">{i.value}</td><td className="mono">{i.reports}</td><td>{i.matches_incident ? <Link className="mono link" to={`/incidents/${i.matches_incident}`}>{i.matches_incident}</Link> : '—'}</td></tr>)}</tbody></table>
        )}
      </Panel>
    </div>
  )
}

function Submit() {
  const { toast, bump } = useApp()
  const [f, setF] = useState<any>({ text: '', mode: 'anonymous', pseudonym: '', category: 'phishing', claimed_org: '', retention_days: 90 })
  const [prev, setPrev] = useState<any>(null)
  const [decisions, setDecisions] = useState<Record<string, boolean>>({})
  const [done, setDone] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const preview = async () => { setBusy(true); try { const p = await api.post('/community/preview', f); setPrev(p); const d: any = {}; p.detections.forEach((x: any) => (d[x.id] = true)); setDecisions(d) } catch (e: any) { toast(e.message, 'error') } finally { setBusy(false) } }
  const submit = async () => { setBusy(true); try { setDone(await api.post('/community', { ...f, decisions })); bump() } catch (e: any) { toast(e.message, 'error') } finally { setBusy(false) } }
  if (done) return (
    <Panel title="Report received" subtitle={`Status: ${label(done.status)}${done.duplicate_of ? ` (similar to ${done.duplicate_of})` : ''}`}>
      <p className="text-[13px]">Your deletion token — shown only once. OMNIS does not know who you are, so this token is the only way to delete the report:</p>
      <div className="mono text-[13px] bg-surface border border-cyan/40 rounded p-3 my-3 select-all break-all">{done.id} · {done.deletion_token}</div>
      <p className="text-[12.5px] text-muted">Retention: {done.retention_days} days. Stored text: “{done.masked_text}”</p>
      <Button className="mt-3" onClick={() => { setDone(null); setPrev(null); setF({ ...f, text: '' }) }}>Submit another</Button>
    </Panel>
  )
  return (
    <div className="grid lg:grid-cols-2 gap-4">
      <Panel title="Your report" subtitle="Describe what you received. Do not include passwords or codes.">
        <div className="space-y-3">
          <Field label="What happened?"><textarea className="input min-h-[140px]" maxLength={5000} value={f.text} onChange={(e) => { setF({ ...f, text: e.target.value }); setPrev(null) }} /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Reporting mode"><Select value={f.mode} onChange={(v) => setF({ ...f, mode: v })} options={[{ value: 'anonymous', label: 'Anonymous' }, { value: 'pseudonymous', label: 'Pseudonymous' }]} /></Field>
            {f.mode === 'pseudonymous' && <Field label="Pseudonym" hint="Do not use your real name"><input className="input" maxLength={64} value={f.pseudonym} onChange={(e) => setF({ ...f, pseudonym: e.target.value })} /></Field>}
            <Field label="Category"><Select value={f.category} onChange={(v) => setF({ ...f, category: v })} options={['phishing', 'delivery_scam', 'callback_scam', 'financial_fraud', 'impersonation', 'unknown'].map((c) => ({ value: c, label: label(c) }))} /></Field>
            <Field label="Claimed organisation"><input className="input" value={f.claimed_org} onChange={(e) => setF({ ...f, claimed_org: e.target.value })} /></Field>
            <Field label="Keep for (days)"><Select value={String(f.retention_days)} onChange={(v) => setF({ ...f, retention_days: Number(v) })} options={['30', '90', '180', '365'].map((d) => ({ value: d, label: `${d} days` }))} /></Field>
          </div>
          <Button variant="primary" busy={busy} disabled={f.text.trim().length < 15} onClick={preview}>Preview privacy</Button>
        </div>
      </Panel>
      <Panel title="Review before submission" subtitle="What will be stored and shared">
        {!prev ? <p className="text-muted text-[12.5px]">Run the privacy preview first.</p> : <>
          <ul className="space-y-1 mb-3">{prev.detections.map((d: any) => <li key={d.id} className="flex items-center gap-2 text-[12.5px]"><input type="checkbox" className="accent-cyan" checked={decisions[d.id]} onChange={(e) => setDecisions({ ...decisions, [d.id]: e.target.checked })} /><Badge tone="amber">{label(d.type)}</Badge><span className="mono">{decisions[d.id] ? d.masked : d.original}</span></li>)}
            {!prev.detections.length && <li className="text-muted text-[12.5px]">No personal information detected.</li>}</ul>
          <pre className="text-[12px] whitespace-pre-wrap font-mono bg-surface border border-line rounded p-3">{prev.masked}</pre>
          <Button variant="primary" className="mt-3" busy={busy} onClick={submit} disabled={f.mode === 'pseudonymous' && !f.pseudonym.trim()}>Submit report</Button>
        </>}
      </Panel>
    </div>
  )
}

function Moderate() {
  const { data, error, loading, reload } = useApi<any[]>('/community')
  const { toast, bump } = useApp()
  const act = async (id: string, action: string) => { try { await api.post(`/community/${id}/moderate`, { action, note: `Moderator: ${action}` }); reload(); bump() } catch (e: any) { toast(e.message, 'error') } }
  const promote = async (id: string) => { try { const r = await api.post(`/community/${id}/promote`); toast(`Promoted to ${r.incident_id}`, 'ok'); reload(); bump() } catch (e: any) { toast(e.message, 'error') } }
  if (loading && !data) return <Loading rows={4} />
  if (error) return <ErrorState error={error} retry={reload} />
  return (
    <Panel title="Moderation queue" subtitle="Moderators see masked text and analytical indicators only — never reporter identity." bodyClass="p-0">
      <table className="w-full text-[12.5px]"><thead><tr className="border-b border-line">{['ID', 'Reporter', 'Masked report', 'Indicators', 'Status', 'Actions'].map((h) => <th key={h} className="label text-left px-3 py-2">{h}</th>)}</tr></thead>
        <tbody>{(data || []).map((r) => (
          <tr key={r.id} className="border-b border-line/50 align-top">
            <td className="px-3 py-2 mono">{r.id}{r.is_synthetic && <div><Badge tone="amber">demo</Badge></div>}</td><td className="px-3 py-2 text-muted">{r.reporter}</td>
            <td className="px-3 py-2 max-w-[360px]">{r.masked_text}<div className="text-2xs text-faint">{when(r.created_at)} · {r.language} · expires {when(r.expires_at)}</div></td>
            <td className="px-3 py-2">{r.indicators.map((i: any) => <div key={i.value} className="mono text-[11px]">{i.value}</div>)}</td>
            <td className="px-3 py-2"><StatusBadge status={r.status} />{r.duplicate_of && <div className="text-2xs text-faint">of {r.duplicate_of} ({Math.round(r.similarity_to_duplicate * 100)}%)</div>}</td>
            <td className="px-3 py-2"><div className="flex flex-wrap gap-1">
              {r.status !== 'approved' && <Button size="sm" onClick={() => act(r.id, 'approve')}>Approve</Button>}
              {r.status !== 'rejected' && <Button size="sm" variant="ghost" onClick={() => act(r.id, 'reject')}>Reject</Button>}
              {r.status === 'approved' && !r.linked_incident_id && <Button size="sm" variant="ai" onClick={() => promote(r.id)}>Promote to incident</Button>}
              {r.linked_incident_id && <Link className="mono link" to={`/incidents/${r.linked_incident_id}`}>{r.linked_incident_id}</Link>}
            </div></td>
          </tr>))}</tbody></table>
    </Panel>
  )
}

function DeleteMine() {
  const [id, setId] = useState('')
  const [token, setToken] = useState('')
  const [open, setOpen] = useState(false)
  const { toast, bump } = useApp()
  return (
    <Panel title="Delete a report you submitted" subtitle="Requires the deletion token you received at submission. Deletion is permanent.">
      <div className="grid md:grid-cols-2 gap-3 max-w-2xl"><Field label="Report ID"><input className="input mono" value={id} onChange={(e) => setId(e.target.value.trim())} placeholder="CR-0001" /></Field><Field label="Deletion token"><input className="input mono" value={token} onChange={(e) => setToken(e.target.value.trim())} /></Field></div>
      <Button variant="danger" className="mt-3" disabled={!id || !token} onClick={() => setOpen(true)}>Delete report</Button>
      <Modal open={open} onClose={() => setOpen(false)} title="Delete report permanently?">
        <p className="text-[13px] text-muted">{id} and its indicators will be removed from community intelligence. This cannot be undone.</p>
        <div className="flex justify-end gap-2 mt-4"><Button variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
          <Button variant="danger" onClick={async () => { try { await api.post(`/community/${id}/delete`, { token }); toast('Report deleted', 'ok'); setId(''); setToken(''); bump() } catch (e: any) { toast(e.message, 'error') } finally { setOpen(false) } }}>Delete</Button></div>
      </Modal>
    </Panel>
  )
}
