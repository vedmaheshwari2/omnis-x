import { ArrowRight, Database, Inbox, Layers, Radar } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Bars, CONF_COLORS, SEV_COLORS } from '../components/charts'
import { Badge, Button, ConfidenceBadge, DemoBadge, EmptyState, ErrorState, Loading, PageHeader, Panel, SeverityBadge, Stat, StatusBadge } from '../components/ui'
import { api } from '../lib/api'
import { label, when } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useApp } from '../lib/store'

export function useLoadSample() {
  const { bump, toast, setInvestigationId } = useApp()
  const [busy, setBusy] = useState(false)
  const load = async () => {
    setBusy(true)
    try {
      const r = await api.post('/demo/load')
      setInvestigationId(r.investigation_id)
      bump()
      toast(`Sample investigation loaded: ${r.incident_ids.length} synthetic incidents analysed${r.ocr_available ? '' : ' (OCR unavailable — transcriptions used)'}.`, 'ok')
      return r
    } catch (e: any) { toast(e.message, 'error') } finally { setBusy(false) }
  }
  return { load, busy }
}

export default function CommandCenter() {
  const { data, error, loading, reload } = useApi<any>('/overview')
  const { load, busy } = useLoadSample()
  const nav = useNavigate()
  const [sevFilter, setSevFilter] = useState('')
  useEffect(() => { if (new URLSearchParams(location.search).get('sample') === '1') { load().then(() => nav('/', { replace: true })) } }, [])  // eslint-disable-line
  if (loading && !data) return <Loading rows={6} label="Assembling intelligence overview…" />
  if (error) return <ErrorState error={error} retry={reload} />
  const d = data!
  const I = d.intelligence
  if (I.total_incidents === 0) {
    return (
      <>
        <PageHeader title="Command Center" purpose="Live overview of incidents, relationships, contradictions and open questions — every number computed from stored records." />
        <div className="panel">
          <EmptyState icon={<Radar size={20} />} title="No intelligence yet" body="OMNIS X has no incidents. Load the fictional sample investigation to explore every feature, or submit your first suspicious message, URL, screenshot or document."
            action={<><Button variant="primary" busy={busy} onClick={load} icon={<Database size={15} />}>Load Sample Investigation</Button><Link to="/intake"><Button icon={<Inbox size={15} />}>Start a new investigation</Button></Link></>} />
        </div>
      </>
    )
  }
  return (
    <>
      <PageHeader title="Command Center" demo={d.demo} purpose="Live overview of the intelligence record. Counts are computed from stored data; nothing here is simulated activity."
        actions={<><Link to="/intake"><Button variant="primary" icon={<Inbox size={15} />}>New incident</Button></Link>{!d.demo && <Button busy={busy} onClick={load} icon={<Database size={15} />}>Load Sample Investigation</Button>}</>} />

      <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-8 gap-3 mb-4">
        <Stat label="Total incidents" value={I.total_incidents} />
        <Stat label="New incidents" value={I.new_incidents} hint={I.new_window} />
        <Stat label="Investigations active" value={I.investigations_in_progress} />
        <Stat label="Possible relationships" value={I.relationships} tone="cyan" />
        <Stat label="Awaiting verification" value={I.awaiting_verification} tone="amber" hint="Machine-assessed, no human decision yet" />
        <Stat label="Confirmed observations" value={I.confirmed_observations} tone="green" hint="Directly observed shared evidence" />
        <Stat label="Unresolved contradictions" value={I.unresolved_contradictions} tone="amber" />
        <Stat label="Open evidence gaps" value={I.open_gaps} tone="violet" />
      </div>

      <div className="grid xl:grid-cols-3 gap-4 mb-4">
        <Panel title="Threat overview" subtitle="Potential seriousness — not certainty" actions={sevFilter && <button className="link text-[12px]" onClick={() => setSevFilter('')}>clear</button>}>
          <Bars data={d.threat.map((t: any) => ({ ...t, name: t.name === 'informational' ? 'info' : t.name === 'unassessed' ? 'n/a' : t.name }))} colors={{ ...SEV_COLORS, info: 'faint', 'n/a': 'faint' }} height={190} />
          <div className="flex flex-wrap gap-1.5 mt-2">{d.threat.filter((t: any) => t.value).map((t: any) => <button key={t.name} onClick={() => nav(`/lab?severity=${t.name}`)}><SeverityBadge level={t.name} /></button>)}</div>
        </Panel>
        <Panel title="Confidence overview" subtitle="Strength of evidence behind each incident assessment">
          <Bars data={d.confidence} colors={CONF_COLORS} height={190} />
          <p className="text-2xs text-faint mt-2">Formula-based ordinal levels; not probabilities. Unverified machine assessments never exceed “high”.</p>
        </Panel>
        <Panel title="Investigation priority queue" subtitle="Impact · evidence quality · urgency · related reports · open questions">
          <ol className="space-y-2">
            {d.queue.map((q: any, i: number) => {
              const v = q.investigation
              return (
                <li key={i}>
                  <Link to={v ? `/lab?inv=${v.id}` : `/incidents/${q.incident.id}`} className="flex items-start gap-3 panel-raised px-3 py-2 hover:border-cyan/40">
                    <span className="mono text-faint pt-0.5">{i + 1}</span>
                    <div className="min-w-0 flex-1">
                      <div className="truncate font-medium text-[13px]">{v ? v.title : q.incident.title}</div>
                      <div className="flex flex-wrap gap-1 mt-1">
                        <SeverityBadge level={q.factors.potential_impact} />
                        {q.factors.evidence_quality && <ConfidenceBadge level={q.factors.evidence_quality} />}
                        {q.factors.related_reports !== undefined && <Badge>{q.factors.related_reports} reports</Badge>}
                        {q.factors.unresolved_questions > 0 && <Badge tone="amber">{q.factors.unresolved_questions} open questions</Badge>}
                      </div>
                    </div>
                    <span className="mono text-cyan text-[12px]" title="Priority score (relative ordering only)">{q.score}</span>
                  </Link>
                </li>
              )
            })}
          </ol>
        </Panel>
      </div>

      <div className="grid xl:grid-cols-3 gap-4 mb-4">
        <Panel className="xl:col-span-2" title="Relationship discovery" subtitle="Newly proposed relationships — each with its reason and current challenge status" actions={<Link to="/graph" className="link text-[12px]">Open graph</Link>}>
          {!d.relationships.length ? <p className="text-muted text-[12.5px]">No relationships proposed. NEXUS only proposes links it can explain.</p> : (
            <ul className="divide-y divide-line/60">
              {d.relationships.map((r: any) => (
                <li key={r.id} className="py-2.5 flex items-start gap-3">
                  <Link to={`/graph?rel=${r.id}`} className="mono text-cyan pt-0.5 shrink-0">{r.id}</Link>
                  <div className="min-w-0 flex-1">
                    <div className="text-[13px]"><Link className="link" to={`/incidents/${r.source_id}`}>{r.source_id}</Link> ↔ <Link className="link" to={`/incidents/${r.target_id}`}>{r.target_id}</Link> <span className="text-muted">· {r.nature === 'observed' ? 'directly observed' : 'inferred'} · {label(r.rel_type)}</span></div>
                    <div className="text-[12px] text-muted truncate">{r.explanation}</div>
                  </div>
                  <div className="flex flex-col items-end gap-1 shrink-0"><ConfidenceBadge level={r.confidence_level} /><StatusBadge status={r.verification_status} /></div>
                </li>
              ))}
            </ul>
          )}
        </Panel>
        <Panel title="Emerging patterns" subtitle="Campaign hypotheses formed from multiple incidents" tone="ai">
          {!d.patterns.length ? <p className="text-muted text-[12.5px]">No multi-incident pattern is currently supported (requires a connected cluster of three or more incidents).</p> :
            d.patterns.map((p: any) => (
              <Link key={p.id} to={`/challenge?h=${p.id}`} className="block panel-raised p-3 mb-2 hover:border-violet/40">
                <div className="flex items-center gap-2 mb-1"><Layers size={14} className="text-violet" /><span className="mono text-violet">{p.id}</span><ConfidenceBadge level={p.confidence} /><StatusBadge status={p.review_status} /></div>
                <div className="text-[12.5px]">{p.conclusion}</div>
                <div className="text-2xs text-faint mt-1">{p.members.length} member incidents · hypothesis, not a finding</div>
              </Link>
            ))}
        </Panel>
      </div>

      <div className="grid xl:grid-cols-3 gap-4">
        <Panel className="xl:col-span-2" title="Intelligence stream" subtitle="Most recent entries from the investigation event log" actions={<Link to="/timeline" className="link text-[12px]">Full timeline</Link>}>
          <ul className="space-y-1 max-h-[340px] overflow-y-auto pr-1">
            {d.stream.map((e: any) => (
              <li key={e.id} className="flex items-start gap-3 py-1">
                <span className="mono text-faint w-[118px] shrink-0">{when(e.at)}</span>
                <Badge tone={e.actor === 'ANALYST' ? 'green' : e.actor === 'VERITAS' ? 'amber' : e.actor === 'NEXUS' ? 'cyan' : 'gray'}>{e.actor}</Badge>
                <span className="text-[12.5px] min-w-0">{e.title}{e.is_synthetic && <span className="text-2xs text-amber ml-1.5">synthetic</span>}</span>
              </li>
            ))}
          </ul>
        </Panel>
        <Panel title="Investigation activity" subtitle="Recently updated investigations">
          {d.activity.map((v: any) => (
            <Link key={v.id} to={`/lab?inv=${v.id}`} className="block py-2 border-b border-line/50 last:border-0 group">
              <div className="flex items-center gap-2"><span className="mono text-cyan">{v.id}</span>{v.is_synthetic && <DemoBadge />}<ArrowRight size={13} className="ml-auto text-faint group-hover:text-cyan" /></div>
              <div className="text-[12.5px] truncate">{v.title}</div>
              <div className="flex gap-1 mt-1"><SeverityBadge level={v.severity} /><ConfidenceBadge level={v.confidence_level} /><Badge tone="violet">{label(v.completeness_level)}</Badge></div>
            </Link>
          ))}
        </Panel>
      </div>
    </>
  )
}
