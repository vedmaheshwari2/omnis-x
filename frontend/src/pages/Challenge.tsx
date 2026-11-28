import clsx from 'clsx'
import { motion } from 'framer-motion'
import { ArrowDown, FileUp } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Lines } from '../components/charts'
import { Badge, Button, ConfidenceBadge, EmptyState, ErrorState, Field, FindingList, InvestigationPicker, Loading, NeedsData, PageHeader, Panel, RefChip, Select, StatusBadge } from '../components/ui'
import { api } from '../lib/api'
import { label, when } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useApp } from '../lib/store'

const STAGES = ['Observation', 'Hypothesis', 'Supporting evidence', 'Contradicting evidence', 'Alternative explanations', 'Missing evidence', 'Confidence', 'Conclusion', 'Human review']

export default function Challenge() {
  const [sp, setSp] = useSearchParams()
  const { investigationId } = useApp()
  const [kind, setKind] = useState('campaign,relationship')
  const { data: list, error, loading } = useApi<any[]>(investigationId ? `/hypotheses?investigation_id=${investigationId}&kind=${kind}` : null, [investigationId, kind])
  const hid = sp.get('h') || list?.[0]?.id
  if (!investigationId) return <><PageHeader title="Self-Challenging Engine" purpose="Hypotheses that argue with themselves." /><NeedsData /></>
  return (
    <>
      <PageHeader title="Self-Challenging Intelligence Engine" question={2} purpose="Every hypothesis is first scored on supporting evidence, then actively challenged with contradictions, alternative explanations and missing evidence. Self-challenge reduces error — it does not guarantee accuracy." actions={<InvestigationPicker />} />
      <div className="grid xl:grid-cols-[320px_1fr] gap-4">
        <Panel title="Hypotheses" actions={<Select className="w-36" value={kind} onChange={setKind} options={[['campaign,relationship', 'Links & campaigns'], ['classification', 'Classifications'], ['campaign,relationship,classification', 'All']].map(([v, l]) => ({ value: v, label: l }))} />} bodyClass="p-2 max-h-[78vh] overflow-y-auto">
          {error && <ErrorState error={error} />}
          {loading && !list ? <Loading /> : !list?.length ? <EmptyState title="No hypotheses" /> : list.map((h) => (
            <button key={h.id} onClick={() => setSp({ h: h.id })} className={clsx('w-full text-left rounded px-2.5 py-2 mb-1 border', h.id === hid ? 'border-violet/50 bg-violet/10' : 'border-transparent hover:bg-raised')}>
              <div className="flex items-center gap-1.5"><span className="mono text-violet text-[11.5px]">{h.id}</span><Badge>{h.kind}</Badge><span className="ml-auto"><ConfidenceBadge level={h.confidence_level} prefix={false} /></span></div>
              <div className="text-[12px] mt-1 line-clamp-2">{h.statement}</div>
              <div className="flex gap-1 mt-1"><StatusBadge status={h.review_status} />{h.status === 'superseded' && <StatusBadge status="superseded" />}</div>
            </button>
          ))}
        </Panel>
        {hid ? <HypothesisCard id={hid} /> : <div className="panel"><EmptyState title="Select a hypothesis" /></div>}
      </div>
    </>
  )
}

function HypothesisCard({ id }: { id: string }) {
  const { data: h, error, loading, reload } = useApi<any>(`/hypotheses/${id}`, [id])
  const { bump, toast } = useApp()
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState('')
  const [reveal, setReveal] = useState(9)
  useEffect(() => { setReveal(9) }, [id])
  if (loading && !h) return <Loading rows={6} />
  if (error) return <ErrorState error={error} retry={reload} />
  const s = h.stages
  const conf = s.confidence || {}
  const decide = async (decision: string) => {
    setBusy(decision)
    try {
      const r = await api.post('/reviews', { target_type: h.relationship_id ? 'relationship' : 'hypothesis', target_id: h.relationship_id || h.id, decision, reasoning: reason })
      toast(r?.status === 'verification_requested' ? `${h.id}: verification requested — a second investigator must confirm it (two-person rule)` : `${h.id}: ${label(decision)} recorded`, 'ok'); setReason(''); bump()
    } catch (e: any) { toast(e.message, 'error') } finally { setBusy('') }
  }
  const hist = h.history.map((x: any) => ({ at: `${x.stage} · ${when(x.at)}`, confidence: Math.round(x.confidence * 100) }))
  const block = (n: number, title: string, body: ReactNode, tone?: string) => n < reveal && (
    <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className={clsx('rounded border p-3', tone === 'warn' ? 'border-amber/30 bg-amber/[0.03]' : tone === 'ai' ? 'border-violet/30 bg-violet/[0.03]' : 'border-line bg-raised/50')}>
      <div className="label mb-1.5">Stage {n + 1} · {title}</div>{body}
    </motion.div>
  )
  return (
    <div className="space-y-4">
      <Panel title={<span className="flex items-center gap-2"><span className="mono text-violet">{h.id}</span>Hypothesis card</span>} subtitle={h.statement} tone="ai"
        actions={<><ConfidenceBadge level={h.confidence_level} /><StatusBadge status={h.review_status} /><Button size="sm" variant="ghost" onClick={() => { setReveal(0); STAGES.forEach((_, i) => setTimeout(() => setReveal(i + 1), 280 * (i + 1))) }}>Replay reasoning</Button></>}>
        <div className="flex flex-wrap gap-1.5 mb-3">{h.incidents.map((i: any) => <RefChip key={i.id} r={{ type: 'incident', id: i.id, label: `${i.id} · ${i.title.slice(0, 28)}` }} />)}{h.relationship_id && <RefChip r={{ type: 'relationship', id: h.relationship_id }} />}</div>
        <div className="grid lg:grid-cols-2 gap-3">
          {block(0, 'Observation — facts only', <FindingList items={s.observation} />)}
          {block(1, 'Hypothesis', <p className="text-[13.5px]">{s.hypothesis}</p>, 'ai')}
          {block(2, 'Supporting evidence', <FindingList items={s.supporting} />)}
          {block(3, 'Contradicting evidence — actively searched', <FindingList items={s.contradicting} empty="No contradicting evidence found. That is not proof the hypothesis is right." />, 'warn')}
          {block(4, 'Alternative explanations', <ul className="space-y-1.5">{s.alternatives?.map((a: any) => <li key={a.explanation} className="text-[12.5px]"><Badge tone={a.plausibility === 'high' ? 'amber' : a.plausibility === 'moderate' ? 'blue' : 'gray'}>{a.plausibility}</Badge> <b>{a.explanation}</b><div className="text-muted text-[12px]">{a.why}</div></li>)}</ul>)}
          {block(5, 'Missing evidence that would discriminate', <ul className="space-y-1.5">{s.missing?.map((g: any) => <li key={g.key} className="text-[12.5px]"><b>{g.title}</b><div className="text-muted text-[12px]">{g.why}</div></li>)}</ul>)}
        </div>
        {reveal > 6 && (
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="mt-3 rounded border border-cyan/30 p-3">
            <div className="label mb-2">Stage 7 · Confidence — quality, independence, relevance, consistency</div>
            <div className="flex flex-wrap items-center gap-3">
              <div className="text-center"><div className="label">Initial (support only)</div><ConfidenceBadge level={conf.initial_level || 'very_low'} prefix={false} /><div className="mono text-faint text-2xs">{conf.initial?.toFixed?.(2)}</div></div>
              <ArrowDown className="-rotate-90 text-faint" size={16} />
              <div className="text-center"><div className="label">After challenge</div><ConfidenceBadge level={conf.level || h.confidence_level} prefix={false} /><div className="mono text-faint text-2xs">{conf.score?.toFixed?.(2)}</div></div>
              <div className="flex flex-wrap gap-1.5 ml-2">{Object.entries(conf.factors || {}).map(([k, v]: any) => <Badge key={k}>{label(k)}: {Array.isArray(v) ? v.join(', ') : String(v)}</Badge>)}</div>
            </div>
            <p className="text-2xs text-faint mt-2">{conf.note}</p>
          </motion.div>
        )}
        {reveal > 7 && <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="mt-3 rounded border border-violet/30 bg-violet/[0.04] p-3"><div className="label mb-1">Stage 8 · Carefully worded conclusion</div><p className="text-[14px]">{h.conclusion}</p>
          {s.coincidence && <p className="text-[12px] text-muted mt-1">Coincidence Detector: <b>{s.coincidence.label}</b> — {s.coincidence.reasoning?.join(' ')}</p>}</motion.div>}
      </Panel>
      <div className="grid lg:grid-cols-2 gap-4">
        <Panel title="Stage 9 · Human review" subtitle="Decisions are recorded with reasoning and never overwritten by the machine.">
          <Field label="Reasoning"><textarea className="input min-h-[70px]" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Why are you making this decision?" /></Field>
          <div className="flex flex-wrap gap-2 mt-3">
            <Button busy={busy === 'accept'} onClick={() => decide('accept')}>Accept for further investigation</Button>
            <Button busy={busy === 'unresolved'} onClick={() => decide('unresolved')}>Mark unresolved</Button>
            <Button variant="danger" busy={busy === 'reject'} onClick={() => decide('reject')}>Reject</Button>
            {h.relationship_id && <Button variant="ai" busy={busy === 'verify'} disabled={reason.trim().length < 10} onClick={() => decide('verify')} title="Two-person rule: the first verify requests verification; a different investigator confirms it">{h.review_status === 'verification_requested' || h.history?.at(-1)?.status === 'verification_requested' ? 'Confirm verification (second investigator)' : 'Request verification'}</Button>}
            {h.relationship_id && <p className="text-2xs text-faint w-full">Two-person rule: verifying needs two different investigators — one requests, another confirms.</p>}
            <Link to={`/incidents/${h.incident_ids[0]}`}><Button variant="ghost" icon={<FileUp size={14} />}>Add evidence</Button></Link>
          </div>
          {h.reviews.length > 0 && <ul className="mt-3 space-y-1">{h.reviews.map((r: any, i: number) => <li key={i} className="text-[12px]"><span className="mono text-faint">{when(r.at)}</span> <StatusBadge status={r.decision === 'reject' ? 'rejected' : r.decision === 'accept' ? 'accepted' : r.decision} /> {r.reviewer}: <span className="text-muted">{r.reasoning}</span></li>)}</ul>}
        </Panel>
        <Panel title="Hypothesis evolution timeline" subtitle="How confidence and wording changed as evidence was added">
          <Lines data={hist} x="at" keys={['confidence']} height={150} />
          <ol className="mt-2 space-y-2">{h.history.map((x: any, i: number) => (
            <li key={i} className="border-l-2 border-violet/40 pl-3"><div className="flex items-center gap-2 text-[12px]"><span className="mono text-faint">{when(x.at)}</span><Badge>{x.stage}</Badge><ConfidenceBadge level={x.level} prefix={false} /></div>
              <div className="text-[12.5px] mt-0.5">“{x.conclusion}”</div><div className="text-[11.5px] text-muted">{x.reason}</div></li>
          ))}</ol>
        </Panel>
      </div>
    </div>
  )
}
