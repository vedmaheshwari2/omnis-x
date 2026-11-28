import clsx from 'clsx'
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Badge, Button, ConfidenceBadge, EmptyState, ErrorState, FindingList, InvestigationPicker, Loading, NeedsData, PageHeader, Panel, Select, StatusBadge } from '../components/ui'
import { label, pct } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useApp } from '../lib/store'

const VERDICT_TONE: Record<string, string> = { supported: 'border-cyan/50 text-cyan', unresolved: 'border-amber/50 text-amber', weak_possible: 'border-linestrong text-muted', insufficient_information: 'border-linestrong text-faint' }
const RATING_TONE: Record<string, string> = { 'highly distinctive': 'green', 'somewhat distinctive': 'blue', generic: 'gray' }

export default function Coincidence() {
  const [sp, setSp] = useSearchParams()
  const { investigationId } = useApp()
  const { data: inv } = useApi<any>(investigationId ? `/investigations/${investigationId}` : null, [investigationId])
  const { data: cand } = useApi<any>(investigationId ? `/coincidence/candidates?investigation_id=${investigationId}` : null, [investigationId])
  const [a, setA] = useState(sp.get('a') || '')
  const [b, setB] = useState(sp.get('b') || '')
  useEffect(() => { if (!a && inv?.incidents?.length > 1) { setA(inv.incidents[0].id); setB(inv.incidents[5]?.id || inv.incidents[1].id) } }, [inv])  // eslint-disable-line
  const ready = a && b && a !== b
  const { data, error, loading } = useApi<any>(ready ? `/coincidence?a=${a}&b=${b}` : null, [a, b])
  if (!investigationId) return <><PageHeader title="Coincidence Detector" purpose="Challenge apparent relationships." /><NeedsData /></>
  const opts = (inv?.incidents || []).map((i: any) => ({ value: i.id, label: `${i.id} · ${i.title.slice(0, 40)}` }))
  const pick = (x: string, y: string) => { setA(x); setB(y); setSp({ a: x, b: y }) }
  const r = data?.assessment
  return (
    <>
      <PageHeader title="Coincidence Detector" question={2} purpose="When two incidents look alike, OMNIS asks whether the similarity is generic or distinctive, independent or duplicated, and what else could explain it. It never automatically declares incidents connected or coincidental." actions={<InvestigationPicker />} />
      <div className="grid xl:grid-cols-[1fr_340px] gap-4">
        <div className="space-y-4">
          <div className="panel p-3 flex flex-wrap items-center gap-2"><Select className="w-72" value={a} onChange={(v) => pick(v, b)} options={opts} /><span className="text-faint">vs</span><Select className="w-72" value={b} onChange={(v) => pick(a, v)} options={opts} /></div>
          {error && <ErrorState error={error} />}
          {!ready ? <div className="panel"><EmptyState title="Choose two different incidents" /></div> : loading && !data ? <Loading rows={5} label="Challenging the apparent relationship…" /> : r && (
            <>
              <div className={clsx('panel p-4 border-2', VERDICT_TONE[r.assessment])}>
                <div className="label">Coincidence assessment</div>
                <div className="text-[22px] font-semibold mt-1">{r.assessment_label}</div>
                <ul className="mt-2 space-y-1 text-[13px] text-ink">{r.reasoning.map((x: string) => <li key={x}>· {x}</li>)}</ul>
                <div className="flex flex-wrap gap-2 mt-3 text-[12px]"><Badge>text cosine {r.text_cosine.toFixed(2)}</Badge><Badge>DNA {pct(r.dna_overall)}</Badge><Badge>intent {pct(r.dna_intent)}</Badge>
                  {data.relationship ? <><Link className="link" to={`/graph?rel=${data.relationship.id}`}>{data.relationship.id}</Link><StatusBadge status={data.relationship.verification_status} /><ConfidenceBadge level={data.relationship.confidence_level} /></> : <Badge tone="gray">NEXUS: {data.decision.create ? 'would propose' : 'no relationship proposed'}</Badge>}</div>
                {!data.decision.create && data.decision.reason && <p className="text-[12px] text-muted mt-2">{data.decision.reason}</p>}
              </div>
              <div className="grid lg:grid-cols-2 gap-4">
                <Panel title="Similarity — what is similar?"><ul className="space-y-1">{r.similarity.length ? r.similarity.map((s: any) => <li key={s.feature} className="text-[12.5px] flex gap-2"><Badge tone={s.kind === 'observed' ? 'green' : s.kind === 'inferred' ? 'blue' : 'gray'}>{s.kind}</Badge>{s.feature}</li>) : <li className="text-muted text-[12.5px]">Nothing meaningful.</li>}</ul></Panel>
                <Panel title="Distinctiveness — how meaningful is it?">
                  <ul className="space-y-1.5 max-h-72 overflow-y-auto">{r.distinctiveness.map((d: any, i: number) => <li key={i} className="text-[12.5px]"><Badge tone={RATING_TONE[d.rating]}>{d.rating}</Badge> {d.feature}<div className="text-[11.5px] text-muted">{d.why}</div></li>)}</ul>
                </Panel>
                <Panel title="Independence, timing & single-feature check">
                  <ul className="text-[12.5px] space-y-1.5">
                    <li><span className="label mr-1">Independent evidence families</span>{r.independence.independent_families.join(', ') || 'none'}</li>
                    {r.independence.concern && <li className="text-amber">{r.independence.concern}</li>}
                    <li><span className="label mr-1">Rests on one weak feature</span>{r.single_weak_feature ? 'yes' : 'no'}</li>
                    <li><span className="label mr-1">Timing</span>{r.timing.close ? `${r.timing.hours} hours apart` : 'not close in time / unknown'} — {r.timing.matters}</li>
                  </ul>
                </Panel>
                <Panel title="Alternative explanations — could it be unrelated?">
                  <ul className="space-y-1.5">{r.alternative_explanations.length ? r.alternative_explanations.map((x: any) => <li key={x.explanation} className="text-[12.5px]"><Badge tone={x.plausibility === 'high' ? 'amber' : x.plausibility === 'moderate' ? 'blue' : 'gray'}>{x.plausibility}</Badge> <b>{x.explanation}</b><div className="text-[11.5px] text-muted">{x.why}</div></li>) : <li className="text-muted text-[12.5px]">None identified.</li>}</ul>
                </Panel>
                <Panel title="Relationship evidence — what actually connects them?"><ul className="list-disc pl-4 text-[12.5px] space-y-1">{r.relationship_evidence.map((x: string) => <li key={x}>{x}</li>)}</ul></Panel>
                <Panel title="Contradictions" tone="warn"><FindingList items={r.contradictions} empty="No contradicting observations." /></Panel>
              </div>
            </>
          )}
        </div>
        <div className="space-y-4">
          <Panel title="Proposed relationships" subtitle="Click to challenge">
            {cand?.relationships?.map((c: any) => (
              <button key={c.id} onClick={() => pick(c.pair[0], c.pair[1])} className={clsx('w-full text-left panel-raised px-2.5 py-2 mb-1.5', a === c.pair[0] && b === c.pair[1] && 'border-cyan/50')}>
                <div className="flex items-center gap-1.5"><span className="mono text-cyan text-[11.5px]">{c.id}</span><span className="mono text-[11.5px]">{c.pair.join(' ↔ ')}</span></div>
                <div className="flex gap-1 mt-1"><Badge>{c.assessment_label}</Badge><StatusBadge status={c.verification_status} /></div>
              </button>
            ))}
          </Panel>
          <Panel title="Candidates NEXUS declined" subtitle="Pairs with some similarity that were not proposed as relationships">
            <ul className="max-h-[420px] overflow-y-auto space-y-1.5">{cand?.suppressed?.map((s: any) => (
              <li key={s.pair.join()}><button onClick={() => pick(s.pair[0], s.pair[1])} className="w-full text-left rounded px-2 py-1.5 hover:bg-raised">
                <div className="mono text-[11.5px]">{s.pair.join(' ↔ ')}</div><div className="text-[11.5px] text-muted">{s.reason}</div></button></li>
            ))}</ul>
          </Panel>
          <Button variant="ghost" onClick={() => pick(b, a)}>Swap</Button>
        </div>
      </div>
    </>
  )
}
