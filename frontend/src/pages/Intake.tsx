import clsx from 'clsx'
import { motion } from 'framer-motion'
import { CheckCircle2, CircleDashed, FileUp, Loader2, ShieldCheck, Upload, X, XCircle } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Badge, Button, ConfidenceBadge, ErrorState, Field, FindingList, KindTag, PageHeader, Panel, Select, SeverityBadge, Triad } from '../components/ui'
import { api } from '../lib/api'
import { label } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useApp } from '../lib/store'

const STEPS = ['Input', 'Incident details', 'Privacy', 'Analysis', 'Results']
const PIPE = [
  ['ingestion', 'Evidence ingestion', 'SPECTRA'], ['text', 'Text extraction', 'LINGUA'], ['ocr', 'OCR', 'SPECTRA'], ['indicators', 'Indicator extraction', 'SENTINEL'],
  ['dna', 'Incident DNA generation', 'LINGUA'], ['comparison', 'Pattern comparison', 'NEXUS'], ['relationships', 'Relationship discovery', 'NEXUS'],
  ['contradictions', 'Contradiction analysis', 'VERITAS'], ['confidence', 'Confidence assessment', 'VERITAS'], ['summary', 'Final investigation summary', 'ORACLE'],
]
const CATEGORIES = ['unknown', 'phishing', 'impersonation', 'delivery_scam', 'financial_fraud', 'scholarship_scam', 'callback_scam', 'malware', 'legitimate', 'other']
const SOURCES = ['sms', 'email', 'url', 'screenshot', 'image', 'qr', 'pdf', 'social', 'phone_call', 'manual']

export default function Intake() {
  const { bump, toast, investigationId } = useApp()
  const [step, setStep] = useState(0)
  const [text, setText] = useState('')
  const [url, setUrl] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [drag, setDrag] = useState(false)
  const [details, setDetails] = useState<any>({ title: '', description: '', category: 'unknown', claimed_org: '', source_type: 'sms', observed_at: '', notes: '', investigation_id: '' })
  const [staged, setStaged] = useState<any>(null)
  const [decisions, setDecisions] = useState<Record<string, boolean>>({})
  const [masked, setMasked] = useState<any[]>([])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [result, setResult] = useState<any>(null)
  const [progress, setProgress] = useState(0)
  const fileRef = useRef<HTMLInputElement>(null)
  const { data: settings } = useApi<any>('/settings')
  const { data: invs } = useApi<any[]>('/investigations')
  const limits = settings?.limits || { max_upload_mb: 10, max_files: 8 }

  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      if (step !== 0) return
      const imgs = Array.from(e.clipboardData?.files || []).filter((f) => f.type.startsWith('image/'))
      if (imgs.length) { setFiles((f) => [...f, ...imgs]); toast(`Pasted ${imgs.length} image(s)`) }
    }
    window.addEventListener('paste', onPaste)
    return () => window.removeEventListener('paste', onPaste)
  }, [step, toast])

  const addFiles = (list: FileList | null) => {
    if (!list) return
    const arr = Array.from(list)
    const tooBig = arr.find((f) => f.size > limits.max_upload_mb * 1024 * 1024)
    if (tooBig) return setErr(`${tooBig.name} exceeds ${limits.max_upload_mb} MB.`)
    setFiles((f) => [...f, ...arr].slice(0, limits.max_files))
    setErr(null)
    const f0 = arr[0]
    if (f0 && details.source_type === 'sms') setDetails((d: any) => ({ ...d, source_type: f0.type === 'application/pdf' ? 'pdf' : f0.name.endsWith('.eml') ? 'email' : 'screenshot' }))
  }

  const doStage = async () => {
    setBusy(true); setErr(null)
    try {
      const fd = new FormData()
      fd.append('text', text); fd.append('url', url)
      files.forEach((f) => fd.append('files', f))
      const r = await api.form('/intake/stage', fd)
      setStaged(r)
      const d: Record<string, boolean> = {}
      r.privacy.detections.forEach((x: any) => { d[x.id] = x.mask })
      setDecisions(d)
      if (!details.title) {
        let first = (text || url || files[0]?.name || '').split('\n')[0]
        r.privacy.detections.filter((x: any) => x.mask).forEach((x: any) => { first = first.split(x.original).join(x.masked) })
        first = first.slice(0, 70)
        setDetails((x: any) => ({ ...x, title: first ? `${label(x.source_type).toUpperCase()}: ${first}` : '', source_type: r.items[0]?.kind === 'email' ? 'email' : x.source_type, investigation_id: investigationId || '' }))
      }
      setStep(1)
    } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }
  useEffect(() => {
    if (step === 2 && staged) api.post('/intake/preview-mask', { token: staged.token, decisions }).then((r) => setMasked(r.items)).catch((e) => setErr(e.message))
  }, [step, decisions, staged])

  const doCommit = async () => {
    setStep(3); setBusy(true); setErr(null); setProgress(0)
    const tick = setInterval(() => setProgress((p) => Math.min(p + 1, 3)), 350)
    try {
      const r = await api.post('/intake/commit', { token: staged.token, decisions, ...details, observed_at: details.observed_at || null, investigation_id: details.investigation_id || null })
      clearInterval(tick)
      setResult(r)
      for (let i = 3; i <= PIPE.length; i++) { setProgress(i); await new Promise((res) => setTimeout(res, 110)) }
      bump()
      setTimeout(() => setStep(4), 350)
    } catch (e: any) { clearInterval(tick); setErr(e.message); setStep(2) } finally { setBusy(false) }
  }
  const reset = () => { setStep(0); setText(''); setUrl(''); setFiles([]); setStaged(null); setResult(null); setDetails({ title: '', description: '', category: 'unknown', claimed_org: '', source_type: 'sms', observed_at: '', notes: '', investigation_id: '' }) }
  const canStage = text.trim() || url.trim() || files.length || details.description.trim()

  return (
    <>
      <PageHeader title="Incident Intake" question={0} purpose="Submit suspicious evidence. Files are validated by content signature and never executed; URLs are analysed as text and never visited." />
      <ol className="flex items-center gap-2 mb-5" aria-label="Progress">
        {STEPS.map((s, i) => (
          <li key={s} className="flex items-center gap-2 flex-1">
            <div className={clsx('h-6 w-6 rounded-full flex items-center justify-center text-[11px] border', i < step ? 'bg-cyan/20 border-cyan/50 text-cyan' : i === step ? 'border-cyan text-cyan' : 'border-line text-faint')}>{i + 1}</div>
            <span className={clsx('text-[12.5px] hidden md:inline', i === step ? 'text-ink' : 'text-faint')}>{s}</span>
            {i < STEPS.length - 1 && <div className={clsx('flex-1 h-px', i < step ? 'bg-cyan/50' : 'bg-line')} />}
          </li>
        ))}
      </ol>
      {err && <div className="mb-4"><ErrorState error={err} /></div>}

      {step === 0 && (
        <div className="grid lg:grid-cols-2 gap-4">
          <Panel title="Paste text, an email or a URL" subtitle="Paste a raw email with headers and OMNIS parses From / Reply-To / authentication results automatically.">
            <Field label="Message text / email source"><textarea className="input min-h-[190px] font-mono text-[12.5px]" value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste the suspicious message here…" /></Field>
            <div className="mt-3"><Field label="Suspicious URL (not visited)"><input className="input font-mono" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="hxxps://example[.]test/login" /></Field></div>
          </Panel>
          <Panel title="Upload evidence" subtitle={`Screenshots, images, QR codes, PDFs, .eml or .txt · up to ${limits.max_files} files · ${limits.max_upload_mb} MB each`}>
            <div onDragOver={(e) => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)} onDrop={(e) => { e.preventDefault(); setDrag(false); addFiles(e.dataTransfer.files) }}
              onClick={() => fileRef.current?.click()} role="button" tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && fileRef.current?.click()}
              className={clsx('rounded-md border border-dashed flex flex-col items-center justify-center py-10 cursor-pointer transition', drag ? 'border-cyan bg-cyan/5' : 'border-linestrong hover:border-cyan/50')}>
              <Upload className="text-cyan mb-2" size={22} />
              <div className="font-medium">Drop files, click to browse, or paste an image</div>
              <div className="text-2xs text-faint mt-1">PNG · JPEG · GIF · WEBP · PDF · EML · TXT — other types are rejected</div>
              <input ref={fileRef} type="file" multiple hidden accept=".png,.jpg,.jpeg,.gif,.webp,.pdf,.eml,.txt" onChange={(e) => addFiles(e.target.files)} />
            </div>
            <ul className="mt-3 space-y-1.5">
              {files.map((f, i) => (
                <li key={i} className="flex items-center gap-2 panel-raised px-3 py-1.5"><FileUp size={14} className="text-muted" /><span className="truncate flex-1 text-[12.5px]">{f.name}</span><span className="mono text-faint">{(f.size / 1024).toFixed(0)} KB</span>
                  <button aria-label={`Remove ${f.name}`} onClick={() => setFiles(files.filter((_, j) => j !== i))} className="text-faint hover:text-danger"><X size={14} /></button></li>
              ))}
            </ul>
            <div className="mt-3"><Field label="Or describe the incident only" hint="Used as the evidence text when nothing else is supplied."><textarea className="input min-h-[70px]" value={details.description} onChange={(e) => setDetails({ ...details, description: e.target.value })} /></Field></div>
          </Panel>
          <div className="lg:col-span-2 flex justify-end"><Button variant="primary" disabled={!canStage} busy={busy} onClick={doStage}>Extract & continue</Button></div>
        </div>
      )}

      {step === 1 && staged && (
        <div className="grid lg:grid-cols-3 gap-4">
          <Panel className="lg:col-span-2" title="Incident details" subtitle="What you know about where this came from. Reporter statements are recorded as claims, not facts.">
            <div className="grid md:grid-cols-2 gap-3">
              <div className="md:col-span-2"><Field label="Incident title *"><input className="input" value={details.title} onChange={(e) => setDetails({ ...details, title: e.target.value })} maxLength={200} /></Field></div>
              <div className="md:col-span-2"><Field label="Description"><textarea className="input min-h-[70px]" value={details.description} onChange={(e) => setDetails({ ...details, description: e.target.value })} /></Field></div>
              <Field label="Category (your view)"><Select value={details.category} onChange={(v) => setDetails({ ...details, category: v })} options={CATEGORIES.map((c) => ({ value: c, label: label(c) }))} /></Field>
              <Field label="Source type"><Select value={details.source_type} onChange={(v) => setDetails({ ...details, source_type: v })} options={SOURCES.map((c) => ({ value: c, label: label(c) }))} /></Field>
              <Field label="Claimed organisation"><input className="input" value={details.claimed_org} onChange={(e) => setDetails({ ...details, claimed_org: e.target.value })} placeholder="Who the message claims to be" /></Field>
              <Field label="Date / time observed (UTC)"><input type="datetime-local" className="input" value={details.observed_at} onChange={(e) => setDetails({ ...details, observed_at: e.target.value })} /></Field>
              <Field label="Investigation"><Select value={details.investigation_id} onChange={(v) => setDetails({ ...details, investigation_id: v })} options={[{ value: '', label: 'Open a new investigation' }, ...(invs || []).map((v) => ({ value: v.id, label: `${v.id} · ${v.title}` }))]} /></Field>
              <Field label="Optional notes"><input className="input" value={details.notes} onChange={(e) => setDetails({ ...details, notes: e.target.value })} /></Field>
            </div>
          </Panel>
          <Panel title="Extracted evidence" subtitle="What SPECTRA read from your submission">
            {staged.items.map((it: any) => (
              <div key={it.sid} className="panel-raised p-2.5 mb-2">
                <div className="flex items-center gap-2 mb-1"><Badge tone="cyan">{it.kind}</Badge><span className="text-[12px] truncate">{it.filename || it.meta.origin}</span></div>
                <pre className="text-[11.5px] text-muted whitespace-pre-wrap max-h-28 overflow-auto font-mono">{it.text.slice(0, 600) || '(no text extracted)'}</pre>
              </div>
            ))}
            <ul className="text-[11.5px] text-muted space-y-0.5 mt-2">{staged.steps.map((s: any, i: number) => <li key={i}>· {label(s.stage)}: {s.detail}</li>)}</ul>
          </Panel>
          <div className="lg:col-span-3 flex justify-between"><Button variant="ghost" onClick={() => setStep(0)}>Back</Button><Button variant="primary" disabled={!details.title.trim()} onClick={() => setStep(2)}>Review privacy</Button></div>
        </div>
      )}

      {step === 2 && staged && (
        <div className="grid lg:grid-cols-2 gap-4">
          <Panel title={<span className="flex items-center gap-2"><ShieldCheck size={15} className="text-ok" />Privacy review</span>} subtitle="Detected personal information. Masked values are never stored. Phone numbers and free-mail addresses are kept only as salted hashes so incidents can still be correlated.">
            {!staged.privacy.detections.length ? <p className="text-muted text-[12.5px]">No personal information detected.</p> : (
              <ul className="divide-y divide-line/60">
                {staged.privacy.detections.map((d: any) => (
                  <li key={d.id} className="py-2 flex items-start gap-3">
                    <input type="checkbox" className="mt-1 accent-cyan" checked={decisions[d.id] ?? d.mask} onChange={(e) => setDecisions({ ...decisions, [d.id]: e.target.checked })} aria-label={`Mask ${d.type}`} />
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2"><Badge tone="amber">{label(d.type)}</Badge><span className="mono">{decisions[d.id] ?? d.mask ? d.masked : d.original}</span></div>
                      <div className="text-2xs text-faint mt-0.5">{d.reason}{d.preserves && ` · ${d.preserves}`}</div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
          <Panel title="Text that will be stored" subtitle="Preview after masking">
            {masked.map((m) => <pre key={m.sid} className="text-[12px] whitespace-pre-wrap font-mono bg-surface border border-line rounded p-2.5 mb-2 max-h-60 overflow-auto">{m.masked}</pre>)}
          </Panel>
          <div className="lg:col-span-2 flex justify-between"><Button variant="ghost" onClick={() => setStep(1)}>Back</Button><Button variant="primary" onClick={doCommit}>Create incident & analyse</Button></div>
        </div>
      )}

      {step === 3 && (
        <Panel title="Analysis pipeline" subtitle={staged?.ai_status?.configured ? 'Deterministic engines with optional AI interpretation' : 'Deterministic local analysis (no AI provider configured)'}>
          <ol className="grid md:grid-cols-2 gap-2">
            {PIPE.map(([k, l, actor], i) => {
              const st = result?.stages?.find((s: any) => s.key === k)
              const done = i < progress
              return (
                <motion.li key={k} initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.03 }} className="panel-raised px-3 py-2 flex items-start gap-3">
                  {done ? (st?.status === 'unavailable' ? <XCircle size={16} className="text-amber mt-0.5" /> : <CheckCircle2 size={16} className="text-ok mt-0.5" />) : i === progress ? <Loader2 size={16} className="text-cyan animate-spin mt-0.5" /> : <CircleDashed size={16} className="text-faint mt-0.5" />}
                  <div className="min-w-0"><div className="text-[13px]">{l} <span className="mono text-faint text-2xs">{actor}</span></div><div className="text-[12px] text-muted">{done && st ? st.detail : i === progress ? 'Running…' : 'Queued'}</div></div>
                </motion.li>
              )
            })}
          </ol>
        </Panel>
      )}

      {step === 4 && result && <IntakeResult r={result} onAnother={reset} />}
    </>
  )
}

function IntakeResult({ r, onAnother }: { r: any; onAnother: () => void }) {
  const i = r.incident
  const ep = i.epistemic
  const c = i.classification
  return (
    <div className="space-y-4">
      <Panel title={<span className="flex items-center gap-2"><CheckCircle2 size={16} className="text-ok" />{i.id} created · {i.title}</span>} subtitle={i.summary}
        actions={<><Link to={`/incidents/${i.id}`}><Button variant="primary" size="sm">Open incident</Button></Link><Button size="sm" onClick={onAnother}>Submit another</Button></>}>
        <Triad severity={i.severity} confidence={i.confidence_level} completeness={i.completeness_level} />
        <div className="flex flex-wrap gap-2 mt-3 items-center text-[12.5px]"><span className="label">Potential threat category</span><Badge tone="cyan">{label(i.detected_category)}</Badge><span className="text-muted">— {c?.conclusion}</span></div>
      </Panel>
      <div className="grid lg:grid-cols-3 gap-4">
        <Panel title="Supporting observations"><FindingList items={c?.stages?.supporting} /></Panel>
        <Panel title="Contradictions"><FindingList items={ep.contradicting} empty="No contradicting evidence recorded." /></Panel>
        <Panel title="Alternative explanations">
          <ul className="space-y-2">{c?.stages?.alternatives?.map((a: any, k: number) => <li key={k} className="text-[12.5px]"><Badge tone={a.plausibility === 'high' ? 'amber' : 'gray'}>{a.plausibility}</Badge> <b>{a.explanation}</b><div className="text-muted text-[12px]">{a.why}</div></li>)}</ul>
        </Panel>
        <Panel title="Extracted indicators">
          {!i.indicators.length ? <p className="text-muted text-[12.5px]">None.</p> : <ul className="space-y-1">{i.indicators.map((x: any) => <li key={x.id} className="flex gap-2 items-center"><Badge>{label(x.type)}</Badge><span className="mono truncate">{x.value}</span></li>)}</ul>}
        </Panel>
        <Panel title="Missing evidence"><FindingList items={ep.verification} empty="No gaps identified." /></Panel>
        <Panel title="Recommended safe actions"><ul className="list-disc pl-4 space-y-1 text-[12.5px]">{i.analysis.recommended_actions?.map((a: string) => <li key={a}>{a}</li>)}</ul></Panel>
      </div>
      <Panel title="Incident DNA (summary)" actions={<Link to={`/dna?ids=${i.id}`} className="link text-[12px]">Open DNA visualiser</Link>}>
        <div className="flex flex-wrap gap-2 text-[12.5px]">
          {[['Language', i.dna.fingerprint.language.primary], ['Type', label(i.dna.fingerprint.communication.type)], ['Urgency', i.dna.fingerprint.urgency.level], ['Identity', label(i.dna.fingerprint.claimed_identity.type)], ['Domains', i.dna.fingerprint.url.registered_domains.join(', ') || '—']].map(([k, v]) => <span key={k} className="panel-raised px-2 py-1"><span className="label mr-1.5">{k}</span>{v}</span>)}
          {i.dna.unknowns.map((u: any) => <span key={u.attribute} className="panel-raised px-2 py-1 text-faint"><KindTag kind="unknown" /> {label(u.attribute)}</span>)}
        </div>
      </Panel>
      {i.relationships.length > 0 && (
        <Panel title="Possible relationships discovered">
          {i.relationships.map((x: any) => <div key={x.id} className="flex items-center gap-2 py-1"><Link className="mono link" to={`/graph?rel=${x.id}`}>{x.id}</Link><span className="text-[12.5px] text-muted flex-1 truncate">{x.explanation}</span><ConfidenceBadge level={x.confidence_level} /></div>)}
        </Panel>
      )}
    </div>
  )
}
