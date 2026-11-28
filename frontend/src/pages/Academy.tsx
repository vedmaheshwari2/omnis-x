import clsx from 'clsx'
import { AnimatePresence, motion } from 'framer-motion'
import { ArrowLeft, ArrowRight, Check, FileText, Globe, Image as ImageIcon, Inbox, Loader2, Mail, MessageSquare, QrCode, X } from 'lucide-react'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { CytoGraph } from '../components/CytoGraph'
import { Logo } from '../components/Shell'
import { Badge, Button, ConfidenceBadge, FindingList, KindTag, Triad } from '../components/ui'
import { api } from '../lib/api'
import { label } from '../lib/format'
import { useApp } from '../lib/store'
import { useLoadSample } from './CommandCenter'

const EX = {
  sms: 'KVU Alert: Your student portal access will be suspended within 24 hours. Verify your credentials now at hxxps://kvu-student-verify[.]example/login -KVU IT Services',
  hindi: 'KVU सूचना: आपका छात्र पोर्टल खाता 24 घंटे में बंद कर दिया जाएगा। तुरंत सत्यापन करें: hxxps://kvu-student-verify[.]example/hi/login',
  parcel: 'SwiftCrate: Your parcel is on hold due to an unpaid customs fee of Rs 49. Pay within 24 hours to avoid return to sender: hxxps://swiftcrate-redelivery[.]example/pay',
  generic_a: 'Dear customer, your account has been suspended. Verify your account within 24 hours: https://alpha-bank-verify.example',
  generic_b: 'Dear customer, your account has been suspended. Verify your account within 24 hours: https://zeta-post-pay.example',
  challenge: 'KVU IT Services: we will never ask for your password by email. Your student mailbox is full — verify your account within 24 hours at hxxps://kvu-mail-verify[.]example/login to avoid suspension.',
  privacy: 'Dear Priya Sharma, your hostel room is cancelled tonight. Call +44 7700 900461 now and confirm. Your OTP is 482913. Reply to warden.desk.kvu@gmail.com',
}

const CHAPTERS = ['Welcome to OMNIS', 'The Incident Intake', 'Incident DNA', 'Intelligence Network', 'The Self-Challenging Engine', 'The Coincidence Detector', 'The Missing Evidence Engine',
  'Investigation Time Machine', 'Investigation Replay', 'Uncertainty and Impact', 'Privacy', 'Your First Investigation']

function usePlayground(text: string, enabled: boolean) {
  const [r, setR] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => { if (!enabled) return; setR(null); api.post('/playground/analyze', { text }).then(setR).catch((e) => setErr(e.message)) }, [text, enabled])
  return { r, err }
}

export default function Academy() {
  const { settings, setSetting } = useApp()
  const nav = useNavigate()
  const [ch, setCh] = useState<number>(-1)
  useEffect(() => { if (settings.tutorial_progress && !settings.tutorial_completed && ch === -1) setCh(-1) }, [settings])  // eslint-disable-line
  const go = (n: number) => { setCh(n); if (n >= 0 && !settings.tutorial_completed) setSetting('tutorial_progress', n).catch(() => {}) }
  const finish = async (to = '/') => { try { await setSetting('tutorial_completed', true) } catch { /* offline */ } nav(to) }
  return (
    <div className="h-full flex flex-col bg-bg">
      <header className="h-14 shrink-0 flex items-center gap-3 px-5 border-b border-line">
        <Logo /><div className="leading-tight"><div className="font-semibold tracking-[0.18em] text-[13px]">OMNIS X <span className="text-cyan">ACADEMY</span></div><div className="text-2xs text-faint">Your guide to understanding the intelligence system.</div></div>
        <div className="flex-1 mx-6 hidden md:block">{ch >= 0 && <div className="h-1 rounded bg-line overflow-hidden"><motion.div className="h-full bg-cyan" animate={{ width: `${((ch + 1) / CHAPTERS.length) * 100}%` }} /></div>}</div>
        {ch >= 0 && <span className="mono text-faint text-[12px]">{ch + 1}/{CHAPTERS.length}</span>}
        <Button variant="ghost" size="sm" onClick={() => finish('/')} icon={<X size={14} />}>Skip tutorial</Button>
      </header>
      <div className="flex-1 min-h-0 flex">
        {ch >= 0 && (
          <nav className="w-[230px] shrink-0 border-r border-line p-3 overflow-y-auto hidden lg:block" aria-label="Chapters">
            {CHAPTERS.map((c, i) => (
              <button key={c} onClick={() => go(i)} className={clsx('w-full text-left flex items-center gap-2 rounded px-2.5 py-2 text-[12.5px]', i === ch ? 'bg-cyan/10 text-ink' : 'text-muted hover:text-ink')}>
                <span className={clsx('h-5 w-5 shrink-0 rounded-full border flex items-center justify-center text-[10px]', i < ch ? 'border-cyan/50 bg-cyan/20 text-cyan' : i === ch ? 'border-cyan text-cyan' : 'border-line')}>{i < ch ? <Check size={11} /> : i + 1}</span>{c}
              </button>
            ))}
          </nav>
        )}
        <main className="flex-1 overflow-y-auto">
          <div className="max-w-5xl mx-auto px-6 py-8">
            <AnimatePresence mode="wait">
              <motion.div key={ch} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }} transition={{ duration: 0.22 }}>
                {ch === -1 ? <Welcome onStart={() => go(0)} resume={!settings.tutorial_completed && settings.tutorial_progress > 0 ? settings.tutorial_progress : 0} onResume={(n) => go(n)} /> : <Chapter n={ch} onFinish={finish} />}
              </motion.div>
            </AnimatePresence>
          </div>
        </main>
      </div>
      {ch >= 0 && (
        <footer className="h-16 shrink-0 border-t border-line flex items-center justify-between px-6">
          <Button variant="ghost" onClick={() => go(ch - 1)} icon={<ArrowLeft size={14} />}>{ch === 0 ? 'Welcome' : 'Previous'}</Button>
          <div className="flex gap-1.5">{CHAPTERS.map((_, i) => <button key={i} aria-label={`Chapter ${i + 1}`} onClick={() => go(i)} className={clsx('h-1.5 rounded-full transition-all', i === ch ? 'w-6 bg-cyan' : 'w-1.5 bg-linestrong')} />)}</div>
          {ch < CHAPTERS.length - 1 ? <Button variant="primary" onClick={() => go(ch + 1)}>Next <ArrowRight size={14} /></Button> : <Button variant="primary" onClick={() => finish('/')}>Finish tutorial <Check size={14} /></Button>}
        </footer>
      )}
    </div>
  )
}

function Welcome({ onStart, resume, onResume }: { onStart: () => void; resume: number; onResume: (n: number) => void }) {
  return (
    <div className="text-center py-10">
      <motion.div initial={{ scale: 0.85, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ duration: 0.5 }} className="inline-block"><Logo size={84} /></motion.div>
      <h1 className="text-[34px] font-semibold tracking-tight mt-6">OMNIS <span className="text-cyan">X</span></h1>
      <p className="text-muted mt-1">Omnis Intelligence & Investigation System</p>
      <p className="text-[18px] mt-6">Beyond Detection. Beyond Investigation. Into Intelligence.</p>
      <p className="text-muted mt-2 max-w-xl mx-auto">See the connection. Challenge the conclusion. Understand the threat. Twelve short chapters — about ten minutes — using the real analysis engine.</p>
      <div className="flex justify-center gap-3 mt-8">
        <Button variant="primary" onClick={onStart}>Begin the Academy <ArrowRight size={14} /></Button>
        {resume > 0 && <Button onClick={() => onResume(resume)}>Resume at chapter {resume + 1}</Button>}
      </div>
      <div className="grid md:grid-cols-5 gap-2 mt-12 text-left">
        {['What do we know?', 'What connects the evidence?', 'What challenges our conclusion?', 'What is still missing?', 'What can we honestly conclude?'].map((q, i) => (
          <motion.div key={q} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.3 + i * 0.08 }} className="panel p-3"><div className="label text-cyan">Q{i + 1}</div><div className="text-[13px] mt-1">{q}</div></motion.div>
        ))}
      </div>
    </div>
  )
}

function H({ n, title, lead }: { n: number; title: string; lead: string }) {
  return <div className="mb-6"><div className="label text-cyan">Chapter {n + 1}</div><h2 className="text-[26px] font-semibold tracking-tight mt-1">{title}</h2><p className="text-muted mt-2 max-w-3xl text-[14px]">{lead}</p></div>
}
const Note = ({ children }: { children: ReactNode }) => <div className="rounded border border-violet/30 bg-violet/[0.05] px-4 py-3 text-[13px] mt-5">{children}</div>

function Chapter({ n, onFinish }: { n: number; onFinish: (to?: string) => void }) {
  switch (n) {
    case 0: return <C1 />
    case 1: return <C2 />
    case 2: return <C3 />
    case 3: return <C4 />
    case 4: return <C5 />
    case 5: return <C6 />
    case 6: return <C7 />
    case 7: return <C8 />
    case 8: return <C9 />
    case 9: return <C10 />
    case 10: return <C11 />
    default: return <C12 onFinish={onFinish} />
  }
}

function C1() {
  const [entered, setEntered] = useState(false)
  useEffect(() => { const t = setTimeout(() => setEntered(true), 700); return () => clearTimeout(t) }, [])
  const items = [{ icon: MessageSquare, t: 'Suspicious text message', s: '“Your portal will be suspended in 24 hours…”' }, { icon: Globe, t: 'Suspicious website', s: 'kvu-student-verify[.]example/login' }, { icon: ImageIcon, t: 'Fake notification screenshot', s: '“Unusual sign-in detected”' }]
  return (
    <>
      <H n={0} title="Welcome to OMNIS" lead="OMNIS X is an intelligence system that transforms suspicious digital reports into structured, explainable investigations." />
      <div className="grid md:grid-cols-[1fr_200px_1fr] items-center gap-6">
        <div className="space-y-3">{items.map((it, i) => (
          <motion.div key={it.t} className="panel p-3 flex items-center gap-3" animate={entered ? { x: 30, opacity: 0.35, scale: 0.95 } : { x: 0, opacity: 1 }} transition={{ delay: i * 0.15, duration: 0.6 }}>
            <it.icon className="text-cyan" size={18} /><div><div className="text-[13px] font-medium">{it.t}</div><div className="mono text-faint text-[11.5px]">{it.s}</div></div></motion.div>))}</div>
        <div className="flex flex-col items-center"><motion.div animate={{ rotate: entered ? 360 : 0 }} transition={{ duration: 2.4, ease: 'easeInOut' }}><Logo size={110} /></motion.div><div className="label mt-2">Intelligence core</div></div>
        <motion.div className="panel p-4 space-y-2" initial={{ opacity: 0 }} animate={{ opacity: entered ? 1 : 0 }} transition={{ delay: 1.1 }}>
          <div className="label">What comes out</div>
          {['Structured fingerprints (DNA) of each incident', 'Possible relationships — each with its reasons', 'Contradictions and alternative explanations', 'What is missing, and the next safe step', 'Separate severity, confidence and completeness'].map((x) => <div key={x} className="text-[13px] flex gap-2"><Check size={14} className="text-ok mt-0.5" />{x}</div>)}
        </motion.div>
      </div>
      <Note>OMNIS does not simply detect suspicious content. It looks for <b>meaningful relationships between incidents</b> — and then questions whether those relationships are real.</Note>
    </>
  )
}

function C2() {
  const [sent, setSent] = useState(false)
  const types = [[MessageSquare, 'Text messages'], [Globe, 'Suspicious URLs'], [Mail, 'Emails (with headers)'], [ImageIcon, 'Screenshots & images'], [QrCode, 'QR codes'], [FileText, 'PDF documents'], [Inbox, 'Incident descriptions']] as const
  return (
    <>
      <H n={1} title="The Incident Intake" lead="Submit evidence in almost any form. Files are validated by their content signature, never executed; URLs are analysed as text and never visited." />
      <div className="grid md:grid-cols-2 gap-6">
        <div className="grid grid-cols-2 gap-2">{types.map(([I, t]) => <div key={t} className="panel p-3 flex items-center gap-2 text-[13px]"><I size={16} className="text-cyan" />{t}</div>)}</div>
        <div className="panel p-4">
          <div className="label mb-2">Simulated submission</div>
          <div className="mono text-[12px] bg-surface border border-line rounded p-3">{EX.sms}</div>
          <Button variant="primary" className="mt-3" onClick={() => setSent(true)} disabled={sent}>Submit</Button>
          <AnimatePresence>{sent && (
            <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="mt-4 rounded border border-cyan/40 p-3">
              <div className="flex items-center gap-2"><Badge tone="cyan">INC-xxxx</Badge><span className="text-[13px] font-medium">Incident record created</span></div>
              <ul className="text-[12.5px] text-muted mt-2 space-y-1"><li>· Evidence fingerprinted (SHA-256) and stored inertly</li><li>· Personal data masked before storage</li><li>· Text, OCR and QR content extracted</li><li>· Ten analysis stages recorded in the event log</li></ul>
            </motion.div>)}</AnimatePresence>
        </div>
      </div>
    </>
  )
}

function C3() {
  const a = usePlayground(EX.sms, true)
  const b = usePlayground(EX.hindi, true)
  const row = (r: any) => r && [['Language', r.dna.fingerprint.language.primary], ['Communication', label(r.dna.fingerprint.communication.type)], ['Urgency', r.dna.fingerprint.urgency.level], ['Claimed identity', label(r.dna.fingerprint.claimed_identity.type)],
    ['Brand references', r.dna.fingerprint.brand_references.join(', ') || '—'], ['URL indicators', r.dna.fingerprint.url.registered_domains.join(', ') || '—'], ['Requested actions', r.dna.fingerprint.requested_actions.map(label).join(', ') || '—'], ['Visual', 'unknown (no image)']]
  const ra = row(a.r), rb = row(b.r)
  return (
    <>
      <H n={2} title="Incident DNA" lead="OMNIS converts each incident into structured characteristics — computed live below by the real engine from two messages in different languages." />
      <div className="grid md:grid-cols-2 gap-4">
        {[[EX.sms, ra], [EX.hindi, rb]].map(([txt, rows]: any, k) => (
          <div key={k} className="panel p-4"><div className="mono text-[11.5px] text-muted mb-3 line-clamp-3">{txt}</div>
            {!rows ? <Loader2 className="animate-spin text-cyan" /> : <table className="w-full text-[12.5px]"><tbody>{rows.map(([x, y]: any, i: number) => {
              const other = (k === 0 ? rb : ra)?.[i]?.[1]
              const same = other !== undefined && other === y
              return <tr key={x} className="border-b border-line/50"><td className="label py-1.5 pr-2">{x}</td><td className={clsx(same ? 'text-cyan' : 'text-ink')}>{y}</td><td>{same ? <Badge tone="cyan">shared</Badge> : <Badge>differs</Badge>}</td></tr>
            })}</tbody></table>}
          </div>
        ))}
      </div>
      <Note>Different wording and language — yet several characteristics are shared. <b>Similar DNA does not automatically mean the incidents are connected.</b> Common templates and popular brands produce similar fingerprints in unrelated attacks.</Note>
    </>
  )
}

function C4() {
  const [sel, setSel] = useState<any>(null)
  const [shown, setShown] = useState(false)
  useEffect(() => { const t = setTimeout(() => setShown(true), 900); return () => clearTimeout(t) }, [])
  const nodes = useMemo(() => [
    { id: 'A', type: 'incident', label: 'SMS · INC-A', severity: 'high' }, { id: 'B', type: 'incident', label: 'Email · INC-B', severity: 'high' }, { id: 'C', type: 'incident', label: 'Parcel SMS · INC-C', severity: 'low', isolated: true },
    { id: 'd1', type: 'domain', label: 'kvu-student-verify[.]example' }, { id: 'b1', type: 'brand', label: 'Kestrel Valley University' }, { id: 's1', type: 'source', label: 'SMS' },
  ], [])
  const edges = useMemo(() => [
    { id: 'eA', source: 'A', target: 'd1', kind: 'contains', explanation: 'Domain extracted directly from INC-A.' }, { id: 'eB', source: 'B', target: 'd1', kind: 'contains', explanation: 'Same domain extracted from INC-B.' },
    { id: 'bA', source: 'A', target: 'b1', kind: 'claims', explanation: 'INC-A claims to be from the university — a claim, not a verified identity.' }, { id: 'bB', source: 'B', target: 'b1', kind: 'claims', explanation: 'INC-B makes the same claim.' },
    { id: 'sA', source: 's1', target: 'A', kind: 'reported_via', explanation: 'Reported by SMS.' }, { id: 'sC', source: 's1', target: 'C', kind: 'reported_via', explanation: 'Reported by SMS. A shared channel is not evidence of a link.' },
    ...(shown ? [{ id: 'R', source: 'A', target: 'B', kind: 'relationship', nature: 'observed', confidence_score: 0.65, explanation: 'INC-A and INC-B share a directly observed indicator: the same domain was extracted from both. Confidence: high (not very high — unverified).' }] : []),
  ], [shown])
  return (
    <>
      <H n={3} title="Intelligence Network" lead="Nodes are incidents, domains, URLs, brands, indicators, report sources and patterns. Every edge carries its reason. Click an edge." />
      <div className="grid md:grid-cols-[1fr_300px] gap-4">
        <CytoGraph nodes={nodes} edges={edges} height={360} onEdge={setSel} onNode={() => setSel(null)} />
        <div className="panel p-4">
          {sel ? <><div className="label">Why does this connection exist?</div><p className="text-[13px] mt-2">{sel.explanation}</p></> : <p className="text-[12.5px] text-muted">Example data. Click any line. The solid cyan line between INC-A and INC-B appeared because they share a <b>directly observed</b> domain.</p>}
          <div className="space-y-1.5 mt-4 text-[12px] text-muted"><div><b className="text-cyan">Solid</b> — shared indicator, observed</div><div><b className="text-info">Dashed</b> — inferred similarity</div><div><b>Dotted</b> — claims & channels</div><div><b className="text-violet">Violet dashed</b> — unresolved hypotheses</div></div>
        </div>
      </div>
      <Note>Edge types: shared indicator · similar message · same claimed brand · temporal relationship · visual similarity · semantic similarity. INC-C sits isolated: same channel, nothing distinctive in common.</Note>
    </>
  )
}

function C5() {
  const { r } = usePlayground(EX.challenge, true)
  const [stage, setStage] = useState(0)
  useEffect(() => { if (!r) return; const ts = [1, 2, 3, 4].map((s, i) => setTimeout(() => setStage(s), 700 * (i + 1))); return () => ts.forEach(clearTimeout) }, [r])
  const c = r?.classification
  return (
    <>
      <H n={4} title="The Self-Challenging Intelligence Engine" lead="OMNIS does not simply agree with its first finding. Watch a live assessment of a mixed-signal message — it urges verification through a link, yet also contains safety guidance — being challenged and revised." />
      {!c ? <Loader2 className="animate-spin text-cyan" /> : (
        <div className="grid md:grid-cols-2 gap-4">
          <div className="panel p-4"><div className="mono text-[11.5px] text-muted mb-3">{EX.challenge}</div><div className="label mb-1">Initial conclusion (supporting evidence only)</div><p className="text-[14px]">{c.initial_conclusion}</p><div className="mt-2"><ConfidenceBadge level={c.stages.confidence.initial_level} /></div>
            <div className="label mt-4 mb-1">What supports it?</div><FindingList items={c.stages.supporting.slice(0, 4)} /></div>
          <div className="space-y-3">
            {stage >= 1 && <motion.div initial={{ opacity: 0, x: 10 }} animate={{ opacity: 1, x: 0 }} className="panel p-3 border-amber/30"><div className="label">What contradicts it?</div><FindingList items={c.stages.contradicting} empty="Nothing found — absence of contradiction is not proof." /></motion.div>}
            {stage >= 2 && <motion.div initial={{ opacity: 0, x: 10 }} animate={{ opacity: 1, x: 0 }} className="panel p-3"><div className="label">Is there another explanation?</div>{c.stages.alternatives.map((a: any) => <div key={a.explanation} className="text-[12.5px] mt-1"><Badge>{a.plausibility}</Badge> {a.explanation}</div>)}</motion.div>}
            {stage >= 3 && <motion.div initial={{ opacity: 0, x: 10 }} animate={{ opacity: 1, x: 0 }} className="panel p-3"><div className="label">What evidence is missing?</div>{c.stages.missing.slice(0, 3).map((g: any) => <div key={g.key} className="text-[12.5px] mt-1">· {g.title}</div>)}</motion.div>}
            {stage >= 4 && <motion.div initial={{ opacity: 0, scale: 0.98 }} animate={{ opacity: 1, scale: 1 }} className="panel p-3 border-violet/40"><div className="label">Revised conclusion</div><p className="text-[14px] mt-1">{c.conclusion}</p><div className="flex items-center gap-2 mt-2"><ConfidenceBadge level={c.stages.confidence.initial_level} /> → <ConfidenceBadge level={c.level} /></div></motion.div>}
          </div>
        </div>
      )}
      <Note>Self-challenge makes reasoning visible and reduces overconfidence. <b>It is not a guarantee of accuracy</b> — which is why every hypothesis also has a human-review stage.</Note>
    </>
  )
}

function C6() {
  const [res, setRes] = useState<any>(null)
  useEffect(() => { api.post('/playground/compare', { a: EX.generic_a, b: EX.generic_b }).then(setRes).catch(() => {}) }, [])
  const a = res?.assessment
  return (
    <>
      <H n={5} title="The Coincidence Detector" lead="Two messages with almost identical wording. Are they connected? The real detector checks whether the shared wording is common or distinctive." />
      <div className="grid md:grid-cols-2 gap-3 mb-4">{[EX.generic_a, EX.generic_b].map((t) => <div key={t} className="panel p-3 mono text-[12px]">{t}</div>)}</div>
      {!a ? <Loader2 className="animate-spin text-cyan" /> : (
        <div className="grid md:grid-cols-3 gap-4">
          <div className="panel p-4 border-amber/40"><div className="label">Assessment</div><div className="text-[20px] font-semibold mt-1">{a.assessment_label}</div><ul className="text-[12.5px] mt-2 space-y-1">{a.reasoning.map((x: string) => <li key={x}>· {x}</li>)}</ul><div className="text-2xs text-faint mt-2">NEXUS: {res.decision.create ? 'would propose a link' : res.decision.reason}</div></div>
          <div className="panel p-4"><div className="label mb-1">Is the shared wording distinctive?</div>{a.distinctiveness.slice(0, 6).map((d: any, i: number) => <div key={i} className="text-[12px] mt-1"><Badge tone={d.rating === 'generic' ? 'gray' : 'blue'}>{d.rating}</Badge> {d.feature}</div>)}</div>
          <div className="panel p-4"><div className="label mb-1">Alternative explanations</div>{a.alternative_explanations.map((x: any) => <div key={x.explanation} className="text-[12.5px] mt-1"><Badge tone={x.plausibility === 'high' ? 'amber' : 'gray'}>{x.plausibility}</Badge> {x.explanation}</div>)}</div>
        </div>
      )}
      <Note>Identical text, different brands and unconnected domains: OMNIS refuses to link incidents on generic wording alone, and tells you why.</Note>
    </>
  )
}

function C7() {
  const { r } = usePlayground(EX.parcel, true)
  return (
    <>
      <H n={6} title="The Missing Evidence Engine" lead="An investigation with incomplete evidence: a single parcel-fee SMS. OMNIS lists what is known, what is unknown, and which missing evidence would actually help." />
      {!r ? <Loader2 className="animate-spin text-cyan" /> : (
        <div className="grid md:grid-cols-3 gap-4">
          <div className="panel p-4"><div className="label mb-2 text-ok">What is known</div>{r.indicators.map((i: any) => <div key={i.normalized} className="text-[12.5px]">· {label(i.type)}: <span className="mono">{i.value}</span></div>)}<div className="text-[12.5px]">· Requests: {r.lingua.sensitive_requests.map(label).join(', ') || 'nothing sensitive'}</div><div className="text-[12.5px]">· Urgency: {r.lingua.urgency.level}</div></div>
          <div className="panel p-4"><div className="label mb-2">What remains unknown</div>{r.dna.unknowns.map((u: any) => <div key={u.attribute} className="text-[12.5px] mt-1 flex gap-1.5"><KindTag kind="unknown" />{u.reason}</div>)}</div>
          <div className="panel p-4 border-violet/30"><div className="label mb-2">Missing evidence that would help</div>{r.classification.stages.missing.slice(0, 4).map((g: any) => <div key={g.key} className="text-[12.5px] mb-2"><b>{g.title}</b><div className="text-muted">{g.why}</div><div className="text-ok text-[12px]">Next safe step: {g.next_step}</div></div>)}</div>
        </div>
      )}
      <Note>Some conclusions <b>cannot currently be established</b> — for example who operates the domain, or whether anyone paid. OMNIS never invents missing information to fill the gap.</Note>
    </>
  )
}

const TM = [
  { t: 'Day 1 09:05', known: ['INC-A submitted (SMS)'], later: ['INC-B', 'Relationship A↔B', 'Contradiction: Reply-To mismatch'] },
  { t: 'Day 1 15:30', known: ['INC-A', 'INC-B submitted (email)', 'Relationship A↔B proposed — shared domain'], later: ['Contradiction: Reply-To mismatch', 'Analyst accepts A↔B'] },
  { t: 'Day 2 09:30', known: ['INC-A', 'INC-B', 'A↔B', 'Full headers added: SPF fail', 'Contradiction recorded'], later: ['Analyst accepts A↔B'] },
  { t: 'Day 4 10:00', known: ['INC-A', 'INC-B', 'A↔B accepted for investigation', 'Contradiction recorded'], later: [] },
]
function C8() {
  const [i, setI] = useState(0)
  return (
    <>
      <H n={7} title="Investigation Time Machine" lead="Move through an investigation. The view separates what was known at that moment from what was discovered later. (Illustrative example.)" />
      <div className="panel p-5">
        <input type="range" min={0} max={TM.length - 1} value={i} onChange={(e) => setI(Number(e.target.value))} className="w-full accent-cyan" aria-label="Time" />
        <div className="flex justify-between text-2xs mono text-faint mt-1">{TM.map((s) => <span key={s.t}>{s.t}</span>)}</div>
        <div className="grid md:grid-cols-2 gap-4 mt-5">
          <div className="rounded border border-cyan/40 bg-cyan/[0.04] p-4"><div className="label text-cyan mb-2">Known at this time</div>{TM[i].known.map((k) => <motion.div key={k} initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="text-[13px]">· {k}</motion.div>)}</div>
          <div className="rounded border border-dashed border-linestrong p-4 opacity-80"><div className="label mb-2">Discovered later</div>{TM[i].later.length ? TM[i].later.map((k) => <div key={k} className="text-[13px] text-muted">· {k}</div>) : <div className="text-[13px] text-muted">Nothing — this is the present.</div>}</div>
        </div>
      </div>
      <Note>OMNIS never pretends knowledge existed before it was discovered. Snapshots are rebuilt from timestamps and each hypothesis's recorded history.</Note>
    </>
  )
}

const RP = ['Evidence submitted', 'Analysis performed', 'Connection proposed', 'Connection challenged', 'Finding revised', 'Final assessment']
function C9() {
  const [i, setI] = useState(0)
  const [play, setPlay] = useState(false)
  useEffect(() => { if (!play) return; if (i >= RP.length - 1) { setPlay(false); return } const t = setTimeout(() => setI(i + 1), 900); return () => clearTimeout(t) }, [play, i])
  const desc = ['A screenshot arrives; SHA-256 fingerprint recorded.', 'OCR reads the text; indicators and DNA are generated.', 'NEXUS proposes a link to an earlier SMS: same look-alike target.', 'VERITAS finds different domains and template-level similarity only.', 'Confidence falls from low to very low; wording becomes more cautious.', 'Analyst rejects the link pending infrastructure evidence.']
  return (
    <>
      <H n={8} title="Investigation Replay" lead="Every investigation can be reconstructed from its event log: submitted, analysed, proposed, challenged, revised, decided." />
      <div className="panel p-5">
        <div className="flex gap-2 mb-4"><Button size="sm" variant="primary" onClick={() => { if (i >= RP.length - 1) setI(0); setPlay(!play) }}>{play ? 'Pause' : 'Play'}</Button><Button size="sm" onClick={() => setI(Math.max(0, i - 1))}>Step back</Button><Button size="sm" onClick={() => setI(Math.min(RP.length - 1, i + 1))}>Step forward</Button></div>
        <div className="flex items-center gap-1">{RP.map((s, k) => <div key={s} className="flex-1"><div className={clsx('h-1.5 rounded', k <= i ? 'bg-cyan' : 'bg-line')} /><div className={clsx('text-[11.5px] mt-1.5', k === i ? 'text-ink' : 'text-faint')}>{s}</div></div>)}</div>
        <AnimatePresence mode="wait"><motion.p key={i} initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="text-[15px] mt-5">{desc[i]}</motion.p></AnimatePresence>
      </div>
      <Note>Replays of real investigations come only from recorded events. The sample investigation's events are labelled <b>synthetic</b>: produced by the real pipeline under a simulated clock.</Note>
    </>
  )
}

function C10() {
  return (
    <>
      <H n={9} title="Uncertainty and Impact" lead="Three measurements that must never be confused — or merged into one score." />
      <Triad severity="high" confidence="moderate" completeness="early_stage" explain={{ severity: 'Threat severity: how serious the threat could be if real.', confidence: 'Evidence confidence: how strongly the evidence supports the conclusion.', completeness: 'Investigation completeness: how much relevant information has been examined.' }} />
      <div className="panel p-4 mt-4 text-[13.5px] leading-relaxed">
        <b>Example:</b> a message asking students for their portal password is <span className="text-danger">high severity</span> — if real, accounts could be taken over. The evidence that it is phishing is only <span className="text-info">moderate</span>: no headers, no confirmation from the university. And investigation completeness is <span className="text-violet">early stage</span>: only the message text has been examined.
        <p className="mt-2 text-muted">A single “risk score” would hide all of that. High severity does not mean high certainty; low completeness means the picture may still change.</p>
      </div>
      <Note>The Impact Simulator follows the same discipline: scenarios are built on explicit assumptions and are always labelled hypothetical — never as harm that has occurred.</Note>
    </>
  )
}

function C11() {
  const { r } = usePlayground(EX.privacy, true)
  return (
    <>
      <H n={10} title="Privacy" lead="Community intelligence keeps the useful indicators while removing what identifies people. Live masking by the real privacy engine:" />
      <div className="grid md:grid-cols-2 gap-4">
        <div className="panel p-4"><div className="label mb-2">As received</div><div className="mono text-[12.5px] leading-relaxed">{EX.privacy}</div></div>
        <div className="panel p-4 border-ok/30"><div className="label mb-2 text-ok">As stored</div>{!r ? <Loader2 className="animate-spin text-cyan" /> : <div className="mono text-[12.5px] leading-relaxed">{r.masked}</div>}</div>
      </div>
      {r && <div className="panel p-4 mt-4"><div className="label mb-2">Detections</div><div className="flex flex-wrap gap-2">{r.privacy.map((d: any) => <Badge key={d.id} tone="amber">{label(d.type)} → {d.masked}{d.preserves && ' · hash kept'}</Badge>)}</div>
        <p className="text-[12.5px] text-muted mt-2">The phone number and free-mail address survive only as salted hashes — so two reports of the same scam number can still be linked, without storing the number.</p></div>}
      <Note>Reporters can stay anonymous or pseudonymous, review masking before submitting, choose a retention period and delete their report with a one-time token. Reporter identity is never shown in shared intelligence.</Note>
    </>
  )
}

function C12({ onFinish }: { onFinish: (to?: string) => void }) {
  const { load, busy } = useLoadSample()
  const { me, can } = useApp()
  return (
    <>
      <H n={11} title="Your First Investigation" lead="Ready. Explore a complete synthetic investigation — ten fictional reports analysed by the real pipeline — or start your own." />
      <div className="grid md:grid-cols-2 gap-4">
        <div className="panel p-6 border-cyan/40">
          <div className="text-[17px] font-semibold">Explore a sample investigation</div>
          <p className="text-muted text-[13px] mt-2">A fictional university faces SMS, email, screenshot, QR-poster and PDF phishing in three languages — plus one genuine notice and two unrelated scams. Includes contradictions, gaps, analyst decisions and a report.</p>
          {can('supervisor', 'admin') ? <Button variant="primary" className="mt-4" busy={busy} onClick={async () => { const r = await load(); if (r) onFinish(`/lab?inv=${r.investigation_id}`) }}>Load sample & open the Lab</Button>
            : me?.is_official ? <p className="text-[12.5px] text-amber mt-4">Loading the sample needs a supervisor. If it is already loaded, open the Lab from the sidebar.</p>
            : <Link to="/login/official"><Button variant="primary" className="mt-4">Sign in as an investigator to explore it</Button></Link>}
        </div>
        <div className="panel p-6">
          <div className="text-[17px] font-semibold">Start a new investigation</div>
          <p className="text-muted text-[13px] mt-2">Paste a suspicious message, URL or email, or upload a screenshot, QR code or PDF. Nothing is executed or visited.</p>
          <Button className="mt-4" onClick={() => onFinish('/intake')}>Open Incident Intake</Button>
        </div>
      </div>
      <p className="text-center text-faint text-[12px] mt-8">You can replay the Academy any time from Help (graduation cap) or Settings → Tutorial.</p>
    </>
  )
}
