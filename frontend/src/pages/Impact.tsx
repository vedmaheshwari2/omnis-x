import { useEffect, useState } from 'react'
import { Badge, Button, ConfidenceBadge, ErrorState, Field, InvestigationPicker, Loading, NeedsData, PageHeader, Panel, RefChip, Select } from '../components/ui'
import { api } from '../lib/api'
import { label } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useApp } from '../lib/store'

const LEVELS = ['none', 'low', 'moderate', 'high']
const AUD = ['students', 'customers', 'employees', 'organizations', 'general_public']

export default function Impact() {
  const { investigationId, toast } = useApp()
  const { data: inv } = useApi<any>(investigationId ? `/investigations/${investigationId}` : null, [investigationId])
  const [scope, setScope] = useState('')
  const [a, setA] = useState<any>({ audience: 'students', audience_size: 2000, interaction_rate_low: 1, interaction_rate_high: 3 })
  const [res, setRes] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const run = async (save = false) => {
    setBusy(true); setErr(null)
    try { setRes(await api.post('/impact', { ...(scope ? { incident_id: scope } : { investigation_id: investigationId }), assumptions: a, save })); if (save) toast('Assumptions saved to incident', 'ok') } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }
  useEffect(() => { if (investigationId) run() }, [investigationId, scope])  // eslint-disable-line
  if (!investigationId) return <><PageHeader title="Human Impact Simulator" purpose="Assumption-driven potential impact." /><NeedsData /></>
  return (
    <>
      <PageHeader title="Human Impact Simulator" purpose="Explore what could happen under explicit assumptions. Scenarios are hypothetical: they never claim that harm has occurred." actions={<InvestigationPicker />} />
      <div className="grid xl:grid-cols-[340px_1fr] gap-4">
        <Panel title="Assumptions" subtitle="Every number here is an analyst assumption, not a measurement.">
          <div className="space-y-3">
            <Field label="Scope"><Select value={scope} onChange={setScope} options={[{ value: '', label: 'Whole investigation (most severe incident)' }, ...(inv?.incidents || []).map((i: any) => ({ value: i.id, label: `${i.id} · ${i.title.slice(0, 32)}` }))]} /></Field>
            <Field label="Potential audience"><Select value={a.audience} onChange={(v) => setA({ ...a, audience: v })} options={AUD.map((x) => ({ value: x, label: label(x) }))} /></Field>
            <Field label={`Estimated recipients: ${Number(a.audience_size).toLocaleString()}`}><input type="range" min={0} max={50000} step={100} value={a.audience_size} onChange={(e) => setA({ ...a, audience_size: Number(e.target.value) })} className="w-full accent-cyan" /></Field>
            <Field label={`Interaction rate: ${a.interaction_rate_low}% – ${a.interaction_rate_high}%`} hint="Share of recipients who might click or reply. Unknown — choose a range.">
              <div className="flex gap-2"><input type="number" min={0} max={100} className="input" value={a.interaction_rate_low} onChange={(e) => setA({ ...a, interaction_rate_low: Number(e.target.value) })} /><input type="number" min={0} max={100} className="input" value={a.interaction_rate_high} onChange={(e) => setA({ ...a, interaction_rate_high: Number(e.target.value) })} /></div>
            </Field>
            <div className="flex gap-2"><Button variant="primary" busy={busy} onClick={() => run()}>Simulate</Button>{scope && <Button onClick={() => run(true)}>Save assumptions</Button>}</div>
          </div>
        </Panel>
        <div className="space-y-4">
          {err && <ErrorState error={err} />}
          {!res ? <Loading rows={4} /> : <>
            <div className="panel p-3 border-amber/30 text-[12.5px]"><b className="text-amber">Hypothetical.</b> {res.disclaimer} Basis: <RefChip r={{ type: 'incident', id: res.basis_incident.id }} /> ({res.basis_incident.severity} severity, {label(res.basis_incident.confidence_level)} confidence).</div>
            <div className="grid lg:grid-cols-2 gap-4">
              {res.scenarios.map((s: any) => (
                <Panel key={s.key} title={s.title} subtitle={s.status} actions={<ConfidenceBadge level={s.confidence_level} />}>
                  <div className="space-y-2">{Object.entries(s.dimensions).map(([d, v]: any) => (
                    <div key={d} title={v.why}><div className="flex justify-between text-[12px]"><span className="capitalize">{d}</span><span className="text-muted">{v.level}</span></div>
                      <div className="h-1.5 rounded bg-line mt-1 overflow-hidden"><div className="h-full rounded bg-info/80" style={{ width: `${(LEVELS.indexOf(v.level) / 3) * 100}%` }} /></div></div>
                  ))}</div>
                  <div className="label mt-3 mb-1">Potential consequences</div><ul className="list-disc pl-4 text-[12.5px] space-y-0.5">{s.consequences.map((c: string) => <li key={c}>{c}</li>)}</ul>
                  {s.exposure && <p className="text-[12px] text-muted mt-2">{s.exposure.statement}</p>}
                  <div className="flex flex-wrap gap-1 mt-2"><span className="label mr-1">Supporting evidence</span>{s.supporting_evidence.map((r: any) => <RefChip key={r.id} r={r} />)}</div>
                </Panel>
              ))}
            </div>
            <Panel title="Assumptions in use"><ul className="space-y-1">{res.assumptions.map((x: any) => <li key={x.text} className="text-[12.5px]"><Badge tone={x.source.startsWith('analyst') ? 'amber' : 'gray'}>{x.source}</Badge> {x.text}</li>)}</ul></Panel>
          </>}
        </div>
      </div>
    </>
  )
}
