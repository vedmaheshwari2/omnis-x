import clsx from 'clsx'
import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Badge, Button, ErrorState, Field, FindingList, InvestigationPicker, Loading, Modal, NeedsData, PageHeader, Panel, RefChip, Select, Stat, StatusBadge } from '../components/ui'
import { api } from '../lib/api'
import { label } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useApp } from '../lib/store'

export default function Missing() {
  const [sp, setSp] = useSearchParams()
  const { investigationId, bump, toast } = useApp()
  const { data, error, loading, reload } = useApi<any>(investigationId ? `/gaps/dashboard?investigation_id=${investigationId}` : null, [investigationId])
  const [status, setStatus] = useState('open')
  const [prio, setPrio] = useState('')
  const [act, setAct] = useState<any>(null)
  const [note, setNote] = useState('')
  const [decision, setDecision] = useState('provided')
  if (!investigationId) return <><PageHeader title="Missing Evidence" purpose="Investigation gap analysis." /><NeedsData /></>
  if (loading && !data) return <Loading rows={6} />
  if (error) return <ErrorState error={error} retry={reload} />
  const gaps = data.missing.filter((g: any) => (!status || g.status === status) && (!prio || g.priority === prio))
  const focus = sp.get('id')
  const submit = async () => {
    try { await api.post('/reviews', { target_type: 'gap', target_id: act.id, decision, reasoning: note }); toast(`${act.id} updated — investigation re-evaluated`, 'ok'); setAct(null); setNote(''); bump() } catch (e: any) { toast(e.message, 'error') }
  }
  return (
    <>
      <PageHeader title="Missing Evidence Engine" question={3} purpose="What we know, what we suspect, what we don't know — and which missing evidence would resolve the most uncertainty. Gaps are derived from the record and never invented." actions={<InvestigationPicker />} />
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4"><Stat label="Open gaps" value={data.counts.open} tone="violet" /><Stat label="High priority" value={data.counts.high} tone="red" /><Stat label="Provided by analyst" value={data.counts.provided} tone="green" /><Stat label="Resolved by new evidence" value={data.counts.resolved} tone="cyan" /></div>
      <div className="grid lg:grid-cols-3 gap-4 mb-4">
        <Panel title="What we know" subtitle="Observed and verified"><div className="max-h-72 overflow-y-auto"><FindingList items={data.know} /></div></Panel>
        <Panel title="What we suspect" subtitle="Hypotheses and interpretations" tone="ai"><ul className="space-y-1.5 max-h-72 overflow-y-auto">{data.suspect.map((s: any) => <li key={s.id} className="text-[12.5px]"><div className="flex gap-1.5 items-center"><RefChip r={s.refs[0]} /><Badge>{s.kind}</Badge><Badge>{label(s.confidence)}</Badge></div><div className="mt-0.5">{s.text}</div></li>)}</ul></Panel>
        <Panel title="What we don't know"><div className="max-h-72 overflow-y-auto"><FindingList items={data.unknown} /></div>
          <div className="label mt-3 mb-1">Cannot currently be established</div><ul className="text-[12.5px] space-y-1">{data.cannot_establish.map((c: any) => <li key={c.text}>· {c.text} <span className="text-faint">— {c.why}</span></li>)}</ul></Panel>
      </div>
      <Panel title="What is missing — ranked by usefulness" subtitle="Priority = discriminating power × how undecided the affected hypotheses are. A gap that could swing an undecided hypothesis ranks above one that only refines a settled one."
        actions={<><Select className="w-36" value={status} onChange={setStatus} options={[['open', 'Open'], ['provided', 'Provided'], ['resolved', 'Resolved'], ['not_obtainable', 'Not obtainable'], ['', 'All']].map(([v, l]) => ({ value: v, label: l }))} />
          <Select className="w-32" value={prio} onChange={setPrio} options={[['', 'Any priority'], ['high', 'High'], ['medium', 'Medium'], ['low', 'Low']].map(([v, l]) => ({ value: v, label: l }))} /></>}>
        <ul className="space-y-2">
          {gaps.map((g: any) => (
            <li key={g.id} className={clsx('panel-raised p-3', focus === g.id && 'border-cyan/60')}>
              <div className="flex flex-wrap items-center gap-2"><span className="mono text-violet">{g.id}</span><StatusBadge status={g.priority} /><span className="font-medium text-[13px] flex-1 min-w-[200px]">{g.title}</span><StatusBadge status={g.status} />
                {g.status === 'open' && g.incident_ids.length > 0 && <AskReporter gap={g} />}
                {g.status === 'open' && <Button size="sm" onClick={() => { setAct(g); setDecision(g.title.startsWith('Independent confirmation') ? 'confirmed_sent' : 'provided') }}>Record outcome</Button>}</div>
              <div className="grid md:grid-cols-2 gap-3 mt-2 text-[12.5px]">
                <div><div className="label">Why it matters</div>{g.why_it_matters}</div>
                <div><div className="label">Next safe step</div><span className="text-ok">{g.next_safe_step}</span></div>
              </div>
              <div className="flex flex-wrap items-center gap-1.5 mt-2 text-2xs text-faint"><span>{g.priority_reason}</span>{g.resolves.map((h: string) => <RefChip key={h} r={{ type: 'hypothesis', id: h }} />)}{g.incident_ids.slice(0, 6).map((i: string) => <RefChip key={i} r={{ type: 'incident', id: i }} />)}</div>
              {g.note && <div className="text-[12px] text-muted mt-1.5">Note: {g.note}</div>}
            </li>
          ))}
          {!gaps.length && <li className="text-muted text-[12.5px]">No gaps match the filters.</li>}
        </ul>
      </Panel>
      <Modal open={!!act} onClose={() => setAct(null)} title={`Record outcome · ${act?.id}`}>
        <p className="text-[12.5px] text-muted mb-3">{act?.title}</p>
        <Field label="Outcome"><Select value={decision} onChange={setDecision} options={[
          ...(act?.title.startsWith('Independent confirmation') ? [['confirmed_sent', 'Organisation confirmed it SENT this'], ['confirmed_not_sent', 'Organisation confirmed it did NOT send this']] : []),
          ['provided', 'Evidence obtained (attach it to the incident)'], ['not_obtainable', 'Not obtainable'], ['open', 'Keep open']].map(([v, l]) => ({ value: v, label: l }))} /></Field>
        <div className="mt-3"><Field label="Note / source of the information"><textarea className="input min-h-[70px]" value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. Confirmed via the registrar's published phone number" /></Field></div>
        <div className="flex justify-end gap-2 mt-4"><Button variant="ghost" onClick={() => setAct(null)}>Cancel</Button><Button variant="primary" disabled={note.trim().length < 5} onClick={submit}>Save & re-evaluate</Button></div>
      </Modal>
      <span className="hidden" onClick={() => setSp({})} />
    </>
  )
}

/** Ask the reporter of the gap's incident for the missing item — only offered when they consented to contact. */
function AskReporter({ gap }: { gap: any }) {
  const { toast, bump } = useApp()
  const [open, setOpen] = useState(false)
  const [inc, setInc] = useState<any>(null)
  const [msg, setMsg] = useState('')
  const load = async () => {
    for (const id of gap.incident_ids.slice(0, 6)) {
      try { const i = await api.get(`/incidents/${id}`); if (i.reporter?.contactable && i.writable) { setInc(i); break } } catch { /* restricted or missing */ }
    }
    setMsg(`To help us verify your report, could you share: ${gap.title.toLowerCase()}? ${gap.next_safe_step || ''}`.trim())
    setOpen(true)
  }
  return (
    <>
      <Button size="sm" variant="ghost" onClick={load}>Request from reporter</Button>
      <Modal open={open} onClose={() => setOpen(false)} title="Request from the reporter">
        {!inc ? <p className="text-[13px] text-muted">None of the reporters for this gap's incidents agreed to be contacted (or you have read-only access). Use another safe source instead.</p> : <div className="space-y-3">
          <p className="text-[12.5px] text-muted">Goes to the reporter of {inc.id} ({inc.reporter.name}). They see your message only — no case details. When they reply with evidence, this gap is marked provided.</p>
          <Field label="Message"><textarea className="input min-h-[90px]" value={msg} onChange={(e) => setMsg(e.target.value)} /></Field>
          <Button variant="primary" disabled={msg.trim().length < 10} onClick={async () => { try { await api.post('/evidence-requests', { incident_id: inc.id, gap_id: gap.id, message: msg }); toast('Request sent to the reporter', 'ok'); setOpen(false); bump() } catch (e: any) { toast(e.message, 'error') } }}>Send request</Button>
        </div>}
      </Modal>
    </>
  )
}
