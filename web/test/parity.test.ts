// The browser engine must give the same results as the Python that wrote parity.json.
import { readFileSync } from 'node:fs'
import { loadPyodide } from 'pyodide'
import { beforeAll, expect, test } from 'vitest'
import { diagnoseStep, openSession, step, type Session } from '../src/engine'

const file = (path: string) => readFileSync(new URL(path, import.meta.url))
const text = (path: string) => file(path).toString()
const parity = JSON.parse(text('./parity.json'))
let session: Session

beforeAll(async () => {
  const wheel = file('../src/generated/gpuggs.whl')
  session = openSession(await loadPyodide(), wheel.buffer.slice(wheel.byteOffset, wheel.byteOffset + wheel.length) as ArrayBuffer)
}, 60_000)

function finish(replicates: number, marginal: number | null) {
  session.begin(replicates, marginal)
  let count = 0
  while (step(session) !== null) count++
  return count
}

test('Pyodide matches Python exactly for the same scenario and seed', () => {
  expect(JSON.parse(session.set_scenario(JSON.stringify(parity.scenario))).error).toBeNull()
  expect(finish(2, 1)).toBeGreaterThan(10)
  const { simulations: _a, ...here } = JSON.parse(session.view())
  const { simulations: _b, ...there } = parity.view
  expect(here).toEqual(there)
}, 120_000)

test('a new value of an hour or price never simulates', () => {
  const changed = { ...parity.scenario, v: 3.7, cloud: { ...parity.scenario.cloud, price_per_gpu_hour: 9 } }
  session.set_scenario(JSON.stringify(changed))
  expect(finish(2, 1)).toBe(0)
  const view = JSON.parse(session.view())
  expect(view.simulations).toBe(0)
  expect(view.v_grid).toContain(3.7)
})

test('shipped example results need no simulation in the browser', () => {
  const example = JSON.parse(text('../src/generated/example.json'))
  session.set_scenario(JSON.stringify(example.scenario))
  session.restore(text('../src/generated/outcomes.json'))
  expect(finish(60, 1)).toBe(0)
  const { simulations: _a, ...view } = JSON.parse(session.view())
  const { simulations: _b, ...shipped } = example.view
  expect(view).toEqual(shipped)
})

test('a bad scenario is refused with the field name', () => {
  const bad = { ...parity.scenario, pool: { gpus: 0, policy: 'easy' } }
  expect(JSON.parse(session.set_scenario(JSON.stringify(bad))).error).toContain('pool.gpus')
})

test('tasks shared between two engines give the same results as one', async () => {
  const wheel = file('../src/generated/gpuggs.whl')
  const other = openSession(await loadPyodide(), wheel.buffer.slice(wheel.byteOffset, wheel.byteOffset + wheel.length) as ArrayBuffer)
  session.set_scenario(JSON.stringify({ ...parity.scenario, seed: 99 }))
  session.set_scenario(JSON.stringify(parity.scenario))       // forget what is stored
  other.set_scenario(JSON.stringify(parity.scenario))
  const kinds = []
  for (let tasks = JSON.parse(session.tasks(2, 1)); tasks.length; tasks = JSON.parse(session.tasks(2, 1))) {
    kinds.push(tasks[0][0])
    other.merge(session.responses())
    tasks.forEach((task: [string, number], i: number) => {
      const s = i % 2 ? other : session
      s.begin_task(...task, 1)
      while (step(s) !== null);
      if (s === other) session.merge(other.share(...task))
    })
  }
  expect(kinds).toEqual(['solve', 'replicate'])
  const { simulations: _a, ...here } = JSON.parse(session.view())
  const { simulations: _b, ...there } = parity.view
  expect(here).toEqual(there)
}, 120_000)

test('the browser gives the same diagnosis as Python', () => {
  const { scenario, diagnosis } = JSON.parse(text('../src/generated/examples/example-line.json'))
  expect(JSON.parse(session.read_log(text('../src/generated/examples/example-line.csv'))).error).toBeNull()
  expect(JSON.parse(session.diagnose(JSON.stringify(scenario.pool))).error).toBeNull()
  while (diagnoseStep(session) !== null);
  const here = JSON.parse(session.diagnosed())
  expect(here).toEqual(diagnosis)
  expect(session.why_report(JSON.stringify({ view: here, name: 'Lab', form: 'md' }))).toContain('Which fix would help most')
}, 120_000)
