import { expect, test } from 'vitest'
import { wrap } from '../src/picture'

test('text on the picture stays inside its box and loses no words', () => {
  const text = 'Split the work: 691 tasks to Gemma 4 31B on 8x H100 and 309 tasks to GLM 5.2 on 8x H200.'
  const lines = wrap(text, 30, (s) => s.length)
  expect(lines.every((x) => x.length <= 30)).toBe(true)
  expect(lines.join(' ')).toBe(text)
  expect(wrap('unbreakable', 3, (s) => s.length)).toEqual(['unbreakable'])
})
