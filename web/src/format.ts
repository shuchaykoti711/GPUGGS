import type { OptionInput, Scenario, View } from './types'

const whole = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 })
export const money = (x: number) => `${x < 0 && Math.round(x) !== 0 ? '-' : ''}$${whole.format(Math.abs(Math.round(x)))}`
export const rate = (x: number) => `$${x.toLocaleString('en-US', { maximumFractionDigits: 2, minimumFractionDigits: Number.isInteger(x) ? 0 : 2 })}`
export const hours = (x: number) => `${x < 10 ? x.toFixed(2) : x < 100 ? x.toFixed(1) : whole.format(x)} h`
export const count = (x: number) => whole.format(x)
export const percent = (x: number) => `${Math.round(x * 100)}%`

/** Compact option name for map cells. */
export function short(id: string, kind: OptionInput['kind']) {
  if (kind === 'keep') return 'Keep'
  if (kind === 'reschedule') return 'Backfill'
  return id.replace(/ GPUs?$/, '').replace('Rent after', 'Rent').replace('Optimize code', 'Code').replace(/ of jobs\)/, ')').replace(/ (h|\d+)$/, '\u00a0$1')
}

export const demandName = (change: number) => (change === 0 ? 'same' : `${change > 0 ? '+' : ''}${change}%`)
export const demandTitle = (name: string) => (name === 'same' ? "today's demand" : `${name} demand`)

/** Position of v in the results, or the nearest one while new results are on their way. */
export function gridIndex(view: View, v: number) {
  let best = 0
  view.v_grid.forEach((x, i) => { if (Math.abs(x - v) < Math.abs(view.v_grid[best] - v)) best = i })
  return best
}

/** Each option keeps its color slot while it exists. New options take the first free slot. Keep is always gray. */
export function assignColors(before: Record<string, number>, options: View['options']): Record<string, number> {
  const ids = options.filter((o) => o.kind !== 'keep').map((o) => o.id)
  const out: Record<string, number> = {}
  for (const id of ids) if (before[id]) out[id] = before[id]
  for (const id of ids) {
    if (out[id]) continue
    let slot = 1
    while (Object.values(out).includes(slot)) slot++
    out[id] = slot
  }
  return out
}
export const colorOf = (colors: Record<string, number>, id: string) => (colors[id] ? `var(--series-${colors[id]})` : 'var(--series-keep)')

/** Save text as a file through the browser. Nothing is uploaded. */
export function download(name: string, type: string, text: string) {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([text], { type }))
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 10_000)
}

/** Accepts a saved scenario file. The engine checks the fields; this only checks that it is one. */
export function readScenario(text: string): Scenario {
  let data: unknown
  try { data = JSON.parse(text) } catch { throw new Error('This file is not valid JSON.') }
  if (!data || typeof data !== 'object' || !('schema_version' in data)) throw new Error('This file is not a G-PUGGs scenario: schema_version is missing.')
  return data as Scenario
}
