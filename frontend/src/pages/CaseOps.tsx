import { Download, FileCheck2, Share2, UserPlus } from 'lucide-react'
import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Badge, Button, EmptyState, Field, Panel, Select, SeverityBadge } from '../components/ui'
import { api } from '../lib/api'
import { label, when } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useApp } from '../lib/store'

/** Case management: team/owner/priority, assignments, cross-org sharing, signed package, STIX. */
export function CasePanel({ inv }: { inv: any }) {
  const { data: c, reload } = useApi<any>(`/investigations/${inv.id}/case`, [inv.id])
  const { data: people } = useApi<any[]>('/officials')
  const { data: orgs } = useApi<any[]>('/orgs')
  const { toast, can, bump } = useApp()
  const [who, setWho] = useState('')
  const [share, setShare] = useState('')
  const [verdict, setVerdict] = useState<any>(null)
  const ref = useRef<HTMLInputElement>(null)
  const act = async (fn: () => Promise<any>, ok: string) => { try { await fn(); toast(ok, 'ok'); reload(); bump() } catch (e: any) { toast(e.message, 'error') } }
  if (!c) return null
  const teams = (orgs || []).flatMap((o) => o.teams.map((t: any) => ({ value: t.id, label: `${t.name} · ${o.name}` })))
  return (
    <div className="grid lg:grid-cols-2 gap-4">
      <Panel title="Case ownership" subtitle={`${c.org || 'No organisation'} · access is need-to-know: only assigned people, the owning team and explicitly shared organisations can see this case.`}>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Team"><Select value={c.team_id || ''} disabled={!c.can_manage} onChange={(v) => act(() => api.patch(`/investigations/${inv.id}/case`, { team_id: v }), 'Team updated')} options={[{ value: '', label: '—' }, ...teams]} /></Field>
          <Field label="Lead investigator"><Select value={c.owner_id || ''} disabled={!c.can_manage} onChange={(v) => act(() => api.patch(`/investigations/${inv.id}/case`, { owner_id: v }), 'Owner updated')} options={[{ value: '', label: '—' }, ...(people || []).map((p) => ({ value: p.id, label: `${p.name} (${p.role})` }))]} /></Field>
          <Field label="Priority"><Select value={c.priority || 'normal'} disabled={!c.can_write} onChange={(v) => act(() => api.patch(`/investigations/${inv.id}/case`, { priority: v }), 'Priority updated')} options={['low', 'normal', 'high', 'urgent'].map((p) => ({ value: p, label: label(p) }))} /></Field>
          <Field label="Due date"><input type="date" className="input" disabled={!c.can_write} defaultValue={c.due_date?.slice(0, 10) || ''} onBlur={(e) => e.target.value && act(() => api.patch(`/investigations/${inv.id}/case`, { due_date: e.target.value }), 'Due date set')} /></Field>
        </div>
        <div className="label mt-4 mb-1">Assigned</div>
        {c.assignments.map((a: any) => <div key={a.id} className="flex items-center gap-2 py-1 text-[12.5px]"><Badge tone="cyan">{a.case_role}</Badge><span className="flex-1">{a.user || a.team}</span>{c.can_manage && <button className="link text-[11px]" onClick={() => act(() => api.del(`/investigations/${inv.id}/assignments/${a.id}`), 'Removed')}>remove</button>}</div>)}
        {c.can_manage && <div className="flex gap-2 mt-2"><Select value={who} onChange={setWho} options={[{ value: '', label: 'Add a person…' }, ...(people || []).map((p) => ({ value: p.id, label: `${p.name} (${p.role})` }))]} />
          <Button size="sm" icon={<UserPlus size={13} />} disabled={!who} onClick={() => act(async () => { await api.post(`/investigations/${inv.id}/assignments`, { user_id: who }); setWho('') }, 'Assigned')}>Assign</Button></div>}
        <div className="label mt-4 mb-1">Shared with organisations</div>
        {c.shares.length ? c.shares.map((s: any) => <div key={s.id} className="flex items-center gap-2 py-1 text-[12.5px]"><Share2 size={12} className="text-violet" /><span className="flex-1">{s.org} <span className="text-faint">by {s.shared_by} · {when(s.created_at)}</span></span>{c.can_manage && <button className="link text-[11px]" onClick={() => act(() => api.del(`/investigations/${inv.id}/share/${s.id}`), 'Sharing revoked')}>revoke</button>}</div>) : <p className="text-[12px] text-faint">Not shared outside {c.org || 'the owning organisation'}.</p>}
        {c.can_manage && <div className="flex gap-2 mt-2"><Select value={share} onChange={setShare} options={[{ value: '', label: 'Share with organisation…' }, ...(orgs || []).filter((o) => o.id !== c.org_id).map((o) => ({ value: o.id, label: o.name }))]} />
          <Button size="sm" disabled={!share} onClick={() => act(async () => { await api.post(`/investigations/${inv.id}/share`, { org_id: share, note: 'Shared from case panel' }); setShare('') }, 'Shared — their supervisors can now assign people')}>Share</Button></div>}
      </Panel>
      <Panel title="Exports for prosecution & partners" subtitle="Signed packages let a court or partner prove nothing was altered after export.">
        <div className="space-y-3">
          {can('investigator', 'supervisor') && <a href={`/api/investigations/${inv.id}/package`}><Button variant="primary" icon={<Download size={14} />}>Download signed evidence package (ZIP)</Button></a>}
          <p className="text-2xs text-faint">Contains the report (PDF + HTML), original evidence files, chain-of-custody log, review history, a SHA-256 manifest and an HMAC signature. The export itself is recorded in custody.</p>
          <a href={`/api/investigations/${inv.id}/stix`}><Button icon={<Download size={14} />}>Export STIX 2.1 bundle</Button></a>
          <p className="text-2xs text-faint">Indicators and relationships only — no personal identifiers, no hashed personal data.</p>
          <div className="pt-2 border-t border-line">
            <Button icon={<FileCheck2 size={14} />} onClick={() => ref.current?.click()}>Verify a package…</Button>
            <input ref={ref} type="file" accept=".zip" hidden onChange={async (e) => { const f = e.target.files?.[0]; if (!f) return; const fd = new FormData(); fd.append('file', f); try { setVerdict(await api.form('/packages/verify', fd)) } catch (x: any) { toast(x.message, 'error') } e.target.value = '' }} />
            {verdict && <div className={`mt-2 panel-raised p-3 text-[12.5px] ${verdict.verdict === 'INTACT' ? 'border-ok/40' : 'border-danger/50'}`}><Badge tone={verdict.verdict === 'INTACT' ? 'green' : 'red'}>{verdict.verdict}</Badge>
              {(verdict.problems || []).length > 0 && <ul className="list-disc pl-4 mt-1">{verdict.problems.map((p: any) => <li key={p.path}>{p.path}: {p.problem}</li>)}</ul>}
              <div className="text-faint mt-1">{verdict.investigation_id} · {verdict.files_checked} files checked · signature {verdict.signature_valid ? 'valid' : 'INVALID'}{verdict.signed_by_this_installation ? ' (this installation)' : ''}</div></div>}
          </div>
        </div>
      </Panel>
    </div>
  )
}

/** Unassigned citizen/community reports waiting to be triaged into an investigation. */
export function Triage() {
  const { data, reload } = useApi<any[]>('/triage')
  const { can, toast, bump } = useApp()
  const { data: investigations } = useApi<any[]>('/investigations')
  const [target, setTarget] = useState<Record<string, string>>({})
  const writable = (investigations || []).filter((v: any) => v.writable)
  return (
    <Panel title="Triage queue" subtitle="Reports from the public and the community, not yet linked to a case. Linking a report updates the reporter's status to “Linked to a case”." bodyClass="p-0">
      {!data?.length ? <EmptyState title="Nothing waiting" body="New public reports appear here." /> :
        <table className="w-full text-[12.5px]"><thead><tr className="border-b border-line">{['Reference', 'Title', 'Severity', 'Reporter', 'Received', can('analyst', 'investigator', 'supervisor') ? 'Link to case' : ''].map((h) => <th key={h} className="label text-left px-3 py-2">{h}</th>)}</tr></thead>
          <tbody>{data.map((i) => <tr key={i.id} className="border-b border-line/50">
            <td className="px-3 py-2"><Link className="link mono" to={`/incidents/${i.id}`}>{i.id}</Link></td><td className="px-3 py-2 max-w-[320px] truncate">{i.title}</td><td className="px-3 py-2"><SeverityBadge level={i.severity} /></td>
            <td className="px-3 py-2">{i.has_reporter_account ? <Badge tone={i.consent === 'contact_ok' ? 'green' : 'gray'}>{label(i.consent)}</Badge> : <span className="text-faint">anonymous</span>}</td><td className="px-3 py-2 mono text-faint">{when(i.submitted_at)}</td>
            <td className="px-3 py-2">{can('analyst', 'investigator', 'supervisor') && <div className="flex gap-1.5"><Select className="w-44" value={target[i.id] || ''} onChange={(v) => setTarget({ ...target, [i.id]: v })} options={[{ value: '', label: 'Choose…' }, ...writable.map((v: any) => ({ value: v.id, label: `${v.id} · ${v.title}`.slice(0, 48) }))]} />
              <Button size="sm" disabled={!target[i.id]} onClick={async () => { try { await api.patch(`/incidents/${i.id}`, { investigation_id: target[i.id] }); toast(`${i.id} linked to ${target[i.id]}`, 'ok'); reload(); bump() } catch (e: any) { toast(e.message, 'error') } }}>Link</Button></div>}</td></tr>)}</tbody></table>}
    </Panel>
  )
}
