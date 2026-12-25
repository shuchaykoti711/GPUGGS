import { useCallback, useEffect, useRef, useState } from 'react'
import example from './generated/example.json'
import outcomes from './generated/outcomes.json?url'
import wheel from './generated/gpuggs.whl?url'
import { download } from './format'
import type { FromWorker, LogInfo, Scenario, ToWorker, View } from './types'

export const EXAMPLE = example.scenario as unknown as Scenario

export interface Engine {
  status: 'loading' | 'ready' | 'failed'
  failure: string
  view: View
  /** True while the shown results belong to earlier inputs. */
  stale: boolean
  running: boolean
  fraction: number
  invalid: string
  send(scenario: Scenario, marginal: number | null): void
  log: LogInfo | null
  readingLog: boolean
  readLog(file: File): void
  report(format: 'html' | 'md'): void
}

export function useEngine(): Engine {
  const [status, setStatus] = useState<Engine['status']>('loading')
  const [failure, setFailure] = useState('')
  const [view, setView] = useState(example.view as unknown as View)
  const [stale, setStale] = useState(false)
  const [running, setRunning] = useState(false)
  const [fraction, setFraction] = useState(1)
  const [invalid, setInvalid] = useState('')
  const [log, setLog] = useState<LogInfo | null>(null)
  const [readingLog, setReadingLog] = useState(false)
  const worker = useRef<Worker | null>(null)
  const latest = useRef(0)

  useEffect(() => {
    const w = new Worker(new URL('./worker.ts', import.meta.url), { type: 'module' })
    const send = (m: ToWorker) => w.postMessage(m)
    w.onmessage = ({ data }: MessageEvent<FromWorker>) => {
      if (data.type === 'ready') return setStatus('ready')
      if (data.type === 'failed') { setStatus('failed'); return setFailure(data.message) }
      if (data.type === 'report') return download(`gpuggs-report.${data.format}`, data.format === 'html' ? 'text/html' : 'text/markdown', data.text)
      if (data.type === 'log') { setLog(data.info); return setReadingLog(false) }
      if (data.id !== latest.current) return
      if (data.type === 'invalid') { setInvalid(data.message); setRunning(false) }
      if (data.type === 'progress') { setRunning(data.running); setFraction(data.fraction) }
      if (data.type === 'view') {
        setInvalid('')
        const settled = data.view.replicates > 0 || data.view.scenarios.every((s) => s.options.every((o) => !o.carries))
        setStale(!settled)
        const { reliability, quality, advice, limits } = data.view
        // The grade is known before any simulation, so it never lags behind the inputs.
        setView((old) => (settled ? data.view : { ...old, reliability, quality, advice, limits }))
      }
    }
    w.onerror = (e) => { setStatus('failed'); setFailure(e.message || 'The engine worker could not start.') }
    const here = document.baseURI
    send({
      type: 'init', base: new URL(import.meta.env.BASE_URL, here).href, wheel: new URL(wheel, here).href,
      outcomes: new URL(outcomes, here).href, example: JSON.stringify(EXAMPLE),
    })
    worker.current = w
    return () => { w.terminate(); worker.current = null }
  }, [])

  const send = useCallback((scenario: Scenario, marginal: number | null) => {
    latest.current += 1
    worker.current?.postMessage({ type: 'scenario', id: latest.current, scenario: JSON.stringify(scenario), marginal } satisfies ToWorker)
  }, [])
  const readLog = useCallback((file: File) => {
    latest.current += 1
    setRunning(false)
    setReadingLog(true)
    worker.current?.postMessage({ type: 'log', file } satisfies ToWorker)
  }, [])
  const report = useCallback((format: 'html' | 'md') => {
    worker.current?.postMessage({ type: 'report', format } satisfies ToWorker)
  }, [])
  return { status, failure, view, stale, running, fraction, invalid, send, log, readingLog, readLog, report }
}
