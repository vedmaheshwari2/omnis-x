import clsx from 'clsx'
import { AnimatePresence, motion } from 'framer-motion'
import {
  Archive, BarChart3, Bell, BookOpen, Bot, FilePlus2, KeyRound, LogOut, ShieldCheck, ListChecks, ChevronsLeft, ChevronsRight, CircleDot, Dna, FileText, GitCompareArrows, Globe2, GraduationCap, History, Inbox,
  LayoutDashboard, Microscope, Moon, Network, PlayCircle, Scale, Search, SearchX, Send, Settings, Split, Sun, Users, X,
} from 'lucide-react'
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom'
import { api } from '../lib/api'
import { routeFor, when } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useApp } from '../lib/store'
import { Badge, DemoBadge, RefChip } from './ui'

export const NAV = [
  { group: 'Operate', items: [
    { to: '/', label: 'Command Center', icon: LayoutDashboard },
    { to: '/intake', label: 'Incident Intake', icon: Inbox },
    { to: '/lab', label: 'Investigation Lab', icon: Microscope },
  ] },
  { group: 'Analyse', items: [
    { to: '/graph', label: 'Intelligence Graph', icon: Network },
    { to: '/dna', label: 'Incident DNA', icon: Dna },
    { to: '/timeline', label: 'Timeline', icon: History },
    { to: '/vault', label: 'Evidence Vault', icon: Archive },
  ] },
  { group: 'Challenge', items: [
    { to: '/challenge', label: 'Self-Challenging Engine', icon: Scale },
    { to: '/coincidence', label: 'Coincidence Detector', icon: GitCompareArrows },
    { to: '/missing', label: 'Missing Evidence', icon: SearchX },
    { to: '/contradictions', label: 'Contradiction Network', icon: Split },
  ] },
  { group: 'Reconstruct', items: [
    { to: '/replay', label: 'Investigation Replay', icon: PlayCircle },
    { to: '/impact', label: 'Impact Simulator', icon: Users },
  ] },
  { group: 'Share', items: [
    { to: '/community', label: 'Community Intelligence', icon: Globe2 },
    { to: '/reports', label: 'Intelligence Reports', icon: FileText },
    { to: '/analytics', label: 'Analytics', icon: BarChart3 },
    { to: '/settings', label: 'Settings', icon: Settings },
  ] },
]
const CITIZEN_NAV = [{ group: 'Reporting', items: [
  { to: '/report', label: 'Report something', icon: FilePlus2 },
  { to: '/my', label: 'My reports & messages', icon: ListChecks },
  { to: '/sessions', label: 'My sessions', icon: KeyRound },
] }]
const WRITE = ['analyst', 'investigator', 'supervisor']
function navFor(role: string) {
  if (role === 'citizen') return CITIZEN_NAV
  const groups = NAV.map((g) => ({ ...g, items: g.items.filter((it) => {
    if (role === 'admin') return ['/', '/community', '/settings'].includes(it.to) && it.to !== '/'
    if (it.to === '/intake') return WRITE.includes(role)
    return true
  }) })).filter((g) => g.items.length)
  const extra = [...(['admin', 'supervisor', 'auditor'].includes(role) ? [{ to: '/admin', label: role === 'supervisor' ? 'Access requests' : 'Admin console', icon: ShieldCheck }] : []),
    { to: '/sessions', label: 'My sessions', icon: KeyRound }]
  return [...groups, { group: 'Account', items: extra }]
}
const FLAT = NAV.flatMap((g) => g.items)

export function Logo({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden>
      <circle cx="16" cy="16" r="10.5" fill="none" stroke="rgb(var(--cyan))" strokeWidth="1.6" />
      <circle cx="16" cy="16" r="5" fill="none" stroke="rgb(var(--cyan) / .45)" strokeWidth="1.2" />
      <path d="M8.5 8.5l15 15M23.5 8.5l-15 15" stroke="rgb(var(--violet))" strokeWidth="1.6" strokeLinecap="round" />
      <circle cx="16" cy="16" r="2" fill="rgb(var(--cyan))" />
    </svg>
  )
}

function Sidebar({ collapsed, setCollapsed }: { collapsed: boolean; setCollapsed: (v: boolean) => void }) {
  const { me } = useApp()
  const groups = navFor(me?.role || 'citizen')
  return (
    <aside className={clsx('no-print shrink-0 h-full border-r border-line bg-surface/80 backdrop-blur flex flex-col transition-[width] duration-200', collapsed ? 'w-[60px]' : 'w-[236px]')}>
      <div className="h-14 flex items-center gap-2.5 px-3.5 border-b border-line">
        <Logo />
        {!collapsed && <div className="leading-tight"><div className="font-semibold tracking-[0.18em] text-[13px]">OMNIS <span className="text-cyan">X</span></div><div className="text-2xs text-faint">Intelligence & Investigation</div></div>}
      </div>
      <nav className="flex-1 overflow-y-auto py-2" aria-label="Main">
        {groups.map((g) => (
          <div key={g.group} className="mb-1">
            {!collapsed && <div className="label px-4 pt-3 pb-1">{g.group}</div>}
            {g.items.map((it) => (
              <NavLink key={it.to} to={it.to} end={it.to === '/'} title={it.label}
                className={({ isActive }) => clsx('relative flex items-center gap-2.5 mx-2 px-2.5 py-[7px] rounded text-[13px] transition', isActive ? 'bg-cyan/10 text-ink' : 'text-muted hover:text-ink hover:bg-raised')}>
                {({ isActive }) => (<>
                  {isActive && <span className="absolute left-0 top-1.5 bottom-1.5 w-[2px] rounded bg-cyan" />}
                  <it.icon size={16} className={isActive ? 'text-cyan' : ''} />
                  {!collapsed && <span className="truncate flex-1">{it.label}</span>}
                  {!collapsed && it.to === '/admin' && (me?.pending_approvals ?? 0) > 0 && <Badge tone="amber">{me!.pending_approvals}</Badge>}
                </>)}
              </NavLink>
            ))}
          </div>
        ))}
      </nav>
      <button onClick={() => setCollapsed(!collapsed)} className="h-10 border-t border-line flex items-center justify-center gap-2 text-muted hover:text-ink text-[12px]" aria-label={collapsed ? 'Expand navigation' : 'Collapse navigation'}>
        {collapsed ? <ChevronsRight size={16} /> : <><ChevronsLeft size={16} />Collapse</>}
      </button>
    </aside>
  )
}

function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const nav = useNavigate()
  const [q, setQ] = useState('')
  const [results, setResults] = useState<any[]>([])
  const [sel, setSel] = useState(0)
  const inputRef = useRef<HTMLInputElement>(null)
  useEffect(() => { if (open) { setQ(''); setResults([]); setSel(0); setTimeout(() => inputRef.current?.focus(), 30) } }, [open])
  useEffect(() => {
    if (q.trim().length < 2) { setResults([]); return }
    const t = setTimeout(() => api.get(`/search?q=${encodeURIComponent(q.trim())}`).then((r) => setResults(r.results)).catch(() => setResults([])), 160)
    return () => clearTimeout(t)
  }, [q])
  const pages = FLAT.filter((p) => p.label.toLowerCase().includes(q.toLowerCase())).map((p) => ({ type: 'page', id: p.to, label: p.label, hint: 'Go to page' }))
  const extras = [{ type: 'page', id: '/academy', label: 'OMNIS X Academy (tutorial)', hint: 'Replay tutorial' }].filter((p) => p.label.toLowerCase().includes(q.toLowerCase()))
  const items = [...pages, ...extras, ...results]
  const go = (it: any) => { onClose(); nav(it.type === 'page' ? it.id : it.type === 'indicator' ? `/incidents/${it.id}` : it.type === 'restricted' ? `/lab?restricted=${it.id}` : routeFor(it)) }
  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-50 bg-black/55 backdrop-blur-sm flex items-start justify-center pt-[12vh] px-4" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onMouseDown={onClose}>
          <motion.div className="panel w-full max-w-xl overflow-hidden" initial={{ y: -8 }} animate={{ y: 0 }} onMouseDown={(e) => e.stopPropagation()} role="dialog" aria-label="Command palette">
            <div className="flex items-center gap-2 px-3 border-b border-line">
              <Search size={16} className="text-muted" />
              <input ref={inputRef} value={q} onChange={(e) => { setQ(e.target.value); setSel(0) }} placeholder="Search incidents, indicators, hypotheses, pages…" className="flex-1 bg-transparent py-3 outline-none"
                onKeyDown={(e) => {
                  if (e.key === 'ArrowDown') { e.preventDefault(); setSel((s) => Math.min(items.length - 1, s + 1)) }
                  if (e.key === 'ArrowUp') { e.preventDefault(); setSel((s) => Math.max(0, s - 1)) }
                  if (e.key === 'Enter' && items[sel]) go(items[sel])
                  if (e.key === 'Escape') onClose()
                }} />
              <kbd className="mono text-faint">esc</kbd>
            </div>
            <ul className="max-h-[50vh] overflow-y-auto py-1">
              {items.length === 0 && <li className="px-4 py-6 text-center text-muted text-[12.5px]">{q.length < 2 ? 'Type to search the investigation record.' : 'No matches in the record.'}</li>}
              {items.map((it, i) => (
                <li key={`${it.type}-${it.id}-${i}`}>
                  <button onMouseEnter={() => setSel(i)} onClick={() => go(it)} className={clsx('w-full flex items-center justify-between gap-3 px-4 py-2 text-left', i === sel ? 'bg-cyan/10' : '')}>
                    <span className="truncate">{it.label}</span>
                    <span className="flex items-center gap-2 shrink-0"><Badge>{it.type}</Badge>{it.hint && <span className="text-2xs text-faint">{it.hint}</span>}</span>
                  </button>
                </li>
              ))}
            </ul>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}

function Notifications() {
  const [open, setOpen] = useState(false)
  const { version } = useApp()
  const { data, reload } = useApi<any>('/notifications', [version])
  const nav = useNavigate()
  return (
    <div className="relative">
      <button aria-label="Notifications" onClick={() => setOpen(!open)} className="relative h-8 w-8 flex items-center justify-center rounded text-muted hover:text-ink hover:bg-raised">
        <Bell size={16} />{data?.unread > 0 && <span className="absolute top-1 right-1 h-4 min-w-4 px-1 rounded-full bg-cyan text-bg text-[9.5px] font-bold flex items-center justify-center">{Math.min(99, data.unread)}</span>}
      </button>
      {open && (
        <div className="absolute right-0 mt-2 w-[360px] panel z-40">
          <div className="flex items-center justify-between px-3 py-2 border-b border-line"><span className="font-medium">Notifications</span>
            <button className="text-[12px] link" onClick={async () => { await api.post('/notifications/read'); reload() }}>Mark all read</button></div>
          <ul className="max-h-[380px] overflow-y-auto">
            {!data?.items?.length && <li className="p-4 text-muted text-[12.5px]">No notifications. Relationship proposals and contradictions will appear here.</li>}
            {data?.items?.map((n: any) => (
              <li key={n.id}><button onClick={() => { setOpen(false); if (n.link) nav(n.link) }} className={clsx('w-full text-left px-3 py-2 border-b border-line/50 hover:bg-raised', !n.read && 'bg-cyan/[0.04]')}>
                <div className="flex items-center gap-2"><CircleDot size={10} className={n.level === 'warning' ? 'text-amber' : 'text-cyan'} /><span className="text-[12.5px] font-medium">{n.title}</span></div>
                <div className="text-[12px] text-muted pl-[18px]">{n.body}</div><div className="text-2xs text-faint pl-[18px]">{when(n.created_at)}</div>
              </button></li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

function renderAnswer(t: string) {
  return t.split('\n').map((line, i) => (
    <div key={i} className={line.startsWith('•') ? 'pl-3 -indent-3' : ''}>{line.split(/(\*\*[^*]+\*\*)/g).map((p, j) => p.startsWith('**') ? <b key={j}>{p.slice(2, -2)}</b> : p)}{!line && <br />}</div>
  ))
}

function Assistant() {
  const { assistantOpen, setAssistantOpen, investigationId, assistantContext, status } = useApp()
  const [msgs, setMsgs] = useState<any[]>([])
  const [q, setQ] = useState('')
  const [busy, setBusy] = useState(false)
  const endRef = useRef<HTMLDivElement>(null)
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [msgs])
  const ask = async (question: string) => {
    if (!question.trim()) return
    setMsgs((m) => [...m, { role: 'user', text: question }])
    setQ(''); setBusy(true)
    try {
      const r = await api.post('/assistant', { question, investigation_id: investigationId || null, incident_id: assistantContext.incident_id || null })
      setMsgs((m) => [...m, { role: 'ai', ...r }])
    } catch (e: any) { setMsgs((m) => [...m, { role: 'ai', answer: e.message, refs: [], grounding: 'error' }]) } finally { setBusy(false) }
  }
  const prompts = ['Summarize this investigation.', 'What evidence contradicts the current hypothesis?', 'Which information is still missing?', 'Which conclusions are directly supported by evidence?',
    assistantContext.incident_id ? `Show me incidents with similar characteristics to ${assistantContext.incident_id}.` : 'Show me incidents with similar characteristics to INC-0001.', 'Why did confidence change?']
  return (
    <AnimatePresence>
      {assistantOpen && (
        <motion.aside initial={{ x: 380 }} animate={{ x: 0 }} exit={{ x: 380 }} transition={{ type: 'tween', duration: 0.2 }} className="no-print fixed right-0 top-0 bottom-0 z-40 w-[380px] border-l border-violet/25 bg-surface/95 backdrop-blur flex flex-col">
          <div className="h-14 px-4 flex items-center justify-between border-b border-line">
            <div className="flex items-center gap-2"><Bot size={17} className="text-violet" /><div><div className="font-semibold text-[13px]">Investigator Assistant</div><div className="text-2xs text-faint">Grounded in the investigation record · {status?.ai?.configured ? 'AI + deterministic' : 'deterministic mode'}</div></div></div>
            <button aria-label="Close assistant" onClick={() => setAssistantOpen(false)} className="text-muted hover:text-ink"><X size={16} /></button>
          </div>
          <div className="flex-1 overflow-y-auto p-3 space-y-3">
            {msgs.length === 0 && (
              <div className="space-y-2">
                <p className="text-[12.5px] text-muted">I answer only from recorded evidence, relationships, hypotheses and gaps — and I say so when the record doesn't contain an answer.{assistantContext.incident_id && <> Context: <b>{assistantContext.incident_id}</b>.</>}</p>
                {prompts.map((p) => <button key={p} onClick={() => ask(p)} className="block w-full text-left panel-raised px-3 py-2 text-[12.5px] hover:border-violet/40">{p}</button>)}
              </div>
            )}
            {msgs.map((m, i) => m.role === 'user'
              ? <div key={i} className="ml-8 rounded bg-cyan/10 border border-cyan/20 px-3 py-2 text-[13px]">{m.text}</div>
              : <div key={i} className="mr-4 rounded bg-raised border border-line px-3 py-2 text-[12.5px] leading-relaxed space-y-0.5">
                  {renderAnswer(m.answer)}
                  {m.refs?.length > 0 && <div className="flex flex-wrap gap-1 pt-2">{m.refs.map((r: any, j: number) => <RefChip key={j} r={r} />)}</div>}
                  <div className="text-2xs text-faint pt-1">Grounding: {m.grounding}</div>
                </div>)}
            {busy && <div className="text-muted text-[12px]">Consulting the record…</div>}
            <div ref={endRef} />
          </div>
          <form className="p-3 border-t border-line flex gap-2" onSubmit={(e) => { e.preventDefault(); ask(q) }}>
            <input className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask about this investigation…" maxLength={1000} />
            <button aria-label="Send" className="px-3 rounded bg-violet/80 text-white hover:bg-violet" disabled={busy}><Send size={15} /></button>
          </form>
        </motion.aside>
      )}
    </AnimatePresence>
  )
}

function Toasts() {
  const { toasts } = useApp()
  return (
    <div className="fixed bottom-4 left-1/2 -translate-x-1/2 z-50 space-y-2" aria-live="polite">
      {toasts.map((t) => <div key={t.id} className={clsx('panel px-4 py-2 text-[13px]', t.tone === 'error' && 'border-danger/40', t.tone === 'ok' && 'border-ok/40', t.tone === 'warn' && 'border-amber/40')}>{t.text}</div>)}
    </div>
  )
}

function Topbar({ openPalette }: { openPalette: () => void }) {
  const { settings, setSetting, status, setAssistantOpen, assistantOpen, me, logout } = useApp()
  const dark = (settings.theme || 'dark') === 'dark'
  const ok = status && !status.error
  return (
    <header className="no-print h-14 shrink-0 border-b border-line bg-surface/60 backdrop-blur flex items-center gap-3 px-4">
      {me?.is_official ? <button onClick={openPalette} className="flex items-center gap-2 w-full max-w-md rounded border border-line bg-panel/60 px-3 py-1.5 text-muted hover:border-linestrong text-left" aria-label="Global search">
        <Search size={15} /><span className="flex-1 text-[12.5px]">Search the record…</span><kbd className="mono text-faint text-2xs">Ctrl K</kbd>
      </button> : <div className="text-[13px] text-muted">OMNIS X · Reporting portal</div>}
      <div className="flex-1" />
      {status?.counts?.synthetic_incidents > 0 && <span className="whitespace-nowrap"><DemoBadge /></span>}
      <Link to="/settings#status" className="hidden xl:flex items-center gap-1.5 text-[12px] text-muted hover:text-ink whitespace-nowrap" title="System status">
        <span className={clsx('h-2 w-2 rounded-full', ok ? 'bg-ok' : 'bg-danger')} />{ok ? (status.ai?.configured ? 'Online · AI assist' : 'Online · deterministic') : 'Backend offline'}
      </Link>
      {me?.is_official && <button onClick={() => setAssistantOpen(!assistantOpen)} className="flex items-center gap-1.5 rounded border border-violet/30 px-2.5 py-1 text-[12.5px] text-violet hover:bg-violet/10 whitespace-nowrap"><Bot size={15} />Assistant</button>}
      <Notifications />
      <Link to="/academy" title="Help · replay the OMNIS X Academy" className="h-8 w-8 flex items-center justify-center rounded text-muted hover:text-ink hover:bg-raised"><GraduationCap size={16} /></Link>
      <button aria-label="Toggle theme" onClick={() => setSetting('theme', dark ? 'light' : 'dark')} className="h-8 w-8 flex items-center justify-center rounded text-muted hover:text-ink hover:bg-raised">{dark ? <Sun size={16} /> : <Moon size={16} />}</button>
      <Link to="/sessions" className="flex items-center gap-2 pl-2 border-l border-line" title={`${me?.display_name} · ${me?.role}${me?.team ? ' · ' + me.team : ''}${me?.is_demo ? ' · demo account' : ''}`}>
        <div className="h-7 w-7 rounded-full bg-gradient-to-br from-cyan/50 to-violet/50 flex items-center justify-center text-[11px] font-semibold">{(me?.display_name || '?').split(' ').map((x) => x[0]).slice(0, 2).join('').toUpperCase()}</div>
        <div className="hidden xl:block leading-tight whitespace-nowrap max-w-[190px]"><div className="text-[12px] truncate">{me?.display_name}</div><div className="text-2xs text-faint capitalize">{me?.role}{me?.team ? ` · ${me.team}` : ''}{me?.is_demo ? ' · demo' : ''}</div></div>
      </Link>
      <button aria-label="Sign out" title="Sign out" onClick={logout} className="h-8 w-8 flex items-center justify-center rounded text-muted hover:text-danger hover:bg-raised"><LogOut size={16} /></button>
    </header>
  )
}

export function Shell({ children }: { children: ReactNode }) {
  const [collapsed, setCollapsed] = useState<boolean>(() => { try { return localStorage.getItem('omnis.nav') === '1' } catch { return false } })
  const [palette, setPalette] = useState(false)
  const loc = useLocation()
  const { assistantOpen, setAssistantContext, me } = useApp()
  useEffect(() => { try { localStorage.setItem('omnis.nav', collapsed ? '1' : '0') } catch { /* ignore */ } }, [collapsed])
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' && me?.is_official) { e.preventDefault(); setPalette(true) } }
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [])
  useEffect(() => {
    const m = loc.pathname.match(/^\/incidents\/(INC-\d+)/)
    setAssistantContext(m ? { incident_id: m[1] } : {})
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loc.pathname])
  const main = useMemo(() => children, [children])
  return (
    <div className="h-full flex">
      <Sidebar collapsed={collapsed} setCollapsed={setCollapsed} />
      <div className={clsx('flex-1 min-w-0 flex flex-col transition-[padding]', assistantOpen && 'xl:pr-[380px]')}>
        <Topbar openPalette={() => setPalette(true)} />
        <main className="flex-1 overflow-y-auto"><div className="max-w-[1480px] mx-auto px-6 py-6">{main}</div></main>
      </div>
      <CommandPalette open={palette} onClose={() => setPalette(false)} />
      <Assistant />
      <Toasts />
      <BookOpen className="hidden" />
    </div>
  )
}
