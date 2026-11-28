import { X } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { CytoGraph } from '../components/CytoGraph'
import { Badge, Button, ConfidenceBadge, ErrorState, FindingList, InvestigationPicker, Loading, NeedsData, PageHeader, Panel, RefChip, Select, SeverityBadge, StatusBadge } from '../components/ui'
import { api } from '../lib/api'
import { label, when } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useApp } from '../lib/store'
import { RestrictedPanel } from '../components/Restricted'

const TYPES = [['incident', 'Incidents'], ['domain', 'Domains'], ['url', 'URLs'], ['brand', 'Brands'], ['indicator', 'Indicators'], ['source', 'Report sources'], ['campaign', 'Campaign hypotheses']]

export default function GraphPage() {
  const [sp, setSp] = useSearchParams()
  const { investigationId, bump, toast } = useApp()
  const [types, setTypes] = useState<string[]>(['incident', 'domain', 'brand', 'indicator', 'campaign'])
  const [minConf, setMinConf] = useState('very_low')
  const [rejected, setRejected] = useState(false)
  const [nature, setNature] = useState('all')
  const [search, setSearch] = useState('')
  const [focus, setFocus] = useState<string | null>(sp.get('focus'))
  const [sel, setSel] = useState<any>(null)
  const [cluster, setCluster] = useState<number | null>(null)
  const path = `/graph?investigation_id=${investigationId}&min_confidence=${minConf}&include_rejected=${rejected}&node_types=${types.join(',')}&include_urls=${types.includes('url')}`
  const { data, error, loading, reload } = useApi<any>(investigationId ? path : null, [path])
  const relId = sp.get('rel')
  const { data: relDetail } = useApi<any>(relId ? `/relationships/${relId}` : null, [relId])
  useEffect(() => { if (relDetail) setSel({ kind: 'relationship', ...relDetail }) }, [relDetail])
  const edges = useMemo(() => (data?.edges || []).filter((e: any) => nature === 'all' || e.kind !== 'relationship' || e.nature === nature), [data, nature])
  const highlight = useMemo(() => {
    if (cluster !== null && data) return data.clusters[cluster] || []
    if (search.trim().length > 1 && data) return data.nodes.filter((n: any) => `${n.id} ${n.label} ${n.title || ''}`.toLowerCase().includes(search.toLowerCase())).map((n: any) => n.id)
    return []
  }, [search, data, cluster])
  if (!investigationId) return <><PageHeader title="Intelligence Graph" purpose="Evidence-first relationship graph." /><NeedsData /></>
  const review = async (decision: string) => {
    await api.post('/reviews', { target_type: 'relationship', target_id: sel.id, decision, reasoning: `Decision from graph panel: ${decision}` })
    toast(`${sel.id} ${label(decision)}`, 'ok'); bump(); setSel(null); setSp({})
  }
  const onEdge = async (e: any) => {
    if (e.kind === 'relationship') { setSp({ rel: e.id }); return }
    setSel(e)
  }
  return (
    <>
      <PageHeader title="Intelligence Graph" question={1} purpose="Every edge is explained: click any connection to see why it exists, what supports it, what contradicts it and how it was verified." actions={<InvestigationPicker />} />
      <div className="panel p-3 mb-3 flex flex-wrap items-center gap-3">
        <input className="input py-1.5 w-56" placeholder="Search nodes…" value={search} onChange={(e) => { setSearch(e.target.value); setCluster(null) }} />
        <div className="flex flex-wrap gap-1">{TYPES.map(([t, l]) => <button key={t} onClick={() => setTypes(types.includes(t) ? types.filter((x) => x !== t) : [...types, t])} className={`rounded border px-2 py-1 text-[12px] ${types.includes(t) ? 'border-cyan/50 bg-cyan/10 text-ink' : 'border-line text-faint'}`}>{l}</button>)}</div>
        <Select className="w-44" value={minConf} onChange={setMinConf} options={[['very_low', 'Any confidence'], ['low', '≥ low'], ['moderate', '≥ moderate'], ['high', '≥ high']].map(([v, l]) => ({ value: v, label: l }))} />
        <Select className="w-40" value={nature} onChange={setNature} options={[['all', 'All relationships'], ['observed', 'Observed only'], ['inferred', 'Inferred only']].map(([v, l]) => ({ value: v, label: l }))} />
        <label className="flex items-center gap-1.5 text-[12.5px] text-muted"><input type="checkbox" className="accent-cyan" checked={rejected} onChange={(e) => setRejected(e.target.checked)} />Show rejected</label>
        <Button size="sm" variant="ghost" onClick={() => { setFocus(null); setSearch(''); setCluster(null); setSel(null); setSp({}); reload() }}>Reset</Button>
      </div>
      {error && <ErrorState error={error} retry={reload} />}
      <div className="grid xl:grid-cols-[1fr_380px] gap-4">
        <div>
          {loading && !data ? <Loading rows={8} /> : data && <CytoGraph nodes={data.nodes} edges={edges} height={620} focusId={focus} highlight={highlight} selectedEdge={sel?.id}
            onNode={(n) => { setSel({ kind: 'node', ...n }); }} onEdge={onEdge} onBackground={() => setSel(null)} />}
          {data && (
            <div className="flex flex-wrap items-center gap-4 mt-2 text-[12px] text-muted">
              <Legend line="solid" c="cyan" t="Directly observed shared evidence" /><Legend line="dashed" c="info" t="Inferred (no shared indicator)" /><Legend line="dashed" c="amber" t="Unresolved / weak" />
              <Legend line="dashed" c="violet" t="Campaign hypothesis" /><Legend line="dotted" c="faint" t="Claim / report channel" /><Legend line="solid" c="ok" t="Accepted / verified by analyst" />
              <span className="ml-auto">{data.stats.incidents} incidents · {data.stats.relationships} relationships{data.stats.rejected_hidden ? ` · ${data.stats.rejected_hidden} rejected hidden` : ''}</span>
            </div>
          )}
        </div>
        <div className="space-y-3">
          {sel ? <Details sel={sel} onClose={() => { setSel(null); setSp({}) }} onFocus={(id: string) => setFocus(id)} onReview={review} /> : (
            <Panel title="Clusters & isolated incidents" subtitle="Connected components (rejected and very-low links excluded)">
              {data?.clusters.length ? data.clusters.map((c: string[], i: number) => (
                <button key={i} onClick={() => { setCluster(cluster === i ? null : i); setSearch('') }} className={`block w-full text-left panel-raised p-2.5 mb-2 ${cluster === i ? 'border-cyan/60' : ''}`}>
                  <div className="label">Cluster {i + 1} · {c.length} incidents</div><div className="mono text-[11.5px] mt-1">{c.join(', ')}</div></button>
              )) : <p className="text-muted text-[12.5px]">No connected clusters.</p>}
              <div className="label mt-3 mb-1">Isolated incidents</div>
              <div className="flex flex-wrap gap-1">{data?.isolated.map((id: string) => <button key={id} onClick={() => setFocus(id)} className="mono text-[11.5px] rounded border border-dashed border-linestrong px-1.5 py-0.5 hover:border-cyan">{id}</button>)}</div>
              <p className="text-2xs text-faint mt-2">Isolation is a finding: nothing distinctive links these incidents to others. It does not prove they are unrelated.</p>
            </Panel>
          )}
        </div>
      </div>
    </>
  )
}

function Legend({ line, c, t }: { line: string; c: string; t: string }) {
  return <span className="flex items-center gap-1.5"><svg width="26" height="6"><line x1="0" y1="3" x2="26" y2="3" stroke={`rgb(var(--${c}))`} strokeWidth="2" strokeDasharray={line === 'dashed' ? '5 3' : line === 'dotted' ? '1 3' : undefined} /></svg>{t}</span>
}

function Details({ sel, onClose, onFocus, onReview }: any) {
  if (sel.kind === 'node' && sel.type === 'external') return <RestrictedPanel info={{ investigation_id: sel.investigation_id, message: `Something in your case is linked to ${sel.investigation_id || 'a report still in triage'}, which is not assigned to you.` }} />
  if (sel.kind !== 'node' && sel.kind === 'external') return <RestrictedPanel info={{ investigation_id: String(sel.target || '').replace('ext:', '') || null, message: sel.explanation || 'This link points into a case you are not assigned to.' }} />
  if (sel.kind === 'node') {
    return (
      <Panel title={<span className="flex items-center gap-2"><Badge tone="cyan">{sel.type}</Badge>{sel.label}</span>} actions={<button aria-label="Close" onClick={onClose}><X size={15} /></button>}>
        {sel.type === 'incident' && <><div className="text-[13px] mb-2">{sel.title}</div><div className="flex gap-1 mb-2"><SeverityBadge level={sel.severity} /><ConfidenceBadge level={sel.confidence} /></div>
          <div className="text-[12px] text-muted">{label(sel.category)} · {sel.source_type} · observed {when(sel.observed_at)}</div>
          {sel.isolated && <p className="text-[12px] text-amber mt-2">Isolated: no supported relationship to other incidents.</p>}
          <div className="flex gap-2 mt-3"><Link to={`/incidents/${sel.id}`}><Button size="sm" variant="primary">Open incident</Button></Link><Button size="sm" onClick={() => onFocus(sel.id)}>Focus mode</Button></div></>}
        {sel.type === 'campaign' && <><p className="text-[13px]">{sel.statement}</p><div className="flex gap-1 mt-2"><ConfidenceBadge level={sel.confidence} /><StatusBadge status={sel.review_status} /></div><Link to={`/challenge?h=${sel.id}`}><Button size="sm" variant="ai" className="mt-3">Open in Self-Challenging Engine</Button></Link></>}
        {!['incident', 'campaign'].includes(sel.type) && <><div className="mono text-[12px] break-all">{sel.value || sel.label}</div>{sel.official && <Badge tone="green">official domain (per reference)</Badge>}
          <div className="label mt-3 mb-1">Seen in {sel.incidents?.length} incident(s)</div><div className="flex flex-wrap gap-1">{sel.incidents?.map((i: string) => <RefChip key={i} r={{ type: 'incident', id: i }} />)}</div>
          <Button size="sm" className="mt-3" onClick={() => onFocus(sel.id)}>Expand neighbourhood</Button></>}
      </Panel>
    )
  }
  const rel = sel.kind === 'relationship'
  return (
    <Panel title={rel ? <span className="flex items-center gap-2"><span className="mono text-cyan">{sel.id}</span>Why are these incidents connected?</span> : 'Edge evidence'} actions={<button aria-label="Close" onClick={onClose}><X size={15} /></button>}>
      <div className="flex flex-wrap gap-1 mb-2">
        <Badge tone={sel.nature === 'observed' ? 'green' : 'blue'}>{sel.nature}</Badge><Badge>{label(sel.rel_type)}</Badge>
        {sel.confidence_level !== 'observed' && <ConfidenceBadge level={sel.confidence_level} />}<StatusBadge status={sel.verification_status} />
      </div>
      <p className="text-[13px] leading-relaxed">{sel.explanation}</p>
      <div className="label mt-3 mb-1">Supporting evidence</div><FindingList items={sel.supporting} />
      <div className="label mt-3 mb-1">Contradicting evidence</div><FindingList items={sel.contradicting} empty="None recorded." />
      {rel && sel.coincidence && <div className="panel-raised p-2.5 mt-3"><div className="label">Coincidence assessment</div><div className="font-medium text-[13px] mt-0.5">{sel.coincidence.assessment_label}</div><div className="text-[12px] text-muted">{sel.coincidence.reasoning?.join(' ')}</div></div>}
      <div className="text-2xs text-faint mt-2">Source incidents: {sel.source_incidents?.join(', ')} · created {when(sel.created_at)}</div>
      {rel && <>
        <div className="label mt-3 mb-1">Verification history</div>
        <ul className="space-y-0.5">{sel.history?.map((h: any, i: number) => <li key={i} className="text-[11.5px]"><span className="mono text-faint">{when(h.at)}</span> <StatusBadge status={h.status} /> <span className="text-muted">{h.reason}</span></li>)}</ul>
        <div className="flex flex-wrap gap-2 mt-3">
          <Button size="sm" onClick={() => onReview('accept')}>Accept for investigation</Button><Button size="sm" onClick={() => onReview('unresolved')}>Mark unresolved</Button><Button size="sm" variant="danger" onClick={() => onReview('reject')}>Reject</Button>
          <Link to={`/coincidence?a=${sel.source_id}&b=${sel.target_id}`}><Button size="sm" variant="ghost">Coincidence detector</Button></Link>
        </div>
      </>}
    </Panel>
  )
}
