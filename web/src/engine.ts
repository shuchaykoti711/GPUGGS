import type { PyodideAPI } from 'pyodide'

async function bytes(url: string) {
  const got = await fetch(url)
  if (!got.ok) throw new Error(`${url} returned ${got.status}`)
  return got.arrayBuffer()
}

/** Pyodide can wait forever for a missing file, so look for it first. */
async function present(url: string) {
  const got = await fetch(url, { method: 'HEAD' })
  if (!got.ok || got.headers.get('content-type')?.includes('text/html')) throw new Error(`${url} is missing`)
}

/** Load Python and the engine inside a worker. */
export async function loadSession(base: string, wheel: string): Promise<Session> {
  await present(`${base}pyodide/pyodide.asm.wasm`)
  const { loadPyodide } = await import(/* @vite-ignore */ `${base}pyodide/pyodide.mjs`)
  const [py, engine] = await Promise.all([loadPyodide({ indexURL: `${base}pyodide/` }), bytes(wheel)])
  return openSession(py, engine)
}

/** Let waiting messages in. */
export const breathe = () => new Promise<void>((resolve) => {
  const channel = new MessageChannel()
  channel.port1.onmessage = () => { channel.port1.close(); resolve() }
  channel.port2.postMessage(0)
})

/** Run every step that was begun, pausing often. False when it is no longer wanted. */
export async function drain(session: Session, wanted: () => boolean, progress: (fraction: number) => void = () => {}) {
  let since = performance.now()
  for (let done = step(session); done !== null; done = step(session)) {
    if (performance.now() - since < 60) continue
    progress(done)
    await breathe()
    if (!wanted()) return false
    since = performance.now()
  }
  return true
}

/** The Python side of the app: src/gpuggs/bridge.py, called with JSON text. */
export interface Session {
  set_scenario(text: string): string
  read_log(text: string): string
  look(text: string): string
  forget_log(): void
  finished(): string
  restore(text: string): void
  begin(replicates: number, marginal?: number | null): void
  tasks(replicates: number, marginal?: number | null): string
  begin_task(kind: string, n: number, marginal?: number | null): void
  share(kind: string, n: number): string
  responses(): string
  merge(text: string): void
  step(): { toJs(): number[]; destroy(): void } | undefined
  view(): string
  diagnose(ask: string): string
  diagnose_step(): { toJs(): number[]; destroy(): void } | undefined
  diagnosed(): string
  why_report(text: string): string
  why_costs(text: string): string
  why_forecast(text: string): string
  export(text: string): string
  replay(options: string): string
  report(format: string, first: string): string
  choose(inputs: string): string
  summaries(files: string): string
  pick(inputs: string): string
  results(files: string): string
}

export function openSession(py: PyodideAPI, wheel: ArrayBuffer): Session {
  py.unpackArchive(wheel, 'wheel')
  return py.runPython('from gpuggs.bridge import Session\nSession()') as Session
}

/** Run one simulation. Returns the share finished, or null when nothing is left. */
export const step = (session: Session) => share(session.step())
/** The same for one replay of the diagnosis. */
export const diagnoseStep = (session: Session) => share(session.diagnose_step())

function share(got: ReturnType<Session['step']>): number | null {
  if (!got) return null
  const [done, total] = got.toJs()
  got.destroy()
  return done / total
}
