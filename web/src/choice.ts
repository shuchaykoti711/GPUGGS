import shipped from './generated/models.json'

/** One model on one machine. Published rows have a value and no success field. null means unknown. */
export interface ModelInput {
  name: string; machine: string
  value?: number | null; success?: number | null; cost: number | null; energy_kj: number | null
  seconds?: number | null; machine_price?: number | null; tested?: number | null; range?: number[] | null
  /** Set when the numbers came from a summary.json, and whether they were changed since. */
  from?: 'measured' | 'edited'
}
export type Limit = 'tasks' | 'energy' | 'budget' | 'hours'
/** What src/gpuggs/modelchoice.py reads. */
export interface ChoiceInputs {
  schema_version: number; models: ModelInput[]
  expert_hours: number; wage: number; scale: number; review: number; missed: number
  own_machine: boolean; electricity: number
  limits: Record<Limit, number | null>; raise: Record<Limit, number>; percent: number
}
interface End { at: number; use: number[]; words: string }
export interface Change { key: string; label: string; unit: string; now: number; below: End | null; above: End | null; holds: boolean | null }
export interface ModelRow {
  label: string; name: string; machine: string; cost: number; energy_kj: number | null; seconds: number | null; success: number | null
  per: { task: number; hour: number | null; mj: number | null }; /** Tasks if they could be split. */ tasks: number; whole: number; never: boolean; range: number[] | null
  sure: { low: number; high: number; tested: number; holds: boolean; then: string[] } | null
}
export interface ChoiceMap { cells: [number, number][][] | null; wide: number; high: number; most_tasks: number; most_energy: number; why: string | null }
export interface ChoiceResult {
  /** Running text. The page shows its parts: what to do, what that assumes, what runs out, and what would change it. */
  answer: string[]; action: string; assumes: string; why: string; turn: string; models: ModelRow[]; best: Record<'task' | 'hour' | 'mj', number | null>; total: number; tasks: number; undone: number | null; spent: Limit[]
  /** The recommendation. total and tasks above are for tasks that can be split, so nothing in whole tasks is worth more. */
  whole: { counts: number[]; worth: number; bound: number; gap: number; proved: boolean; words: string }
  limits: { limit: Limit; cap: number; used: number; whole_used: number; full: boolean; worth: number; step: number; gain: number; gain_exact: boolean; gain_low: number; gain_high: number }[]
  changes: Change[]; percent: number; map: ChoiceMap; notes: string[]; off: Partial<Record<Limit, string>>
}
export interface Imported {
  models: { file: string; row: ModelInput; dataset: string; queries: number; notes: string[] }[]
  problems: { file: string; message: string }[]; warnings: string[]
}

export const PAPER = shipped.inputs as unknown as ChoiceInputs
export const PAPER_RESULT = shipped.result as unknown as ChoiceResult
/** Ready-made comparisons with their results. They use the paper's rows, so they keep their source. */
export const EXAMPLES = [...(shipped.examples as unknown as { id: string; inputs: ChoiceInputs; result: ChoiceResult }[])
  .map((x) => ({ ...x, inputs: { ...x.inputs, models: PAPER.models } })), { id: 'paper', inputs: PAPER, result: PAPER_RESULT }]
/** What the page opens on when nothing is saved. */
export const START = EXAMPLES.find((x) => x.id === 'energy')!.inputs
export const MOST = 6
export const isPublished = (m: ModelInput) => m.success === undefined
/** Where a row's numbers come from. */
export const sourceOf = (m: ModelInput) => PAPER.models.some((p) => JSON.stringify(p) === JSON.stringify(m)) ? 'Published'
  : m.from === 'measured' ? 'Measured' : m.from === 'edited' ? 'Measured, with your edits' : 'You entered'
export const blank = (): ModelInput => ({ name: '', machine: '', success: null, cost: null, energy_kj: null, seconds: null, machine_price: null, tested: null })
/** A model behind an API. Its energy and machine time are unknown, so they stay blank. */
export const API = 'API'
export const apiModel = (): ModelInput => ({ ...blank(), machine: API })

/** Any plain data, as text that is safe in an address. */
export function pack(data: unknown) {
  const bytes = new TextEncoder().encode(JSON.stringify(data))
  return btoa(Array.from(bytes, (b) => String.fromCharCode(b)).join('')).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '')
}
/** Throws when the text is damaged. */
export function unpack(text: string): unknown {
  const bytes = Uint8Array.from(atob(text.replaceAll('-', '+').replaceAll('_', '/')), (c) => c.charCodeAt(0))
  return JSON.parse(new TextDecoder().decode(bytes))
}
export const toLink = (inputs: ChoiceInputs) => pack(inputs)

const number = (x: unknown) => typeof x === 'number' && Number.isFinite(x)
const maybe = (x: unknown) => x === undefined || x === null || number(x)
/** Refuses anything the page could not draw. The engine checks the values. */
export function checked(data: unknown): ChoiceInputs {
  const x = data as ChoiceInputs
  if (!x || typeof x !== 'object' || [x.raise, x.limits].some((y) => !y || typeof y !== 'object')) throw new Error('damaged')
  const numbers = [x.expert_hours, x.wage, x.scale, x.review, x.missed, x.electricity, x.percent, ...Object.keys(PAPER.raise).map((k) => x.raise[k as Limit])]
  const fine = x.schema_version === PAPER.schema_version && numbers.every(number) && typeof x.own_machine === 'boolean'
    && Object.keys(PAPER.limits).every((k) => maybe(x.limits[k as Limit]))
    && Array.isArray(x.models) && x.models.length <= MOST && x.models.every((m) =>
      typeof m.name === 'string' && typeof m.machine === 'string'
      && [m.value, m.success, m.cost, m.energy_kj, m.seconds, m.machine_price, m.tested].every(maybe)
      && [undefined, 'measured', 'edited'].includes(m.from)
      && (m.range === undefined || m.range === null || (Array.isArray(m.range) && m.range.length === 2 && m.range.every(number))))
  if (!fine) throw new Error('damaged')
  // The paper's rows stay the paper's rows, so they keep their source.
  if (JSON.stringify(x.models) === JSON.stringify(PAPER.models)) x.models = PAPER.models
  return JSON.stringify(x) === JSON.stringify(PAPER) ? PAPER : x
}

/** Reads a link. Throws when it is damaged. */
export const fromLink = (text: string): ChoiceInputs => checked(unpack(text))

// Files

export const toFile = (inputs: ChoiceInputs) => JSON.stringify({ format: 'gpuggs-models', version: 1, inputs }, null, 2)
/** Reads an exported comparison, or the one inside a backup. */
export function fromFile(text: string): ChoiceInputs {
  let data: { format?: unknown; version?: unknown; inputs?: unknown; models?: unknown }
  try { data = JSON.parse(text) } catch { throw new Error('This file is not valid JSON.') }
  const backup = data?.format === 'gpuggs-backup'
  if (!backup && data?.format !== 'gpuggs-models') throw new Error('This file is not a G-PUGGs model comparison.')
  if (typeof data.version !== 'number' || data.version > (backup ? 2 : 1)) throw new Error('This file comes from a newer version of G-PUGGs.')
  const inputs = backup ? data.models : data.inputs
  if (backup && !inputs) throw new Error('This backup has no model comparison.')
  try { return checked(inputs) } catch { throw new Error('This comparison is damaged.') }
}

// The comparison someone is working on, kept in this browser.

const KEPT = 'gpuggs-models'
export function saved(): ChoiceInputs | null {
  try { const text = localStorage.getItem(KEPT); return text ? checked(JSON.parse(text)) : null } catch { return null }
}
/** Returns false when the browser refuses to store it. */
export function save(inputs: ChoiceInputs) {
  try { localStorage.setItem(KEPT, JSON.stringify(inputs)); return true } catch { return false }
}
