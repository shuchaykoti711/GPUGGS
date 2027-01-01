/** A piece of work that any engine with the same scenario can do. */
export type Task = ['solve' | 'replicate', number]

export type OptionInput =
  | { kind: 'keep' }
  | { kind: 'reschedule' }
  | { kind: 'buy'; add_gpus: number }
  | { kind: 'rent'; max_wait_h: number }
  | { kind: 'commit'; gpus: number; price_per_gpu_hour: number; months: number }
  | { kind: 'optimize'; speedup: number; share: number; hours: number; wage: number; other_cost?: number; measured?: [number, number][] | null }

export type Workload =
  | {
      kind: 'synthetic'; load: number; median_runtime_h: number; sigma: number; max_runtime_h: number
      gpu_mix: [number, number][]; users: number; padding: [number, number]
    }
  | { kind: 'import'; partition?: string; /** "all" combines every type on purpose. */ gpu_type?: string; /** Leaves out jobs that used a slice of a GPU. */ no_slices?: boolean }

/** The same JSON object the CLI reads. src/gpuggs/scenario.py checks it. */
export interface Scenario {
  schema_version: number
  name: string
  seed: number
  replicates: number
  workload: Workload
  pool: { gpus: number; policy: string; cutoff?: number | null }
  ownership: { price: number; resale_share: number; yearly_cost: number; discount_rate: number; years: number }
  cloud: { price_per_gpu_hour: number; fee_per_job: number; provision_min: number; max_gpus?: number | null; speed?: number | null }
  /** Low and high prices to try, around the ones above. */
  price_range?: { gpu?: [number, number] | null; cloud?: [number, number] | null } | null
  prices_as_of: string
  prices_are_example: boolean
  options: OptionInput[]
  demand: { name: string; multiplier: number }[]
  v: number
  v_grid: number[]
  induced: { on: boolean; elasticity: number }
  /** Share of the best gain at which a fix with no new hardware leads. Missing means 90%. */
  enough?: number | null
  /** Hourly rate, and hours to set up and hours a month for each fix. What is missing keeps its default. */
  staff?: Staff | null
}
export interface Staff { wage?: number; hours?: Record<string, [number, number]> }

export interface Priced {
  value: number; total_cost: number; net: number | null; share_positive: number | null
  p10: number | null; worst_tenth: number | null; nets: number[] | null
}

export interface Row {
  id: string; kind: OptionInput['kind']; load: number; carries: boolean; level: Level; guess?: boolean; response: number; response_capped: boolean
  jobs: number | null; wait_h: number | null; turnaround_h: number | null; cash: number | null
  cloud_gpu_hours: number | null; cloud_jobs: number | null; user_queue_hours: number | null; by_v: Priced[]
}

/** best: the highest gain. lead: what to do first, which may be a cheaper fix that gets most of it. Older results have no lead. */
export interface Cell { v: number; best: string | null; lead?: string | null; runner_up: string | null; margin: number | null }
/** normal: below the cutoff. tight: up to 100% busy. over: 100% or more. overloaded covers the last two. */
export type Level = 'normal' | 'tight' | 'over'
export interface DemandView { name: string; multiplier: number; overloaded: boolean; level: Level; options: Row[]; cells: Cell[] }
export interface Marginal { gpu: number; load: number; carries: boolean; net_by_v: number[] | null }

export interface Reliability {
  grade: 'supported' | 'caution' | 'not_supported' | 'example'; label: string; reason: string; note: string
  median_factor: number | null; median_zero_factor: number | null
  windows: { begin: number; jobs: number; recorded_h: number; simulated_h: number; factor: number; zero_factor: number }[]
}

export interface Quality {
  format: string; rows_read: number; rows_kept: number; dropped: Record<string, number>; gpu_hours_kept: number
  gpu_hours_dropped_share: number; first: string; last: string; full_weeks: number; users: number; peak_gpus: number | null
  left_out?: Left[]; gave_up?: GaveUp | null
  estimates_from_limits: number; estimates_from_history: number; warnings: string[]
}

/** Jobs left out of the replay, and why. */
export interface Left { what: string; jobs: number }
export interface GaveUp { jobs: number; timed: number; waited_h: number | null; gpus: number | null; words: string }
export interface Part { name: string; jobs: number; gpu_hours: number; peak_gpus: number | null; types: { name: string; jobs: number; peak_gpus: number | null }[]; slices: { name: string; jobs: number }[] }
export type LogInfo =
  | { error: string; /** Set when columns are missing and the person can say which ones they are. */ found?: string[]; missing?: string[] }
  | { error: null; hash: string; format: string; rows_read: number; partitions: Part[]; /** The first line with standard names, once columns were matched by hand. */ header?: string }

/** A price at which another option becomes best. */
export interface Turn { at: number; id: string }
export interface View {
  options: { id: string; kind: OptionInput['kind']; measured?: { speedup: number; runs: number; low: number; high: number }; /** Marks a speedup nobody has measured, such as "if you can make jobs 1.2x faster". */ guess?: string; /** For a committed rental: when it beats paying by the hour. */ commit?: { above: number | null; words: string } }[]
  /** GPUs this busy or more are never recommended. Missing in results saved by older builds, which used 95%. */
  cutoff?: number
  enough?: number
  v_grid: number[]; v: number; replicates: number; replicates_planned: number; settled: boolean; gpu_month: number
  scenarios: DemandView[]
  safest: { v: number; id: string | null; max_regret: number | null; regrets: Record<string, number> }[]
  answer: string[]; changes: string[][]
  /** The best option for each demand if one price were different. Missing in results saved by older builds. */
  prices?: { what: string; case?: string | null; price: string; now: boolean; best: (string | null)[] }[][]
  break_even?: { demand: string; best: string | null; gpu: Record<'below' | 'above', Turn | null>; cloud: Record<'below' | 'above', Turn | null> }[][]
  /** Between which demand levels the best option changes. */
  turns?: string[][]
  /** What to do today and what that assumes. Missing in results saved by older builds. */
  action?: ({ do: string; if: string; /** The option with the highest gain, when another one leads. */ second?: string } | null)[]
  /** The best way to fix the queue, rent and buy at today's demand, for each v. Missing in results saved by older builds. */
  ways?: { name: string; option: string | null; gain: number | null; cost: number | null; wait_h: number | null; why: string | null }[][]
  /** What the best option today takes for granted, when it is faster code. */
  speedup: ({ if: string; without: string } | null)[]
  /** What a guessed speedup would be worth today. It never leads. Missing in results saved by older builds. */
  faster?: (string | null)[]
  /** Why Which fix can name another number of GPUs. Empty without a log it can replay. */
  scope: string
  marginal: Record<string, Marginal[]>
  reliability: Reliability; quality: Quality | null
  /** full: headline. results: dollars, no headline. none: no dollars unless the person asks to explore. */
  advice: 'full' | 'results' | 'none'
  limits: string[]
  policy_information: string; first_batch: number; simulations: number
}

/** src/gpuggs/diagnose.py: why the jobs of a log waited, and each fix replayed. */
export interface Fix {
  id: string; name: string; gpus: boolean; words: string; waited_h: number; cut: number; low: number; high: number; draws: number
  /** Null for a kind of job that the replay gets wrong. */
  one_cut: number | null; many_cut: number | null; worse: number; ceiling: boolean
  /** Running it adds, and the change from submit to finish. Hours. gain is that as a share of all waiting. */
  run_h: number; total_h: number; gain: number; later: boolean; stopped: number; hurt: Hurt
  /** GPUs added, and what sharing saves and adds. */
  add?: number; trade?: string
  /** For sharing: the worst and the best of every slowdown tried, in words. Empty until all are replayed. */
  range?: string
  /** Uses true run times, which nobody knows beforehand. */
  hindsight?: boolean
  /** For a new job order: who waits longer, and whether big jobs would by over 25%. */
  pays?: string; harm?: boolean
}
/** Who waits longer. Null for a group with too few jobs. */
export interface Hurt { longer: number | null; big_h: number | null; most_h: number | null }
/** A fix that rests on a guess, from the low guess to the high one. It is never ranked. */
export interface Could { id: string; name: string; words: string; sooner: string; ends: (Fix & { at: number; guess: string })[] }
/** The fix to try first, when it needs no new hardware. */
export interface Lead { id: string; name: string; words: string; month: number; do: string; gain: string }
/** src/gpuggs/fixcost.py: what each fix costs a month. */
export interface FixCosts {
  rows: { id: string; name: string; cut: number; drop: string; month: number; covers: string }[]
  /** Missing in results saved by older builds. */
  answer?: string; enough?: number; lead?: Lead | null
  /** Whether the answer holds up at every guess replayed. Null when it names no fix, or the guesses are still running. */
  holds?: { line: string; note: string; /** What to measure first. Empty unless the answer changes. */ measure: string } | null
  /** Why this is not the number of GPUs to buy. */
  scope: string
  line: string; next: string; note: string; wage: number; hours: Record<string, [number, number]>; ownership: Scenario['ownership']
}
export interface Diagnosed {
  error: null; gpus: number; policy: string; finished: boolean
  match: { ok: boolean; words: string; rows: { who: string; jobs: number; real_h: number; replayed_h: number; factor: number }[]; warning: string } | null
  /** A warning when GPU types were combined. */
  mixed: string | null
  settings: { idle_range: [number, number]; share_range: [number, number] }
  why: {
    answer: string; waited_h: number; short_h: number; free_h: number; free_share: number; jobs: number; delayed: number; first: string; last: string
    by_size: { who: string; jobs: number; waited_h: number; free_h: number; mean_h: number }[]
    held: { known: boolean; words: string }; cannot: string[]; next: string; left_out: Left[]; gave_up: GaveUp | null
  }
  fixes: {
    answer: string; now_h: number; rows: Fix[]; could: Could[]; measure: string; hurt: Hurt; costs?: FixCosts; /** Every guess has been replayed. */ tried?: boolean; periods?: number; effort?: { name: string; words: string }[]
    left_out?: { name: string; words: string }[]; assumed?: string[]; memory?: { checked: boolean; ones: number; could: number; gpu_gb: number; fill: number; words: string } | null; caution?: string | null
  } | null
  limits: string[]; warnings: string[]; credit: string
  /** The fixes are ranked. What one job cost may still be running. Missing in results saved by older builds. */
  ranked?: boolean
  one_job?: { done: boolean; tried: number; line: string; rows: { day: string; gpus: number; hours: number; added_h: number }[]; later: string; notes: string[] } | null
}
export type Diagnosis = Diagnosed | { error: string }

/** src/gpuggs/replay.py: number, submitted, left the queue, started, ended, GPUs, in cloud. Null is after the week. */
export interface ReplayPool { id: string; gpus: number; jobs: [number, number | null, number | null, number | null, number | null, number, number][] }
export interface Replay { hours: number; crowded: boolean; pools: ReplayPool[] }

/** Questions the engine answers without a pool. */
export type Question = 'look' | 'choose' | 'summaries' | 'pick' | 'results' | 'why_report' | 'why_costs' | 'why_forecast' | 'export'
export type Format = 'html' | 'md' | 'json' | 'csv'
export type ToWorker =
  | { type: 'init'; base: string; wheel: string; outcomes: string; example: string }
  | { type: 'scenario'; id: number; scenario: string; marginal: number | null; saved: { scenario: string; results: string } | null }
  | { type: 'log'; id: number; file: File }
  | { type: 'close' }
  | { type: 'diagnose'; id: number; ask: string }
  | { type: 'replay'; id: number; options: string[] }
  | { type: 'report'; format: Format; /** The fix that comes first, as JSON. */ first: string }
  | { type: 'ask'; id: number; what: Question; text: string }

export type FromWorker =
  | { type: 'ready' }
  | { type: 'failed'; message: string }
  | { type: 'log'; id: number; info: LogInfo }
  | { type: 'report'; format: Format; text: string }
  | { type: 'diagnosis'; id: number; view: Diagnosis; fraction: number; done: boolean }
  | { type: 'reply'; id: number; text: string | null }
  | { type: 'replay'; id: number; text: string }
  | { type: 'invalid'; id: number; message: string }
  | { type: 'view'; id: number; view: View }
  | { type: 'progress'; id: number; fraction: number; running: boolean }
  | { type: 'done'; id: number; results: string; final: boolean }
