import { expect, test } from 'vitest'
import { frame, place } from '../src/watch'

// Job 0 runs from before the week, 1 waits behind it, 2 goes to the cloud, 3 starts after the week.
const pool = place({ id: 'x', gpus: 2, jobs: [
  [0, -5, -4, -4, 10, 2, 0], [1, 1, 10, 10, 12, 1, 0], [2, 2, 6, 7, 9, 1, 1], [3, 11, null, null, null, 2, 0],
] })
const at = (t: number) => { const f = frame(pool, t); return [f.bays.map((b) => b?.n ?? null), f.line.map((j) => j.n), f.cloud] }

test('each moment shows who runs, who waits and what is in the cloud', () => {
  expect(at(0)).toEqual([[0, 0], [], 0])
  expect(at(3)).toEqual([[0, 0], [1, 2], 0])
  expect(at(6.5)).toEqual([[0, 0], [1], 1])
  expect(at(10)).toEqual([[1, null], [], 0])
  expect(at(11)).toEqual([[1, null], [3], 0])
})

test('waiting adds up inside the week only', () => {
  expect(frame(pool, 0).waited).toBe(0)
  expect(frame(pool, 3).waited).toBe(3)
  expect(frame(pool, 20).waited).toBe(9 + 5 + 9)
})
