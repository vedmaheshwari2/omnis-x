export const label = (s?: string | null) => (s ?? '').replace(/_/g, ' ')
export const title = (s?: string | null) => label(s).replace(/\b\w/g, (c) => c.toUpperCase())

export function when(iso?: string | null, withYear = false): string {
  if (!iso) return 'unknown'
  const d = new Date(iso.endsWith('Z') || iso.includes('+') ? iso : iso + 'Z')
  return d.toLocaleString(undefined, { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', ...(withYear ? { year: 'numeric' } : {}), timeZone: 'UTC' }) + ' UTC'
}
export const day = (iso?: string | null) => (iso ? new Date(iso + (iso.length <= 10 ? 'T00:00:00Z' : 'Z')).toLocaleDateString(undefined, { day: '2-digit', month: 'short', timeZone: 'UTC' }) : '')
export const pct = (v?: number | null) => (v == null ? '—' : `${Math.round(v * 100)}%`)

/** Route for any reference returned by the API. */
export function routeFor(ref: { type: string; id: string }): string {
  const id = encodeURIComponent(ref.id)
  switch (ref.type) {
    case 'incident': return `/incidents/${id}`
    case 'restricted': return `/lab?restricted=${id}`
    case 'relationship': return `/graph?rel=${id}`
    case 'hypothesis': return `/challenge?h=${id}`
    case 'contradiction': return `/contradictions?id=${id}`
    case 'gap': return `/missing?id=${id}`
    case 'evidence': return `/vault?ev=${id}`
    case 'indicator': return `/vault`
    case 'dna': return `/dna?ids=${id}`
    case 'timeline': return `/timeline`
    case 'investigation': return `/lab?inv=${id}`
    case 'reference': return `/lab?tab=doppelganger`
    case 'report': return `/reports?id=${id}`
    case 'coincidence': { const [a, b] = ref.id.split('|'); return `/coincidence?a=${a}&b=${b}` }
    default: return '/'
  }
}

export const SEV_ORDER = ['critical', 'high', 'medium', 'low', 'informational', 'unassessed']
export const CONF_ORDER = ['very_low', 'low', 'moderate', 'high', 'very_high']
export const COMP_ORDER = ['early_stage', 'partial', 'substantial', 'extensive']
