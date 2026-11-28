import { useState } from 'react'
import { Bars, CONF_COLORS, Lines, SEV_COLORS } from '../components/charts'
import { Badge, DemoBadge, ErrorState, InvestigationPicker, Loading, NeedsData, PageHeader, Panel, Select, Stat } from '../components/ui'
import { label } from '../lib/format'
import { useApi } from '../lib/hooks'
import { qs } from '../lib/api'
import { useApp } from '../lib/store'

export default function Analytics() {
  const { investigationId } = useApp()
  const [days, setDays] = useState('')
  const [scope, setScope] = useState('inv')
  const { data: d, error, loading, reload } = useApi<any>(`/analytics${qs({ days, investigation_id: scope === 'inv' ? investigationId : '' })}`, [days, scope, investigationId])
  if (loading && !d) return <Loading rows={6} />
  if (error) return <ErrorState error={error} retry={reload} />
  if (!d.scope.incidents) return <><PageHeader title="Analytics" purpose="Pattern discovery from stored records." /><NeedsData /></>
  const conf = d.confidence_trend.map((p: any) => ({ at: p.at.slice(5, 16).replace('T', ' '), score: Math.round(p.score * 100), id: p.incident_id }))
  return (
    <>
      <PageHeader title="Analytics & Pattern Discovery" purpose="All charts are computed from the database. Counts are small and shown as counts — no extrapolation or false precision." demo={d.scope.contains_demo_data}
        actions={<><Select className="w-44" value={scope} onChange={setScope} options={[{ value: 'inv', label: 'Current investigation' }, { value: 'all', label: 'All investigations' }]} />{scope === 'inv' && <InvestigationPicker />}
          <Select className="w-36" value={days} onChange={setDays} options={[['', 'All time'], ['1', 'Last 24 h'], ['3', 'Last 3 days'], ['7', 'Last 7 days'], ['30', 'Last 30 days']].map(([v, l]) => ({ value: v, label: l }))} /></>} />
      {d.scope.contains_demo_data && <div className="mb-3"><DemoBadge text="DEMO DATA — synthetic sample included in these charts" /></div>}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4"><Stat label="Incidents in scope" value={d.scope.incidents} /><Stat label="Relationships" value={d.relationship_patterns.by_nature.reduce((s: number, x: any) => s + x.value, 0)} tone="cyan" />
        <Stat label="Contradictions" value={d.contradiction_types.reduce((s: number, x: any) => s + x.value, 0)} tone="amber" /><Stat label="Recurring indicators" value={d.recurring_indicators.length} tone="violet" hint="Seen in ≥2 incidents" /></div>
      <div className="grid lg:grid-cols-2 xl:grid-cols-3 gap-4">
        <Panel title="Incident trend" subtitle="Submitted vs observed, per day"><Lines data={d.incident_trend.map((x: any) => ({ ...x, day: x.day.slice(5) }))} x="day" keys={['submitted', 'observed']} /></Panel>
        <Panel title="Assessed category distribution"><Bars data={d.category_distribution} horizontal height={220} /></Panel>
        <Panel title="Severity distribution"><Bars data={d.severity_distribution} colors={SEV_COLORS} height={220} /></Panel>
        <Panel title="Temporal pattern" subtitle="Hour of observation (UTC)"><Bars data={d.hour_of_day.map((h: any) => ({ name: String(h.hour), value: h.count }))} height={200} color="violet" /></Panel>
        <Panel title="Language distribution"><Bars data={d.language_distribution} horizontal height={200} color="info" /></Panel>
        <Panel title="Brand impersonation patterns" subtitle="Organisations referenced (a claim, not verification)"><Bars data={d.brand_impersonation} horizontal height={200} color="amber" /></Panel>
        <Panel title="Indicator frequency"><Bars data={d.indicator_types} horizontal height={200} />
          <div className="label mt-3 mb-1">Recurring indicators</div><ul className="space-y-1">{d.recurring_indicators.map((i: any) => <li key={i.value} className="text-[12px] flex gap-2"><Badge>{label(i.type)}</Badge><span className="mono truncate flex-1">{i.value}</span><span className="mono text-cyan">{i.incidents}</span></li>)}</ul></Panel>
        <Panel title="Relationship patterns"><div className="grid grid-cols-2 gap-2"><div><div className="label">By nature</div><Bars data={d.relationship_patterns.by_nature} height={140} /></div><div><div className="label">By status</div><Bars data={d.relationship_patterns.by_status} height={140} color="ok" /></div></div>
          <div className="label mt-2">By confidence</div><Bars data={d.relationship_patterns.by_confidence} colors={CONF_COLORS} height={130} /></Panel>
        <Panel title="Investigation activity" subtitle="Events per day by engine / analyst"><Lines area data={d.investigation_activity.map((x: any) => ({ ...x, day: x.day.slice(5) }))} x="day" keys={d.activity_actors} height={240} /></Panel>
        <Panel title="Confidence trend" subtitle="Each point is a recorded confidence change"><Lines data={conf} x="at" keys={['score']} height={200} /></Panel>
        <Panel title="Contradiction trends"><Bars data={d.contradiction_types} horizontal height={150} color="amber" /><div className="label mt-2">Status</div><Bars data={d.contradiction_status} height={120} color="amber" /></Panel>
        <Panel title="Community reporting trend"><Lines data={d.community_trend.map((x: any) => ({ ...x, day: x.day.slice(5) }))} x="day" keys={['reports']} height={200} /></Panel>
      </div>
    </>
  )
}
