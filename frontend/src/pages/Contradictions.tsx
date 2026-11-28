import clsx from 'clsx'
import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { CytoGraph } from '../components/CytoGraph'
import { Badge, Button, EmptyState, ErrorState, Field, InvestigationPicker, Loading, NeedsData, PageHeader, Panel, RefChip, Select, StatusBadge } from '../components/ui'
import { api } from '../lib/api'
import { label, when } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useApp } from '../lib/store'

export default function Contradictions() {
  const [sp, setSp] = useSearchParams()
  const { investigationId, bump, toast } = useApp()
  const [status, setStatus] = useState('')
  const { data, error, loading, reload } = useApi<any[]>(investigationId ? `/contradictions?investigation_id=${investigationId}` : null, [investigationId])
  const { data: net } = useApi<any>(investigationId ? `/contradictions/network?investigation_id=${investigationId}` : null, [investigationId])
  const sel = sp.get('id')
  const [res, setRes] = useState('')
  if (!investigationId) return <><PageHeader title="Contradiction Network" purpose="Conflicting evidence, side by side." /><NeedsData /></>
  if (loading && !data) return <Loading rows={5} />
  if (error) return <ErrorState error={error} retry={reload} />
  const rows = (data || []).filter((c) => !status || c.status === status)
  const cur = (data || []).find((c) => c.id === sel)
  const decide = async (decision: string) => { await api.post('/reviews', { target_type: 'contradiction', target_id: cur.id, decision, reasoning: res }); toast(`${cur.id} → ${label(decision)}`, 'ok'); setRes(''); bump() }
  return (
    <>
      <PageHeader title="Intelligence Contradiction Network" question={2} purpose="Conflicting claims, timestamps, identities and descriptions are kept side by side. OMNIS does not force conflicting evidence into a single conclusion." actions={<InvestigationPicker />} />
      <div className="grid xl:grid-cols-[1fr_420px] gap-4">
        <div className="space-y-4">
          {net && net.nodes.length > 0 && <CytoGraph nodes={net.nodes} edges={net.edges} height={360} layout="cose" onEdge={(e) => e.kind === 'conflicts' && setSp({ id: e.id })} onNode={(n) => n.contradiction && setSp({ id: n.contradiction })} />}
          <div className="flex gap-3 text-[12px] text-muted"><span><Badge tone="amber">claim</Badge> conflicting claims (linked by ⊣⊢)</span><span><Badge tone="red">→</Badge> evidence that weakens a hypothesis</span><span><Badge tone="green">dashed</Badge> resolved</span></div>
          <Panel title="Contradictions" actions={<Select className="w-40" value={status} onChange={setStatus} options={[['', 'All statuses'], ['unresolved', 'Unresolved'], ['under_review', 'Under review'], ['resolved', 'Resolved'], ['invalid', 'Invalid']].map(([v, l]) => ({ value: v, label: l }))} />} bodyClass="p-0">
            {!rows.length ? <EmptyState title="No contradictions" body="None recorded for this filter. Absence of contradictions does not mean the conclusions are right." /> : (
              <table className="w-full text-[12.5px]"><thead><tr className="border-b border-line">{['ID', 'Type', 'Claim A', 'Claim B', 'Status'].map((h) => <th key={h} className="label text-left px-3 py-2">{h}</th>)}</tr></thead>
                <tbody>{rows.map((c) => (
                  <tr key={c.id} onClick={() => setSp({ id: c.id })} className={clsx('border-b border-line/50 cursor-pointer hover:bg-raised/60 align-top', sel === c.id && 'bg-cyan/5')}>
                    <td className="px-3 py-2 mono text-amber">{c.id}</td><td className="px-3 py-2">{label(c.type)}</td><td className="px-3 py-2">{c.claim_a.text}</td><td className="px-3 py-2">{c.claim_b.text}</td><td className="px-3 py-2"><StatusBadge status={c.status} /></td>
                  </tr>))}</tbody></table>
            )}
          </Panel>
        </div>
        <div>
          {!cur ? <div className="panel"><EmptyState title="Select a contradiction" body="Click a row or a conflict edge in the network." /></div> : (
            <Panel title={<span className="flex items-center gap-2"><span className="mono text-amber">{cur.id}</span>{label(cur.type)}</span>} actions={<StatusBadge status={cur.status} />} tone="warn">
              <div className="grid gap-2">
                <div className="panel-raised p-3"><div className="label">Claim A · source: {cur.claim_a.source}</div><div className="text-[13px] mt-1">{cur.claim_a.text}</div></div>
                <div className="text-center text-amber text-[12px]">conflicts with</div>
                <div className="panel-raised p-3"><div className="label">Claim B · source: {cur.claim_b.source}</div><div className="text-[13px] mt-1">{cur.claim_b.text}</div></div>
              </div>
              <div className="label mt-3 mb-1">Why it matters</div><p className="text-[12.5px]">{cur.significance}</p>
              <div className="label mt-3 mb-1">Relevant evidence</div><div className="flex flex-wrap gap-1">{cur.evidence.map((r: any, i: number) => <RefChip key={i} r={r} />)}{cur.incident_ids.map((i: string) => <RefChip key={i} r={{ type: 'incident', id: i }} />)}{cur.hypothesis_id && <RefChip r={{ type: 'hypothesis', id: cur.hypothesis_id }} />}</div>
              {cur.resolution && <><div className="label mt-3 mb-1">Resolution / notes</div><p className="text-[12.5px]">{cur.resolution}</p></>}
              <div className="mt-4"><Field label="Analyst note"><textarea className="input min-h-[60px]" value={res} onChange={(e) => setRes(e.target.value)} placeholder="What explains the conflict?" /></Field>
                <div className="flex flex-wrap gap-2 mt-2"><Button size="sm" onClick={() => decide('under_review')}>Under review</Button><Button size="sm" onClick={() => decide('resolved')} disabled={!res.trim()}>Resolved</Button><Button size="sm" onClick={() => decide('invalid')} disabled={!res.trim()}>Invalid contradiction</Button><Button size="sm" variant="ghost" onClick={() => decide('unresolved')}>Reopen</Button></div></div>
              <div className="text-2xs text-faint mt-3">Discovered {when(cur.created_at)}</div>
            </Panel>
          )}
        </div>
      </div>
    </>
  )
}
