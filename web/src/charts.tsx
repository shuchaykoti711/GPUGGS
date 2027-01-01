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
      Plot.dot(points.filter((p) => p.kind === 'Recorded'), { x: 'wait', y: 'day', r: 4, fill: 'var(--ink)' }),
      Plot.dot(points.filter((p) => p.kind === 'Simulated'), { x: 'wait', y: 'day', r: 7, fill: 'none', stroke: 'var(--accent)', strokeWidth: 2.5 }),
      Plot.tip(points, Plot.pointer({ x: 'wait', y: 'day', title: (p) => `28 days from ${p.day}\n${p.kind}: ${p.wait.toFixed(2)} h\nOff by ${p.factor.toFixed(2)}x, ${p.jobs} jobs`, fill: 'var(--surface)', stroke: 'var(--axis)' })),
    ],
  })
  return <Chart draw={draw} label="Recorded and simulated mean wait per 28 day window. A table follows." />
}

/** Average wait at each demand level the example simulates. A line ends where the queue would keep growing. */
export function DemandLines({ lines, at }: { lines: { id: string; color: string; points: { m: number; wait: number }[] }[]; at: number }) {
  const all = lines.flatMap((l) => l.points.map((p) => ({ ...p, id: l.id, color: l.color })))
  const draw = (width: number) => Plot.plot({
    width, height: 260, marginLeft: 40, marginRight: 24, marginTop: 18, marginBottom: 38, style,
    x: { label: 'Demand compared with today', labelAnchor: 'center', labelArrow: 'none', domain: [0.8, 2], ticks: [0.8, 1, 1.25, 1.5, 2], tickFormat: (m: number) => (m === 1 ? 'today' : `${m > 1 ? '+' : ''}${Math.round((m - 1) * 100)}%`), tickSize: 0 },
    y: { label: 'Average wait, hours', labelArrow: 'none', grid: true, nice: true, ticks: 5 },
    marks: [
      Plot.ruleX([at], { stroke: 'var(--ink-2)', strokeDasharray: '3 4' }),
      Plot.line(all, { x: 'm', y: 'wait', z: 'id', stroke: 'color', strokeWidth: 2 }),
      Plot.dot(all, { x: 'm', y: 'wait', r: (p) => (p.m === at ? 6 : 4), fill: 'color', stroke: 'var(--page)', strokeWidth: 2 }),
      Plot.tip(all, Plot.pointer({ x: 'm', y: 'wait', title: (p) => `${p.id}\n${p.wait.toFixed(1)} h average wait`, fill: 'var(--surface)', stroke: 'var(--axis)' })),
    ],
  })
  return <Chart draw={draw} label="Average wait by demand for three choices. The sentence below has the numbers for the demand you pick." />
}

/** Recorded against simulated average wait in minutes, one dot per window. One minute is added to both, as in the error factor. */
export function HeliosDots({ windows }: { windows: number[][] }) {
  const dots = windows.map(([recorded, simulated, off]) => ({ recorded, simulated, off, x: recorded + 1, y: simulated + 1 }))
  const most = Math.max(...dots.flatMap((d) => [d.x, d.y])) * 1.3
  const axis = { type: 'log' as const, domain: [1, most], ticks: [1, 11, 101, 1001], tickFormat: (n: number) => (n - 1).toLocaleString('en-US'), labelArrow: 'none' as const, grid: true }
  const draw = (width: number) => Plot.plot({
    width, height: Math.min(440, width), marginLeft: 48, marginBottom: 40, marginTop: 22, marginRight: 12, style,
    x: { ...axis, label: 'Recorded wait, minutes', labelAnchor: 'center' }, y: { ...axis, label: 'Simulated wait, minutes' },
    marks: [
      Plot.areaY([1, 2, most / 2, most], { x: (x) => x, y1: (x) => Math.max(1, x / 2), y2: (x) => Math.min(most, x * 2), fill: 'var(--line)' }),
      Plot.line([[1, 1], [most, most]], { stroke: 'var(--axis)' }),
      Plot.dot(dots, { x: 'x', y: 'y', r: 4, fill: (d) => (d.off <= 2 ? 'var(--accent)' : 'var(--series-keep)'), fillOpacity: 0.75 }),
      Plot.tip(dots, Plot.pointer({ x: 'x', y: 'y', title: (d) => `Recorded: ${d.recorded} min\nSimulated: ${d.simulated} min\nOff by ${d.off.toFixed(2)}x`, fill: 'var(--surface)', stroke: 'var(--axis)' })),
    ],
  })
  return <Chart draw={draw} label="Recorded against simulated average wait for 251 four-week windows. 68% are within 2x." />
}
