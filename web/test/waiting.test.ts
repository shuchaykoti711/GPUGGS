import { readFileSync } from 'node:fs'
import { expect, test } from 'vitest'
import line from '../src/generated/examples/example-line.json'
import full from '../src/generated/examples/example-full.json'
import { dayOf } from '../src/format'
import { chosenPart } from '../src/importer'
import { current, readBackup, slowerHelp, typedSlower, WAITING, waitingAsk, waitingKey, withSlower, type Pool, type Waiting } from '../src/pools'
import { EXAMPLE } from '../src/useEngine'
import { hasStarts } from '../src/waiting'
import type { Diagnosed } from '../src/types'

const pool = (over: Partial<Pool> = {}): Pool =>
  ({ id: 'a', scenario: { ...EXAMPLE, workload: { kind: 'import' } }, created: 1, updated: 1, summary: null, logName: 'jobs.csv', ...over })
const backup = (p: unknown) => JSON.stringify({ format: 'gpuggs-backup', version: 2, pools: [p], runs: [] })

test('the two example logs tell opposite stories', () => {
  const [a, b] = [line, full].map((x) => x.diagnosis as unknown as Diagnosed)
  expect(a.why.free_share).toBeGreaterThan(.5)
  expect(a.why.next).toContain('Buying may not fix this')
  expect(a.fixes!.costs!.lead!.id).toBe('backfill')
  expect(b.why.free_share).toBeLessThan(.1)
  expect(b.fixes!.rows[0].gpus).toBe(true)
  expect(b.fixes!.answer).toContain('3 more GPUs would help most of the fixes tried here, and no larger number was tried')
  expect(b.fixes!.costs!.scope).toContain('tried at most 3 more GPUs')
  expect(full.view.scope).toContain('tried buying 2, 4 and 8 more')
  expect(b.fixes!.costs!.lead).toBeNull()
  expect([a.finished, b.finished, b.why.held.known]).toEqual([true, true, true])
})

test('a new setting or another log asks again, and a described pool has nothing to ask', () => {
  const ask = waitingAsk(pool())!
  expect(waitingAsk(pool({ waiting: { ...WAITING, slower: 1.5 } }))).not.toBe(ask)
  expect(waitingKey('one', ask)).not.toBe(waitingKey('two', ask))
  expect(waitingAsk(pool({ scenario: EXAMPLE }))).toBeNull()
})

test('a typed slowdown is told from the default, and a saved 1.2 is the default', () => {
  const sent = (waiting?: Partial<Waiting>) => JSON.parse(waitingAsk(pool(waiting ? { waiting: { ...WAITING, ...waiting } } : {}))!)
  expect([sent().slower, sent({}).slower, sent({ slower: 1.2 }).slower]).toEqual([null, null, null])
  expect([sent({ slower: 1.5 }).slower, sent({ slower: 1.2, slower_typed: true }).slower]).toEqual([1.5, 1.2])
  expect(sent({ slower: 1.2, slower_typed: true })).not.toHaveProperty('slower_typed')
  const kept = (waiting: Waiting) => readBackup(backup(pool({ waiting }))).pools[0].waiting!
  expect(kept({ ...WAITING, slower: 1.2, slower_typed: true })).toEqual({ ...WAITING, slower: 1.2, slower_typed: true })
  const old = { before: [], won_back: .03, share: .5, slower: 1.2 }       // as older builds wrote it
  expect([typedSlower(kept(old)), typedSlower(kept({ ...old, slower: 1.7 }))]).toEqual([null, 1.7])
})

test('the tabs need a log with start times', () => {
  const log = (peak_gpus: number | null) => ({ log: { error: null, partitions: [{ peak_gpus }] } }) as never
  expect([hasStarts(log(4)), hasStarts(log(null))]).toEqual([true, false])
})

test('settings survive a backup and broken ones are refused', () => {
  const waiting = { before: [['2026-05-10', 56]] as [string, number][], won_back: .05, share: .25, slower: 1.5 }
  expect(readBackup(backup(pool({ waiting }))).pools[0].waiting).toEqual(waiting)
  expect(readBackup(backup(pool())).pools[0]).not.toHaveProperty('waiting')
  for (const bad of [{ ...waiting, slower: 9 }, { ...waiting, before: [['soon', 4]] }, { ...waiting, before: 1 }, { ...waiting, share: '1' }])
    expect(() => readBackup(backup({ ...pool(), waiting: bad }))).toThrow('damaged')
})

test('no page names a user', () => {
  expect(readFileSync(new URL('../src/waiting.tsx', import.meta.url)).toString()).not.toMatch(/\buser(s|_)?\b(?! names)/)
})

test('a diagnosis counts only for the engine it came from', () => {
  const view = line.diagnosis as unknown as Diagnosed
  expect(current({ id: 'a', key: waitingKey('h', waitingAsk(pool())!), view })).toBe(true)
  expect(current({ id: 'a', key: 'old.whl|h|{}', view })).toBe(false)
})

test('guess ranges, a GPU type and slices are kept in a backup and part of the question', () => {
  const p = pool({ scenario: { ...EXAMPLE, workload: { kind: 'import', gpu_type: 'a100', no_slices: true } }, waiting: { ...WAITING, share_range: [.2, .4], idle_range: [.02, .02] } })
  expect(readBackup(backup(p)).pools[0]).toEqual(p)
  expect(JSON.parse(waitingAsk(p)!)).toMatchObject({ gpu_type: 'a100', no_slices: true, share_range: [.2, .4] })
  expect(() => readBackup(backup({ ...p, waiting: { ...p.waiting, share_range: [.4, .2] } }))).toThrow('damaged')
})

test('the pool size is suggested once everything is picked', () => {
  const part = { name: 'gpu', jobs: 3, gpu_hours: 9, peak_gpus: 32, types: [{ name: 'a100', jobs: 2, peak_gpus: 20 }, { name: 'v100', jobs: 1, peak_gpus: 12 }], slices: [{ name: '1g.10gb', jobs: 5 }] }
  const info = { error: null, hash: '', format: 'slurm', rows_read: 3, partitions: [part] }
  expect(chosenPart(info, { kind: 'import', no_slices: true }).peak).toBeNull()
  expect(chosenPart(info, { kind: 'import', gpu_type: 'a100' }).done).toBe(false)
  expect(chosenPart(info, { kind: 'import', gpu_type: 'v100', no_slices: true }).peak).toBe(12)
  expect(chosenPart(info, { kind: 'import', gpu_type: 'all', no_slices: true }).peak).toBe(32)
})

test('the shipped examples say whether their answer holds up', () => {
  const of = (x: unknown) => (x as { diagnosis: Diagnosed }).diagnosis.fixes!
  expect(of(line).costs!.holds!.line).toBe('This answer holds up at every guess we tried.')
  expect(of(full).costs!.holds).not.toBeUndefined()
  expect([of(line).tried, of(full).tried]).toEqual([true, true])
  expect(of(line).could.find((x) => x.id === 'share')!.ends.every((e) => e.range!.includes('depending on how much sharing slows jobs'))).toBe(true)
})

test('the empty slowdown box says what empty means, and clearing a number goes back to that', () => {
  expect(slowerHelp(WAITING)).toContain('Empty tries 1.2x, 1.5x and 1.7x.')
  for (const x of [1.2, 1.5]) {
    const typed = withSlower(WAITING, x), cleared = withSlower(typed, null)
    expect([typedSlower(typed), typedSlower(cleared)]).toEqual([x, null])
    expect(slowerHelp(typed)).toContain('Only this number is used.')
    expect([slowerHelp(cleared), waitingAsk(pool({ waiting: cleared }))]).toEqual([slowerHelp(WAITING), waitingAsk(pool())])
  }
})

test('the page passes the day of this computer', () => {
  expect(dayOf(new Date(2026, 0, 5, 23, 59))).toBe('2026-01-05')
})
