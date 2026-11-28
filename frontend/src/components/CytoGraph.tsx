import cytoscape, { type Core } from 'cytoscape'
import { Maximize2, RefreshCw, ZoomIn, ZoomOut } from 'lucide-react'
import { useEffect, useRef } from 'react'

const css = (n: string, a = 1) => {
  const v = getComputedStyle(document.documentElement).getPropertyValue(`--${n}`).trim().split(' ').join(',')
  return `rgba(${v},${a})`
}
const SEV: Record<string, string> = { critical: 'danger', high: 'danger', medium: 'amber', low: 'info', informational: 'faint', unassessed: 'faint' }

export type GraphProps = {
  nodes: any[]; edges: any[]; height?: number | string; onNode?: (n: any) => void; onEdge?: (e: any) => void; onBackground?: () => void
  highlight?: string[]; focusId?: string | null; layout?: 'cose' | 'concentric' | 'breadthfirst'; selectedEdge?: string | null
}

export function CytoGraph({ nodes, edges, height = 560, onNode, onEdge, onBackground, highlight, focusId, layout = 'cose', selectedEdge }: GraphProps) {
  const ref = useRef<HTMLDivElement>(null)
  const cy = useRef<Core | null>(null)
  const handlers = useRef({ onNode, onEdge, onBackground })
  handlers.current = { onNode, onEdge, onBackground }

  useEffect(() => {
    if (!ref.current) return
    const ink = css('ink'), muted = css('muted', 0.9), line = css('linestrong')
    const inst = cytoscape({
      container: ref.current,
      elements: [
        ...nodes.map((n) => ({ data: { ...n, _sev: n.type === 'incident' ? css(SEV[n.severity] || 'faint') : '' } })),
        ...edges.map((e) => ({ data: { ...e, _w: e.kind === 'relationship' ? 1 + 4 * (e.confidence_score ?? 0.3) : 1 } })),
      ],
      wheelSensitivity: 0.25, minZoom: 0.15, maxZoom: 3,
      style: [
        { selector: 'node', style: { label: 'data(label)', 'font-family': 'IBM Plex Mono, monospace', 'font-size': 9, color: muted, 'text-valign': 'bottom', 'text-margin-y': 4, 'border-width': 1.2, 'border-color': line, 'background-color': css('raised'), width: 18, height: 18, 'text-max-width': '120px', 'text-wrap': 'ellipsis' } as any },
        { selector: 'node[type="incident"]', style: { shape: 'ellipse', width: 30, height: 30, 'background-color': css('panel'), 'border-width': 2.5, 'border-color': 'data(_sev)', color: ink, 'font-size': 10, 'font-weight': 600 } as any },
        { selector: 'node[type="incident"][?isolated]', style: { 'border-style': 'dashed', opacity: 0.85 } },
        { selector: 'node[type="domain"]', style: { shape: 'diamond', 'background-color': css('cyan', 0.18), 'border-color': css('cyan', 0.8), width: 20, height: 20 } },
        { selector: 'node[type="domain"][?official]', style: { 'background-color': css('ok', 0.2), 'border-color': css('ok') } },
        { selector: 'node[type="url"]', style: { shape: 'round-rectangle', width: 12, height: 12, 'background-color': css('cyan', 0.1), 'border-color': css('cyan', 0.5) } },
        { selector: 'node[type="brand"]', style: { shape: 'hexagon', 'background-color': css('amber', 0.15), 'border-color': css('amber', 0.8), width: 22, height: 22 } },
        { selector: 'node[type="indicator"]', style: { shape: 'triangle', 'background-color': css('info', 0.18), 'border-color': css('info'), width: 16, height: 16 } },
        { selector: 'node[type="source"]', style: { shape: 'tag', 'background-color': css('faint', 0.12), 'border-color': css('faint', 0.6), width: 16, height: 16 } },
        { selector: 'node[type="campaign"]', style: { shape: 'octagon', 'background-color': css('violet', 0.16), 'border-color': css('violet'), 'border-style': 'dashed', width: 34, height: 34, color: css('violet'), 'font-size': 9.5 } },
        { selector: 'node[type="claim"]', style: { shape: 'round-rectangle', width: 26, height: 16, 'background-color': css('amber', 0.12), 'border-color': css('amber', 0.7) } },
        { selector: 'node[type="hypothesis"]', style: { shape: 'octagon', 'background-color': css('violet', 0.16), 'border-color': css('violet') } },
        { selector: 'node[type="external"]', style: { shape: 'barrel', width: 30, height: 22, 'background-color': css('amber', 0.08), 'border-color': css('amber', 0.7), 'border-style': 'dashed', color: css('amber'), 'font-size': 9 } as any },
        { selector: 'edge', style: { width: 'data(_w)', 'line-color': line, 'curve-style': 'bezier', opacity: 0.75 } as any },
        { selector: 'edge[kind="relationship"][nature="observed"]', style: { 'line-color': css('cyan', 0.85), 'line-style': 'solid' } },
        { selector: 'edge[kind="relationship"][nature="inferred"]', style: { 'line-color': css('info', 0.8), 'line-style': 'dashed', 'line-dash-pattern': [6, 4] } as any },
        { selector: 'edge[kind="relationship"][?unresolved]', style: { 'line-color': css('amber', 0.75) } },
        { selector: 'edge[verification_status="rejected"]', style: { 'line-color': css('danger', 0.6), 'line-style': 'dashed', opacity: 0.45 } },
        { selector: 'edge[verification_status="accepted_for_investigation"], edge[verification_status="verified"]', style: { 'line-color': css('ok', 0.9) } },
        { selector: 'edge[kind="external"]', style: { 'line-color': css('amber', 0.55), 'line-style': 'dashed', 'line-dash-pattern': [3, 4], width: 1.2 } as any },
        { selector: 'edge[kind="contains"]', style: { 'line-color': css('cyan', 0.3), width: 1 } },
        { selector: 'edge[kind="claims"], edge[kind="reported_via"]', style: { 'line-color': css('faint', 0.45), 'line-style': 'dotted', width: 1 } },
        { selector: 'edge[kind="hypothesis_member"]', style: { 'line-color': css('violet', 0.55), 'line-style': 'dashed', 'line-dash-pattern': [2, 4], width: 1.4 } as any },
        { selector: 'edge[kind="conflicts"]', style: { 'line-color': css('amber', 0.9), width: 2.2, 'target-arrow-shape': 'tee', 'source-arrow-shape': 'tee', 'target-arrow-color': css('amber'), 'source-arrow-color': css('amber') } as any },
        { selector: 'edge[kind="weakens"]', style: { 'line-color': css('danger', 0.6), 'target-arrow-shape': 'triangle', 'target-arrow-color': css('danger', 0.6) } },
        { selector: 'edge[kind="conflicts"][status="resolved"], edge[kind="conflicts"][status="invalid"]', style: { 'line-color': css('ok', 0.6), 'line-style': 'dashed' } },
        { selector: '.dim', style: { opacity: 0.12 } },
        { selector: '.hl', style: { 'border-color': css('cyan'), 'border-width': 3, color: ink } },
        { selector: 'edge.hl', style: { 'line-color': css('cyan'), opacity: 1, width: 4 } },
        { selector: ':selected', style: { 'overlay-color': css('cyan'), 'overlay-opacity': 0.12, 'overlay-padding': 6 } as any },
      ],
      layout: layoutOpts(layout),
    })
    inst.on('tap', 'node', (e) => handlers.current.onNode?.(e.target.data()))
    inst.on('tap', 'edge', (e) => handlers.current.onEdge?.(e.target.data()))
    inst.on('tap', (e) => { if (e.target === inst) handlers.current.onBackground?.() })
    cy.current = inst
    return () => inst.destroy()
  }, [nodes, edges, layout])

  useEffect(() => {
    const c = cy.current
    if (!c) return
    c.elements().removeClass('dim hl')
    const target = focusId ? c.getElementById(focusId) : null
    if (target && target.nonempty()) {
      const hood = target.closedNeighborhood()
      c.elements().not(hood).addClass('dim')
      target.addClass('hl')
      c.animate({ fit: { eles: hood, padding: 60 } }, { duration: 300 })
    } else if (highlight?.length) {
      const set = c.collection(highlight.map((id) => c.getElementById(id)).filter((x) => x.nonempty()) as any)
      c.elements().not(set.closedNeighborhood()).addClass('dim')
      set.addClass('hl')
    }
    if (selectedEdge) c.getElementById(selectedEdge).addClass('hl')
  }, [focusId, highlight, selectedEdge, nodes, edges])

  const btn = 'h-7 w-7 flex items-center justify-center rounded border border-line bg-panel/90 text-muted hover:text-ink'
  return (
    <div className="relative rounded-md border border-line bg-surface/70 grid-bg overflow-hidden" style={{ height }}>
      <div ref={ref} className="absolute inset-0" aria-label="Interactive graph" />
      <div className="absolute right-2 top-2 flex flex-col gap-1">
        <button className={btn} aria-label="Zoom in" onClick={() => cy.current?.zoom({ level: (cy.current.zoom() || 1) * 1.25, renderedPosition: { x: (ref.current?.clientWidth || 0) / 2, y: (ref.current?.clientHeight || 0) / 2 } })}><ZoomIn size={14} /></button>
        <button className={btn} aria-label="Zoom out" onClick={() => cy.current?.zoom({ level: (cy.current.zoom() || 1) / 1.25, renderedPosition: { x: (ref.current?.clientWidth || 0) / 2, y: (ref.current?.clientHeight || 0) / 2 } })}><ZoomOut size={14} /></button>
        <button className={btn} aria-label="Fit" onClick={() => cy.current?.fit(undefined, 40)}><Maximize2 size={14} /></button>
        <button className={btn} aria-label="Re-run layout" onClick={() => cy.current?.layout(layoutOpts(layout)).run()}><RefreshCw size={14} /></button>
      </div>
    </div>
  )
}

function layoutOpts(name: string): any {
  if (name === 'concentric') return { name: 'concentric', concentric: (n: any) => (n.data('type') === 'incident' ? 2 : 1), levelWidth: () => 1, padding: 30, animate: false }
  if (name === 'breadthfirst') return { name: 'breadthfirst', padding: 30, spacingFactor: 1.1, animate: false }
  return { name: 'cose', animate: false, padding: 40, nodeRepulsion: () => 9000, idealEdgeLength: (e: any) => (e.data('kind') === 'relationship' ? 120 : 60), edgeElasticity: () => 80, gravity: 0.35, numIter: 1200, randomize: false }
}
