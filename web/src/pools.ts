import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { calm } from './handover'
import shipped from '../examples.json'
import { checked, save, saved, type ChoiceInputs } from './choice'
import { checkedPick, savedPick, savePick, type PickInputs } from './pick'
import * as db from './db'
import { complete, CUTOFF, cutoffOf, ENOUGH, exact, gridIndex, hours, leadOf, money, move, rate, STAFF } from './format'
import type { Diagnosed, Lead, Scenario, Staff, View } from './types'
import { exampleUrl, FIRST, logUrl } from './examples'
import { ENGINE, EXAMPLE, EXAMPLE_VIEW } from './useEngine'

/** What a result said, small enough to list. */
export interface Summary {
  advice: View['advice']; overloaded: boolean; move: string | null
  net: number | null; cash: number | null; wait: number | null; waitNow: number | null
  assumes?: string | null; cutoff?: number
}
export interface Pool { id: string; scenario: Scenario; created: number; updated: number; summary: Summary | null; logName: string | null; /** The engine behind summary and lead. */ engine?: string; /** The last result came from an earlier version and waits for a new one. */ old?: boolean; /** The example a copy was made from. */ base?: string; waiting?: Waiting; /** What Which fix says to try first, if it needs no new hardware. */ lead?: Lead | null }
export interface Run { id: string; pool: string; at: number; scenario: Scenario; summary: Summary; changes: string[]; note: string; logName: string | null; engine?: string }
/** Finished simulations of a pool, and the inputs and engine they came from. */
export interface Saved { id: string; view: View; results: string | null; scenario: Scenario; engine: string }
interface Log { id: string; file: File }

/** What the diagnosis assumes, and the sizes the pool had before some dates. */
export interface Waiting { before: [string, number][]; won_back: number; share: number; slower: number; /** Someone typed slower, even if it is 1.2. Older builds did not keep this. */ slower_typed?: true; /** Hours after which a job goes ahead of smaller ones. */ patience?: number; /** Memory of one GPU in GB, when it is not the one in the log. */ gpu_gb?: number; /** Part of it two jobs may use together. */ fill?: number; /** Low and high guesses for a log without GPU use. Missing means the engine's own. */ share_range?: [number, number]; idle_range?: [number, number] }
export const WAITING: Waiting = { before: [], won_back: .03, share: .5, slower: 1.2, patience: 24 }
/** How much longer a shared job runs, if someone gave a number. A saved 1.2 without the mark is the old default. */
export const typedSlower = ({ slower, slower_typed }: Waiting) => (slower_typed || slower !== WAITING.slower ? slower : null)
/** The settings after someone types a slowdown, or empties the box. */
export const withSlower = (waiting: Waiting, x: number | null): Waiting =>
  (x === null ? { ...waiting, slower: WAITING.slower, slower_typed: undefined } : { ...waiting, slower: x, slower_typed: true })
export const slowerHelp = (waiting: Waiting) => (typedSlower(waiting) === null
  ? 'Empty tries 1.2x, 1.5x and 1.7x. Measure two of your own jobs together, and put that in.' : 'Only this number is used. Empty tries 1.2x, 1.5x and 1.7x.')
/** A finished diagnosis. key names the log, the settings and the engine it came from. */
export interface Diagnosis { id: string; key: string; view: Diagnosed }
export const waitingAsk = ({ scenario: s, waiting: { slower_typed, ...waiting } = WAITING }: Pick<Pool, 'scenario' | 'waiting'>) => (s.workload.kind !== 'import' ? null
  : JSON.stringify({ gpus: s.pool.gpus, policy: s.pool.policy, partition: s.workload.partition ?? null, gpu_type: s.workload.gpu_type ?? null, no_slices: s.workload.no_slices === true, ...WAITING, ...waiting, slower: typedSlower({ ...WAITING, ...waiting, slower_typed }) }))
export const waitingKey = (hash: string, ask: string) => `${ENGINE}|${hash}|${ask}`
export const current = ({ key }: Diagnosis) => key.startsWith(`${ENGINE}|`)
/** A result from an earlier version is not shown. The inputs and the log stay, and opening the pool works it out again. */
export const dropOld = (pool: Pool): Pool =>
  (pool.engine === ENGINE || !(pool.summary || pool.lead) ? pool : { ...pool, summary: null, lead: null, old: true })
/** The staff costs of older builds were kept beside the scenario. They belong in it, so every page uses the same ones. */
function moveStaff<T extends Pool>({ staff, ...pool }: T & { staff?: Staff }): Pool {
  return staff && !pool.scenario.staff ? { ...pool, scenario: { ...pool.scenario, staff } } : pool
}
/** Older builds let a guessed speedup lead. That is no longer an answer, so the list waits for a new one. */
export function dropGuess<T extends Pick<Pool, 'id' | 'scenario' | 'summary'>>(pool: T): T {
  const { options } = pool.scenario
  if (!pool.summary?.move?.startsWith('Speed up code') || options.some((o) => o.kind === 'optimize' && o.measured?.length)) return pool
  return { ...pool, summary: pool.id === 'example' && JSON.stringify(pool.scenario) === JSON.stringify(EXAMPLE) ? summarize(EXAMPLE_VIEW, EXAMPLE.v) : null }
}
const whyId = (id: string) => `${id}/waiting`

export function summarize(view: View, v: number): Summary {
  const k = gridIndex(view, v)
  const today = view.scenarios.find((s) => s.multiplier === 1) ?? view.scenarios[0]
  const best = today.options.find((o) => o.id === leadOf(today.cells[k]))
  const now = today.options[0], top = today.options.find((o) => o.id === today.cells[k].best)
  const second = top && best && top !== best ? `Highest gain: ${move(top)}, ${money(top.by_v[k].net!)} a month better off.` : null
  return {
    advice: view.advice, overloaded: today.overloaded, move: best ? move(best) : null,
    net: best && !today.overloaded ? best.by_v[k].net : null, cash: best?.cash ?? null,
    wait: best?.wait_h ?? null, waitNow: today.overloaded ? null : now.wait_h,
    assumes: view.speedup?.[k]?.if ?? second, cutoff: cutoffOf(view),
  }
}

/** The result in a few words, or why there is none. */
export const headline = (s: Summary | null, old = false) => (!s ? old ? 'Open it to update this report' : 'Not run yet' : s.advice !== 'full' ? 'No advice, see Accuracy' : s.move ?? `No option stays below ${exact(s.cutoff ?? CUTOFF)} busy`)

/** The fix that comes before the dollar answer. Null when there is none, or when both say backfill. */
export const fixFirst = ({ lead, summary }: Pick<Pool, 'lead' | 'summary'>) =>
  (lead && !(lead.id === 'backfill' && summary?.advice === 'full' && summary.move === 'Switch to backfill') ? lead : null)

/** The main answer as an instruction. The overview, Which fix and the first page of a pool all say this one. Null while there is none. */
export const mainAnswer = (pool: Pick<Pool, 'lead' | 'summary'>, view: View | null, v: number) =>
  fixFirst(pool)?.do ?? (view?.advice === 'full' ? view.action?.[gridIndex(view, v)]?.do ?? null : null)

const HOUR_LINE = 'Value of an hour'
const describe = (o: Scenario['options'][number]) =>
  o.kind === 'buy' ? `buy ${o.add_gpus}` : o.kind === 'rent' ? `rent after ${o.max_wait_h} h`
    : o.kind === 'commit' ? `commit to ${o.gpus} GPUs at ${rate(o.price_per_gpu_hour)} for ${o.months} months`
    : o.kind === 'optimize' ? `code ${o.measured?.length ? `from ${o.measured.length} measured job${o.measured.length > 1 ? 's' : ''},` : `${o.speedup}x`} on ${Math.round(o.share * 100)}% of jobs, ${o.hours} h at ${rate(o.wage)}${o.other_cost ? ` plus ${money(o.other_cost)}` : ''}` : o.kind === 'reschedule' ? 'backfill' : 'keep'

/** Every input that differs, in words. */
export function changes(a: Scenario, b: Scenario): string[] {
  const out: string[] = []
  const add = (name: string, x: unknown, y: unknown, show: (z: never) => string = String) => {
    if (JSON.stringify(x) !== JSON.stringify(y)) out.push(`${name}: ${show(x as never)} to ${show(y as never)}`)
  }
  const share = (x: number) => `${Math.round(x * 1000) / 10}%`
  const p = a.workload, q = b.workload
  add('GPUs', a.pool.gpus, b.pool.gpus)
  add('Scheduler', a.pool.policy, b.pool.policy)
  add('Safety cutoff', a.pool.cutoff ?? CUTOFF, b.pool.cutoff ?? CUTOFF, exact)
  add('Lead with no new hardware at', a.enough ?? ENOUGH, b.enough ?? ENOUGH, (x: number) => `${share(x)} of the best gain`)
  add('Staff cost', a.staff?.wage ?? STAFF.wage, b.staff?.wage ?? STAFF.wage, (x: number) => `${rate(x)} an hour`)
  for (const id of new Set([...Object.keys(a.staff?.hours ?? {}), ...Object.keys(b.staff?.hours ?? {})])) {
    const pair = (s: Scenario) => s.staff?.hours?.[id] ?? (id === 'backfill' ? STAFF.backfill : null)
    add(`Staff hours, ${id}`, pair(a), pair(b), (x: [number, number] | null) => (x ? `${x[0]} to set up and ${x[1]} a month` : 'as assumed'))
  }
  if (p.kind !== q.kind) out.push(q.kind === 'import' ? 'Jobs now come from a log' : 'Jobs now come from a description')
  if (p.kind === 'synthetic' && q.kind === 'synthetic') {
    add('Busy', p.load, q.load, share)
    add('Typical job', p.median_runtime_h, q.median_runtime_h, hours)
    add('Longest job', p.max_runtime_h, q.max_runtime_h, hours)
    add('Runtime spread', p.sigma, q.sigma)
    add('Users', p.users, q.users)
    if (JSON.stringify(p.gpu_mix) !== JSON.stringify(q.gpu_mix)) out.push('Job sizes changed')
  }
  if (p.kind === 'import' && q.kind === 'import') {
    add('Partition', p.partition ?? 'all', q.partition ?? 'all')
    add('GPU type', p.gpu_type ?? 'all', q.gpu_type ?? 'all')
    add('Jobs on a slice of a GPU', p.no_slices ? 'left out' : 'not left out', q.no_slices ? 'left out' : 'not left out')
  }
  add('Price per GPU', a.ownership.price, b.ownership.price, money)
  add('Resale value', a.ownership.resale_share, b.ownership.resale_share, share)
  add('Yearly running cost', a.ownership.yearly_cost, b.ownership.yearly_cost, money)
  add('Discount rate', a.ownership.discount_rate, b.ownership.discount_rate, share)
  add('Years of use', a.ownership.years, b.ownership.years)
  add('Cloud price', a.cloud.price_per_gpu_hour, b.cloud.price_per_gpu_hour, rate)
  add('Cloud fee per job', a.cloud.fee_per_job, b.cloud.fee_per_job, rate)
  add('Cloud start time', a.cloud.provision_min, b.cloud.provision_min, (x: number) => `${x} min`)
  add('Most cloud GPUs at once', a.cloud.max_gpus ?? 'no limit', b.cloud.max_gpus ?? 'no limit')
  add('Cloud GPU speed', a.cloud.speed ?? 1, b.cloud.speed ?? 1, (x: number) => `${x}x`)
  const span = (show: (x: number) => string) => (x: [number, number] | null) => (x ? `${show(x[0])} to ${show(x[1])}` : 'none')
  add('GPU price range', a.price_range?.gpu ?? null, b.price_range?.gpu ?? null, span(money))
  add('Cloud price range', a.price_range?.cloud ?? null, b.price_range?.cloud ?? null, span(rate))
  add('Options', a.options, b.options, (x: Scenario['options']) => x.filter((o) => o.kind !== 'keep').map(describe).join(', ') || 'none')
  add('Demand', a.demand, b.demand, (x: Scenario['demand']) => x.map((d) => d.name).join(', '))
  add('Extra jobs when faster', a.induced, b.induced, (x: Scenario['induced']) => (x.on ? String(x.elasticity) : 'off'))
  add('Simulated years', a.replicates, b.replicates)
  add('Seed', a.seed, b.seed)
  add(HOUR_LINE, a.v, b.v, rate)
  return out
}
const onlyHour = (c: string[]) => c.length === 1 && c[0].startsWith(HOUR_LINE)

/** The history after a finished run. Trying several values of an hour in a row stays one entry. */
export function record(before: Run[], run: Omit<Run, 'changes' | 'note'>): Run | null {
  const [last, previous] = before
  if (!last) return { ...run, changes: [], note: '' }
  const since = (r: Run) => [...(r.logName !== run.logName && run.logName ? [`Job log: ${run.logName}`] : []), ...changes(r.scenario, run.scenario)]
  const now = [...(last.engine !== run.engine ? ['Worked out again by another version of G-PUGGs'] : []), ...since(last)]
  if (!now.length) return null
  if (onlyHour(now) && onlyHour(last.changes) && !last.note && previous) return { ...run, id: last.id, changes: since(previous), note: '' }
  return { ...run, changes: now, note: '' }
}

/** Version 1 had no model comparison. Job logs and simulations are never in a backup. */
interface Backup { format: 'gpuggs-backup'; version: 1 | 2; pools: Pool[]; runs: Run[]; models?: ChoiceInputs | null; pick?: PickInputs | null }
/** Checks every field that the pages draw, and drops the ones it does not know. */
export function readBackup(text: string): Backup {
  let data: Backup
  try { data = JSON.parse(text) as Backup } catch { throw new Error('This file is not valid JSON.') }
  if (data?.format !== 'gpuggs-backup' || !Array.isArray(data.pools) || !Array.isArray(data.runs)) throw new Error('This file is not a G-PUGGs backup.')
  if (typeof data.version === 'number' && data.version > 2) throw new Error('This backup comes from a newer version of G-PUGGs.')
  const damaged = (): never => { throw new Error('This backup is damaged.') }
  const word = (x: unknown, most = 200) => (typeof x === 'string' && x.length <= most ? x : damaged())
  const words = (x: unknown, most = 200) => (x === null || x === undefined ? null : word(x, most))
  const time = (x: unknown) => (typeof x === 'number' && x >= 0 && x < 1e14 ? x : damaged())
  const amount = (x: unknown) => (x === null || (typeof x === 'number' && Number.isFinite(x)) ? x as number | null : damaged())
  const id = (x: unknown) => (/^[\w-]{1,40}$/.test(word(x)) ? x as string : damaged())
  const scenario = (x: unknown) => { const s = complete(x, EXAMPLE); word(s.name); return s }
  const summary = (x: Summary): Summary => ({
    advice: ['full', 'results', 'none'].includes(x?.advice) ? x.advice : damaged(), overloaded: x.overloaded === true, move: words(x.move),
    net: amount(x.net), cash: amount(x.cash), wait: amount(x.wait), waitNow: amount(x.waitNow), assumes: words(x.assumes, 500), ...(typeof x.cutoff === 'number' && { cutoff: x.cutoff }),
  })
  const within = (x: unknown, low: number, high: number) => (typeof x === 'number' && x >= low && x <= high ? x : damaged())
  const waiting = (x: Waiting): Waiting => ({
    before: Array.isArray(x?.before) && x.before.length <= 50 ? x.before.map(([date, n]) => [/^\d{4}-\d\d-\d\d$/.test(word(date)) ? date : damaged(), within(n, 1, 100_000)]) : damaged(),
    won_back: within(x.won_back, 0, .5), share: within(x.share, 0, 1), slower: within(x.slower, 1, 3), ...(x.slower_typed === true && { slower_typed: true as const }), ...(x.patience !== undefined && { patience: within(x.patience, 1, 10_000) }),
    ...(x.gpu_gb !== undefined && { gpu_gb: within(x.gpu_gb, 1, 100_000) }), ...(x.fill !== undefined && { fill: within(x.fill, .1, 1) }),
    ...(x.share_range !== undefined && { share_range: pair(x.share_range, 1) }), ...(x.idle_range !== undefined && { idle_range: pair(x.idle_range, .5) }),
  })
  const pair = (x: unknown, high: number): [number, number] => {
    if (!Array.isArray(x) || x.length !== 2) return damaged()
    const low = within(x[0], 0, high)
    return [low, within(x[1], low, high)]
  }
  const staff = (x: Staff): Staff => ({
    ...(x.wage !== undefined && { wage: within(x.wage, 0, 1e5) }),
    ...(x.hours && { hours: Object.fromEntries(Object.entries(x.hours).slice(0, 10).map(([k, pair]) => [id(k),
      Array.isArray(pair) && pair.length === 2 ? [within(pair[0], 0, 1e5), within(pair[1], 0, 1e5)] as [number, number] : damaged()])) }),
  })
  const lead = (x: Lead): Lead => ({ id: id(x?.id), name: word(x.name), words: word(x.words), month: within(x.month, 0, 1e12), do: word(x.do, 500), gain: word(x.gain, 500) })
  if (data.pools.length > 1000 || data.runs.length > 20_000) damaged()
  const pools = data.pools.map((p: Pool & { staff?: Staff }): Pool => moveStaff({
    id: id(p?.id), scenario: scenario(p.scenario), created: time(p.created), updated: time(p.updated), summary: p.summary ? summary(p.summary) : null,
    logName: words(p.logName), ...(p.engine !== undefined && { engine: word(p.engine, 500) }), ...(p.old === true && { old: true }), ...(p.base !== undefined && { base: id(p.base) }), ...(p.waiting && { waiting: waiting(p.waiting) }), ...(p.staff && { staff: staff(p.staff) }), ...(p.lead && { lead: lead(p.lead) }),
  }))
  const runs = data.runs.map((r): Run => ({
    id: id(r?.id), pool: id(r.pool), at: time(r.at), scenario: scenario(r.scenario), summary: summary(r.summary), note: word(r.note ?? '', 5000), logName: words(r.logName), ...(r.engine !== undefined && { engine: word(r.engine, 500) }),
    changes: Array.isArray(r.changes) ? r.changes.map((c) => word(c, 5000)) : damaged(),
  }))
  if (new Set(pools.map((p) => p.id)).size < pools.length || new Set(runs.map((r) => r.id)).size < runs.length) damaged()
  let models = null
  if (data.models) try { models = checked(data.models) } catch { damaged() }
  let pick = null
  if (data.pick) try { pick = checkedPick(data.pick) } catch { damaged() }
  return { format: 'gpuggs-backup', version: 2, pools, runs, models, pick }
}

/** The scenario a pool started from, to tell the numbers someone typed from the ones that came with it. */
export const baseOf = (pool: Pick<Pool, 'id' | 'base'>): Scenario => {
  const patch = shipped.find((x) => x.id === (pool.base ?? pool.id))?.scenario as Partial<Scenario> | undefined
  return patch ? { ...EXAMPLE, ...Object.fromEntries(Object.entries(patch).map(([k, x]) => [k, x && typeof x === 'object' && !Array.isArray(x) ? { ...EXAMPLE[k as keyof Scenario] as object, ...x } : x])) } : EXAMPLE
}

const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(6)), (x) => x.toString(16).padStart(2, '0')).join('')
interface Shipped { scenario: Scenario; view: View; results: unknown; diagnosis?: Diagnosed; hash?: string }
async function shippedExample(id: string): Promise<Shipped & { file: File | null }> {
  const got = await fetch(exampleUrl(id))
  if (!got.ok) throw new Error(`The example did not load (${got.status}).`)
  const data = await got.json() as Shipped
  if (!data.diagnosis) return { ...data, file: null }
  const log = await fetch(logUrl(id))
  if (!log.ok) throw new Error(`The example's job log did not load (${log.status}).`)
  return { ...data, file: new File([await log.blob()], `${id}.csv`) }
}
const seed = (): Pool => ({ id: 'example', scenario: EXAMPLE, created: 0, updated: 0, summary: summarize(EXAMPLE_VIEW, EXAMPLE.v), logName: null, engine: ENGINE })

/** All pools and their history. Changes show at once and are written to the browser's database behind the scenes. */
export function usePools() {
  const [pools, setPools] = useState<Pool[]>([])
  const [runs, setRuns] = useState<Run[]>([])
  const [ready, setReady] = useState(false)
  const [trouble, setTrouble] = useState('')
  const [slow, setSlow] = useState(false)
  const [unread, setUnread] = useState(false)    // the saved pools could not be read, which does not mean they are gone
  const [writing, setWriting] = useState(0)
  const [empty, setEmpty] = useState(false)      // a first visit, which starts with one example
  const now = useRef({ pools, runs })
  const renewing = useRef(new Map<string, Promise<void>>())

  const write = useCallback(async (...jobs: (() => Promise<unknown>)[]) => {
    setWriting((n) => n + 1)
    try { await Promise.all(jobs.map((j) => j())); setTrouble('') } catch (e) {
      setTrouble(`Not saved. This browser refused to store data (${(e as Error)?.message || 'storage is blocked'}). Use Back up to keep your work.`)
    } finally { setWriting((n) => n - 1) }
  }, [])
  const show = useCallback((next: Partial<{ pools: Pool[]; runs: Run[] }>) => {
    now.current = { ...now.current, ...next }
    setPools(now.current.pools)
    setRuns(now.current.runs)
  }, [])

  useEffect(() => {
    let live = true
    const timer = setTimeout(() => setSlow(true), 1500)
    void (async () => {
      let found: { pools: Pool[]; runs: Run[] } = { pools: [], runs: [] }
      try {
        const [p, r] = await Promise.all([db.all<Pool>('pools'), db.all<Run>('runs')])
        found = { pools: p, runs: r.sort((a, b) => b.at - a.at) }
      } catch (e) { setUnread(true); setTrouble(`Nothing will be kept after you close this tab. This browser blocks storage (${(e as Error)?.message || 'no reason given'}).`) }
      if (!live) return
      show({ ...found, pools: found.pools.map(moveStaff).map(dropGuess).map(dropOld).sort((a, b) => a.created - b.created) })
      clearTimeout(timer)
      setReady(true)
      setEmpty(!found.pools.length)
    })()
    return () => { live = false; clearTimeout(timer) }
  }, [show])

  const store = useMemo(() => {
    const find = (id: string) => now.current.pools.find((p) => p.id === id)
    const set = (id: string, patch: Partial<Pool>) => {
      const old = find(id)
      if (!old) return
      const next = { ...old, ...patch }
      show({ pools: now.current.pools.map((p) => (p.id === id ? next : p)) })
      void write(() => db.put('pools', next))
    }
    const insert = (pool: Pool, ...more: (() => Promise<unknown>)[]) => {
      show({ pools: [...now.current.pools, pool] })
      if (!pool.id.startsWith('example')) void navigator.storage?.persist?.().catch(() => false)   // ask the browser not to clear it when space runs low
      return write(() => db.put('pools', pool), ...more)
    }
    /** What ships with the app for an example, ready to store. */
    const fromApp = async (id: string) => {
      const { scenario, view, results, diagnosis, hash, file } = await shippedExample(id)
      const more = [() => db.put('results', { id, view, results: JSON.stringify(results), scenario, engine: ENGINE } satisfies Saved)]
      if (file) more.push(() => db.put('logs', { id, file } as Log))
      if (diagnosis) more.push(() => db.put('results', { id: whyId(id), key: waitingKey(hash!, waitingAsk({ scenario })!), view: diagnosis } satisfies Diagnosis))
      return { more, pool: { scenario, summary: summarize(view, scenario.v), logName: file?.name ?? null, lead: diagnosis?.fixes?.costs?.lead ?? null, engine: ENGINE } }
    }
    return {
      find,
      /** An example nobody changed takes the result that ships with this version. */
      renew(id: string) {
        const old = find(id)
        if (!old?.old || old.updated !== 0 || !shipped.some((x) => x.id === id) && id !== 'example') return
        if (!renewing.current.has(id)) renewing.current.set(id, (async () => {
          if (id === 'example') { await db.remove('results', id).catch(() => {}); return set(id, { ...seed(), created: old.created, old: false }) }
          const { more, pool } = await fromApp(id)
          if (find(id)?.updated !== 0) return
          await Promise.all(more.map((x) => x()))
          set(id, { ...pool, old: false })
        })().catch(() => {}))      // it is worked out again when opened
      },
      /** New inputs make the listed result out of date until the next run. A new name does not. */
      change(id: string, scenario: Scenario) {
        const old = find(id)
        if (old) set(id, { scenario, updated: Date.now(), ...(changes(old.scenario, scenario).length ? { summary: null } : {}), ...(waitingAsk(old) !== waitingAsk({ ...old, scenario }) ? { lead: null } : {}) })
      },
      async create(scenario: Scenario, file: File | null) {
        const id = newId(), at = Date.now()
        await insert({ id, scenario, created: at, updated: at, summary: null, logName: file?.name ?? null },
          ...(file ? [() => db.put('logs', { id, file } as Log)] : []))
        return id
      },
      /** Put a ready-made example, with its finished simulations, among the pools. */
      async addExample(id: string) {
        if (find(id)) return
        if (id === 'example') return void await insert(seed())
        const { more, pool } = await fromApp(id)
        if (find(id)) return
        await insert({ id, created: Date.now(), updated: 0, ...pool }, ...more)
      },
      async duplicate(id: string) {
        const old = find(id)!, copy = newId(), at = Date.now()
        const [saved, log, why] = await Promise.all([db.get<Saved>('results', id), db.get<Log>('logs', id), db.get<Diagnosis>('results', whyId(id))]).catch(() => [undefined, undefined, undefined])
        await insert({ ...old, id: copy, base: old.base ?? old.id, scenario: { ...old.scenario, name: `${old.scenario.name} copy` }, created: at, updated: at },
          ...(saved ? [() => db.put('results', { ...saved, id: copy })] : []), ...(log ? [() => db.put('logs', { ...log, id: copy })] : []), ...(why ? [() => db.put('results', { ...why, id: whyId(copy) })] : []))
        return copy
      },
      remove(id: string) {
        const gone = now.current.runs.filter((r) => r.pool === id)
        show({ pools: now.current.pools.filter((p) => p.id !== id), runs: now.current.runs.filter((r) => r.pool !== id) })
        void write(() => db.remove('pools', id), () => db.remove('results', id), () => db.remove('results', whyId(id)), () => db.remove('logs', id), ...gone.map((r) => () => db.remove('runs', r.id)))
      },
      /** Finished simulations and the job log of a pool. The example's results ship with the app. */
      async open(id: string): Promise<{ saved: Saved | null; file: File | null }> {
        await renewing.current.get(id)
        const [saved, log] = await Promise.all([db.get<Saved>('results', id), db.get<Log>('logs', id)]).catch(() => [undefined, undefined])
        const shipped = id === 'example' && !saved ? { id, view: EXAMPLE_VIEW, results: null, scenario: EXAMPLE, engine: ENGINE } : null
        return { saved: saved ?? shipped, file: log?.file ?? null }
      },
      waiting: (id: string) => db.get<Diagnosis>('results', whyId(id)).catch(() => undefined),
      keepWaiting(id: string, key: string, view: Diagnosed) {
        if (find(id)) void write(() => db.put('results', { id: whyId(id), key, view } satisfies Diagnosis))
      },
      setWaiting: (id: string, waiting: Waiting) => set(id, { waiting, lead: null, updated: Date.now() }),
      /** What Which fix says now, so the list of pools and Overview say the same. */
      setLead(id: string, lead: Lead | null) { if (JSON.stringify(find(id)?.lead ?? null) !== JSON.stringify(lead)) set(id, { lead }) },
      keepLog(id: string, file: File) {
        set(id, { logName: file.name, lead: null })
        void write(() => db.put('logs', { id, file } as Log))
      },
      finish(saved: Saved, final: boolean) {
        const pool = find(saved.id)
        if (!pool) return
        const summary = summarize(saved.view, saved.scenario.v)
        set(saved.id, { summary, engine: saved.engine, old: false })
        if (!final) return void write(() => db.put('results', saved))
        const mine = now.current.runs.filter((r) => r.pool === saved.id)
        const run = record(mine, { id: newId(), pool: saved.id, at: Date.now(), scenario: saved.scenario, summary, logName: saved.scenario.workload.kind === 'import' ? pool.logName : null, engine: saved.engine })
        if (run) show({ runs: [run, ...now.current.runs.filter((r) => r.id !== run.id)] })
        void write(() => db.put('results', saved), ...(run ? [() => db.put('runs', run)] : []))
      },
      note(id: string, note: string) {
        const run = now.current.runs.find((r) => r.id === id)
        if (!run || run.note === note) return
        show({ runs: now.current.runs.map((r) => (r.id === id ? { ...r, note } : r)) })
        void write(() => db.put('runs', { ...run, note }))
      },
      backup: () => JSON.stringify({ format: 'gpuggs-backup', version: 2, pools: now.current.pools, runs: now.current.runs, models: saved(), pick: savedPick() } satisfies Backup),
      /** Adds what is missing. A pool that exists here is replaced only by a newer copy. Says what happened to the model comparison and the model test. */
      restore(text: string) {
        const data = readBackup(text)
        const newer = data.pools.filter((p) => !(find(p.id) && find(p.id)!.updated >= p.updated))
          .map((p) => ({ ...p, logName: find(p.id)?.logName ?? null }))      // the log itself is not in a backup
        const known = new Set(now.current.runs.map((r) => r.id))
        const ids = new Set(newer.map((p) => p.id))
        const added = data.runs.filter((r) => !known.has(r.id) && (ids.has(r.pool) || find(r.pool)))
        const put = <T,>(mine: T | null, theirs: T | null | undefined, keep: (x: T) => boolean) =>
          !theirs || JSON.stringify(mine) === JSON.stringify(theirs) ? null : mine ? 'kept' as const : keep(theirs) ? 'restored' as const : 'blocked' as const
        const models = put(saved(), data.models, save), pick = put(savedPick(), data.pick, savePick)
        show({
          pools: [...now.current.pools.filter((p) => !ids.has(p.id)), ...newer.map(dropGuess).map(dropOld)].sort((a, b) => a.created - b.created),
          runs: [...now.current.runs, ...added].sort((a, b) => b.at - a.at),
        })
        void write(...newer.map((p) => () => db.put('pools', p)), ...added.map((r) => () => db.put('runs', r)))
        return { pools: newer.length, models, pick }
      },
      pools, runs, ready, slow, unread, trouble, saving: writing > 0,
    }
  }, [pools, runs, ready, slow, unread, trouble, writing, show, write])

  useEffect(() => { if (ready) for (const p of now.current.pools) store.renew(p.id) }, [ready, pools.length])
  const add = useRef(store.addExample)
  useEffect(() => { add.current = store.addExample })
  useEffect(() => { if (empty) { setEmpty(false); void calm.then(() => add.current(FIRST)).catch(() => add.current('example')) } }, [empty, store])
  return store
}
export type Pools = ReturnType<typeof usePools>
