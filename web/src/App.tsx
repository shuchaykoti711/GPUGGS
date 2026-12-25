import { useEffect, useMemo, useRef, useState } from 'react'
import { assignColors, gridIndex, readScenario } from './format'
import { Inputs, NumberField } from './inputs'
import { DecisionMap, MarginalView, Outcomes } from './results'
import type { Scenario } from './types'
import { EXAMPLE, useEngine } from './useEngine'

export function App() {
  const engine = useEngine()
  const [scenario, setScenario] = useState<Scenario>(EXAMPLE)
  const [demand, setDemand] = useState('same')
  const [open, setOpen] = useState(false)
  const [fileProblem, setFileProblem] = useState('')
  const { view, status, send } = engine

  const k = gridIndex(view, scenario.v)
  const s = view.scenarios.find((x) => x.name === demand) ?? view.scenarios.find((x) => x.multiplier === 1) ?? view.scenarios[0]
  const marginal = scenario.demand.find((d) => d.name === demand)?.multiplier ?? scenario.demand[0].multiplier

  const colorsBefore = useRef<Record<string, number>>({})
  const colors = useMemo(() => (colorsBefore.current = assignColors(colorsBefore.current, view.options)), [view.options])

  // A short pause, so typing "12" does not first simulate "1".
  useEffect(() => {
    if (status !== 'ready') return
    const timer = setTimeout(() => send(scenario, marginal), 200)
    return () => clearTimeout(timer)
  }, [scenario, marginal, status, send])

  useEffect(() => {
    const close = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    addEventListener('keydown', close)
    return () => removeEventListener('keydown', close)
  }, [])

  const theme = () => {
    const dark = document.documentElement.dataset.theme === 'dark' || (!document.documentElement.dataset.theme && matchMedia('(prefers-color-scheme: dark)').matches)
    const next = dark ? 'light' : 'dark'
    document.documentElement.dataset.theme = next
    try { localStorage.setItem('gpuggs-theme', next) } catch { /* private window */ }
  }
  const save = () => {
    const link = document.createElement('a')
    link.href = URL.createObjectURL(new Blob([JSON.stringify(scenario, null, 2)], { type: 'application/json' }))
    link.download = 'scenario.json'
    link.click()
    URL.revokeObjectURL(link.href)
  }
  const loadFile = async (file?: File) => {
    if (!file) return
    try { setScenario(readScenario(await file.text())); setFileProblem('') } catch (e) { setFileProblem((e as Error).message) }
  }

  return (
    <div className="app">
      <header>
        <h1>GPuggs</h1>
        <p>Under what future demand does buying, renting, rescheduling or optimizing GPUs become worthwhile?</p>
        <button className="inputs-button" onClick={() => setOpen(true)} aria-expanded={open}>Edit inputs</button>
        <button className="quiet" onClick={theme}>Light / dark</button>
      </header>

      <aside className={open ? 'open' : ''} aria-label="Inputs">
        <div className="aside-head">
          <h2>Inputs</h2>
          <button className="inputs-button" onClick={() => setOpen(false)}>Show results</button>
        </div>
        {status === 'loading' && <p className="note" role="status">Loading the engine. You can edit once it is ready. The results shown are already complete.</p>}
        {status === 'failed' && <p className="notice bad" role="alert">The engine did not load, so inputs cannot be changed. The example results still work. Reload the page to try again. ({engine.failure})</p>}
        <fieldset disabled={status !== 'ready'} className="plain">
          <Inputs scenario={scenario} change={setScenario} />
          <div className="row files">
            <button onClick={save}>Save scenario</button>
            <label className="button">Load scenario<input type="file" accept=".json,application/json" onChange={(e) => { void loadFile(e.target.files?.[0]); e.target.value = '' }} /></label>
            <button onClick={() => setScenario(EXAMPLE)}>Reset to example</button>
          </div>
          {fileProblem && <p className="problem" role="alert">{fileProblem}</p>}
        </fieldset>
      </aside>

      <main>
        <div className="answer">
          <p className="line">{view.answer[k]}</p>
          <span className="badge">Example workload, exploration only</span>
        </div>
        <div className="value">
          <fieldset disabled={status !== 'ready'} className="plain">
            <NumberField label="Value of getting results one hour sooner" unit="$ per job-hour" value={scenario.v} min={0} max={1e6} onChange={(v) => setScenario({ ...scenario, v })} />
          </fieldset>
          <Progress engine={engine} />
        </div>
        {engine.invalid && <p className="notice bad" role="alert">These inputs cannot be used: {engine.invalid}. The results below are from the last valid inputs.</p>}
        <div className={engine.stale && !engine.invalid ? 'results stale' : 'results'} aria-busy={engine.stale}>
          <DecisionMap view={view} k={k} demand={s.name} colors={colors} onSelect={(d, v) => { setDemand(d); setScenario({ ...scenario, v }) }} />
          <Outcomes view={view} s={s} k={k} colors={colors} />
          <MarginalView view={view} s={s} k={k} />
          <section aria-labelledby="change-title">
            <h2 id="change-title">What would change the answer</h2>
            <ul className="plain-list">{view.changes[k].map((x) => <li key={x}>{x}</li>)}</ul>
          </section>
          <section aria-labelledby="limits-title">
            <h2 id="limits-title">Limits</h2>
            <ul className="plain-list">
              <li>One pool of identical GPUs. No priorities, node placement, preemption or GPU sharing.</li>
              <li>Cloud capacity is unlimited and jobs run at the same speed there.</li>
              <li>GPuggs compares options under demand you choose. It does not predict demand or the return on a purchase.</li>
            </ul>
          </section>
        </div>
      </main>
    </div>
  )
}

function Progress({ engine: e }: { engine: ReturnType<typeof useEngine> }) {
  if (e.status === 'loading') return <p className="progress" role="status">Example results shown. Loading the engine.</p>
  if (e.status === 'failed') return <p className="progress">Example results shown. The engine did not load.</p>
  if (!e.running) return <p className="progress" role="status">{e.view.replicates} simulated years per option.</p>
  return (
    <p className="progress">
      <progress value={e.fraction} max={1} aria-label="Simulation progress" />
      {e.stale ? 'Simulating. The results below are from earlier inputs.' : `${e.view.replicates} of ${e.view.replicates_planned} simulated years so far.`}
    </p>
  )
}
