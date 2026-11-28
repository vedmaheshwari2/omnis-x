import clsx from 'clsx'
import { AnimatePresence, motion } from 'framer-motion'
import { Pause, Play, SkipBack, SkipForward } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Badge, Button, DemoBadge, EmptyState, ErrorState, InvestigationPicker, Loading, NeedsData, PageHeader, Panel, RefChip, Select } from '../components/ui'
import { label, when } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useApp } from '../lib/store'

export default function Replay() {
  const { investigationId } = useApp()
  const { data, error, loading, reload } = useApi<any>(investigationId ? `/replay/${investigationId}` : null, [investigationId])
  const [i, setI] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState('1')
  const frames = data?.frames || []
  useEffect(() => { setI(0); setPlaying(false) }, [investigationId])
  useEffect(() => {
    if (!playing) return
    if (i >= frames.length - 1) { setPlaying(false); return }
    const t = setTimeout(() => setI((x) => x + 1), 1100 / Number(speed))
    return () => clearTimeout(t)
  }, [playing, i, frames.length, speed])
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if ((e.target as HTMLElement).tagName === 'INPUT') return; if (e.key === 'ArrowRight') setI((x) => Math.min(frames.length - 1, x + 1)); if (e.key === 'ArrowLeft') setI((x) => Math.max(0, x - 1)); if (e.key === ' ') { e.preventDefault(); setPlaying((p) => !p) } }
    window.addEventListener('keydown', h); return () => window.removeEventListener('keydown', h)
  }, [frames.length])
  if (!investigationId) return <><PageHeader title="Investigation Replay" purpose="Reconstruct an investigation step by step." /><NeedsData /></>
  if (loading && !data) return <Loading rows={5} />
  if (error) return <ErrorState error={error} retry={reload} />
  if (!frames.length) return <div className="panel"><EmptyState title="No events recorded" /></div>
  const f = frames[i]
  return (
    <>
      <PageHeader title="Investigation Replay" demo={data.is_synthetic} question={4} purpose={data.note} actions={<InvestigationPicker />} />
      <Panel className="mb-4" bodyClass="p-3">
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" onClick={() => setI(Math.max(0, i - 1))} icon={<SkipBack size={14} />}>Back</Button>
          <Button size="sm" variant="primary" onClick={() => { if (i >= frames.length - 1) setI(0); setPlaying(!playing) }} icon={playing ? <Pause size={14} /> : <Play size={14} />}>{playing ? 'Pause' : 'Play'}</Button>
          <Button size="sm" onClick={() => setI(Math.min(frames.length - 1, i + 1))} icon={<SkipForward size={14} />}>Forward</Button>
          <Select className="w-24" value={speed} onChange={setSpeed} options={['0.5', '1', '2', '4'].map((s) => ({ value: s, label: `${s}×` }))} />
          <input type="range" min={0} max={frames.length - 1} value={i} onChange={(e) => setI(Number(e.target.value))} className="flex-1 min-w-[200px] accent-cyan" aria-label="Jump to event" />
          <span className="mono text-faint">{i + 1}/{frames.length}</span>
        </div>
      </Panel>
      <div className="grid xl:grid-cols-[1fr_360px] gap-4">
        <div className="space-y-4">
          <AnimatePresence mode="wait">
            <motion.div key={f.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.18 }}>
              <Panel title={<span className="flex items-center gap-2"><Badge tone="cyan">{f.actor}</Badge>{f.title}</span>} subtitle={`${when(f.at, true)} · ${label(f.type)}${f.user_handle ? ' · by ' + f.user_handle : ''}`} actions={f.is_synthetic && <DemoBadge text="SYNTHETIC EVENT" />}>
                <p className="text-[13.5px] leading-relaxed">{f.description || '—'}</p>
                <div className="grid md:grid-cols-2 gap-3 mt-3">
                  <div className="panel-raised p-3"><div className="label mb-1">Input</div><KV o={f.input} /></div>
                  <div className="panel-raised p-3"><div className="label mb-1">Result</div><KV o={f.result} /></div>
                </div>
                <div className="mt-3 rounded border border-violet/30 bg-violet/[0.04] p-3"><div className="label mb-1">Why this event matters</div><p className="text-[13px]">{f.why}</p></div>
                {f.refs?.length > 0 && <div className="flex flex-wrap gap-1 mt-3"><span className="label mr-1">Evidence at this stage</span>{f.refs.map((r: any, k: number) => <RefChip key={k} r={r} />)}</div>}
              </Panel>
            </motion.div>
          </AnimatePresence>
          <Panel title="Investigation state after this event">
            <div className="grid grid-cols-3 md:grid-cols-7 gap-2">{Object.entries(f.state).map(([k, v]: any) => <div key={k} className="panel-raised p-2 text-center"><div className="text-[18px] font-semibold tabular-nums">{v}</div><div className="label">{label(k)}</div></div>)}</div>
          </Panel>
        </div>
        <Panel title="Event log" bodyClass="p-2 max-h-[70vh] overflow-y-auto">
          {frames.map((x: any, k: number) => (
            <button key={x.id} onClick={() => { setI(k); setPlaying(false) }} className={clsx('w-full text-left px-2 py-1.5 rounded text-[12px] flex gap-2', k === i ? 'bg-cyan/10 text-ink' : k < i ? 'text-muted' : 'text-faint')}>
              <span className="mono shrink-0 w-6 text-right">{k + 1}</span><span className="truncate">{x.title}</span>
            </button>
          ))}
        </Panel>
      </div>
    </>
  )
}

function KV({ o }: { o: any }) {
  const e = Object.entries(o || {})
  if (!e.length) return <div className="text-faint text-[12px]">—</div>
  return <dl className="space-y-0.5">{e.map(([k, v]) => <div key={k} className="text-[12px] flex gap-2"><dt className="text-faint">{label(k)}</dt><dd className="mono break-all">{Array.isArray(v) ? v.join(', ') : typeof v === 'object' ? JSON.stringify(v) : String(v)}</dd></div>)}</dl>
}
