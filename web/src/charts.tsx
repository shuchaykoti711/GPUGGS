import * as Plot from '@observablehq/plot'
import { useEffect, useRef, useState } from 'react'
import { colorOf, money } from './format'
import type { Marginal, Reliability, Row } from './types'

function Chart({ draw, label }: { draw: (width: number) => Element; label: string }) {
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    const watch = new ResizeObserver(([e]) => setWidth(Math.floor(e.contentRect.width)))
    watch.observe(box.current!)
    return () => watch.disconnect()
  }, [])
  useEffect(() => {
    if (!width) return
    const plot = draw(width)
    box.current!.replaceChildren(plot)
    return () => plot.remove()
  }, [draw, width])
  return <div className="chart" ref={box} role="img" aria-label={label} />
}

const style = { background: 'transparent', color: 'var(--ink-2)', fontFamily: 'inherit', fontSize: '12px', overflow: 'visible' }
const compact = (x: number) => (x < 0 ? '-' : '') + '$' + new Intl.NumberFormat('en-US', { notation: Math.abs(x) >= 10000 ? 'compact' : 'standard' }).format(Math.abs(x))

/** One dot per simulated year. */
export function Spread({ rows, k, colors }: { rows: Row[]; k: number; colors: Record<string, number> }) {
  const shown = rows.filter((r) => r.kind !== 'keep' && r.carries && r.by_v[k]?.nets)
  const draw = (width: number) => {
    const dots = shown.flatMap((r) => r.by_v[k].nets!.map((net) => ({ id: r.id, net })))
    const means = shown.map((r) => ({ id: r.id, net: r.by_v[k].net! }))
    return Plot.plot({
      width, height: 44 + shown.length * 34, marginLeft: Math.min(140, width * 0.36), marginRight: 16, marginTop: 8, marginBottom: 36, style,
      x: { label: 'Net benefit per month', labelAnchor: 'center', labelArrow: 'none', ticks: width < 500 ? 4 : 7, tickFormat: compact, grid: true, nice: true },
      y: { label: null, domain: shown.map((r) => r.id), tickSize: 0 },
      marks: [
        Plot.ruleX([0], { stroke: 'var(--axis)' }),
        Plot.dot(dots, { x: 'net', y: 'id', r: 4, fill: (d) => colorOf(colors, d.id), fillOpacity: 0.4 }),
        Plot.tickX(means, { x: 'net', y: 'id', stroke: 'var(--ink)', strokeWidth: 2, insetTop: 4, insetBottom: 4 }),
        Plot.tip(dots, Plot.pointer({ x: 'net', y: 'id', title: (d) => `${d.id}\n${money(d.net)} a month in this simulated year`, fill: 'var(--surface)', stroke: 'var(--axis)' })),
      ],
    })
  }
  return shown.length ? <Chart draw={draw} label="Net benefit of each option in every simulated year. The table above has the averages." /> : null
}

export function MarginalBars({ rows, k }: { rows: Marginal[]; k: number }) {
  const bars = rows.filter((r) => r.net_by_v).map((r) => ({ gpu: r.gpu, net: r.net_by_v![k] }))
  const draw = (width: number) => Plot.plot({
    width, height: 220, marginLeft: 56, marginBottom: 38, marginTop: 14, style,
    x: { type: 'band', domain: rows.map((r) => r.gpu), label: 'Added GPU', labelAnchor: 'center', labelArrow: 'none', tickSize: 0, tickFormat: (n: number) => `${n}`, padding: 0.6 },
    y: { label: null, tickFormat: compact, ticks: 5, grid: true, nice: true },
    marks: [
      Plot.barY(bars, { x: 'gpu', y: 'net', fill: 'var(--accent)', ry2: 4, insetLeft: 1, insetRight: 1 }),
      Plot.ruleY([0], { stroke: 'var(--axis)' }),
      Plot.tip(bars, Plot.pointerX({ x: 'gpu', y: 'net', title: (d) => `Added GPU ${d.gpu}\n${money(d.net)} a month over the one before`, fill: 'var(--surface)', stroke: 'var(--axis)' })),
    ],
  })
  return bars.length ? <Chart draw={draw} label="Net benefit of each added GPU over the one before. A table follows." /> : null
}

/** Recorded and simulated mean wait for each 28 day window. */
export function BacktestChart({ windows }: { windows: Reliability['windows'] }) {
  const day = (w: { begin: number }) => new Date(w.begin * 1000).toISOString().slice(0, 10)
  const rows = windows.map((w) => ({ ...w, day: day(w) }))
  const points = rows.flatMap((w) => [{ ...w, kind: 'Recorded', wait: w.recorded_h }, { ...w, kind: 'Simulated', wait: w.simulated_h }])
  const draw = (width: number) => Plot.plot({
    width, height: 56 + rows.length * 30, marginLeft: 84, marginRight: 16, marginTop: 8, marginBottom: 36, style,
    x: { label: 'Mean wait, hours', labelAnchor: 'center', labelArrow: 'none', grid: true, zero: true, nice: true, ticks: width < 500 ? 4 : 7 },
    y: { label: null, domain: rows.map((w) => w.day), tickSize: 0 },
    marks: [
      Plot.link(rows, { x1: 'recorded_h', x2: 'simulated_h', y: 'day', stroke: 'var(--axis)', strokeWidth: 2 }),
      Plot.dot(points.filter((p) => p.kind === 'Recorded'), { x: 'wait', y: 'day', r: 6, fill: 'var(--ink)', stroke: 'var(--page)', strokeWidth: 2 }),
      Plot.dot(points.filter((p) => p.kind === 'Simulated'), { x: 'wait', y: 'day', r: 6, fill: 'var(--page)', stroke: 'var(--accent)', strokeWidth: 3 }),
      Plot.tip(points, Plot.pointer({ x: 'wait', y: 'day', title: (p) => `28 days from ${p.day}\n${p.kind}: ${p.wait.toFixed(2)} h\nOff by ${p.factor.toFixed(2)}x, ${p.jobs} jobs`, fill: 'var(--surface)', stroke: 'var(--axis)' })),
    ],
  })
  return <Chart draw={draw} label="Recorded and simulated mean wait per 28 day window. A table follows." />
}
