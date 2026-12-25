import { expect, test } from 'vitest'
import example from '../src/generated/example.json'
import { assignColors, demandName, gridIndex, money, readScenario, short } from '../src/format'
import type { View } from '../src/types'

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
