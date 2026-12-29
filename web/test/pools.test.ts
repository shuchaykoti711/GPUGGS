import { expect, test } from 'vitest'
import { canReport } from '../src/pool'
import { FIRST_PICK } from '../src/pick'
import { complete, STAFF, when } from '../src/format'
import line from '../src/generated/examples/example-line.json'
import type { Diagnosed, Scenario, View } from '../src/types'
import { PAPER } from '../src/choice'
import { baseOf, changes, dropGuess, dropOld, fixFirst, headline, mainAnswer, readBackup, record, summarize, type Run } from '../src/pools'
import { ENGINE, EXAMPLE, EXAMPLE_VIEW } from '../src/useEngine'

const run = (over: Partial<Run> = {}) =>
  ({ id: 'a', pool: 'p', at: 1, scenario: EXAMPLE, summary: summarize(EXAMPLE_VIEW, 1), logName: null, ...over })

test('a summary matches the results it came from', () => {
  const s = summarize(EXAMPLE_VIEW, 1)
  const today = EXAMPLE_VIEW.scenarios.find((d) => d.multiplier === 1)!
  const best = today.options.find((o) => o.id === today.cells[EXAMPLE_VIEW.v_grid.indexOf(1)].best)!
  expect([s.net, s.cash, s.wait, s.waitNow]).toEqual([best.by_v[EXAMPLE_VIEW.v_grid.indexOf(1)].net, best.cash, best.wait_h, today.options[0].wait_h])
  expect(headline(s)).toBe('Rent cloud after 4 h')
  expect(headline(null)).toBe('Not run yet')
})

test('changes are listed in words, and a new name is not one', () => {
  const next = { ...EXAMPLE, name: 'Other', pool: { ...EXAMPLE.pool, gpus: 16 }, cloud: { ...EXAMPLE.cloud, price_per_gpu_hour: 2 } }
  expect(changes(EXAMPLE, next)).toEqual(['GPUs: 8 to 16', 'Cloud price: $2.89 to $2'])
  expect(changes(EXAMPLE, { ...EXAMPLE, name: 'Other' })).toEqual([])
})

test('history keeps one entry while only the value of an hour is tried', () => {
  const first = record([], run())!
  expect(first.changes).toEqual([])
  expect(record([first], run({ id: 'b' }))).toBeNull()
  const second = record([first], run({ id: 'b', scenario: { ...EXAMPLE, v: 2 } }))!
  const third = record([second, first], run({ id: 'c', scenario: { ...EXAMPLE, v: 5 } }))!
  expect([third.id, third.changes]).toEqual(['b', ['Value of an hour: $1 to $5']])
  expect(record([{ ...second, note: 'keep' }, first], run({ id: 'c', scenario: { ...EXAMPLE, v: 5 } }))!.id).toBe('c')
})

test('broken scenarios are refused and missing parts are filled', () => {
  expect(complete({ pool: { gpus: 4 } }, EXAMPLE).pool).toEqual({ gpus: 4, policy: 'easy' })
  expect(complete(EXAMPLE, EXAMPLE)).toEqual(EXAMPLE)
  expect(complete({ workload: { kind: 'import', partition: 'x' } }, EXAMPLE).workload).toEqual({ kind: 'import', partition: 'x' })
  for (const bad of [{ pool: null }, { options: {} }, { options: [{ kind: 'lease' }] }, { demand: [] }, { workload: { gpu_mix: [1] } }, { ownership: [] }]) {
    expect(() => complete(bad, EXAMPLE)).toThrow('unusable')
  }
})

test('backups are checked before they are used', () => {
  expect(() => readBackup('{')).toThrow('not valid JSON')
  expect(() => readBackup('null')).toThrow('not a G-PUGGs backup')
  expect(() => readBackup('{"format":"gpuggs-backup","pools":[{}],"runs":[]}')).toThrow('damaged')
  const pool = { id: 'p', scenario: EXAMPLE, created: 1, updated: 1, summary: null, logName: null }
  const text = JSON.stringify({ format: 'gpuggs-backup', version: 1, pools: [pool], runs: [record([], run())] })
  expect(readBackup(text).pools[0]).toEqual(pool)       // files from version 1 still open
  expect(readBackup(text).models).toBeNull()
})

test('dates read naturally', () => {
  const now = new Date(2026, 11, 28, 15, 0).getTime()
  expect([when(new Date(2026, 11, 28, 9, 5).getTime(), now), when(new Date(2026, 11, 27, 9, 5).getTime(), now), when(new Date(2025, 2, 3).getTime(), now)]).toEqual(['09:05', 'Yesterday', '3 Mar 2025'])
})

test('advanced settings and measured runtimes are listed and checked', () => {
  const next = {
    ...EXAMPLE, pool: { ...EXAMPLE.pool, cutoff: 0.9 }, cloud: { ...EXAMPLE.cloud, max_gpus: 16, speed: 1.5 }, price_range: { gpu: [20000, 40000] as [number, number], cloud: null },
    options: [{ kind: 'keep' as const }, { kind: 'optimize' as const, speedup: 1.2, share: 1, hours: 80, wage: 100, other_cost: 500, measured: [[10, 5]] as [number, number][] }],
  }
  expect(changes(EXAMPLE, next)).toEqual([
    'Safety cutoff: 95% to 90%', 'Most cloud GPUs at once: no limit to 16', 'Cloud GPU speed: 1x to 1.5x', 'GPU price range: none to $20,000 to $40,000',
    expect.stringMatching(/to code from 1 measured job, on 100% of jobs, 80 h at \$100 plus \$500$/)])
  expect(complete(next, EXAMPLE)).toEqual(next)
  // Writing out the defaults is not a change.
  expect(changes(EXAMPLE, { ...EXAMPLE, pool: { ...EXAMPLE.pool, cutoff: null }, cloud: { ...EXAMPLE.cloud, max_gpus: null, speed: 1 }, price_range: null })).toEqual([])
  for (const bad of [{ pool: { cutoff: '95' } }, { cloud: { speed: 'fast' } }, { cloud: { max_gpus: [1] } }, { price_range: { gpu: [1] } }, { price_range: 5 }, { options: [{ ...next.options[1], measured: [['a', 1]] }] }]) {
    expect(() => complete(bad, EXAMPLE)).toThrow('unusable')
  }
})

test('a copy of an example is still compared with that example', () => {
  expect(baseOf({ id: 'example' })).toBe(EXAMPLE)
  expect(baseOf({ id: 'x', base: 'example-jam' }).pool).toEqual({ gpus: 16, policy: 'fcfs' })
  expect(baseOf({ id: 'mine' })).toBe(EXAMPLE)
})

test('a backup carries the model comparison, and nothing it does not know', () => {
  const pool = { id: 'p', scenario: EXAMPLE, created: 1, updated: 1, summary: null, logName: 'jobs.csv', log: 'secret' }
  const file = (part: object) => JSON.stringify({ format: 'gpuggs-backup', version: 2, pools: [pool], runs: [], models: { ...PAPER, percent: 30 }, ...part })
  const got = readBackup(file({}))
  expect(got.models).toEqual({ ...PAPER, percent: 30 })
  expect(JSON.stringify(got)).not.toContain('secret')
  expect(() => readBackup(file({ version: 3 }))).toThrow('newer version')
  const run = record([], { id: 'r', pool: 'p', at: 1, scenario: EXAMPLE, summary: summarize(EXAMPLE_VIEW, 1), logName: null })!
  for (const bad of [{ models: { ...PAPER, limits: 5 } }, { pools: [pool, pool] }, { pools: [{ ...pool, id: '../x' }] }, { pools: [{ ...pool, updated: 'now' }] },
    { pools: [{ ...pool, summary: { advice: 'full', net: '<b>' } }] }, { runs: [{ ...run, changes: [{}] }] }, { runs: [{ ...run, note: 5 }] }]) {
    expect(() => readBackup(file(bad))).toThrow('damaged')
  }
  expect(readBackup(file({ runs: [run] })).runs).toEqual([run])
  expect(got.pick).toBeNull()      // backups made before the model test still open
  expect(readBackup(file({ pick: FIRST_PICK })).pick).toEqual(FIRST_PICK)
  expect(() => readBackup(file({ pick: { ...FIRST_PICK, tasks: 'x' } }))).toThrow('damaged')
})

test('the list says what Which fix says, unless both say backfill', () => {
  const lead = { id: 'idle', name: 'Stop idle jobs', words: '67% less', month: 877, do: 'Stop idle jobs.', gain: 'Less waiting.' }
  const summary = { ...summarize(EXAMPLE_VIEW, 1), move: 'Switch to backfill' }
  expect(fixFirst({ lead, summary })).toEqual(lead)
  expect(fixFirst({ lead: { ...lead, id: 'backfill' }, summary })).toBeNull()
  expect(fixFirst({ lead: { ...lead, id: 'backfill' }, summary: { ...summary, move: 'Buy 2 more GPUs' } })).not.toBeNull()
  expect(fixFirst({ summary })).toBeNull()
})

test('staff costs: one default, one place, and old saves keep theirs', () => {
  const { wage, hours } = (line.diagnosis as unknown as Diagnosed).fixes!.costs!
  expect([wage, hours.backfill]).toEqual([STAFF.wage, STAFF.backfill])
  const old = { id: 'p', scenario: EXAMPLE, created: 1, updated: 1, summary: null, logName: null, staff: { wage: 60, hours: { backfill: [4, 2] } } }
  const { pools } = readBackup(JSON.stringify({ format: 'gpuggs-backup', version: 2, pools: [old], runs: [] }))
  expect(pools[0].scenario.staff).toEqual(old.staff)
  expect(changes(EXAMPLE, pools[0].scenario)).toEqual(['Staff cost: $100 an hour to $60 an hour', 'Staff hours, backfill: 8 to set up and 1 a month to 4 to set up and 2 a month'])
  expect(changes(EXAMPLE, { ...EXAMPLE, enough: .8 })).toEqual(['Lead with no new hardware at: 90% of the best gain to 80% of the best gain'])
  expect(() => complete({ ...EXAMPLE, staff: { hours: { backfill: [1] } } }, EXAMPLE)).toThrow('unusable')
})

test('an answer that rested on a guessed speedup is dropped from older saved work', () => {
  const old = { ...summarize(EXAMPLE_VIEW, 1), move: 'Speed up code 1.2x' }
  const code = { kind: 'optimize' as const, speedup: 1.2, share: 1, hours: 80, wage: 100 }
  const pool = (more: object) => ({ id: 'mine', summary: old, scenario: { ...EXAMPLE, options: [{ kind: 'keep' as const }, { ...code, ...more }] } })
  expect(dropGuess(pool({})).summary).toBeNull()
  expect(dropGuess(pool({ measured: [[12, 10]] })).summary).toBe(old)
  expect(dropGuess({ id: 'example', scenario: EXAMPLE, summary: old }).summary!.move).toBe('Rent cloud after 4 h')
})

test('every example gives one main answer on the home page, its first page and Which fix', () => {
  const files = import.meta.glob<{ scenario: Scenario; view: View; diagnosis?: Diagnosed }>('../src/generated/examples/*.json', { eager: true, import: 'default' })
  const shipped = [{ scenario: EXAMPLE, view: EXAMPLE_VIEW, diagnosis: undefined }, ...Object.values(files)]
  expect(shipped.length).toBe(10)
  const said = shipped.map(({ scenario, view, diagnosis }) => {
    const pool = { lead: diagnosis?.fixes?.costs?.lead ?? null, summary: summarize(view, scenario.v) }
    const main = mainAnswer(pool, view, scenario.v)!
    const start = (fixFirst(pool)?.name ?? headline(pool.summary)).replace('Rent cloud after 4 h', 'Rent cloud GPUs for jobs that have waited 4 hours')
    expect(main.startsWith(start)).toBe(true)
    return main
  })
  expect(said.some((x) => x.startsWith('Speed up'))).toBe(false)
  expect(said.filter((x) => x.startsWith('Stop idle jobs')).length).toBe(1)
})

test('an answer from an earlier version is not shown, and inputs stay', () => {
  const summary = summarize(EXAMPLE_VIEW, 1)
  const pool = { id: 'a', scenario: EXAMPLE, created: 1, updated: 2, summary, logName: 'jobs.csv', waiting: { before: [], won_back: .03, share: .5, slower: 1.5 } }
  const old = dropOld({ ...pool, engine: 'another.whl' })
  expect([old.summary, old.lead, old.old, headline(old.summary, old.old)]).toEqual([null, null, true, 'Open it to update this report'])
  expect([old.scenario, old.logName, old.waiting]).toEqual([pool.scenario, pool.logName, pool.waiting])
  expect(dropOld(pool).summary).toBeNull()                         // saved before versions were kept
  expect(dropOld({ ...pool, engine: ENGINE }).summary).toBe(summary)
  expect(record([run({ changes: [], note: '', engine: 'another.whl' } as Partial<Run>) as Run], run({ id: 'b', engine: ENGINE }))!.changes[0]).toContain('another version')
})

test('a report waits until the engine holds the open pool', () => {
  const engine = { status: 'ready' as const, running: false, invalid: '', valid: 3 }
  expect(canReport(engine)).toBe(true)
  expect(canReport({ ...engine, valid: 0 })).toBe(false)
  expect(canReport({ ...engine, running: true })).toBe(false)
})
