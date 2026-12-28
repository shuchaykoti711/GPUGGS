// Helper engines that share the simulation work. Without them everything still runs, only slower.
import type { FromHelper, ToHelper } from './helper'
import type { Task } from './types'

const MAX_HELPERS = 3
const MAX_SHARED_BYTES = 50e6    // every helper holds its own copy of the log

class Helper {
  alive = true
  ready: Promise<void>
  private worker = new Worker(new URL('./helper.ts', import.meta.url), { type: 'module' })
  private asked = ''
  private answer: ((results: string | null) => void) | null = null

  constructor(base: string, wheel: string) {
    this.ready = new Promise((resolve) => {
      this.worker.onmessage = ({ data }: MessageEvent<FromHelper>) => {
        if (data.type === 'ready') return resolve()
        if (this.asked === `${data.id}:${data.task}`) this.answer?.(data.results)   // else it is for an older scenario
      }
      this.worker.onerror = () => {
        this.alive = false
        this.worker.terminate()
        this.answer?.(null)
        resolve()
      }
    })
    this.send({ type: 'init', base, wheel })
  }

  send(m: ToHelper) { this.worker.postMessage(m) }

  ask(id: number, task: Task, marginal: number | null) {
    return new Promise<string | null>((resolve) => {
      this.asked = `${id}:${task}`
      this.answer = resolve
      this.send({ type: 'task', id, task, marginal })
    })
  }
}

export class Crew {
  private helpers: Helper[] = []
  private file: File | null = null
  constructor(private base: string, private wheel: string) {}

  /** How many fit this machine. Phones have too little memory for more engines. */
  private size() {
    if (/Mobi|Android|iPhone|iPad/.test(navigator.userAgent) || (this.file?.size ?? 0) > MAX_SHARED_BYTES) return 0
    return Math.min(MAX_HELPERS, Math.max(0, (navigator.hardwareConcurrency || 2) - 2))
  }

  log(file: File) {
    this.file = file
    if (this.size()) this.helpers.forEach((h) => h.send({ type: 'log', file }))
    else this.stop()
  }

  stop() { this.helpers.forEach((h) => h.send({ type: 'stop' })) }

  /** Start the helpers if needed and give them the scenario. */
  prepare(id: number, scenario: string) {
    this.helpers = this.helpers.filter((h) => h.alive)
    if (!this.helpers.length) {
      this.helpers = Array.from({ length: this.size() }, () => new Helper(this.base, this.wheel))
      if (this.file) this.log(this.file)
    }
    this.helpers.forEach((h) => h.send({ type: 'scenario', id, scenario }))
  }

  /** Pass on results the helpers need before the next tasks. */
  merge(id: number, results: string) { this.helpers.forEach((h) => h.send({ type: 'merge', id, results })) }

  /** Take tasks from the queue until it is empty. One that fails goes back for someone else. */
  work(id: number, queue: Task[], marginal: number | null, wanted: () => boolean, done: (results: string) => void) {
    if (!this.size()) return []
    return this.helpers.map(async (h) => {
      await h.ready
      while (h.alive && wanted() && queue.length) {
        const task = queue.shift()!
        const results = await h.ask(id, task, marginal)
        if (!wanted()) return
        if (results === null) { queue.push(task); return }
        done(results)
      }
    })
  }
}
