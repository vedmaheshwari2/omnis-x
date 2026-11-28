import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis, Legend, Area, AreaChart } from 'recharts'

const v = (n: string, a = 1) => `rgb(var(--${n}) / ${a})`
export const SERIES = ['cyan', 'violet', 'amber', 'info', 'ok', 'danger', 'faint']
const axis = { stroke: v('faint'), fontSize: 11, tickLine: false, axisLine: { stroke: v('line') } }
const tip = { contentStyle: { background: v('raised'), border: `1px solid ${v('line')}`, borderRadius: 6, fontSize: 12, color: v('ink') }, labelStyle: { color: v('muted') }, cursor: { fill: v('cyan', 0.06) } }

export function Bars({ data, x = 'name', y = 'value', height = 200, colors, horizontal, color = 'cyan' }: { data: any[]; x?: string; y?: string; height?: number; colors?: Record<string, string>; horizontal?: boolean; color?: string }) {
  if (!data?.length || data.every((d) => !d[y])) return <div className="text-faint text-[12px] italic py-6 text-center">No data recorded.</div>
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} layout={horizontal ? 'vertical' : 'horizontal'} margin={{ left: horizontal ? 8 : -18, right: 12, top: 6, bottom: 0 }}>
        <CartesianGrid stroke={v('line', 0.5)} vertical={!!horizontal} horizontal={!horizontal} />
        {horizontal ? <><XAxis type="number" allowDecimals={false} {...axis} /><YAxis type="category" dataKey={x} width={130} {...axis} /></> : <><XAxis dataKey={x} {...axis} interval={0} /><YAxis allowDecimals={false} {...axis} /></>}
        <Tooltip {...tip} />
        <Bar dataKey={y} radius={[3, 3, 3, 3]} maxBarSize={34}>
          {data.map((d, i) => <Cell key={i} fill={v(colors?.[d[x]] || color, 0.85)} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  )
}

export function Lines({ data, x, keys, height = 220, area }: { data: any[]; x: string; keys: string[]; height?: number; area?: boolean }) {
  if (!data?.length) return <div className="text-faint text-[12px] italic py-6 text-center">No data recorded.</div>
  const C: any = area ? AreaChart : LineChart
  return (
    <ResponsiveContainer width="100%" height={height}>
      <C data={data} margin={{ left: -18, right: 12, top: 6, bottom: 0 }}>
        <CartesianGrid stroke={v('line', 0.5)} vertical={false} />
        <XAxis dataKey={x} {...axis} /><YAxis allowDecimals={false} {...axis} /><Tooltip {...tip} />
        {keys.length > 1 && <Legend wrapperStyle={{ fontSize: 11, color: v('muted') }} />}
        {keys.map((k, i) => area
          ? <Area key={k} type="monotone" dataKey={k} stackId="1" stroke={v(SERIES[i % SERIES.length])} fill={v(SERIES[i % SERIES.length], 0.25)} />
          : <Line key={k} type="monotone" dataKey={k} stroke={v(SERIES[i % SERIES.length])} strokeWidth={2} dot={{ r: 2.5 }} />)}
      </C>
    </ResponsiveContainer>
  )
}

export const SEV_COLORS: Record<string, string> = { critical: 'danger', high: 'danger', medium: 'amber', low: 'info', informational: 'faint', unassessed: 'faint' }
export const CONF_COLORS: Record<string, string> = { 'very low': 'faint', low: 'amber', moderate: 'info', high: 'cyan', 'very high': 'ok', Low: 'amber', Medium: 'info', High: 'cyan' }
