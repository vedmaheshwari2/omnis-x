import clsx from 'clsx'
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Badge, ConfidenceBadge, ErrorState, InvestigationPicker, Loading, NeedsData, PageHeader, Panel, RefChip, Select, StatusBadge } from '../components/ui'
import { label, when } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useApp } from '../lib/store'

const GROUPS: Record<string, string[]> = {
  all: [], submissions: ['incident_submitted', 'evidence_ingested', 'evidence_added', 'ocr_performed'], analysis: ['indicators_extracted', 'dna_created', 'analysis_completed', 'hypothesis_challenged', 'confidence_changed'],
  relationships: ['relationship_proposed', 'relationship_challenged', 'relationship_rejected'], contradictions: ['contradiction_discovered', 'evidence_gap_identified'], human: ['human_review', 'relationship_rejected', 'status_changed', 'report_generated'],
}
const ACTOR_TONE: Record<string, string> = { ANALYST: 'green', VERITAS: 'amber', NEXUS: 'cyan', SPECTRA: 'blue', LINGUA: 'blue', SENTINEL: 'blue', ATLAS: 'violet', INTAKE: 'gray', ORACLE: 'gray' }

export default function TimelinePage() {
  const { investigationId } = useApp()
  const { data, error, loading, reload } = useApi<any>(investigationId ? `/timeline?investigation_id=${investigationId}` : null, [investigationId])
  const [group, setGroup] = useState('all')
  const evs = data?.events || []
  const [idx, setIdx] = useState(0)
  useEffect(() => { setIdx(Math.max(0, evs.length - 1)) }, [evs.length])
  const at = evs[idx]?.at
  const { data: snap } = useApi<any>(investigationId && at ? `/timeline/snapshot?investigation_id=${investigationId}&at=${encodeURIComponent(at)}` : null, [at])
  const filtered = useMemo(() => evs.map((e: any, i: number) => ({ ...e, i })).filter((e: any) => group === 'all' || GROUPS[group].includes(e.type)), [evs, group])
  if (!investigationId) return <><PageHeader title="Timeline" purpose="Investigation time machine." /><NeedsData /></>
  if (loading && !data) return <Loading rows={6} />
  if (error) return <ErrorState error={error} retry={reload} />
  const synthetic = evs.some((e: any) => e.is_synthetic)
  return (
    <>
      <PageHeader title="Timeline · Investigation Time Machine" demo={synthetic} question={0} purpose="Move through the investigation to see exactly what was known at each moment — and what was only discovered later." actions={<InvestigationPicker />} />
      <Panel className="mb-4" title={at ? `State at ${when(at, true)}` : 'No events'} subtitle={evs[idx]?.title}>
        <input type="range" min={0} max={Math.max(0, evs.length - 1)} value={idx} onChange={(e) => setIdx(Number(e.target.value))} className="w-full accent-cyan" aria-label="Timeline position" />
        <div className="flex justify-between text-2xs text-faint mono mt-1"><span>{when(evs[0]?.at)}</span><span>event {idx + 1} / {evs.length}</span><span>{when(evs[evs.length - 1]?.at)}</span></div>
        {snap && (
          <div className="grid md:grid-cols-2 gap-4 mt-4">
            <div className="rounded border border-cyan/30 bg-cyan/[0.04] p-3">
              <div className="label text-cyan mb-2">Known at this time</div>
              <div className="flex flex-wrap gap-1.5 mb-2"><Badge tone="cyan">{snap.known.incidents.length} incidents</Badge><Badge>{snap.known.indicators} indicators</Badge><Badge>{snap.known.relationships.length} relationships</Badge><Badge tone="amber">{snap.known.contradictions.length} contradictions</Badge><Badge tone="violet">{snap.known.gaps.length} gaps</Badge></div>
              {snap.known.relationships.length > 0 && <><div className="label mb-1">Relationships as they stood then</div>
                <ul className="space-y-1 mb-2">{snap.known.relationships.map((r: any) => <li key={r.id} className="text-[12px] flex flex-wrap items-center gap-1.5"><RefChip r={{ type: 'relationship', id: r.id }} />{r.source_id}↔{r.target_id}<StatusBadge status={r.status_then || 'proposed'} />{r.confidence_then && <ConfidenceBadge level={r.confidence_then} prefix={false} />}{r.status_now !== r.status_then && <span className="text-2xs text-faint">(now: {label(r.status_now)})</span>}</li>)}</ul></>}
              {snap.known.hypotheses.filter((h: any) => h.kind !== 'classification').map((h: any) => (
                <div key={h.id} className="text-[12px] mb-1.5"><RefChip r={{ type: 'hypothesis', id: h.id }} /> then: <ConfidenceBadge level={h.confidence_then || 'very_low'} prefix={false} /> {h.changed_since && <span className="text-amber text-2xs">changed later → {label(h.confidence_now)}</span>}<div className="text-muted">{h.conclusion_then}</div></div>
              ))}
            </div>
            <div className="rounded border border-dashed border-linestrong p-3 opacity-90">
              <div className="label mb-2">Discovered later (not known at this time)</div>
              {Object.values(snap.discovered_later).every((v: any) => !v.length) ? <p className="text-[12.5px] text-muted">Nothing — this is the present state.</p> : <>
                <div className="flex flex-wrap gap-1.5 mb-2"><Badge>{snap.discovered_later.incidents.length} incidents</Badge><Badge>{snap.discovered_later.relationships.length} relationships</Badge><Badge>{snap.discovered_later.contradictions.length} contradictions</Badge><Badge>{snap.discovered_later.gaps.length} gaps</Badge></div>
                <ul className="space-y-0.5">{snap.discovered_later.incidents.map((i: any) => <li key={i.id} className="text-[12px] text-muted"><span className="mono">{i.id}</span> {i.title} <span className="text-faint">({when(i.submitted_at)})</span></li>)}
                  {snap.discovered_later.relationships.map((r: any) => <li key={r.id} className="text-[12px] text-muted"><span className="mono">{r.id}</span> {r.source_id}↔{r.target_id} <span className="text-faint">({when(r.created_at)})</span></li>)}</ul>
              </>}
            </div>
          </div>
        )}
      </Panel>
      <Panel title="Event log" subtitle={`${evs.length} recorded events. Click an event to move the time machine there.`} actions={<Select className="w-48" value={group} onChange={setGroup} options={Object.keys(GROUPS).map((g) => ({ value: g, label: g === 'all' ? 'All events' : label(g) }))} />}>
        <ol className="relative border-l border-line ml-2">
          {filtered.map((e: any) => (
            <li key={e.id} className="ml-4 py-1.5">
              <span className={clsx('absolute -left-[5px] mt-1.5 h-2.5 w-2.5 rounded-full border', e.i <= idx ? 'bg-cyan border-cyan' : 'bg-bg border-linestrong')} />
              <button onClick={() => setIdx(e.i)} className={clsx('text-left w-full rounded px-2 py-1 hover:bg-raised', e.i === idx && 'bg-cyan/10', e.i > idx && 'opacity-50')}>
                <div className="flex flex-wrap items-center gap-2"><span className="mono text-faint">{when(e.at)}</span><Badge tone={ACTOR_TONE[e.actor] || 'gray'}>{e.actor}</Badge><span className="text-[13px]">{e.title}</span>{e.user_handle && <span className="text-2xs text-muted">by {e.user_handle}</span>}{e.is_synthetic && <span className="text-2xs text-amber">synthetic</span>}</div>
                {e.description && <div className="text-[12px] text-muted mt-0.5">{e.description}</div>}
              </button>
            </li>
          ))}
        </ol>
        <p className="text-2xs text-faint mt-3">Sample events were produced by the real pipeline under a simulated clock; analyst decisions in the sample are scripted. See <Link to="/replay" className="link">Investigation Replay</Link> for a step-by-step reconstruction.</p>
      </Panel>
    </>
  )
}
