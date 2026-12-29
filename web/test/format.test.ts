import { expect, test } from 'vitest'
import example from '../src/generated/example.json'
import { assignColors, busy, complete, demandName, gridIndex, money, movedTo, readScenario, short, tooBusy } from '../src/format'
import type { View } from '../src/types'
import { EXAMPLE } from '../src/useEngine'

const view = example.view as unknown as View

test('colors stay with their option when another is removed', () => {
  const first = assignColors({}, view.options)
  expect(new Set(Object.values(first)).size).toBe(view.options.length - 1)
  const fewer = view.options.filter((o) => o.id !== 'Buy 1 GPU')
  const second = assignColors(first, fewer)
  for (const id of Object.keys(second)) expect(second[id]).toBe(first[id])
  expect(assignColors(second, [...fewer, { id: 'Buy 3 GPUs', kind: 'buy' }])['Buy 3 GPUs']).toBe(first['Buy 1 GPU'])
})

test('labels and numbers', () => {
  expect([money(1234.4), money(-880), money(-0.2)]).toEqual(['$1,234', '-$880', '$0'])
  expect(view.options.map((o) => short(o.id, o.kind))).toEqual(['Keep', 'Buy\u00a01', 'Buy\u00a02', 'Buy\u00a04', 'Rent 4\u00a0h', 'Rent 24\u00a0h', 'Code 1.2x'])
  expect([demandName(0), demandName(25), demandName(-20)]).toEqual(['same', '+25%', '-20%'])
  expect(view.v_grid[gridIndex(view, 1)]).toBe(1)
})

test('files that are not scenarios are explained', () => {
  expect(() => readScenario('{')).toThrow('not valid JSON')
  expect(() => readScenario('[]')).toThrow('schema_version')
  expect(readScenario(JSON.stringify(example.scenario)).name).toBe('Example lab')
})

test('another cutoff changes the words, not the levels at 100%', () => {
  expect([busy(0.899, 0.9), busy(0.95, 0.9), busy(0.996, 0.9), busy(0.949)]).toEqual(['under 90%', '95%', 'under 100%', 'under 95%'])
  expect(tooBusy({ level: 'tight', kind: 'keep', load: 0.92 }, 0.9)).toBe('Past your 90% cutoff')
  expect(tooBusy({ level: 'over', kind: 'keep', load: 1.1 }, 0.9)).toContain('exceeds capacity')
})

test('only the address the app has left says it moved', () => {
  const site = 'https://gpuggs.pages.dev/'
  expect(movedTo('shuchaykoti711.github.io', site)).toBe(site)
  for (const here of ['gpuggs.pages.dev', 'abc123.gpuggs.pages.dev', 'localhost', '127.0.0.1', '', 'gpu.example.edu']) expect(movedTo(here, site)).toBeNull()
  expect(movedTo('someone.github.io', 'https://someone.github.io/fork/')).toBeNull()
})

test('a committed rental is optional, checked, and named in short', () => {
  const deal = { kind: 'commit', gpus: 2, price_per_gpu_hour: 2, months: 12 }
  expect(EXAMPLE.options.some((o) => o.kind === 'commit')).toBe(false)
  expect(complete({ ...EXAMPLE, options: [deal] }, EXAMPLE).options).toEqual([deal])
  expect(() => complete({ ...EXAMPLE, options: [{ ...deal, months: undefined }] }, EXAMPLE)).toThrow('option')
  expect(short('Commit to 2 GPUs for 12 months', 'commit')).toBe('Commit\u00a02')
})
