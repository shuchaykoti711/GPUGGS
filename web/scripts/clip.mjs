// Records the Traffic jam replay, today's pool beside backfill, as a 12 second 1280x720 MP4 in web/clips/ (not in Git).
//
//     npm run dev                    # in one terminal
//     node scripts/clip.mjs          # in another, or pass the address of another copy of the app
//
// Needs Google Chrome and a Mac: Chrome draws each frame and clip.swift turns them into a video with the system's encoder.
import { execFileSync, spawn } from 'node:child_process'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const site = process.argv[2] ?? 'http://localhost:5173/'
const chrome = process.env.CHROME ?? '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
const here = dirname(fileURLToPath(import.meta.url)), out = join(here, '../clips/traffic-jam.mp4')
const FPS = 30, FRAMES = 12 * FPS, HOLD = FPS      // the last second stands still
const LOOK = `
  .side, .bar.top, .tabs, .controls, .at, .lead, .watch > .note, .queue .more { display: none !important }
  .app { display: block !important } main { padding: 30px 56px 0 !important; max-width: none !important }
  .story { font-size: 21px; max-width: none !important; margin: 0 !important } .story small { font-size: 19px; color: var(--accent) }
  .watch { margin-top: 26px !important } .pair { gap: 64px !important; margin-top: 0 !important } .side-by-side h2 { font-size: 38px }
  .total { font-size: 20px } .total b { font-size: 46px !important } .now { font-size: 18px } .queue { font-size: 16px }
  #mark { position: fixed; left: 56px; right: 56px; bottom: 26px; display: flex; justify-content: space-between; font-size: 22px; font-weight: 600; background: var(--page); padding-top: 10px }
  #mark b { color: var(--accent) }`

const wait = (ms) => new Promise((done) => setTimeout(done, ms))
const work = mkdtempSync(join(tmpdir(), 'gpuggs-clip-')), port = 9222 + Math.floor(Math.random() * 20000)
const browser = spawn(chrome, ['--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${work}/profile`, '--hide-scrollbars', 'about:blank'], { stdio: 'ignore' })
try {
  let page
  for (let i = 0; i < 100 && !page; i++) {
    await wait(200)
    page = await fetch(`http://127.0.0.1:${port}/json`).then((r) => r.json()).then((all) => all.find((x) => x.type === 'page')).catch(() => null)
  }
  if (!page) throw new Error('Chrome did not start. Set CHROME to its path.')
  const socket = new WebSocket(page.webSocketDebuggerUrl), open = new Map()
  await new Promise((done) => { socket.onopen = done })
  let n = 0
  socket.onmessage = ({ data }) => { const m = JSON.parse(data); open.get(m.id)?.(m.result) }
  const send = (method, params = {}) => new Promise((done) => { open.set(++n, done); socket.send(JSON.stringify({ id: n, method, params })) })
  const run = async (code) => (await send('Runtime.evaluate', { expression: `(async () => { ${code} })()`, awaitPromise: true, returnByValue: true })).result?.value
  const until = async (test) => {
    for (let i = 0; i < 600; i++) { if (await run(`return !!(${test})`)) return; await wait(100) }
    throw new Error(`Gave up waiting for ${test}. Is the app running at ${site}?`)
  }
  await send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 720, deviceScaleFactor: 1, mobile: false })
  await send('Page.navigate', { url: site })
  await until(`document.querySelector('a[href="#pool/example-jam"]')`)
  await run(`location.hash = '#pool/example-jam/watch'`)
  await until(`document.querySelectorAll('.side-by-side').length === 2`)
  // Pause, then move the app's own slider. Any step, so half hours show too.
  await run(`
    document.head.append(Object.assign(document.createElement('style'), { textContent: ${JSON.stringify(LOOK)} }))
    const mark = document.body.appendChild(Object.assign(document.createElement('div'), { id: 'mark' }))
    mark.append(document.createElement('span'), Object.assign(document.createElement('b'), { textContent: 'gpuggs.pages.dev' }))
    const pause = [...document.querySelectorAll('.controls button')].find((x) => x.textContent === 'Pause'); pause?.click()
    document.querySelector('.controls input').step = 'any'; await document.fonts.ready`)
  for (let i = 0; i < FRAMES; i++) {
    await run(`
      const bar = document.querySelector('.controls input'), t = ${Math.min(1, i / (FRAMES - HOLD))} * bar.max
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(bar, t)
      bar.dispatchEvent(new Event('input', { bubbles: true }))
      await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))
      document.querySelector('#mark span').textContent = document.querySelector('.controls output').textContent.split(',')[0] + ' of 7, simulated'`)
    const { data } = await send('Page.captureScreenshot', { format: 'png' })
    writeFileSync(join(work, `${String(i).padStart(4, '0')}.png`), Buffer.from(data, 'base64'))
  }
  mkdirSync(dirname(out), { recursive: true })
  execFileSync('swift', [join(here, 'clip.swift'), work, out, String(FPS)], { stdio: 'inherit' })
  console.log(out)
} finally {
  browser.kill()
  await wait(500)
  rmSync(work, { recursive: true, force: true, maxRetries: 5 })
}
