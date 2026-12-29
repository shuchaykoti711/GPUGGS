import { readFileSync } from 'node:fs'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { expect, test } from 'vitest'
import { First } from '../src/first'

const read = (path: string) => readFileSync(new URL(path, import.meta.url))
const site = /^VITE_SITE_URL=(.+)$/m.exec(read('../.env').toString())![1]
const page = read('../index.html').toString().replaceAll('%VITE_SITE_URL%', site)
const meta = (name: string) => new RegExp(`<meta (?:name|property)="${name}" content="([^"]+)"`).exec(page)?.[1]

test('a shared link shows the right title, text, picture and address', () => {
  expect(site).toMatch(/^https:\/\/\S+\/$/)
  expect(/<link rel="canonical" href="([^"]+)"/.exec(page)![1]).toBe(site)
  expect(meta('og:url')).toBe(site)
  expect([meta('og:image'), meta('twitter:image')]).toEqual([`${site}preview.png`, `${site}preview.png`])
  expect(meta('twitter:card')).toBe('summary_large_image')
  expect(meta('og:title')).toBe('G-PUGGs: find the cheapest way to shorten your GPU queue')
  expect([meta('twitter:title'), meta('twitter:description')]).toEqual([meta('og:title'), meta('og:description')])
  expect(meta('description')).toBe(meta('og:description'))
})

test('the preview picture is the size the page says', () => {
  const png = read('../public/preview.png')
  expect(png.subarray(1, 4).toString()).toBe('PNG')
  expect([png.readUInt32BE(16), png.readUInt32BE(20)].map(String)).toEqual([meta('og:image:width'), meta('og:image:height')])
})

test('the opening words are ready to go into the HTML, and only one page of the app shows at a time', () => {
  const first = renderToStaticMarkup(createElement(First))
  for (const words of ['<h1>Find the cheapest way to shorten your GPU queue.</h1>', 'See why jobs are waiting', 'Open an example report</button>']) expect(first).toContain(words)
  expect(page).toContain('<div id="first"><!--first--></div>')
  expect(page).toContain('<div id="root" hidden></div>')
})
