import { readFileSync } from 'node:fs'
import { loadPyodide } from 'pyodide'
import { beforeAll, expect, test } from 'vitest'
import { openSession, type Session } from '../src/engine'
import { CASES, checkedPick, FIRST_PICK, madeUp, pickLink, PICKS, readPick, SAMPLE_CSV, untested, type PickInputs, type PickResult, type ReadResults } from '../src/pick'

let session: Session
beforeAll(async () => {
  const wheel = readFileSync(new URL('../src/generated/gpuggs.whl', import.meta.url))
  session = openSession(await loadPyodide(), wheel.buffer.slice(wheel.byteOffset, wheel.byteOffset + wheel.length) as ArrayBuffer)
}, 60_000)
const ask = (x: PickInputs) => JSON.parse(session.pick(JSON.stringify(x))) as { error: string | null; result: PickResult }

test('the worked cases shown before the engine loads are what it gives', () => {
  for (const x of PICKS) expect(ask(x.inputs)).toEqual({ error: null, result: x.result })
  expect(PICKS.map((x) => [x.result.counts, x.result.undone, x.result.state, Math.round(x.result.at_risk), x.result.more]))
    .toEqual([[[0, 2400], 600, 'enough', 0, null], [[600, 400], 0, 'more', 84, 88], [[500, 0], 0, 'more', 70, 88]])
  expect(PICKS[0].inputs).toBe(FIRST_PICK)
})

test('four models with every limit answer quickly in the browser engine', () => {
  const row = (name: string, right: number, seconds: number, price: number, watts: number) => ({ name, right, tested: 60, seconds, price, watts })
  const since = performance.now()
  const got = ask({ ...FIRST_PICK, budget: 20, energy: 2, models: [row('A', 50, 31, .01, 200), row('B', 45, 17, .004, 150), row('C', 40, 7, .002, 90), row('D', 52, 53, .02, 300)] })
  expect(got.error).toBeNull()
  expect(performance.now() - since).toBeLessThan(5000)
})

test('the filled sample gives the example scores', () => {
  const { error, read } = JSON.parse(session.results(JSON.stringify([{ name: 'a.csv', text: SAMPLE_CSV }]))) as { error: string | null; read: ReadResults }
  expect(error).toBeNull()
  expect(read).toEqual({ models: FIRST_PICK.models, different: false, matched: [5, 2], notes: [] })
  expect(ask({ ...FIRST_PICK, matched: read.matched }).result.gap!.p).toBeCloseTo(0.453, 3)
})

test('a link carries every number and nothing else', () => {
  const mine: PickInputs = { ...FIRST_PICK, judged: true, matched: [5, 2], models: [{ ...untested(), name: 'Größe 模型', right: 3 }, untested()] }
  expect(pickLink(mine)).toMatch(/^[\w-]+$/)
  expect(readPick(pickLink(mine))).toEqual(mine)
  expect(checkedPick({ ...mine, prompts: ['secret'] })).toEqual(mine)
  expect(madeUp(mine)).toBe(false)
  expect(madeUp({ ...FIRST_PICK, tasks: 7 })).toBe(true)
})

test('damaged links are refused', () => {
  expect(() => readPick('%%%')).toThrow()
  for (const bad of [{ models: null }, { models: [untested()] }, { models: Array(5).fill(untested()) }, { models: [1, 2] }, { tasks: '5' }, { judged: 1 }, { matched: [1] }, { schema_version: 2 }]) {
    expect(() => readPick(pickLink({ ...FIRST_PICK, ...bad } as unknown as PickInputs))).toThrow()
  }
})

test('a link made before local costs existed still opens, and the real questions carry a cost', () => {
  const { kwh, ...old } = FIRST_PICK
  expect(kwh).toBeNull()
  expect(readPick(pickLink(old as PickInputs))).toEqual(FIRST_PICK)
  for (const x of CASES) {
    expect(ask(x.inputs)).toEqual({ error: null, result: x.result })
    expect(madeUp(x.inputs)).toBe(true)
    expect(x.result.costs!.rows.every((r) => r.per_1000! > 0)).toBe(true)
  }
})
