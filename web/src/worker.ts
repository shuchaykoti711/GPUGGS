import { openSession, step, type Session } from './engine'
import type { FromWorker, ToWorker } from './types'

const post = (message: FromWorker) => self.postMessage(message)
const BATCH = 10
const MAX_BYTES = 200e6   // the engine has the same limit in characters
let session: Session | null = null
let current = 0

/** Let waiting messages in. A newer scenario then replaces the running one. */
const breathe = () => new Promise<void>((resolve) => {
  const channel = new MessageChannel()
  channel.port1.onmessage = () => { channel.port1.close(); resolve() }
  channel.port2.postMessage(0)
})

async function bytes(url: string) {
  const got = await fetch(url)
  if (!got.ok) throw new Error(`${url} returned ${got.status}`)
  return got.arrayBuffer()
}

const LIMIT = 90_000
const tooLong = () => new Promise<never>((_, reject) =>
  setTimeout(() => reject(new Error('it took more than 90 seconds')), LIMIT))

/** Pyodide can wait forever for a missing file, so look for it first. */
async function present(url: string) {
  const got = await fetch(url, { method: 'HEAD' })
  if (!got.ok || got.headers.get('content-type')?.includes('text/html')) throw new Error(`${url} is missing`)
}

async function init(m: Extract<ToWorker, { type: 'init' }>) {
  await present(`${m.base}pyodide/pyodide.asm.wasm`)
  const { loadPyodide } = await import(/* @vite-ignore */ `${m.base}pyodide/pyodide.mjs`)
  const [py, wheel, outcomes] = await Promise.all([
    loadPyodide({ indexURL: `${m.base}pyodide/` }), bytes(m.wheel), bytes(m.outcomes)])
  session = openSession(py, wheel)
  session.set_scenario(m.example)
  session.restore(new TextDecoder().decode(outcomes))
}

async function run(m: Extract<ToWorker, { type: 'scenario' }>) {
  const s = session!
  const checked = JSON.parse(s.set_scenario(m.scenario)) as { error: string | null; replicates: number }
  if (checked.error) return post({ type: 'invalid', id: m.id, message: checked.error })
  const show = () => post({ type: 'view', id: m.id, view: JSON.parse(s.view()) })
  show()   // results already simulated, priced again
  const batches = Math.ceil(checked.replicates / BATCH)
  let fresh = false
  for (let b = 0; b < batches; b++) {
    s.begin(Math.min((b + 1) * BATCH, checked.replicates), m.marginal)
    let since = performance.now()
    for (let done = step(s); done !== null; done = step(s)) {
      fresh = true
      if (performance.now() - since < 60) continue
      post({ type: 'progress', id: m.id, fraction: (b + done) / batches, running: true })
      await breathe()
      if (current !== m.id) return
      since = performance.now()
    }
    if (fresh) show()
    fresh = false
  }
  post({ type: 'progress', id: m.id, fraction: 1, running: false })
}

let ready: Promise<void> = Promise.resolve()
self.onmessage = async ({ data }: MessageEvent<ToWorker>) => {
  if (data.type === 'init') {
    ready = Promise.race([init(data), tooLong()])
    try {
      await ready
      post({ type: 'ready' })
    } catch (error) {
      post({ type: 'failed', message: error instanceof Error ? error.message : String(error) })
    }
    return
  }
  if (data.type === 'report') {
    if (session) post({ type: 'report', format: data.format, text: session.report(data.format) })
    return
  }
  if (data.type === 'log') {
    current = -1   // stop the running simulation
    try {
      await ready
      if (data.file.size > MAX_BYTES) throw new Error(`The file is over the limit of ${MAX_BYTES / 1e6} MB. Export a shorter period.`)
      post({ type: 'log', info: JSON.parse(session!.read_log(await data.file.text())) })
    } catch (error) {
      post({ type: 'log', info: { error: error instanceof Error ? error.message : String(error) } })
    }
    return
  }
  current = data.id
  try {
    await ready
    if (current === data.id) await run(data)
  } catch (error) {
    post({ type: 'invalid', id: data.id, message: `The engine stopped: ${error instanceof Error ? error.message.trim().split('\n').at(-1) : error}` })
  }
}
