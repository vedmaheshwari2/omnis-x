import clsx from 'clsx'
import { CheckCircle2, Circle, LifeBuoy, Paperclip, Send, ShieldCheck, Upload } from 'lucide-react'
import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Badge, Button, EmptyState, ErrorState, Field, Loading, PageHeader, Panel, Select, StatusBadge } from '../components/ui'
import { api } from '../lib/api'
import { label, when } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useApp } from '../lib/store'

const CONSENT = [
  { value: 'anonymous', label: 'Anonymous — investigators never see who I am' },
  { value: 'investigators_only', label: 'Share my identity with investigators only' },
  { value: 'contact_ok', label: 'OK to contact me for more information' },
]

export function Guidance({ items }: { items: any[] }) {
  return (
    <div className="panel p-5 border-ok/30">
      <div className="flex items-center gap-2 mb-3"><LifeBuoy size={17} className="text-ok" /><div className="font-semibold">What to do now</div></div>
      <div className="grid md:grid-cols-3 gap-3">
        {items.map((g) => (
          <div key={g.title} className="panel-raised p-3"><div className="font-medium text-[13px] mb-1.5">{g.title}</div><ul className="space-y-1 text-[12.5px] list-disc pl-4">{g.steps.map((s: string) => <li key={s}>{s}</li>)}</ul></div>
        ))}
      </div>
    </div>
  )
}

/** Simple, mobile-friendly reporting form for the public (anonymous or signed in). */
export function CitizenReport() {
  const { me } = useApp()
  const [text, setText] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [title, setTitle] = useState('')
  const [source, setSource] = useState('sms')
  const [consent, setConsent] = useState(me ? 'contact_ok' : 'anonymous')
  const [staged, setStaged] = useState<any>(null)
  const [dec, setDec] = useState<Record<string, boolean>>({})
  const [done, setDone] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const ref = useRef<HTMLInputElement>(null)
  const stage = async () => {
    setBusy(true); setErr(null)
    try {
      const fd = new FormData(); fd.append('text', text); files.forEach((f) => fd.append('files', f))
      const r = await api.form('/intake/stage', fd)
      const d: Record<string, boolean> = {}; r.privacy.detections.forEach((x: any) => (d[x.id] = true))
      setStaged(r); setDec(d)
    } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }
  const submit = async () => {
    setBusy(true); setErr(null)
    try { setDone(await api.post('/intake/commit', { token: staged.token, decisions: dec, title: title || 'Suspicious message', source_type: source, consent })) } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }
  if (done) return (
    <div className="space-y-4 max-w-5xl">
      <Panel title={<span className="flex items-center gap-2"><CheckCircle2 size={16} className="text-ok" />Report received — reference {done.reference}</span>}
        subtitle={done.tracked ? 'You can follow its progress under My reports.' : 'Keep the reference number. You reported anonymously, so status updates are not available.'}>
        {done.recommended_actions?.length > 0 && <><div className="label mb-1">Advice for this kind of message</div><ul className="list-disc pl-4 text-[13px] space-y-1">{done.recommended_actions.map((a: string) => <li key={a}>{a}</li>)}</ul></>}
        <div className="flex gap-2 mt-4">{done.tracked && <Link to="/my"><Button variant="primary">My reports</Button></Link>}<Button onClick={() => { setDone(null); setStaged(null); setText(''); setFiles([]) }}>Report something else</Button></div>
      </Panel>
      <Guidance items={done.safety_guidance} />
    </div>
  )
  return (
    <div className="max-w-5xl">
      <PageHeader title="Report something suspicious" purpose="Paste the message or upload a screenshot, QR code or PDF. Files are checked, never opened or run, and links are never visited." />
      {err && <div className="mb-3"><ErrorState error={err} /></div>}
      {!staged ? (
        <div className="grid md:grid-cols-2 gap-4">
          <Panel title="What did you receive?">
            <Field label="Message text or link"><textarea className="input min-h-[150px]" value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste the message here…" /></Field>
            <button onClick={() => ref.current?.click()} className="mt-3 w-full rounded border border-dashed border-linestrong py-6 text-center hover:border-cyan/50"><Upload className="mx-auto text-cyan mb-1" size={18} /><div className="text-[13px]">Add screenshots or files</div><div className="text-2xs text-faint">PNG, JPEG, PDF, EML, TXT</div></button>
            <input ref={ref} type="file" multiple hidden accept=".png,.jpg,.jpeg,.gif,.webp,.pdf,.eml,.txt" onChange={(e) => setFiles([...files, ...Array.from(e.target.files || [])])} />
            {files.map((f) => <div key={f.name} className="text-[12.5px] mt-1.5 flex items-center gap-1.5"><Paperclip size={12} />{f.name}</div>)}
          </Panel>
          <Panel title="A few details">
            <div className="space-y-3">
              <Field label="Short title"><input className="input" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. SMS asking me to verify my account" /></Field>
              <Field label="How did you get it?"><Select value={source} onChange={setSource} options={['sms', 'email', 'screenshot', 'qr', 'pdf', 'social', 'phone_call', 'url'].map((s) => ({ value: s, label: label(s) }))} /></Field>
              {me ? <Field label="Your privacy choice"><Select value={consent} onChange={setConsent} options={CONSENT} /></Field>
                : <p className="text-[12.5px] text-muted">You are reporting <b>anonymously</b>. <Link to="/login" className="link">Sign in</Link> if you want to track this report.</p>}
              <Button variant="primary" busy={busy} disabled={!text.trim() && !files.length} onClick={stage}>Continue</Button>
            </div>
          </Panel>
        </div>
      ) : (
        <Panel title={<span className="flex items-center gap-2"><ShieldCheck size={15} className="text-ok" />Check what will be stored</span>} subtitle="We hide personal details before saving. Untick anything you want to keep visible.">
          {staged.privacy.detections.length === 0 ? <p className="text-[13px] text-muted">No personal details detected.</p> :
            staged.privacy.detections.map((d: any) => <label key={d.id} className="flex items-center gap-2 py-1 text-[13px]"><input type="checkbox" className="accent-cyan" checked={dec[d.id]} onChange={(e) => setDec({ ...dec, [d.id]: e.target.checked })} /><Badge tone="amber">{label(d.type)}</Badge><span className="mono">{dec[d.id] ? d.masked : d.original}</span></label>)}
          <div className="flex gap-2 mt-4"><Button variant="ghost" onClick={() => setStaged(null)}>Back</Button><Button variant="primary" busy={busy} onClick={submit}>Submit report</Button></div>
        </Panel>
      )}
    </div>
  )
}

export function MyReports() {
  const { data, error, loading, reload } = useApi<any>('/my/reports')
  const { data: reqs, reload: reloadReqs } = useApi<any[]>('/my/requests')
  const { data: guide } = useApi<any[]>('/safety-guidance')
  if (loading && !data) return <Loading rows={4} />
  if (error) return <ErrorState error={error} retry={reload} />
  return (
    <div className="space-y-5 max-w-5xl">
      <PageHeader title="My reports" purpose="Status only. Investigation details stay with the investigating team, but you will see when your report is reviewed, linked to a case and closed."
        actions={<Link to="/report"><Button variant="primary">New report</Button></Link>} />
      {(reqs || []).filter((r) => r.status === 'open').length > 0 && <div className="panel p-3 border-cyan/40 text-[13px]">An investigator has asked you for more information — see <b>Messages</b> below.</div>}
      {!data.reports.length && !data.community_reports.length ? <div className="panel"><EmptyState title="No reports yet" body="Reports you submit while signed in appear here." action={<Link to="/report"><Button variant="primary">Report something</Button></Link>} /></div> :
        data.reports.map((r: any) => (
          <Panel key={r.reference} title={<span className="flex items-center gap-2"><span className="mono text-cyan">{r.reference}</span>{r.title}</span>} subtitle={`Submitted ${when(r.submitted_at)} · privacy: ${label(r.consent)}`}
            actions={<><Badge tone="cyan">{r.stage}</Badge>{r.open_requests > 0 && <Badge tone="amber">{r.open_requests} question(s) for you</Badge>}</>}>
            <ol className="flex flex-wrap items-center gap-2">
              {r.stages.map((s: any, i: number) => (
                <li key={s.name} className="flex items-center gap-2">
                  {s.reached ? <CheckCircle2 size={16} className="text-ok" /> : <Circle size={16} className="text-faint" />}
                  <div><div className={clsx('text-[13px]', !s.reached && 'text-faint')}>{s.name}</div><div className="text-2xs text-faint">{s.at ? when(s.at) : '—'}</div></div>
                  {i < r.stages.length - 1 && <div className={clsx('w-8 h-px', s.reached ? 'bg-ok/60' : 'bg-line')} />}
                </li>
              ))}
            </ol>
            {r.safe_actions?.length > 0 && <ul className="list-disc pl-4 text-[12.5px] text-muted mt-3 space-y-0.5">{r.safe_actions.map((a: string) => <li key={a}>{a}</li>)}</ul>}
          </Panel>
        ))}
      {data.community_reports.length > 0 && <Panel title="Community reports">{data.community_reports.map((c: any) => <div key={c.reference} className="flex items-center gap-2 py-1 text-[12.5px]"><span className="mono">{c.reference}</span><StatusBadge status={c.status} /><span className="text-muted truncate">{c.text}</span></div>)}</Panel>}
      <Panel title="Messages from investigators" subtitle="Reply or attach evidence. Attachments go through the same privacy check as new reports.">
        {!reqs?.length ? <p className="text-muted text-[12.5px]">No messages.</p> : reqs.map((q) => <Thread key={q.id} q={q} onDone={() => { reloadReqs(); reload() }} />)}
      </Panel>
      {guide && <Guidance items={guide} />}
    </div>
  )
}

function Thread({ q, onDone }: { q: any; onDone: () => void }) {
  const { toast } = useApp()
  const [body, setBody] = useState('')
  const [staged, setStaged] = useState<any>(null)
  const [dec, setDec] = useState<Record<string, boolean>>({})
  const [busy, setBusy] = useState(false)
  const ref = useRef<HTMLInputElement>(null)
  const attach = async (fl: FileList | null) => {
    if (!fl?.length) return
    setBusy(true)
    try { const fd = new FormData(); Array.from(fl).forEach((f) => fd.append('files', f)); const r = await api.form('/intake/stage', fd); const d: any = {}; r.privacy.detections.forEach((x: any) => (d[x.id] = true)); setStaged(r); setDec(d) }
    catch (e: any) { toast(e.message, 'error') } finally { setBusy(false) }
  }
  const send = async () => {
    setBusy(true)
    try { await api.post(`/my/requests/${q.id}/reply`, { body, token: staged?.token, decisions: dec }); toast('Sent. Thank you — the investigator has been notified.', 'ok'); setBody(''); setStaged(null); onDone() }
    catch (e: any) { toast(e.message, 'error') } finally { setBusy(false) }
  }
  return (
    <div className="panel-raised p-3 mb-3">
      <div className="flex items-center gap-2 mb-2"><span className="mono text-cyan">{q.reference}</span><span className="text-[13px] font-medium flex-1">{q.title}</span><StatusBadge status={q.status === 'answered' ? 'provided' : q.status} /></div>
      {q.messages.map((m: any) => <div key={m.id} className={clsx('rounded px-3 py-2 my-1.5 text-[13px]', m.author_role === 'citizen' ? 'ml-10 bg-cyan/10' : 'mr-10 bg-surface border border-line')}><div className="text-2xs text-faint mb-0.5">{m.author} · {when(m.at)}{m.attachments ? ` · ${m.attachments} attachment(s)` : ''}</div>{m.body}</div>)}
      {q.status !== 'closed' && <div className="mt-2 space-y-2">
        <textarea className="input min-h-[60px]" placeholder="Write a reply…" value={body} onChange={(e) => setBody(e.target.value)} />
        {staged && <div className="text-[12px]">{staged.items.length} file(s) ready. Personal details to hide: {staged.privacy.detections.length === 0 ? 'none found' : staged.privacy.detections.map((d: any) => <label key={d.id} className="inline-flex items-center gap-1 mr-2"><input type="checkbox" className="accent-cyan" checked={dec[d.id]} onChange={(e) => setDec({ ...dec, [d.id]: e.target.checked })} />{label(d.type)}</label>)}</div>}
        <div className="flex gap-2"><Button size="sm" icon={<Paperclip size={13} />} busy={busy && !staged} onClick={() => ref.current?.click()}>Attach evidence</Button>
          <input ref={ref} type="file" multiple hidden accept=".png,.jpg,.jpeg,.gif,.webp,.pdf,.eml,.txt" onChange={(e) => attach(e.target.files)} />
          <Button size="sm" variant="primary" icon={<Send size={13} />} busy={busy} disabled={!body.trim() && !staged} onClick={send}>Send</Button></div>
      </div>}
    </div>
  )
}

export function Sessions() {
  const { data, reload } = useApi<any[]>('/auth/sessions')
  const { me, toast } = useApp()
  return (
    <div className="max-w-4xl">
      <PageHeader title="My sessions" purpose={`Signed in as ${me?.display_name} (${me?.role}). Revoke any session you don't recognise.`} />
      <Panel bodyClass="p-0">
        <table className="w-full text-[12.5px]"><thead><tr className="border-b border-line">{['Started', 'Last seen', 'IP', 'Browser', 'Status', ''].map((h) => <th key={h} className="label text-left px-3 py-2">{h}</th>)}</tr></thead>
          <tbody>{(data || []).map((s) => (
            <tr key={s.id} className="border-b border-line/50"><td className="px-3 py-2 mono">{when(s.created_at)}</td><td className="px-3 py-2 mono">{when(s.last_seen)}</td><td className="px-3 py-2 mono">{s.ip}</td>
              <td className="px-3 py-2 max-w-[260px] truncate text-muted">{s.user_agent}</td><td className="px-3 py-2">{s.current ? <Badge tone="green">this device</Badge> : <StatusBadge status={s.active ? 'open' : 'resolved'} />}</td>
              <td className="px-3 py-2">{s.active && <Button size="sm" variant="danger" onClick={async () => { await api.post(`/auth/sessions/${s.id}/revoke`); toast('Session revoked'); s.current ? window.location.assign('/') : reload() }}>Revoke</Button>}</td></tr>))}</tbody></table>
      </Panel>
    </div>
  )
}
