import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { expect, test } from 'vitest'
import { How } from '../src/guide'

const page = (hash: string) => {
  Object.assign(globalThis, { location: { hash } })
  return renderToStaticMarkup(createElement(How))
}

test('each chapter opens from its address, and an unknown one opens the first', () => {
  const starts = { queue: 'Start with what you have', waiting: 'Split each wait in two', money: 'What if more people come?', model: 'Have you tested enough?', trust: 'Tested on real queues' }
  for (const [id, title] of Object.entries(starts)) expect(page(`#how/${id}`)).toContain(`<h2>${title}</h2>`)
  for (const hash of ['#how', '#how/nothing']) expect(page(hash)).toContain(starts.queue)
})

test('the pictures start on what the example gives', () => {
  expect(page('#how/waiting')).toContain('The answer stays: <b>more GPUs</b>')
  expect(page('#how/money')).toContain('<b>Rent after 4 h</b> gains the most, $1,471 a month')
  expect(page('#how/money')).toContain('One GPU costs <b>$1,117</b> a month')
  expect(page('#how/trust')).toContain('68% within 2x')
})
