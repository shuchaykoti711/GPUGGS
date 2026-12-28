import { useState } from 'react'
import { HowShort } from './how'
import { WorkloadSource } from './importer'
import { Blank } from './inputs'
import { PugOnRack } from './pug'
import type { Scenario } from './types'
import type { Engine } from './useEngine'

/** The opening page: one sentence about the pool, with the numbers left to fill in. */
export function Home({ scenario: s, change, engine, synthetic }: {
  scenario: Scenario; change: (s: Scenario) => void; engine: Engine; synthetic: Scenario['workload']
}) {
  const w = s.workload
  const [log, setLog] = useState(w.kind === 'import')
  const today = engine.view.scenarios.find((d) => d.multiplier === 1)
  const load = w.kind === 'synthetic' ? (log ? null : w.load) : engine.stale || !today ? null : today.options[0].load
  const waiting = engine.readingLog || (log && w.kind !== 'import')
  return (
    <main className="home">
      <div className="start">
      <div className="words">
        <h1>G-PUGGs works out whether to buy GPUs, rent cloud or speed up your code.</h1>
        {engine.status === 'failed' && <p className="notice bad" role="alert">The engine did not load, so your own numbers cannot be simulated. Reload the page to try again. ({engine.failure})</p>}
        <p className="sentence">
          We share <Blank label="GPUs you share" value={s.pool.gpus} min={1} max={512} whole onChange={(gpus) => change({ ...s, pool: { ...s.pool, gpus } })} /> GPUs.{' '}
          {!log && w.kind === 'synthetic' && <>
            They are busy <span className="together"><Blank label="Percent of the time the GPUs are busy" value={Math.round(w.load * 1e4) / 100} min={1} max={300} onChange={(x) => change({ ...s, workload: { ...w, load: x / 100 } })} />%</span> of the time.{' '}
            A typical job runs about <Blank label="Typical job length in hours" value={w.median_runtime_h} min={0.01} max={1000}
              onChange={(x) => change({ ...s, workload: { ...w, median_runtime_h: x, max_runtime_h: Math.max(w.max_runtime_h, x) } })} /> hours.{' '}
          </>}
          Each hour a job finishes sooner is worth <span className="together">$<Blank label="Dollars per hour a job finishes sooner" value={s.v} min={0} max={1e6} onChange={(v) => change({ ...s, v })} />.</span>
        </p>
        {log && <div className="log"><WorkloadSource key={w.kind} logOnly scenario={s} change={change} engine={engine} synthetic={synthetic} /></div>}
        {engine.invalid && <p className="problem" role="alert">{engine.invalid}</p>}
        <div className="go">
          {waiting || engine.invalid
            ? <button className="main" disabled>Show the best move</button>
            : <a className="button main" href="#results">Show the best move</a>}
          {log
            ? <button className="link" onClick={() => { setLog(false); if (w.kind === 'import') change({ ...s, workload: synthetic }) }}>Describe the jobs instead</button>
            : <button className="link" onClick={() => setLog(true)}>Use a Slurm or CSV job log instead</button>}
        </div>
        <p className="note">The numbers above are an example until you change them. Everything runs in this browser tab, and nothing is uploaded.</p>
      </div>
      <PugOnRack gpus={s.pool.gpus} load={load} />
      </div>
      <HowShort />
    </main>
  )
}
