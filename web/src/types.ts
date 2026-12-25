export type OptionInput =
  | { kind: 'keep' }
  | { kind: 'reschedule' }
  | { kind: 'buy'; add_gpus: number }
  | { kind: 'rent'; max_wait_h: number }
  | { kind: 'optimize'; speedup: number; share: number; hours: number; wage: number }

export type Workload =
  | {
      kind: 'synthetic'; load: number; median_runtime_h: number; sigma: number; max_runtime_h: number
      gpu_mix: [number, number][]; users: number; padding: [number, number]
    }
  | { kind: 'import' }

/** The same JSON object the CLI reads. src/gpuggs/scenario.py checks it. */
export interface Scenario {
  schema_version: number
  name: string
  seed: number
  replicates: number
  workload: Workload
  pool: { gpus: number; policy: string }
  ownership: { price: number; resale_share: number; yearly_cost: number; discount_rate: number; years: number }
  cloud: { price_per_gpu_hour: number; fee_per_job: number; provision_min: number }
  prices_as_of: string
  prices_are_example: boolean
  options: OptionInput[]
  demand: { name: string; multiplier: number }[]
  v: number
  v_grid: number[]
  induced: { on: boolean; elasticity: number }
}

export interface Priced {
  value: number; total_cost: number; net: number | null; share_positive: number | null
  p10: number | null; worst_tenth: number | null; nets: number[] | null
}

export interface Row {
  id: string; kind: OptionInput['kind']; load: number; carries: boolean; response: number; response_capped: boolean
  jobs: number | null; wait_h: number | null; turnaround_h: number | null; cash: number | null
  cloud_gpu_hours: number | null; cloud_jobs: number | null; user_queue_hours: number | null; by_v: Priced[]
}

export interface Cell { v: number; best: string | null; runner_up: string | null; margin: number | null }
export interface DemandView { name: string; multiplier: number; overloaded: boolean; options: Row[]; cells: Cell[] }
export interface Marginal { gpu: number; load: number; carries: boolean; net_by_v: number[] | null }

export interface View {
  options: { id: string; kind: OptionInput['kind'] }[]
  v_grid: number[]; v: number; replicates: number; replicates_planned: number; gpu_month: number
  scenarios: DemandView[]
  safest: { v: number; id: string | null; max_regret: number | null; regrets: Record<string, number> }[]
  answer: string[]; changes: string[][]
  marginal: Record<string, Marginal[]>
  policy_information: string; first_batch: number; simulations: number
}

export type ToWorker =
  | { type: 'init'; base: string; wheel: string; outcomes: string; example: string }
  | { type: 'scenario'; id: number; scenario: string; marginal: number | null }

export type FromWorker =
  | { type: 'ready' }
  | { type: 'failed'; message: string }
  | { type: 'invalid'; id: number; message: string }
  | { type: 'view'; id: number; view: View }
  | { type: 'progress'; id: number; fraction: number; running: boolean }
