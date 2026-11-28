import clsx from 'clsx'
import { Eye, FileText, Globe, Send } from 'lucide-react'
import { useState } from 'react'
import { Badge, Button, Field, Modal, Panel, StatusBadge } from '../components/ui'
import { api } from '../lib/api'
import { label, when } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useApp } from '../lib/store'

/** Two-way, consent-gated questions to the person who reported the incident. */
export function ReporterRequests({ inc, gapId }: { inc: any; gapId?: string }) {
  const { data, reload } = useApi<any[]>(`/evidence-requests?incident_id=${inc.id}`, [inc.id])
  const { toast, bump } = useApp()
  const [msg, setMsg] = useState('')
  const [reply, setReply] = useState<Record<string, string>>({})
  const can = inc.reporter?.contactable && inc.writable
  const run = async (fn: () => Promise<any>, ok: string) => { try { await fn(); toast(ok, 'ok'); reload(); bump() } catch (e: any) { toast(e.message, 'error') } }
  return (
    <Panel title="Requests to the reporter" subtitle="The reporter sees only your message and the report's status — never case details, other incidents or analysis.">
      {!can && <p className="text-[12.5px] text-muted mb-3">{!inc.reporter ? 'This report was made anonymously without an account, so the reporter cannot be contacted.' : !inc.reporter.contactable ? 'The reporter did not consent to being contacted (privacy choice: ' + label(inc.consent) + ').' : 'You have read-only access to this case.'}</p>}
      {can && <div className="space-y-2 mb-4">
        <Field label="New request" hint="Be specific and never ask for passwords, OTPs or bank details."><textarea className="input min-h-[70px]" value={msg} onChange={(e) => setMsg(e.target.value)} placeholder="e.g. Could you upload a screenshot of the original SMS showing the sender and the time it arrived?" /></Field>
        <Button size="sm" variant="primary" icon={<Send size={13} />} disabled={msg.trim().length < 10} onClick={() => run(async () => { await api.post('/evidence-requests', { incident_id: inc.id, gap_id: gapId || null, message: msg }); setMsg('') }, 'Request sent to the reporter')}>Send request</Button>
      </div>}
      {(data || []).map((q) => (
        <div key={q.id} className="panel-raised p-3 mb-2">
          <div className="flex items-center gap-2 mb-1"><span className="mono text-cyan">{q.id}</span><span className="text-[13px] flex-1">{q.title}</span>{q.gap_id && <Badge>gap {q.gap_id}</Badge>}<StatusBadge status={q.status === 'answered' ? 'provided' : q.status} /></div>
          {q.messages.map((m: any) => <div key={m.id} className={clsx('rounded px-3 py-2 my-1 text-[12.5px]', m.author_role === 'citizen' ? 'mr-10 bg-cyan/10' : 'ml-10 bg-surface border border-line')}><div className="text-2xs text-faint">{m.author} · {when(m.at)}{m.evidence_ids?.length ? ` · evidence ${m.evidence_ids.join(', ')}` : ''}</div>{m.body}</div>)}
          {can && q.status !== 'closed' && <div className="flex gap-2 mt-2"><input className="input py-1.5" placeholder="Follow-up message…" value={reply[q.id] || ''} onChange={(e) => setReply({ ...reply, [q.id]: e.target.value })} />
            <Button size="sm" disabled={!reply[q.id]?.trim()} onClick={() => run(async () => { await api.post(`/evidence-requests/${q.id}/messages`, { body: reply[q.id] }); setReply({ ...reply, [q.id]: '' }) }, 'Sent')}>Send</Button>
            <Button size="sm" variant="ghost" onClick={() => run(() => api.post(`/evidence-requests/${q.id}/close`), 'Request closed')}>Close</Button></div>}
        </div>
      ))}
      {!data?.length && <p className="text-[12.5px] text-faint">No requests yet.</p>}
    </Panel>
  )
}

export function Custody({ incId }: { incId: string }) {
  const { data } = useApi<any[]>(`/incidents/${incId}/custody`, [incId])
  return (
    <Panel title="Chain of custody" subtitle="Every ingest, view, download and export is recorded with the user, time and IP. Downloads re-hash the stored file and record whether it still matches." bodyClass="p-0">
      <table className="w-full text-[12px]"><thead><tr className="border-b border-line">{['Time (UTC)', 'Evidence', 'Action', 'User', 'Integrity', 'SHA-256', 'IP'].map((h) => <th key={h} className="label text-left px-3 py-2">{h}</th>)}</tr></thead>
        <tbody>{(data || []).map((c) => <tr key={c.id} className="border-b border-line/50"><td className="px-3 py-1.5 mono">{when(c.at)}</td><td className="px-3 py-1.5 mono">{c.evidence_id}</td><td className="px-3 py-1.5">{c.action}</td><td className="px-3 py-1.5">{c.user}</td>
          <td className="px-3 py-1.5">{c.integrity ? <Badge tone={c.integrity === 'ok' ? 'green' : 'red'}>{c.integrity === 'ok' ? 'hash matches' : 'MISMATCH'}</Badge> : <span className="text-faint">—</span>}</td>
          <td className="px-3 py-1.5 mono text-faint">{(c.sha256_actual || c.sha256_expected || '').slice(0, 16)}…</td><td className="px-3 py-1.5 mono text-faint">{c.ip}</td></tr>)}</tbody></table>
      {!data?.length && <p className="p-4 text-faint text-[12.5px]">No custody events.</p>}
    </Panel>
  )
}

export function Indicators({ inc, onChange }: { inc: any; onChange: () => void }) {
  const { toast, bump } = useApp()
  const [draft, setDraft] = useState<any>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const run = async (k: string, fn: () => Promise<any>) => { setBusy(k); try { return await fn() } catch (e: any) { toast(e.message, 'error') } finally { setBusy(null) } }
  return (
    <Panel title="Indicators" subtitle="Values are defanged. Watching an indicator alerts you when it appears in any new report you can access. Registration lookups (RDAP) query the public registry only — the suspicious site itself is never contacted.">
      <div className="space-y-1.5">{inc.indicators.map((x: any) => (
        <div key={x.id} className="flex flex-wrap items-center gap-2 panel-raised px-3 py-2">
          <Badge tone="cyan">{label(x.type)}</Badge><span className="mono text-[12.5px] flex-1 break-all">{x.value}</span>
          <Button size="sm" variant="ghost" icon={<Eye size={13} />} busy={busy === 'w' + x.id} onClick={() => run('w' + x.id, async () => { await api.post('/watches', { indicator_id: x.id }); toast('Watching — you will be alerted on new matches', 'ok') })}>Watch</Button>
          {x.type === 'domain' && inc.writable && <Button size="sm" variant="ghost" icon={<Globe size={13} />} busy={busy === 'r' + x.id} onClick={() => run('r' + x.id, async () => { const r = await api.post('/rdap', { incident_id: inc.id, domain: x.value }); toast(`Registry record stored as ${r.evidence_id}. Assessment updated.`, 'ok'); onChange(); bump() })}>Registry lookup (RDAP)</Button>}
          {x.type === 'domain' && <Button size="sm" variant="ghost" icon={<FileText size={13} />} onClick={() => run('a' + x.id, async () => setDraft(await api.get(`/incidents/${inc.id}/abuse-draft?domain=${encodeURIComponent(x.value)}`)))}>Abuse-report draft</Button>}
        </div>))}</div>
      {!inc.indicators.length && <p className="text-faint text-[12.5px]">No indicators extracted.</p>}
      <Modal open={!!draft} onClose={() => setDraft(null)} title="Abuse-report draft (not sent)">
        {draft && <div className="space-y-2 text-[12.5px]">
          <div className="text-amber">{draft.note}</div>
          <div><span className="label mr-1">To</span>{String(draft.to)}</div>
          <div><span className="label mr-1">Subject</span>{draft.subject}</div>
          <pre className="whitespace-pre-wrap bg-surface border border-line rounded p-3 max-h-80 overflow-auto font-mono text-[12px]">{draft.body}</pre>
          <Button size="sm" onClick={() => { navigator.clipboard?.writeText(`${draft.subject}\n\n${draft.body}`); toast('Copied') }}>Copy text</Button>
        </div>}
      </Modal>
    </Panel>
  )
}
