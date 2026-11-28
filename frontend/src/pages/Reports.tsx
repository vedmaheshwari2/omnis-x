import { Download, FileJson, FileText, Plus, Printer } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Bars, SEV_COLORS } from '../components/charts'
import { Badge, Button, DemoBadge, EmptyState, ErrorState, InvestigationPicker, Loading, PageHeader, Panel, Triad } from '../components/ui'
import { api } from '../lib/api'
import { when } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useApp } from '../lib/store'

export default function Reports() {
  const [sp, setSp] = useSearchParams()
  const { investigationId, bump, toast } = useApp()
  const { data: list, error, loading, reload } = useApi<any[]>('/reports')
  const [busy, setBusy] = useState(false)
  const id = sp.get('id') || list?.find((r) => r.investigation_id === investigationId)?.id || list?.[0]?.id
  const { data: rep } = useApi<any>(id ? `/reports/${id}` : null, [id])
  useEffect(() => { if (sp.get('inv') && !sp.get('id') && list) { const r = list.find((x) => x.investigation_id === sp.get('inv')); if (r) setSp({ id: r.id }) } }, [list])  // eslint-disable-line
  const gen = async () => { setBusy(true); try { const r = await api.post('/reports', { investigation_id: investigationId }); toast(`${r.id} generated`, 'ok'); bump(); setSp({ id: r.id }) } catch (e: any) { toast(e.message, 'error') } finally { setBusy(false) } }
  return (
    <>
      <PageHeader title="Intelligence Reports" question={4} purpose="Professional reports generated only from the investigation record — no invented evidence, sources or certainty. Export as PDF, printable HTML or JSON."
        actions={<><InvestigationPicker /><Button variant="primary" busy={busy} disabled={!investigationId} onClick={gen} icon={<Plus size={14} />}>Generate report</Button></>} />
      {error && <ErrorState error={error} retry={reload} />}
      <div className="grid xl:grid-cols-[280px_1fr] gap-4">
        <Panel title="Reports" bodyClass="p-2">
          {loading && !list ? <Loading /> : !list?.length ? <EmptyState title="No reports yet" body="Generate one from the current investigation." /> : list.map((r) => (
            <button key={r.id} onClick={() => setSp({ id: r.id })} className={`w-full text-left rounded px-2.5 py-2 mb-1 border ${r.id === id ? 'border-cyan/50 bg-cyan/5' : 'border-transparent hover:bg-raised'}`}>
              <div className="flex items-center gap-1.5"><FileText size={13} className="text-cyan" /><span className="mono text-[12px]">{r.id}</span>{r.is_synthetic && <Badge tone="amber">demo</Badge>}</div>
              <div className="text-[12px] truncate mt-0.5">{r.title.replace('Intelligence Report — ', '')}</div><div className="text-2xs text-faint">{when(r.created_at)} · {r.sections} sections</div>
            </button>
          ))}
        </Panel>
        {!rep ? <div className="panel"><EmptyState title="Select a report" /></div> : <ReportView rep={rep} />}
      </div>
    </>
  )
}

function ReportView({ rep }: { rep: any }) {
  const c = rep.content
  return (
    <div className="panel">
      <div className="flex flex-wrap items-center gap-2 px-5 py-3 border-b border-line no-print">
        <a href={`/api/reports/${rep.id}/pdf`}><Button variant="primary" size="sm" icon={<Download size={13} />}>PDF</Button></a>
        <a href={`/api/reports/${rep.id}/html?download=true`}><Button size="sm" icon={<FileText size={13} />}>HTML</Button></a>
        <a href={`/api/reports/${rep.id}/json`}><Button size="sm" icon={<FileJson size={13} />}>JSON</Button></a>
        <a href={`/api/reports/${rep.id}/html`} target="_blank" rel="noreferrer"><Button size="sm" variant="ghost" icon={<Printer size={13} />}>Print view</Button></a>
      </div>
      <article className="px-8 py-6 max-w-[920px]">
        <div className="label text-cyan">OMNIS X · Intelligence report · {rep.id}</div>
        <h2 className="text-[22px] font-semibold mt-1">{rep.title}</h2>
        <div className="text-[12px] text-faint mt-1">Generated {when(rep.created_at, true)} · Investigation {c.investigation_id}</div>
        {c.synthetic && <div className="mt-3"><DemoBadge text="SYNTHETIC DEMO DATA — FICTIONAL ORGANISATIONS AND DOMAINS" /></div>}
        <div className="my-4"><Triad compact severity={c.measures.severity} confidence={c.measures.confidence} completeness={c.measures.completeness} /></div>
        {c.sections.filter((s: any) => s.key !== 'title').map((s: any) => (
          <section key={s.key} className="mt-6">
            <h3 className="text-[14.5px] font-semibold border-b border-line pb-1 mb-2">{s.title}</h3>
            {s.body && <p className="text-[13px] leading-relaxed">{s.body}</p>}
            {s.chart && <div className="max-w-lg mt-2"><div className="label mb-1">{s.chart.title}</div><Bars data={s.chart.data.map(([n, v]: any) => ({ name: n, value: v }))} colors={SEV_COLORS} height={150} /></div>}
            {s.bullets?.length > 0 && <ul className="list-disc pl-5 mt-1.5 text-[13px] space-y-1">{s.bullets.map((b: string, i: number) => <li key={i}>{b}</li>)}</ul>}
            {s.table && (s.table.rows.length ? (
              <div className="overflow-x-auto mt-2"><table className="w-full text-[12px] border border-line"><thead className="bg-raised"><tr>{s.table.columns.map((h: string) => <th key={h} className="text-left px-2 py-1.5 border-b border-line font-medium">{h}</th>)}</tr></thead>
                <tbody>{s.table.rows.map((r: string[], i: number) => <tr key={i} className="border-b border-line/60 align-top">{r.map((x, j) => <td key={j} className="px-2 py-1.5">{x}</td>)}</tr>)}</tbody></table></div>
            ) : <p className="text-[12px] text-faint italic">None recorded.</p>)}
            {s.items?.map((it: any, i: number) => <div key={i} className="border-l-2 border-cyan/40 pl-3 my-2"><div className="font-medium text-[13px]">{it.title}</div><div className="text-[12.5px] text-muted">{it.body}</div>{it.bullets?.length > 0 && <ul className="text-[12px] list-disc pl-4 mt-1">{it.bullets.map((b: string, k: number) => <li key={k}>{b}</li>)}</ul>}</div>)}
          </section>
        ))}
      </article>
    </div>
  )
}
