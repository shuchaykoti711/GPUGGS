import { useEffect, useMemo, useRef, useState } from 'react'
import { assignColors, download, gridIndex, rate, readScenario } from './format'
import { WorkloadSource } from './importer'
import { Inputs, NumberField } from './inputs'
import { BacktestView, DecisionMap, MarginalView, Outcomes } from './results'
import type { Scenario } from './types'
import { EXAMPLE, useEngine } from './useEngine'

export function App() {
  const engine = useEngine()
  const [scenario, setScenario] = useState<Scenario>(EXAMPLE)
  const [demand, setDemand] = useState('same')
  const [open, setOpen] = useState(false)
  const [explore, setExplore] = useState(false)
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

  // Start using a log as soon as it is read, unless a partition must be picked first.
  const { log } = engine
  useEffect(() => {
    if (!log) return
    const usable = log.error === null && log.partitions.length === 1
    setScenario((x) => (usable ? { ...x, workload: { kind: 'import' } } : { ...x }))   // a new object runs again
    setExplore(false)
  }, [log])
  const synthetic = useRef(EXAMPLE.workload)
  if (scenario.workload.kind === 'synthetic') synthetic.current = scenario.workload
  const dollars = view.advice !== 'none' || explore

  const theme = () => {
    const dark = document.documentElement.dataset.theme === 'dark' || (!document.documentElement.dataset.theme && matchMedia('(prefers-color-scheme: dark)').matches)
    const next = dark ? 'light' : 'dark'
    document.documentElement.dataset.theme = next
    try { localStorage.setItem('gpuggs-theme', next) } catch { /* private window */ }
  }
  const save = () => download('scenario.json', 'application/json', JSON.stringify(scenario, null, 2))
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
          <Inputs scenario={scenario} change={setScenario} workload={
            <WorkloadSource key={scenario.workload.kind} scenario={scenario} change={setScenario} engine={engine} synthetic={synthetic.current} />} />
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
          <p className="line">
            {engine.stale && !engine.invalid && view.advice !== 'none' ? 'Simulating your inputs.'
              : view.advice === 'full' ? view.answer[k]
              : view.advice === 'results' ? 'The engine reproduces this pool only roughly, so there is no headline recommendation. Read the results below with care.'
                : 'This log does not support dollar advice.'}
          </p>
          <span className={`badge ${view.reliability.grade}`}>{view.reliability.label}</span>
          {view.advice !== 'full' && <p className="reason">{view.reliability.reason}{view.quality && view.quality.full_weeks < 4 ? ` The log has ${view.quality.full_weeks} full weeks and needs 4.` : ''}</p>}
          {view.advice === 'none' && !explore && <button onClick={() => setExplore(true)}>Explore anyway</button>}
          {view.advice === 'none' && explore && <p className="reason">Exploration only. Do not base a purchase on these numbers.</p>}
        </div>
        <div className="value">
          <fieldset disabled={status !== 'ready'} className="plain">
            <NumberField label="Value of getting results one hour sooner" unit="$ per job-hour" value={scenario.v} min={0} max={1e6} onChange={(v) => setScenario({ ...scenario, v })} />
          </fieldset>
          <Progress engine={engine} />
        </div>
        {engine.invalid && <p className="notice bad" role="alert">These inputs cannot be used: {engine.invalid.replace(/\.$/, '')}. The results below are from the last valid inputs.</p>}
        <div className={engine.stale && !engine.invalid ? 'results stale' : 'results'} aria-busy={engine.stale}>
          {dollars && <><DecisionMap view={view} k={k} demand={s.name} colors={colors} onSelect={(d, v) => { setDemand(d); setScenario({ ...scenario, v }) }} />
          <Outcomes view={view} s={s} k={k} colors={colors} />
          <MarginalView view={view} s={s} k={k} /></>}
          <BacktestView view={view} />
          {dollars && <section aria-labelledby="change-title">
            <h2 id="change-title">What would change the answer</h2>
            <ul className="plain-list">{view.changes[k].map((x) => <li key={x}>{x}</li>)}</ul>
          </section>}
          <section aria-labelledby="report-title">
            <h2 id="report-title">Report</h2>
            <p className="note">Everything above at {rate(view.v_grid[k])} per hour, for every scenario, with inputs, limits and the seed to repeat it.</p>
            <div className="row">
              {(['html', 'md'] as const).map((f) => (
                <button key={f} disabled={status !== 'ready' || engine.stale || !!engine.invalid} onClick={() => engine.report(f)}>
                  Download {f === 'html' ? 'HTML' : 'Markdown'}
                </button>
              ))}
            </div>
          </section>
          <section aria-labelledby="limits-title">
            <h2 id="limits-title">Limits</h2>
            <ul className="plain-list">
              {view.limits.map((x) => <li key={x}>{x}</li>)}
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
  if (!e.running && !e.stale) return <p className="progress" role="status">{e.view.replicates} simulated years per option.</p>
  return (
    <p className="progress">
      <progress value={e.fraction} max={1} aria-label="Simulation progress" />
      {e.stale ? 'Simulating. The results below are from earlier inputs.' : `${e.view.replicates} of ${e.view.replicates_planned} simulated years so far.`}
    </p>
  )
}
