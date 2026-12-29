import { readFileSync } from 'node:fs'
import { expect, test } from 'vitest'
import line from '../src/generated/examples/example-line.json'
import full from '../src/generated/examples/example-full.json'
import { readBackup, WAITING, waitingAsk, waitingKey, type Pool } from '../src/pools'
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
  expect(b.fixes!.answer).toContain('3 more GPUs would help most here')
  expect(b.fixes!.costs!.lead).toBeNull()
  expect([a.finished, b.finished, b.why.held.known]).toEqual([true, true, true])
})

test('a new setting or another log asks again, and a described pool has nothing to ask', () => {
  const ask = waitingAsk(pool())!
  expect(waitingAsk(pool({ waiting: { ...WAITING, slower: 1.5 } }))).not.toBe(ask)
  expect(waitingKey('one', ask)).not.toBe(waitingKey('two', ask))
  expect(waitingAsk(pool({ scenario: EXAMPLE }))).toBeNull()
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
