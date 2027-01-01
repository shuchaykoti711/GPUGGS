import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { expect, test } from 'vitest'
import { readFileSync } from 'node:fs'
import { Features, SHORT } from '../src/features'
import { entries, FILES, Research } from '../src/research'

test('every number drawn for a study is in its answer', () => {
  for (const x of entries(FILES)) for (const b of x.bars ?? []) {
    const numbers = b.text.match(/[\d,]+/g)!
    for (const y of numbers) expect(x.answer.match(/[\d,]*\d/g)).toContain(y)
    const [n, of] = numbers.map((y) => Number(y.replaceAll(',', '')))
    expect(b.part).toBeCloseTo(b.text.includes('%') ? n / 100 : of ? n / of : n, 3)
  }
})

test('the research page keeps every word of each study', () => {
  const page = renderToStaticMarkup(createElement(Research, { list: entries(FILES) })).replaceAll('&#x27;', "'")
  for (const x of entries(FILES)) for (const words of [x.question, x.method, ...x.limits, x.answer.slice(x.answer.indexOf('. ') + 1).trim()]) expect(page).toContain(words)
})

test('the home page shows every feature with the numbers of its example', () => {
  const page = renderToStaticMarkup(createElement(Features))
  for (const to of ['why', 'fix', 'compare', 'overview', 'watch']) expect(page).toMatch(new RegExp(`#pool/example[a-z-]*/${to}"`))
  for (const to of ['#pick/', '#models/', '#examples', '#research', '#how']) expect(page).toContain(`href="${to}`)
  expect(readFileSync('src/generated/examples/example-line.json', 'utf8')).toContain(`For ${SHORT}% of the waiting, too few GPUs were free`)
})
