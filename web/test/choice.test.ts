import { readFileSync } from 'node:fs'
import { loadPyodide } from 'pyodide'
import { beforeAll, expect, test } from 'vitest'
import { apiModel, blank, EXAMPLES, fromFile, fromLink, isPublished, PAPER, PAPER_RESULT, sourceOf, START, toFile, toLink, type ChoiceInputs, type ChoiceResult, type Imported } from '../src/choice'
import { openSession, type Session } from '../src/engine'
import { blend } from '../src/models'

const file = (path: string) => readFileSync(new URL(path, import.meta.url))
let session: Session
beforeAll(async () => {
  const wheel = file('../src/generated/gpuggs.whl')
  session = openSession(await loadPyodide(), wheel.buffer.slice(wheel.byteOffset, wheel.byteOffset + wheel.length) as ArrayBuffer)
}, 60_000)
const choose = (inputs: ChoiceInputs) => JSON.parse(session.choose(JSON.stringify(inputs))) as { error: string | null; result: ChoiceResult }
const atEnergy = (energy: number, raise = PAPER.raise) => choose({ ...PAPER, raise, limits: { ...PAPER.limits, energy } }).result

test('the example shown before the engine loads is what the engine gives', () => {
  expect(choose(PAPER)).toEqual({ error: null, result: PAPER_RESULT })
})

test('the check values hold in the browser engine', () => {
  const { models } = PAPER_RESULT
  expect(models.map((m) => m.per.task.toFixed(2))).toEqual(['72.27', '63.69', '40.52', '37.75', '34.76'])
  const published = [168.1, 123.4, 417.5, 275.7, 336.0]
  models.forEach((m, i) => expect(Math.abs(m.per.mj! / published[i] - 1)).toBeLessThan(0.01))
  expect(models.map((m) => m.never)).toEqual([false, true, false, true, true])
  for (const [energy, glm, gemma, total] of [[50, 0, 515.5, 20887], [97, 0, 1000, 40520], [200, 309.3, 690.7, 50341], [430, 1000, 0, 72270]]) {
    const got = atEnergy(energy)
    expect([got.models[0].tasks, got.models[2].tasks].map((x) => Number(x.toFixed(1)))).toEqual([glm, gemma])
    expect(Math.round(got.total)).toBe(total)
  }
  const got = atEnergy(200, { ...PAPER.raise, energy: 1 })
  expect(got.whole.counts).toEqual([309, 0, 691, 0, 0])
  expect(got.whole.worth).toBeCloseTo(50330.75, 6)
  expect(got.limits[1].worth).toBeCloseTo(95.35, 2)
  expect(got.limits[1].gain).toBeCloseTo(95.25, 6)
  expect(PAPER_RESULT.changes.find((c) => c.key === 'boost:2')!.above!.at).toBeCloseTo(1.78, 2)
})

test('real ipw files import in the browser engine', () => {
  const files = ['run', 'bench', 'run-cloud', 'profile'].map((name) => ({ name, text: file(`../../tests/ipw/${name}.json`).toString() }))
  const got = JSON.parse(session.summaries(JSON.stringify(files))) as Imported
  expect(got.models.map((m) => [m.row.name, m.row.energy_kj])).toEqual([['small-model', 33], ['bench-model', 40], ['cloud-model', null]])
  expect(got.problems[0].message).toContain('ipw profile')
})

test('a link carries every input', () => {
  const mine = { ...PAPER, review: 2.5, models: [{ ...blank(), name: 'Größe 模型', machine: '8x H100', success: 0.5 }] }
  expect(toLink(mine)).toMatch(/^[\w-]+$/)
  expect(fromLink(toLink(mine))).toEqual(mine)
  expect(fromLink(toLink(PAPER))).toBe(PAPER)
  expect(fromLink(toLink({ ...PAPER, review: 1 })).models).toBe(PAPER.models)      // so its source stays on the page
})

test('damaged links are refused', () => {
  const broken = (change: object) => () => fromLink(toLink({ ...PAPER, ...change } as ChoiceInputs))
  expect(() => fromLink('%%%')).toThrow()
  expect(() => fromLink(toLink(PAPER).slice(0, 40))).toThrow()
  for (const change of [{ models: null }, { models: [1] }, { models: [{ name: 1 }] }, { limits: null }, { wage: '50' }, { schema_version: 2 }, { models: Array(7).fill(PAPER.models[0]) }]) {
    expect(broken(change)).toThrow()
  }
})

test('rows and map colors', () => {
  expect([isPublished(PAPER.models[0]), isPublished(blank())]).toEqual([true, false])
  expect(blend([[0, 1]])).toBe('var(--series-1)')
  expect(blend([[0, 0.25], [2, 0.75]])).toBe('color-mix(in oklab, var(--series-3) 75.0%, var(--series-1))')
  expect(blend([[2, 0.5]])).toBe('color-mix(in oklab, var(--series-3) 50.0%, var(--bay))')
  expect(blend([])).toBe('var(--bay)')
})

test('an exported comparison comes back the same, and other files are refused', () => {
  const mine = { ...PAPER, limits: { ...PAPER.limits, budget: 500 }, models: [{ ...blank(), name: 'Mine', cost: 1, success: 0.5, from: 'measured' as const }] }
  expect(fromFile(toFile(mine))).toEqual(mine)
  expect(fromFile(toFile(PAPER))).toBe(PAPER)
  expect(fromFile(JSON.stringify({ format: 'gpuggs-backup', version: 2, pools: [], runs: [], models: mine }))).toEqual(mine)
  expect(() => fromFile('{')).toThrow('not valid JSON')
  expect(() => fromFile('{"schema_version":1}')).toThrow('not a G-PUGGs model comparison')
  expect(() => fromFile('{"format":"gpuggs-models","version":2}')).toThrow('newer version')
  expect(() => fromFile('{"format":"gpuggs-backup","version":1}')).toThrow('no model comparison')
  expect(() => fromFile('{"format":"gpuggs-models","version":1,"inputs":{"models":[]}}')).toThrow('damaged')
})

test('every row says where its numbers come from', () => {
  const row = PAPER.models[0]
  expect([row, { ...row, cost: 1, range: null }, { ...blank(), from: 'measured' as const }, { ...blank(), from: 'edited' as const }].map(sourceOf))
    .toEqual(['Published', 'You entered', 'Measured', 'Measured, with your edits'])
})

test('the page opens on the 200 MJ example and keeps the 500 MJ one', () => {
  expect([START.limits.tasks, START.limits.energy, START.models]).toEqual([1000, 200, PAPER.models])
  expect(EXAMPLES.find((x) => x.id === 'paper')!.inputs).toBe(PAPER)
  expect(PAPER.limits.energy).toBe(500)
  for (const x of EXAMPLES) expect(choose(x.inputs)).toEqual({ error: null, result: x.result })
})

test('an API model needs a name, a price and a success rate, and its energy stays unknown', () => {
  const api = apiModel()
  expect([api.energy_kj, api.seconds, api.cost, api.success]).toEqual([null, null, null, null])
  const { error, result } = choose({ ...START, models: [...PAPER.models, { ...api, name: 'Mine', cost: 0.5, success: 0.6 }] })
  expect(error).toBeNull()
  expect(result.models[5].energy_kj).toBeNull()
  expect(result.off.energy).toContain('Mine')
})
