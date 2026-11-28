import { Database, Download, GraduationCap, RotateCcw, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Logo } from '../components/Shell'
import { Badge, Button, Confirm, Field, PageHeader, Panel, Select } from '../components/ui'
import { api } from '../lib/api'
import { useApp } from '../lib/store'
import { useLoadSample } from './CommandCenter'

function Toggle({ k, labelText, hint }: { k: string; labelText: string; hint?: string }) {
  const { settings, setSetting } = useApp()
  return (
    <label className="flex items-start justify-between gap-4 py-2 border-b border-line/50 last:border-0 cursor-pointer">
      <div><div className="text-[13px]">{labelText}</div>{hint && <div className="text-2xs text-faint">{hint}</div>}</div>
      <input type="checkbox" className="accent-cyan mt-1 h-4 w-4" checked={!!settings[k]} onChange={(e) => setSetting(k, e.target.checked)} />
    </label>
  )
}

export default function SettingsPage() {
  const { settings, setSetting, status, bump, toast } = useApp()
  const nav = useNavigate()
  const { load, busy } = useLoadSample()
  const [reset, setReset] = useState(false)
  const [wipe, setWipe] = useState(false)
  return (
    <>
      <PageHeader title="Settings" purpose="Appearance, AI configuration, privacy, data management, notifications, tutorial and system status." />
      <div className="grid lg:grid-cols-2 gap-4">
        <Panel title="Appearance">
          <Field label="Theme"><Select value={settings.theme || 'dark'} onChange={(v) => setSetting('theme', v)} options={[{ value: 'dark', label: 'Dark (intelligence)' }, { value: 'light', label: 'Light' }]} /></Field>
        </Panel>
        <Panel title="AI configuration" tone="ai" subtitle="Credentials are read from server environment variables only — never stored in the browser or database.">
          <div className="flex items-center gap-2 mb-2"><Badge tone={status?.ai?.configured ? 'green' : 'gray'}>{status?.ai?.mode || '…'}</Badge>{status?.ai?.configured && <span className="mono text-[12px]">{status.ai.provider} · {status.ai.model}</span>}</div>
          <p className="text-[12.5px] text-muted">{status?.ai?.note}</p>
          <pre className="mono text-[11.5px] bg-surface border border-line rounded p-2.5 mt-2">{`OMNIS_LLM_PROVIDER=anthropic   # or openai\nOMNIS_LLM_API_KEY=…\nOMNIS_LLM_MODEL=…             # optional`}</pre>
          <Toggle k="ai_assist_enabled" labelText="Allow AI interpretations when a provider is configured" hint="AI never creates indicators, relationships or confidence scores." />
        </Panel>
        <Panel title="Privacy & masking" subtitle="Defaults for new submissions; submitters can review each detection.">
          <Toggle k="mask_phone_numbers" labelText="Mask phone numbers" hint="Kept as salted hashes for correlation" />
          <Toggle k="mask_personal_emails" labelText="Mask personal (free-mail) addresses" hint="Kept as salted hashes" />
          <Toggle k="mask_names" labelText="Mask personal names" />
          <Toggle k="mask_financial_numbers" labelText="Mask card, ID and tax numbers" />
          <div className="mt-3"><Field label="Default community retention"><Select value={String(settings.community_retention_days || 90)} onChange={(v) => setSetting('community_retention_days', Number(v))} options={['30', '90', '180', '365'].map((d) => ({ value: d, label: `${d} days` }))} /></Field></div>
        </Panel>
        <Panel title="Notifications"><Toggle k="notify_relationships" labelText="New possible relationships" /><Toggle k="notify_contradictions" labelText="New contradictions" /></Panel>
        <Panel title="Data management" subtitle="Demo data is synthetic and removable without touching your own incidents.">
          <div className="flex flex-wrap gap-2">
            <Button icon={<Database size={14} />} busy={busy} onClick={load}>Load sample investigation</Button>
            <Button icon={<RotateCcw size={14} />} onClick={() => setReset(true)}>Reset demo data</Button>
            <a href="/api/data/export"><Button icon={<Download size={14} />}>Export all data</Button></a>
            <Button variant="danger" icon={<Trash2 size={14} />} onClick={() => setWipe(true)}>Delete all data</Button>
          </div>
        </Panel>
        <Panel title="Tutorial">
          <p className="text-[12.5px] text-muted mb-3">Status: {settings.tutorial_completed ? 'completed' : `in progress (chapter ${Number(settings.tutorial_progress || 0) + 1})`}</p>
          <Button variant="primary" icon={<GraduationCap size={14} />} onClick={() => nav('/academy')}>Replay OMNIS X Academy</Button>
        </Panel>
        <Panel title="System status" className="lg:col-span-2">
          <div id="status" className="grid md:grid-cols-3 gap-3 text-[12.5px]">
            {[['Backend', status && !status.error ? `online · v${status.version}` : status?.error || '…'], ['Database', status?.database], ['Authentication', status?.auth === 'demo' ? 'Accounts + demo accounts enabled' : 'Accounts (demo accounts off)'],
              ['OCR', status?.ocr?.available ? `Tesseract ${status.ocr.version}` : status?.ocr?.note], ['QR decoding', status?.qr?.available ? 'OpenCV available' : status?.qr?.note], ['Similarity', status?.embeddings?.note],
              ['URL reputation', status?.url_reputation?.note], ['Incidents', `${status?.counts?.incidents ?? 0} (${status?.counts?.synthetic_incidents ?? 0} synthetic)`], ['API docs', '/api/docs']].map(([k, v]) => (
              <div key={k} className="panel-raised p-3"><div className="label">{k}</div><div className="mt-0.5">{v}</div></div>
            ))}
          </div>
        </Panel>
        <Panel title="About OMNIS X" className="lg:col-span-2">
          <div className="flex items-start gap-4"><Logo size={44} />
            <div className="text-[13px] space-y-1.5"><div className="font-semibold">OMNIS X — Omnis Intelligence & Investigation System</div><div className="text-muted">Beyond Detection. Beyond Investigation. Into Intelligence.</div>
              <p className="text-muted">“Intelligence without evidence is speculation. Detection without context is incomplete. Conclusions without uncertainty are dangerous.”</p>
              <p className="text-2xs text-faint">A defensive tool: OMNIS never executes uploads, opens suspicious links, scans, probes or attacks systems.</p></div></div>
        </Panel>
      </div>
      <Confirm open={reset} onClose={() => setReset(false)} title="Reset demo data?" confirmText="Remove sample" body="All synthetic sample records are removed. Incidents you created are kept."
        onConfirm={async () => { await api.post('/demo/reset'); bump(); toast('Demo data removed', 'ok') }} />
      <Confirm open={wipe} onClose={() => setWipe(false)} title="Delete ALL data?" typed="DELETE ALL DATA" confirmText="Delete everything" body="Every incident, evidence file, report and community report is permanently deleted, including your own. Export first if you need a copy."
        onConfirm={async () => { await api.post('/data/delete-all', { confirm: 'DELETE ALL DATA' }); bump(); toast('All data deleted') }} />
    </>
  )
}
