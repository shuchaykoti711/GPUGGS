import { readFileSync } from 'node:fs'
import { expect, test } from 'vitest'
import { entries, FILES } from '../src/research'

const one = { title: 'A', date: '2026-01-01', question: 'q', answer: 'a', method: 'm', limits: ['l'], code: 'https://example.com' }

test('finished studies are complete and listed newest first', () => {
  expect(() => entries(FILES)).not.toThrow()
  expect(entries({ a: one, b: { ...one, title: 'B', date: '2026-02-01' } }).map((x) => x.title)).toEqual(['B', 'A'])
  expect(() => entries({ a: { ...one, answer: ' ' } })).toThrow('a has no answer')
  expect(() => entries({ a: { ...one, limits: [] } })).toThrow('a has no limits')
})

test('nothing links to the research page before the first study is finished', () => {
  const pages = ['App', 'home', 'how', 'examples', 'models', 'pool'].map((x) => readFileSync(new URL(`../src/${x}.tsx`, import.meta.url)).toString()).join('')
  if (!Object.keys(FILES).length) expect(pages).not.toContain('href="#research"')
})
