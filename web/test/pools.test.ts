import { expect, test } from 'vitest'
import { complete, when } from '../src/format'
import { changes, headline, readBackup, record, summarize, type Run } from '../src/pools'
import { EXAMPLE, EXAMPLE_VIEW } from '../src/useEngine'

const run = (over: Partial<Run> = {}) =>
  ({ id: 'a', pool: 'p', at: 1, scenario: EXAMPLE, summary: summarize(EXAMPLE_VIEW, 1), logName: null, ...over })

test('a summary matches the results it came from', () => {
  const s = summarize(EXAMPLE_VIEW, 1)
  const today = EXAMPLE_VIEW.scenarios.find((d) => d.multiplier === 1)!
  const best = today.options.find((o) => o.id === today.cells[EXAMPLE_VIEW.v_grid.indexOf(1)].best)!
  expect([s.net, s.cash, s.wait, s.waitNow]).toEqual([best.by_v[EXAMPLE_VIEW.v_grid.indexOf(1)].net, best.cash, best.wait_h, today.options[0].wait_h])
  expect(headline(s)).toBe('Speed up code 1.2x')
  expect(headline(null)).toBe('Not run yet')
})

test('changes are listed in words, and a new name is not one', () => {
  const next = { ...EXAMPLE, name: 'Other', pool: { ...EXAMPLE.pool, gpus: 16 }, cloud: { ...EXAMPLE.cloud, price_per_gpu_hour: 2 } }
  expect(changes(EXAMPLE, next)).toEqual(['GPUs: 8 to 16', 'Cloud price: $2.73 to $2'])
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
  expect(readBackup(text).pools[0]).toEqual(pool)
})

test('dates read naturally', () => {
  const now = new Date(2026, 11, 28, 15, 0).getTime()
  expect([when(new Date(2026, 11, 28, 9, 5).getTime(), now), when(new Date(2026, 11, 27, 9, 5).getTime(), now), when(new Date(2025, 2, 3).getTime(), now)]).toEqual(['09:05', 'Yesterday', '3 Mar 2025'])
})
