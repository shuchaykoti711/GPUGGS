import { useCallback, useEffect, useRef, useState } from 'react'
import example from './generated/example.json'
import outcomes from './generated/outcomes.json?url'
import wheel from './generated/gpuggs.whl?url'
import { saveResult } from './format'
import { calm } from './handover'
import type { Saved } from './pools'
import type { Diagnosis, Format, FromWorker, Lead, LogInfo, Question, Scenario, ToWorker, View } from './types'

export const EXAMPLE = example.scenario as unknown as Scenario
/** Which build of the engine this is. Saved simulations from another build are not reused. */
export const ENGINE = wheel
/** Where the default prices were looked up. */
export const SOURCES = example.sources
export const EXAMPLE_VIEW = example.view as unknown as View

export interface Engine {
  status: 'loading' | 'ready' | 'failed'
  failure: string
  /** Results of the open pool, or null before its first run. */
  view: View | null
  /** What is known about the job log before any simulation. */
  checked: Pick<View, 'reliability' | 'quality' | 'advice' | 'limits'> | null
  /** True while the shown results belong to earlier inputs. */
  stale: boolean
  running: boolean
  fraction: number
  invalid: string
  /** Switch to another pool. Nothing of the one before stays. */
  open(view: View | null): void
  send(pool: string, scenario: Scenario, marginal: number | null, saved: Saved | null): void
  log: LogInfo | null
  readingLog: boolean
  readLog(file: File): void
  /** first is the fix that comes before the dollar answer. */
  report(format: Format, first: Lead | null): void
  /** Number of the last inputs the engine accepted, 0 before any. */
  valid: number
  /** One week of jobs under each named option, as JSON. */
  askReplay(options: string[]): void
  replay: string | null
  /** Ask why the jobs of the open log waited. key names the log and the settings, and comes back with the answer. */
  diagnose(ask: string, key: string): void
  diagnosis: { key: string; view: Diagnosis; fraction: number; done: boolean } | null
  /** A question about AI models, answered at once. null when a newer one replaced it. */
  ask(what: Question, text: string): Promise<string | null>
}

/** finished is called with the results after each batch, and once more with final when a run ends. */
export function useEngine(finished: (saved: Saved, final: boolean) => void): Engine {
  const [status, setStatus] = useState<Engine['status']>('loading')
  const [failure, setFailure] = useState('')
  const [view, setView] = useState<View | null>(null)
  const [checked, setChecked] = useState<Engine['checked']>(null)
  const [stale, setStale] = useState(false)
  const [running, setRunning] = useState(false)
  const [fraction, setFraction] = useState(1)
  const [invalid, setInvalid] = useState('')
  const [log, setLog] = useState<LogInfo | null>(null)
  const [readingLog, setReadingLog] = useState(false)
  const [valid, setValid] = useState(0)
  const [replay, setReplay] = useState<string | null>(null)
  const [diagnosis, setDiagnosis] = useState<Engine['diagnosis']>(null)
  const why = useRef({ id: 0, key: '' })
  const worker = useRef<Worker | null>(null)
  const latest = useRef(0)
  const lastLog = useRef(0)
  const sent = useRef<{ pool: string; scenario: Scenario; view: View | null } | null>(null)
  const asked = useRef({ last: 0, open: new Map<number, (text: string | null) => void>() })
  const tell = useRef(finished)
  useEffect(() => { tell.current = finished })

  useEffect(() => {
    const w = new Worker(new URL('./worker.ts', import.meta.url), { type: 'module' })
    const send = (m: ToWorker) => w.postMessage(m)
    w.onmessage = ({ data }: MessageEvent<FromWorker>) => {
      if (data.type === 'ready') return setStatus('ready')
      if (data.type === 'failed') { setStatus('failed'); return setFailure(data.message) }
      if (data.type === 'report') return saveResult('gpuggs-report', data.format, data.text)
      if (data.type === 'reply') { asked.current.open.get(data.id)?.(data.text); return void asked.current.open.delete(data.id) }
      if (data.type === 'diagnosis') { if (data.id === why.current.id) setDiagnosis({ key: why.current.key, view: data.view, fraction: data.fraction, done: data.done }); return }
      if (data.type === 'log' && data.id !== lastLog.current) return
      if (data.type === 'log') { setLog(data.info); return setReadingLog(false) }
      if (data.id !== latest.current) return
      if (data.type === 'replay') return setReplay(data.text)
      if (data.type === 'invalid') { setInvalid(data.message); setRunning(false) }
      if (data.type === 'progress') { setRunning(data.running); setFraction(data.fraction) }
      if (data.type === 'view') {
        setInvalid('')
        setValid(data.id)
        const { settled, reliability, quality, advice, limits } = data.view
        setStale(!settled)
        // The grade is known before any simulation, so it never lags behind the inputs.
        setChecked({ reliability, quality, advice, limits })
        if (settled) { setView(data.view); sent.current!.view = data.view }
      }
      if (data.type === 'done' && sent.current?.view) {
        const { pool, scenario, view } = sent.current
        tell.current({ id: pool, scenario, view, results: data.results, engine: wheel }, data.final)
      }
    }
    w.onerror = (e) => { setStatus('failed'); setFailure(e.message || 'The engine worker could not start.') }
    const here = document.baseURI
    void calm.then(() => send({
      type: 'init', base: new URL(import.meta.env.BASE_URL, here).href, wheel: new URL(wheel, here).href,
      outcomes: new URL(outcomes, here).href, example: JSON.stringify(EXAMPLE),
    }))
    worker.current = w
    return () => { w.terminate(); worker.current = null }
  }, [])

  const open = useCallback((shown: View | null) => {
    latest.current += 1
    lastLog.current += 1
    why.current.id += 1
    setDiagnosis(null)
    setView(shown); setChecked(shown); setStale(false); setRunning(false); setFraction(0); setInvalid(''); setLog(null); setReadingLog(false); setValid(0); setReplay(null)
    worker.current?.postMessage({ type: 'close' } satisfies ToWorker)
  }, [])
  const send = useCallback((pool: string, scenario: Scenario, marginal: number | null, saved: Saved | null) => {
    latest.current += 1
    sent.current = { pool, scenario, view: null }
    const usable = saved?.results && saved.engine === wheel ? { scenario: JSON.stringify(saved.scenario), results: saved.results } : null
    worker.current?.postMessage({ type: 'scenario', id: latest.current, scenario: JSON.stringify(scenario), marginal, saved: usable } satisfies ToWorker)
  }, [])
  const readLog = useCallback((file: File) => {
    latest.current += 1
    lastLog.current += 1
    why.current.id += 1
    setDiagnosis(null)
    setRunning(false)
    setReadingLog(true)
    worker.current?.postMessage({ type: 'log', id: lastLog.current, file } satisfies ToWorker)
  }, [])
  const diagnose = useCallback((question: string, key: string) => {
    why.current = { id: why.current.id + 1, key }
    setDiagnosis(null)
    worker.current?.postMessage({ type: 'diagnose', id: why.current.id, ask: question } satisfies ToWorker)
  }, [])
  const askReplay = useCallback((options: string[]) => {
    worker.current?.postMessage({ type: 'replay', id: latest.current, options } satisfies ToWorker)
  }, [])
  const report = useCallback((format: Format, first: Lead | null) => {
    worker.current?.postMessage({ type: 'report', format, first: first ? JSON.stringify(first) : '' } satisfies ToWorker)
  }, [])
  const ask = useCallback<Engine['ask']>((what, text) => new Promise((resolve) => {
    const id = ++asked.current.last
    asked.current.open.set(id, resolve)
    worker.current?.postMessage({ type: 'ask', id, what, text } satisfies ToWorker)
  }), [])
  return { status, failure, view, checked, stale, running, fraction, invalid, open, send, log, readingLog, readLog, report, valid, askReplay, replay, diagnose, diagnosis, ask }
}
