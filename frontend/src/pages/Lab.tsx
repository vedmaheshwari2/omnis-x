import { AlertTriangle, CheckCircle2, FileText, Plus, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Lines } from '../components/charts'
import { Badge, Button, CompletenessBadge, ConfidenceBadge, Confirm, DemoBadge, EmptyState, ErrorState, Field, FindingList, InvestigationPicker, Loading, Modal, NeedsData, PageHeader, Panel, Select, SeverityBadge, StatusBadge, Tabs, Triad } from '../components/ui'
import { api } from '../lib/api'
import { label, pct, when } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useApp } from '../lib/store'
import { RestrictedPanel } from '../components/Restricted'
import { CasePanel, Triage } from './CaseOps'

export default function Lab() {
  const [sp, setSp] = useSearchParams()
  const { investigationId, setInvestigationId } = useApp()
  useEffect(() => { const v = sp.get('inv'); if (v && v !== investigationId) setInvestigationId(v) }, [sp])  // eslint-disable-line
  const [tab, setTab] = useState(sp.get('tab') || 'overview')
  const { data: inv, error, loading, reload, restricted } = useApi<any>(investigationId ? `/investigations/${investigationId}` : null, [investigationId])
  const { data: rinfo } = useApi<any>(sp.get('restricted') ? `/investigations/${sp.get('restricted')}` : null, [sp.get('restricted')])
  if (sp.get('restricted') && !rinfo) return <RestrictedPanel info={{ investigation_id: sp.get('restricted'), message: `A search match is in ${sp.get('restricted')}, which is not assigned to you.` }} />
  if (!investigationId) return <><PageHeader title="Investigation Lab" purpose="Work an investigation: its incidents, the uncertainty dashboard and impersonation analysis." /><div className="mb-4"><Triage /></div><NeedsData /></>
  if (restricted) return <RestrictedPanel info={restricted} />
  if (loading && !inv) return <Loading rows={5} />
  if (error) return <ErrorState error={error} retry={reload} />
  return (
    <>
      <PageHeader title="Investigation Lab" demo={inv.is_synthetic} question={4} crumbs={[{ label: 'Investigations', to: '/lab' }, { label: inv.id }]}
        purpose={inv.title} actions={<><InvestigationPicker /><Link to={`/reports?inv=${inv.id}`}><Button icon={<FileText size={14} />}>Report</Button></Link>{inv.writable && <Link to="/intake"><Button variant="primary" icon={<Plus size={14} />}>Add incident</Button></Link>}{!inv.writable && <Badge tone="amber">read-only access</Badge>}</>} />
      <Tabs value={tab} onChange={(t) => { setTab(t); setSp({ tab: t }) }} tabs={[{ id: 'overview', label: 'Overview & uncertainty' }, { id: 'incidents', label: `Incidents (${inv.incidents.length})` }, { id: 'doppelganger', label: 'Digital Doppelgänger' }, { id: 'case', label: 'Case, access & exports' }, { id: 'triage', label: 'Triage queue' }]} />
      {tab === 'overview' && <Overview inv={inv} />}
      {tab === 'incidents' && <Incidents inv={inv} initialSeverity={sp.get('severity') || ''} />}
      {tab === 'doppelganger' && <Doppelganger inv={inv} />}
      {tab === 'case' && <CasePanel inv={inv} />}
      {tab === 'triage' && <Triage />}
    </>
  )
}

function Overview({ inv }: { inv: any }) {
  const { data: u } = useApi<any>(`/investigations/${inv.id}/uncertainty`, [inv.id])
  const { bump, toast } = useApp()
  const camp = inv.hypotheses.filter((h: any) => h.kind === 'campaign' && h.status !== 'superseded')
  const hist = useMemo(() => (u?.history || []).filter((h: any) => h.hypothesis).map((h: any) => ({ at: when(h.at), confidence: Math.round(h.confidence * 100), stage: h.stage })), [u])
  const setStatus = async (s: string) => { await api.patch(`/investigations/${inv.id}`, { status: s }); bump(); toast(`Investigation marked ${label(s)}`) }
  return (
    <div className="space-y-4">
      <Panel title="AI uncertainty dashboard" subtitle="Three separate measurements — they are never combined into a single number.">
        <Triad severity={inv.severity} confidence={inv.confidence_level} completeness={inv.completeness_level}
          explain={{ severity: u?.severity.explanation, confidence: u?.confidence.explanation, completeness: u?.completeness.explanation }} />
        <p className="text-2xs text-faint mt-2">{u?.confidence.note}</p>
      </Panel>
      <div className="grid lg:grid-cols-3 gap-4">
        <Panel className="lg:col-span-2" title="What can we honestly conclude?" tone="ai">
          <p className="text-[14px] leading-relaxed">{inv.conclusion}</p>
          <div className="flex flex-wrap gap-2 mt-3 text-[12px]">
            <Badge>{inv.counts.relationships} relationships</Badge><Badge tone="amber">{inv.counts.contradictions} contradictions</Badge><Badge tone="violet">{inv.counts.open_gaps} open gaps</Badge><Badge>{inv.counts.reports} reports</Badge>
            <span className="ml-auto flex items-center gap-2"><span className="label">Status</span><Select className="w-40" value={inv.status} onChange={setStatus} options={['open', 'in_progress', 'closed'].map((s) => ({ value: s, label: label(s) }))} /></span>
          </div>
        </Panel>
        <Panel title="Confidence history" subtitle="Campaign hypothesis confidence as evidence changed">
          {hist.length ? <Lines data={hist} x="at" keys={['confidence']} height={170} /> : <p className="text-muted text-[12.5px]">No campaign-level hypothesis yet.</p>}
        </Panel>
      </div>
      {camp.map((h: any) => (
        <Panel key={h.id} title={<span className="flex items-center gap-2"><span className="mono text-violet">{h.id}</span> Campaign hypothesis</span>} subtitle={h.statement}
          actions={<><ConfidenceBadge level={h.confidence_level} /><StatusBadge status={h.review_status} /><Link to={`/challenge?h=${h.id}`}><Button size="sm" variant="ai">Challenge</Button></Link></>}>
          <div className="grid md:grid-cols-2 gap-4">
            <div><div className="label mb-1">Contradicting</div><FindingList items={h.stages.contradicting} /></div>
            <div><div className="label mb-1">Confidence history</div>
              <ul className="space-y-1">{h.history.map((x: any, i: number) => <li key={i} className="text-[12px]"><span className="mono text-faint">{when(x.at)}</span> <Badge>{x.stage}</Badge> <ConfidenceBadge level={x.level} prefix={false} /> <span className="text-muted">{x.reason}</span></li>)}</ul></div>
          </div>
        </Panel>
      ))}
    </div>
  )
}

function Incidents({ inv, initialSeverity }: { inv: any; initialSeverity: string }) {
  const { bump, toast } = useApp()
  const [q, setQ] = useState('')
  const [sev, setSev] = useState(initialSeverity)
  const [src, setSrc] = useState('')
  const [delInc, setDelInc] = useState<any>(null)
  const [confirmId, setConfirmId] = useState('')
  const [busyId, setBusyId] = useState<string | null>(null)
  const rows = inv.incidents.filter((i: any) => (!sev || i.severity === sev) && (!src || i.source_type === src) && (!q || `${i.id} ${i.title} ${i.claimed_org} ${i.detected_category}`.toLowerCase().includes(q.toLowerCase())))
  const toggleClose = async (inc: any) => {
    const next = inc.status === 'closed' ? 'analyzed' : 'closed'
    setBusyId(inc.id)
    try {
      await api.patch(`/incidents/${inc.id}`, { status: next })
      toast(next === 'closed' ? `${inc.id} closed` : `${inc.id} reopened`, 'ok')
      bump()
    } catch (e: any) { toast(e.message, 'error') } finally { setBusyId(null) }
  }
  return (
    <Panel title="Incidents" actions={<div className="flex flex-wrap gap-2"><input className="input py-1.5 w-56" placeholder="Filter…" value={q} onChange={(e) => setQ(e.target.value)} />
      <Select className="w-36" value={sev} onChange={setSev} options={[{ value: '', label: 'Any severity' }, ...['critical', 'high', 'medium', 'low', 'informational'].map((s) => ({ value: s, label: s }))]} />
      <Select className="w-32" value={src} onChange={setSrc} options={[{ value: '', label: 'Any source' }, ...Array.from(new Set(inv.incidents.map((i: any) => i.source_type))).map((s: any) => ({ value: s, label: s }))]} /></div>} bodyClass="p-0">
      {!rows.length ? <EmptyState title="No incidents match the filters" /> : (
        <div className="overflow-x-auto"><table className="w-full text-[12.5px]">
          <thead className="text-left text-faint"><tr className="border-b border-line">{['ID', 'Title', 'Status', 'Source', 'Assessed as', 'Severity', 'Confidence', 'Links', 'Observed', ...(inv.writable ? ['Actions'] : [])].map((h) => <th key={h} className="px-3 py-2 font-medium label whitespace-nowrap">{h}</th>)}</tr></thead>
          <tbody>{rows.map((i: any) => (
            <tr key={i.id} className="border-b border-line/50 hover:bg-raised/60">
              <td className="px-3 py-2 whitespace-nowrap"><Link className="mono link" to={`/incidents/${i.id}`}>{i.id}</Link></td>
              <td className="px-3 py-2 max-w-[280px] truncate">{i.title}</td>
              <td className="px-3 py-2 whitespace-nowrap"><StatusBadge status={i.status} /></td>
              <td className="px-3 py-2 whitespace-nowrap"><Badge>{i.source_type}</Badge></td>
              <td className="px-3 py-2">{label(i.detected_category)}</td><td className="px-3 py-2"><SeverityBadge level={i.severity} /></td>
              <td className="px-3 py-2"><ConfidenceBadge level={i.confidence_level} prefix={false} /></td>
              <td className="px-3 py-2 mono">{i.related_count}</td><td className="px-3 py-2 mono text-faint whitespace-nowrap">{when(i.observed_at)}</td>
              {inv.writable && <td className="px-3 py-2 whitespace-nowrap"><div className="flex items-center gap-1.5">
                <Button size="sm" variant="subtle" busy={busyId === i.id} icon={<CheckCircle2 size={13} />} onClick={() => toggleClose(i)}>{i.status === 'closed' ? 'Reopen' : 'Close'}</Button>
                <Button size="sm" variant="danger" icon={<Trash2 size={13} />} onClick={() => { setConfirmId(''); setDelInc(i) }}>Delete</Button>
              </div></td>}
            </tr>))}</tbody>
        </table></div>
      )}
      <Modal open={!!delInc} onClose={() => setDelInc(null)} title={`Delete incident ${delInc?.id || ''}`}>
        {delInc && <div className="space-y-4">
          <div className="flex items-start gap-3 rounded-lg border border-danger/40 bg-danger/10 p-3.5">
            <AlertTriangle className="text-danger shrink-0 mt-0.5" size={18} />
            <div className="text-[12.5px]">
              <div className="font-semibold text-ink">Permanent deletion — cannot be undone</div>
              <p className="text-muted mt-1">All evidence, indicators, DNA, and relationships for this incident will be permanently removed. Close it instead if you want to keep the record.</p>
            </div>
          </div>
          <div className="panel-raised p-3 rounded border border-line">
            <div className="flex items-center justify-between gap-2"><span className="mono text-cyan text-[12px]">{delInc.id}</span><StatusBadge status={delInc.status} /></div>
            <div className="font-medium text-[13.5px] mt-1">{delInc.title}</div>
          </div>
          <div>
            <div className="label mb-1.5">Type <span className="mono text-danger">{delInc.id}</span> to confirm deletion</div>
            <input className="input mono" placeholder={delInc.id} value={confirmId} onChange={(e) => setConfirmId(e.target.value.trim())} />
          </div>
          <div className="flex items-center justify-end gap-2">
            <Button variant="ghost" onClick={() => setDelInc(null)}>Cancel</Button>
            <Button variant="danger" icon={<Trash2 size={14} />} busy={busyId === delInc.id} disabled={confirmId !== delInc.id} onClick={async () => {
              const target = delInc
              setBusyId(target.id)
              try {
                await api.del(`/incidents/${target.id}?confirm=${target.id}`)
                setDelInc(null)
                toast(`${target.id} deleted`, 'ok')
                bump()
              } catch (e: any) { toast(e.message, 'error') } finally { setBusyId(null) }
            }}>Delete permanently</Button>
          </div>
        </div>}
      </Modal>
    </Panel>
  )
}

const EMPTY_REF = { name: '', aliases: '', official_domains: '', official_emails: '', brand_colors: '', communication_policies: '', visual_notes: '' }
function Doppelganger({ inv }: { inv: any }) {
  const { data: refs, reload } = useApi<any[]>('/references')
  const { bump, toast } = useApp()
  const [incident, setIncident] = useState(inv.incidents[0]?.id || '')
  const [refId, setRefId] = useState('')
  const [res, setRes] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const [form, setForm] = useState<any>(null)
  const [del, setDel] = useState<any>(null)
  useEffect(() => { if (refs?.length && !refId) setRefId(refs[0].id) }, [refs])  // eslint-disable-line
  const run = async () => { setBusy(true); try { setRes(await api.post('/doppelganger', { incident_id: incident, reference_id: refId })) } catch (e: any) { toast(e.message, 'error') } finally { setBusy(false) } }
  const save = async () => {
    const split = (s: string) => s.split(/[,\n]/).map((x) => x.trim()).filter(Boolean)
    const body = { name: form.name, aliases: split(form.aliases), official_domains: split(form.official_domains), official_emails: split(form.official_emails), brand_colors: split(form.brand_colors), communication_policies: form.communication_policies.split('\n').map((x: string) => x.trim()).filter(Boolean), visual_notes: form.visual_notes }
    try { form.id ? await api.put(`/references/${form.id}`, body) : await api.post('/references', body); toast('Reference saved — all incidents re-analysed against it.', 'ok'); setForm(null); reload(); bump() } catch (e: any) { toast(e.message, 'error') }
  }
  return (
    <div className="grid lg:grid-cols-3 gap-4">
      <Panel title="Reference identities" subtitle="Manually supplied official information. OMNIS never crawls or contacts sites to build these." actions={<Button size="sm" icon={<Plus size={13} />} onClick={() => setForm({ ...EMPTY_REF })}>Add</Button>}>
        {!refs?.length ? <p className="text-muted text-[12.5px]">No references. Add one to compare claimed identities.</p> : refs.map((r) => (
          <div key={r.id} className="panel-raised p-3 mb-2">
            <div className="flex items-center gap-2"><b className="text-[13px]">{r.name}</b>{r.is_synthetic && <DemoBadge text="SAMPLE" />}
              <button className="ml-auto text-faint hover:text-ink text-[12px]" onClick={() => setForm({ ...r, aliases: r.aliases.join(', '), official_domains: r.official_domains.join(', '), official_emails: r.official_emails.join(', '), brand_colors: r.brand_colors.join(', '), communication_policies: r.communication_policies.join('\n') })}>Edit</button>
              <button aria-label="Delete reference" className="text-faint hover:text-danger" onClick={() => setDel(r)}><Trash2 size={13} /></button></div>
            <div className="text-[12px] text-muted mt-1">Domains: <span className="mono">{r.official_domains.join(', ') || '—'}</span></div>
            <div className="flex gap-1 mt-1">{r.brand_colors.map((c: string) => <span key={c} title={c} className="h-4 w-4 rounded-sm border border-line" style={{ background: c }} />)}</div>
            <div className="text-2xs text-faint mt-1">{r.source_note}</div>
          </div>
        ))}
      </Panel>
      <Panel className="lg:col-span-2" title="Impersonation analysis" subtitle="Compares an incident's claimed identity with the reference. Style differences alone never establish fraud."
        actions={<><Select className="w-56" value={incident} onChange={setIncident} options={inv.incidents.map((i: any) => ({ value: i.id, label: `${i.id} · ${i.title.slice(0, 36)}` }))} />
          <Select className="w-48" value={refId} onChange={setRefId} options={(refs || []).map((r) => ({ value: r.id, label: r.name }))} /><Button variant="primary" size="sm" busy={busy} disabled={!refId} onClick={run}>Compare</Button></>}>
        {!res ? <EmptyState title="Choose an incident and a reference identity" body="OMNIS compares names, domains, contact addresses, stated policies and visual palette." /> : (
          <div className="space-y-4">
            <div className="grid grid-cols-3 gap-3">
              <div className="panel-raised p-3"><div className="label">Identity similarity</div><div className="text-[20px] font-semibold">{pct(res.identity_similarity)}</div><div className="text-2xs text-faint">How strongly it presents as {res.reference.name}</div></div>
              <div className="panel-raised p-3"><div className="label">Inconsistency</div><div className="text-[20px] font-semibold text-amber">{pct(res.inconsistency)}</div><div className="text-2xs text-faint">Technical identifiers that do not match</div></div>
              <div className="panel-raised p-3"><div className="label">Confidence</div><div className="mt-1"><ConfidenceBadge level={res.confidence_level} /></div></div>
            </div>
            <p className="text-[13.5px]">{res.assessment}</p>
            <div className="grid md:grid-cols-2 gap-4">
              <div><div className="label mb-1">Resemblance</div><FindingList items={res.resemblance} /></div>
              <div><div className="label mb-1">Mismatch observations</div><FindingList items={res.mismatches} /></div>
              <div><div className="label mb-1">Matching identifiers</div><FindingList items={res.matches} empty="No identifiers match the reference." /></div>
              <div><div className="label mb-1">Unknown information</div><ul className="text-[12.5px] text-muted list-disc pl-4">{res.unknowns.map((u: string) => <li key={u}>{u}</li>)}</ul></div>
            </div>
            <div><div className="label mb-1">Alternative explanations</div><ul className="text-[12.5px] space-y-1">{res.alternative_explanations.map((a: any) => <li key={a.explanation}><Badge tone={a.plausibility === 'moderate' ? 'amber' : 'gray'}>{a.plausibility}</Badge> {a.explanation}</li>)}</ul></div>
          </div>
        )}
      </Panel>
      <Modal open={!!form} onClose={() => setForm(null)} title={form?.id ? 'Edit reference identity' : 'Add reference identity'}>
        {form && <div className="space-y-3">
          <Field label="Organisation name *"><input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
          <Field label="Aliases (comma separated)"><input className="input" value={form.aliases} onChange={(e) => setForm({ ...form, aliases: e.target.value })} /></Field>
          <Field label="Official domains" hint="From the organisation's own published information"><input className="input font-mono" value={form.official_domains} onChange={(e) => setForm({ ...form, official_domains: e.target.value })} /></Field>
          <Field label="Official sender addresses"><input className="input font-mono" value={form.official_emails} onChange={(e) => setForm({ ...form, official_emails: e.target.value })} /></Field>
          <Field label="Brand colours (hex)"><input className="input font-mono" value={form.brand_colors} onChange={(e) => setForm({ ...form, brand_colors: e.target.value })} placeholder="#1f3a5f, #c8a951" /></Field>
          <Field label="Stated communication policies (one per line)"><textarea className="input" value={form.communication_policies} onChange={(e) => setForm({ ...form, communication_policies: e.target.value })} placeholder="We never ask for passwords by email." /></Field>
          <div className="flex justify-end gap-2"><Button variant="ghost" onClick={() => setForm(null)}>Cancel</Button><Button variant="primary" disabled={!form.name.trim()} onClick={save}>Save & re-analyse</Button></div>
        </div>}
      </Modal>
      <Confirm open={!!del} onClose={() => setDel(null)} title="Delete reference identity?" confirmText="Delete" body={<>Removing <b>{del?.name}</b> re-runs analysis for every incident; look-alike and official-domain findings based on it will disappear.</>}
        onConfirm={async () => { await api.del(`/references/${del.id}`); reload(); bump(); toast('Reference removed') }} />
    </div>
  )
}
