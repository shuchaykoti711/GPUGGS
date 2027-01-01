import type { Cell, Format, OptionInput, Row, Scenario, View } from './types'

const whole = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 })
export const money = (x: number) => `${x < 0 && Math.round(x) !== 0 ? '-' : ''}$${whole.format(Math.abs(Math.round(x)))}`
export const rate = (x: number) => `$${x.toLocaleString('en-US', { maximumFractionDigits: 2, minimumFractionDigits: Number.isInteger(x) ? 0 : 2 })}`
export const hours = (x: number) => `${x < 10 ? x.toFixed(2) : x < 100 ? x.toFixed(1) : whole.format(x)} h`
export const count = (x: number) => whole.format(x)
export const percent = (x: number) => `${Math.round(x * 100)}%`
/** The safety cutoff of a result, and how to write it. */
export const CUTOFF = 0.95
export const cutoffOf = (view: Pick<View, 'cutoff'> | null) => view?.cutoff ?? CUTOFF
/** Share of the best gain at which a fix with no new hardware leads. */
export const ENOUGH = 0.9
/** Guesses, the same as in economics.py: dollars an hour, and hours to set up and a month for backfill. */
export const STAFF = { wage: 100, backfill: [8, 1] as [number, number] }
/** What to do first in a cell. */
export const leadOf = (cell: Cell) => (cell.lead === undefined ? cell.best : cell.lead)
export const exact = (x: number) => `${Number((x * 100).toFixed(2))}%`
/** GPU load. Never rounds up into the next level. */
export const busy = (x: number, cutoff = CUTOFF) => (x >= cutoff - 0.005 && x < cutoff ? `under ${exact(cutoff)}` : x >= 0.995 && x < 1 ? 'under 100%' : percent(x))
/** Why an option is not recommended. */
export const tooBusy = ({ level, kind, load }: Pick<Row, 'level' | 'kind' | 'load'>, cutoff = CUTOFF) =>
  level === 'over' ? 'Demand exceeds capacity, the queue keeps growing' : load < CUTOFF ? `Past your ${exact(cutoff)} cutoff` : kind === 'rent' ? 'Little headroom' : 'Very long waits, little headroom'

/** Compact option name for map cells. */
export function short(id: string, kind: OptionInput['kind']) {
  if (kind === 'keep') return 'Keep'
  if (kind === 'reschedule') return 'Backfill'
  if (kind === 'commit') return id.replace(/^Commit to (\d+) .*$/, 'Commit\u00a0$1')
  return id.replace(/ GPUs?$/, '').replace('Rent after', 'Rent').replace('Optimize code', 'Code').replace(/ of jobs\)/, ')').replace(/ (h|\d+)$/, '\u00a0$1')
}

/** An option as an instruction. */
export function move({ id, kind }: Pick<Row, 'id' | 'kind'>) {
  if (kind === 'keep') return 'Change nothing'
  if (kind === 'reschedule') return 'Switch to backfill'
  return id.replace('Rent after', 'Rent cloud after').replace('Optimize code', 'Speed up code').replace(/^Buy (\d+) GPU/, 'Buy $1 more GPU')
}

const DAY = 86_400_000
/** "14:05" today, else "3 Dec", with the year when it is another one. */
export function when(at: number, now = Date.now()) {
  const d = new Date(at), n = new Date(now)
  if (d.toDateString() === n.toDateString()) return d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })
  if (d.toDateString() === new Date(now - DAY).toDateString()) return 'Yesterday'
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', ...(d.getFullYear() !== n.getFullYear() && { year: 'numeric' }) })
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

const FORMATS = { html: ['HTML', 'text/html'], md: ['Markdown', 'text/markdown'], csv: ['CSV', 'text/csv'], json: ['JSON', 'application/json'] } as const
export const formats = Object.keys(FORMATS) as Format[]
export const formatName = (f: Format) => FORMATS[f][0]
/** Save one result in one of the four formats. */
export const saveResult = (name: string, f: Format, text: string) => download(`${name}.${f}`, FORMATS[f][1], text)

/** A day as 2026-12-31, by the clock of this computer. */
export const dayOf = (d: Date) => [d.getFullYear(), d.getMonth() + 1, d.getDate()].map((x) => String(x).padStart(2, '0')).join('-')

/** Save text as a file through the browser. Nothing is uploaded. */
export function download(name: string, type: string, text: string) {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([text], { type }))
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 10_000)
}

/** Where the app lives now, when this copy is served from an address it has left. Local copies and previews are not old. */
export function movedTo(here: string, site: string): string | null {
  const home = new URL(site).hostname
  return here === home || here.endsWith(`.${home}`) || /^(localhost|127\.0\.0\.1|\[::1\]|)$/.test(here) || !here.endsWith('.github.io') ? null : site
}

/** Before reading a chosen file into memory. */
export function smallEnough(file: File, most = 30) {
  if (file.size > most * 1e6) throw new Error(`This file is over ${most} MB, too large to be one of ours.`)
}

/** Accepts a saved scenario file. The engine checks the fields; this only checks that it is one. */
export function readScenario(text: string): Scenario {
  let data: unknown
  try { data = JSON.parse(text) } catch { throw new Error('This file is not valid JSON.') }
  if (!data || typeof data !== 'object' || !('schema_version' in data)) throw new Error('This file is not a G-PUGGs scenario: schema_version is missing.')
  if (data.schema_version !== 1) throw new Error('This scenario comes from another version of G-PUGGs.')
  return data as Scenario
}

type Loose = Record<string, unknown>
/** Fill what is missing from base and refuse what has the wrong type, so the form can always draw it. The engine checks the values. */
export function complete(data: unknown, base: Scenario): Scenario {
  const given = (data ?? {}) as Loose
  const same = (x: unknown, like: unknown, name: string): unknown => {
    if (x === undefined) return like
    if (Array.isArray(like) ? !Array.isArray(x) : typeof x !== typeof like || x === null || (typeof like === 'object' && Array.isArray(x))) throw new Error(`This scenario has an unusable ${name}.`)
    if (typeof like !== 'object' || Array.isArray(like)) return x
    return { ...x as Loose, ...Object.fromEntries(Object.entries(like as Loose).map(([k, v]) => [k, same((x as Loose)[k], v, k)])) }
  }
  const imported = (given.workload as Loose | undefined)?.kind === 'import'
  const s = same(given, imported ? { ...base, workload: { kind: 'import' } } : base, 'scenario') as Scenario
  for (const o of s.options) {
    const like = { buy: { add_gpus: 1 }, rent: { max_wait_h: 1 }, commit: { gpus: 1, price_per_gpu_hour: 1, months: 1 }, optimize: { speedup: 1.2, share: 1, hours: 0, wage: 0 }, keep: {}, reschedule: {} }[o?.kind]
    if (!like || Object.keys(like).some((k) => typeof (o as unknown as Loose)[k] !== 'number')) throw new Error('This scenario has an unusable option.')
  }
  // Optional fields. Missing and null both mean the default.
  const fine = (x: unknown) => x === undefined || x === null || (typeof x === 'number' && Number.isFinite(x))
  const two = (x: unknown) => Array.isArray(x) && x.length === 2 && x.every((n) => typeof n === 'number' && Number.isFinite(n))
  if (![s.pool.cutoff, s.enough, s.cloud.max_gpus, s.cloud.speed].every(fine)) throw new Error('This scenario has an unusable advanced setting.')
  const staff = s.staff as Loose | undefined | null
  if (staff !== undefined && staff !== null && (typeof staff !== 'object' || Array.isArray(staff) || !fine(staff.wage) || (staff.hours !== undefined && (typeof staff.hours !== 'object' || !staff.hours || !Object.values(staff.hours).every(two))))) throw new Error('This scenario has unusable staff costs.')
  const range = s.price_range
  if (range !== undefined && range !== null && (typeof range !== 'object' || ![range.gpu, range.cloud].every((x) => x === undefined || x === null || two(x)))) throw new Error('This scenario has an unusable price range.')
  if (s.options.some((o) => o.kind === 'optimize' && !(fine(o.other_cost) && (o.measured === undefined || o.measured === null || (Array.isArray(o.measured) && o.measured.every(two)))))) throw new Error('This scenario has an unusable option.')
  if (!s.demand.length || s.demand.some((d) => typeof d?.name !== 'string' || typeof d.multiplier !== 'number')) throw new Error('This scenario has an unusable demand.')
  if (s.workload.kind === 'synthetic' && s.workload.gpu_mix.some((m) => !Array.isArray(m) || m.length !== 2)) throw new Error('This scenario has unusable job sizes.')
  return s
}
