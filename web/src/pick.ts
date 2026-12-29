import { pack, unpack } from './choice'
import shipped from './generated/pick.json'
import cases from './generated/pick-cases.json'

/** One model and how it did on a test. null means unknown, never zero. */
export interface Tested { name: string; right: number | null; tested: number | null; seconds: number | null; price: number | null; watts: number | null }
/** What src/gpuggs/modelpick.py reads. It holds names and numbers, never prompts or answers. */
export interface PickInputs {
  schema_version: number; models: Tested[]; tasks: number | null; hours: number | null; budget: number | null; energy: number | null
  /** The models got different prompts. */ different: boolean
  /** An AI judge gave the scores. */ judged: boolean
  /** Same prompts on two models: how many only the first got right, and only the second. */ matched: number[] | null
  /** Dollars per kWh, for models that run here. */ kwh: number | null
}
export interface PickResult {
  state: 'none' | 'stuck' | 'enough' | 'best' | 'more' | 'unsettled'
  action: string; expect: string; verdict: string; risk: string; next: string; short: string; warnings: string[]
  counts: number[]; undone: number; right: number; at_risk: number; other: string; more: number | null
  gap: { clear: boolean; points: number; low: number; high: number; p: number | null; words: string } | null
  costs: {
    rows: { name: string; task: number | null; per_1000: number | null; words: string; local: boolean }[]
    extra: string; more: { dollars: number; seconds: number | null } | null; plan: number | null; plan_words: string; notes: string[]
  } | null
  models: { name: string; rate: number; low: number; high: number; right: number; tested: number }[]
}
export interface ReadResults { models: Tested[]; different: boolean; matched: number[] | null; notes: string[] }

/** The made-up test at three job sizes, with results from the Python engine. */
export const PICKS = shipped as unknown as { id: string; inputs: PickInputs; result: PickResult }[]
/** Real questions with made-up numbers. */
export const CASES = cases as unknown as { id: string; question: string; story: string; inputs: PickInputs; result: PickResult }[]
export const FIRST_PICK = PICKS[0].inputs
export const MOST_TESTED = 4
export const untested = (): Tested => ({ name: '', right: null, tested: null, seconds: null, price: null, watts: null })
/** Made-up scores stay marked as made up, whatever job they are used for. */
export const madeUp = (x: PickInputs) => [FIRST_PICK, ...CASES.map((c) => c.inputs)].some((y) => JSON.stringify(x.models) === JSON.stringify(y.models))

/** Refuses anything the page could not draw, and drops fields it does not know. The engine checks the values. */
export function checkedPick(data: unknown): PickInputs {
  const bad = (): never => { throw new Error('damaged') }
  const maybe = (x: unknown) => (x === null || (typeof x === 'number' && Number.isFinite(x)) ? x as number | null : bad())
  const flag = (x: unknown) => (typeof x === 'boolean' ? x : bad())
  const x = data as PickInputs
  if (!x || typeof x !== 'object' || x.schema_version !== FIRST_PICK.schema_version || !Array.isArray(x.models) || x.models.length < 2 || x.models.length > MOST_TESTED) return bad()
  return {
    schema_version: x.schema_version,
    models: x.models.map((m) => ({
      name: typeof m?.name === 'string' && m.name.length <= 60 ? m.name : bad(),
      right: maybe(m.right), tested: maybe(m.tested), seconds: maybe(m.seconds), price: maybe(m.price), watts: maybe(m.watts),
    })),
    tasks: maybe(x.tasks), hours: maybe(x.hours), budget: maybe(x.budget), energy: maybe(x.energy), different: flag(x.different), judged: flag(x.judged),
    matched: x.matched === null ? null : Array.isArray(x.matched) && x.matched.length === 2 && x.matched.every((n) => Number.isInteger(n) && n >= 0) ? x.matched : bad(),
    kwh: maybe(x.kwh ?? null),       // links made before local costs existed do not have it
  }
}
export const pickLink = (x: PickInputs) => pack(x)
export const readPick = (text: string) => checkedPick(unpack(text))

const KEPT = 'gpuggs-pick'
export function savedPick(): PickInputs | null {
  try { const text = localStorage.getItem(KEPT); return text ? checkedPick(JSON.parse(text)) : null } catch { return null }
}
/** Returns false when the browser refuses to store it. */
export function savePick(x: PickInputs) {
  try { localStorage.setItem(KEPT, JSON.stringify(x)); return true } catch { return false }
}

const HEAD = 'prompt,model,right,seconds\n'
export const BLANK_CSV = HEAD
/** The made-up test as a file. Big wins 5 prompts and Small wins 2, which gives 21 and 18 right out of 24. */
export const SAMPLE_CSV = HEAD + Array.from({ length: 24 }, (_, i) =>
  `Example prompt ${i + 1},Big,${i < 21 ? 1 : 0},40\nExample prompt ${i + 1},Small,${i < 16 || (i >= 21 && i < 23) ? 1 : 0},12\n`).join('')
