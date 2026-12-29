import { Crew } from './crew'
import { breathe, diagnoseStep, drain, loadSession, type Session } from './engine'
import type { Diagnosis, FromWorker, LogInfo, Question, Task, ToWorker } from './types'

const post = (message: FromWorker) => self.postMessage(message)
const ROUGH = 2     // simulated years behind the first, rough result
const BATCH = 10
const MAX_BYTES = 200e6   // the engine has the same limit in characters
let session: Session | null = null
let crew: Crew | undefined
let current = 0
let lastLog = 0
let lastWhy = 0
const latest: Partial<Record<Question, number>> = {}

const LIMIT = 90_000
const tooLong = () => new Promise<never>((_, reject) =>
  setTimeout(() => reject(new Error('it took more than 90 seconds')), LIMIT))

async function init(m: Extract<ToWorker, { type: 'init' }>) {
  const [loaded, outcomes] = await Promise.all([loadSession(m.base, m.wheel), fetch(m.outcomes)])
  if (!outcomes.ok) throw new Error(`${m.outcomes} returned ${outcomes.status}`)
  loaded.set_scenario(m.example)
  loaded.restore(await outcomes.text())
  session = loaded
  crew = new Crew(m.base, m.wheel)
}

async function run(m: Extract<ToWorker, { type: 'scenario' }>) {
  const s = session!
  const wanted = () => current === m.id
  if (m.saved && !(JSON.parse(s.set_scenario(m.saved.scenario)) as { error: string | null }).error) s.merge(m.saved.results)
  const checked = JSON.parse(s.set_scenario(m.scenario)) as { error: string | null; replicates: number }
  if (checked.error) return post({ type: 'invalid', id: m.id, message: checked.error })
  const show = () => post({ type: 'view', id: m.id, view: JSON.parse(s.view()) })
  const tasks = (replicates: number) => JSON.parse(s.tasks(replicates, m.marginal)) as Task[]
  show()   // results already simulated, priced again
  let helped = false

  /** Do the tasks together with the helpers. from and to are shares of the whole run. */
  async function share(queue: Task[], from: number, to: number) {
    const total = queue.length
    const progress = (done: number) =>
      post({ type: 'progress', id: m.id, fraction: from + (to - from) * done / total, running: true })
    if (!helped) crew!.prepare(m.id, m.scenario)
    helped = true
    if (queue[0][0] === 'replicate') crew!.merge(m.id, s.responses())
    let done = 0
    const helpers = crew!.work(m.id, queue, m.marginal, wanted, (results) => { s.merge(results); progress(++done) })
    for (let waited = false; queue.length || !waited;) {
      if (queue.length) {
        s.begin_task(...queue.shift()!, m.marginal)
        if (!await drain(s, wanted, (f) => progress(done + f))) return
        done += 1
      } else {
        await Promise.all(helpers)   // a helper that failed put its task back
        if (!wanted()) return
        waited = true
      }
    }
  }

  let todo = tasks(BATCH), start = 0
  if (todo[0]?.[0] === 'solve') {
    start = .5
    await share(todo, 0, start)
    if (!wanted()) return
    show()
  }
  const all = checked.replicates, share_of = (n: number) => start + (1 - start) * n / all
  let before = 0
  for (const n of [ROUGH, ...Array.from({ length: Math.ceil(all / BATCH) }, (_, i) => (i + 1) * BATCH)].map((x) => Math.min(x, all))) {
    todo = tasks(n)
    if (todo.length) await share(todo, share_of(before), share_of(n))
    if (!wanted()) return
    before = n
    show()
    if (n >= BATCH && n < all) post({ type: 'done', id: m.id, results: s.finished(), final: false })   // so leaving now loses nothing
  }
  post({ type: 'progress', id: m.id, fraction: 1, running: false })
  post({ type: 'done', id: m.id, results: s.finished(), final: true })
}

/** Why jobs waited comes at once. The fixes follow one replay at a time, beside the simulation. */
async function diagnose({ id, ask }: Extract<ToWorker, { type: 'diagnose' }>) {
  const s = session!
  const show = (text: string, fraction: number, done: boolean) => post({ type: 'diagnosis', id, view: JSON.parse(text) as Diagnosis, fraction, done })
  const first = s.diagnose(ask)
  if ((JSON.parse(first) as Diagnosis).error) return show(first, 1, true)
  show(first, 0, false)
  let since = performance.now(), drawn = since
  for (let done = diagnoseStep(s); done !== null; done = diagnoseStep(s)) {
    if (performance.now() - since < 60) continue
    await breathe()
    if (lastWhy !== id) return
    since = performance.now()
    if (since - drawn > 700) { show(s.diagnosed(), done, false); drawn = performance.now() }
  }
  show(s.diagnosed(), 1, true)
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
    if (session) post({ type: 'report', format: data.format, text: session.report(data.format, data.first) })
    return
  }
  if (data.type === 'ask') {
    const { id, what, text } = data
    latest[what] = id
    await ready.catch(() => {})
    await breathe()      // a slider sends many, and only the newest is worth working out
    post({ type: 'reply', id, text: !session || ((what === 'choose' || what === 'pick') && latest[what] !== id) ? null : session[what](text) })
    return
  }
  if (data.type === 'replay') {
    if (session && current === data.id) post({ type: 'replay', id: data.id, text: session.replay(JSON.stringify(data.options)) })
    return
  }
  if (data.type === 'diagnose') {
    lastWhy = data.id
    try {
      await ready
      if (lastWhy === data.id) await diagnose(data)
    } catch (error) {
      post({ type: 'diagnosis', id: data.id, view: { error: `The engine stopped: ${error instanceof Error ? error.message.trim().split('\n').at(-1) : error}` }, fraction: 1, done: true })
    }
    return
  }
  if (data.type === 'close') {
    current = lastLog = lastWhy = -1
    await ready.catch(() => {})
    crew?.stop()
    session?.forget_log()
    return
  }
  if (data.type === 'log') {
    current = lastWhy = -1   // stop what is running
    lastLog = data.id
    try {
      await ready
      crew!.stop()
      if (data.file.size > MAX_BYTES) throw new Error(`The file is over the limit of ${MAX_BYTES / 1e6} MB. Export a shorter period.`)
      const text = await data.file.text()
      if (lastLog !== data.id) return
      const info = JSON.parse(session!.read_log(text)) as LogInfo
      if (!info.error) crew!.log(data.file)
      post({ type: 'log', id: data.id, info })
    } catch (error) {
      post({ type: 'log', id: data.id, info: { error: error instanceof Error ? error.message : String(error) } })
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
