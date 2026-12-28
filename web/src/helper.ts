// A second engine. It does single tasks for worker.ts and sends the results back.
import { drain, loadSession, type Session } from './engine'
import type { Task } from './types'

export type ToHelper =
  | { type: 'init'; base: string; wheel: string }
  | { type: 'log'; file: File }
  | { type: 'scenario'; id: number; scenario: string }
  | { type: 'stop' }
  | { type: 'merge'; id: number; results: string }
  | { type: 'task'; id: number; task: Task; marginal: number | null }
export type FromHelper = { type: 'ready' } | { type: 'done'; id: number; task: Task; results: string | null }

const post = (message: FromHelper) => self.postMessage(message)
let session: Session
let current = 0
let turn: Promise<void> = Promise.resolve()

async function handle(m: ToHelper) {
  if (m.type === 'init') {
    session = await loadSession(m.base, m.wheel)
    post({ type: 'ready' })
  }
  if (m.type === 'log') session.read_log(await m.file.text())
  if (m.type === 'scenario' && m.id === current && JSON.parse(session.set_scenario(m.scenario)).error) current = -1
  if (m.type === 'merge' && m.id === current) session.merge(m.results)
  if (m.type === 'task') {
    let results = null
    if (m.id === current) {
      session.begin_task(...m.task, m.marginal)
      if (await drain(session, () => m.id === current)) results = session.share(...m.task)
    }
    post({ type: 'done', id: m.id, task: m.task, results })
  }
}

// One message at a time, but a newer scenario stops the running task at once.
self.onmessage = ({ data }: MessageEvent<ToHelper>) => {
  if (data.type === 'scenario') current = data.id
  if (data.type === 'stop' || data.type === 'log') current = -1
  turn = turn.then(() => handle(data)).catch((error) => { setTimeout(() => { throw error }) })   // reaches onerror in crew.ts
}
