import type { PyodideAPI } from 'pyodide'

/** The Python side of the app: src/gpuggs/bridge.py, called with JSON text. */
export interface Session {
  set_scenario(text: string): string
  read_log(text: string): string
  restore(text: string): void
  begin(replicates: number, marginal?: number | null): void
  step(): { toJs(): number[]; destroy(): void } | undefined
  view(): string
  report(format: string): string
}

export function openSession(py: PyodideAPI, wheel: ArrayBuffer): Session {
  py.unpackArchive(wheel, 'wheel')
  return py.runPython('from gpuggs.bridge import Session\nSession()') as Session
}

/** Run one simulation. Returns the share finished, or null when nothing is left. */
export function step(session: Session): number | null {
  const got = session.step()
  if (!got) return null
  const [done, total] = got.toJs()
  got.destroy()
  return done / total
}
