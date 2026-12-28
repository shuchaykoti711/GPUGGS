import type { ReactNode } from 'react'
import { NumberField } from './inputs'
import { PugOnCard } from './pug'
import type { Engine } from './useEngine'
import type { Scenario } from './types'

export function Home({ onExample }: { onExample: () => void }) {
  return (
    <main className="home">
      <div className="hero">
        <div>
          <h1>Stop guessing on GPUs.</h1>
          <p className="pitch">
            Buy more. Rent cloud. Speed up code. G-PUGGs simulates your queue and shows which one pays off.
          </p>
          <div className="row">
            <a className="button big primary" href="#setup">Set up my GPUs</a>
            <a className="button big" href="#results" onClick={onExample}>See an example</a>
          </div>
          <p className="note">Runs in your browser. Your data stays on this computer.</p>
        </div>
        <div className="picture"><PugOnCard /></div>
      </div>
      <section aria-labelledby="how-title">
        <h2 id="how-title">How it works</h2>
        <ol className="how">
          <li><h3>Drop your numbers</h3><p>Three quick inputs, or a job log from Slurm or CSV.</p></li>
          <li><h3>It runs the years</h3><p>Every option gets the same simulated jobs, at today's demand and beyond.</p></li>
          <li><h3>Get the move</h3><p>One clear answer. Costs, waits and limits included.</p></li>
        </ol>
        <p className="note">You choose the demand, G-PUGGs compares the options. No predictions, no promised returns.</p>
      </section>
    </main>
  )
}

const BUSY = [['Quiet', .4], ['Steady', .7], ['Packed', .9]] as const

export function Setup({ scenario: s, change, engine, source }: {
  scenario: Scenario; change: (s: Scenario) => void; engine: Engine; source: ReactNode
}) {
  const w = s.workload
  const waiting = engine.readingLog
  return (
    <main className="setup">
      <h1>Your setup</h1>
      <p className="pitch">Rough numbers work. Change anything later.</p>
      {engine.status === 'failed' && <p className="notice bad" role="alert">The engine did not load, so your own numbers cannot be simulated. Reload the page to try again. ({engine.failure})</p>}
      <ol className="questions">
        <li>
          <h2>Your GPUs</h2>
          <NumberField label="GPUs you share" unit="GPUs" value={s.pool.gpus} min={1} max={512} whole onChange={(gpus) => change({ ...s, pool: { ...s.pool, gpus } })} />
        </li>
        <li>
          <h2>Your jobs</h2>
          <div className="fields">
            {source}
            {w.kind === 'synthetic' && <>
              <div className="field">
                <span id="busy">How busy your GPUs are</span>
                <div className="row" role="group" aria-labelledby="busy">
                  {BUSY.map(([name, load]) => (
                    <button key={name} className="choice" aria-pressed={w.load === load} onClick={() => change({ ...s, workload: { ...w, load } })}>
                      {name}<small>{load * 100}% in use</small>
                    </button>
                  ))}
                </div>
              </div>
              <NumberField label="Typical job length" unit="hours" value={w.median_runtime_h} min={0.01} max={1000}
                onChange={(x) => change({ ...s, workload: { ...w, median_runtime_h: x, max_runtime_h: Math.max(w.max_runtime_h, x) } })}
                help="Half your jobs run shorter, half run longer." />
            </>}
          </div>
        </li>
        <li>
          <h2>Your time</h2>
          <NumberField label="What getting one result an hour sooner is worth" unit="$ per hour" value={s.v} min={0} max={1e6} onChange={(v) => change({ ...s, v })}
            help="Keep $1 if unsure. The results show other values too." />
        </li>
      </ol>
      <div className="row">
        {waiting || engine.invalid
          ? <button className="big primary" disabled>Run it</button>
          : <a className="button big primary" href="#results">Run it</a>}
        <a className="button big" href="#">Back</a>
      </div>
      {engine.invalid && <p className="problem" role="alert">{engine.invalid}</p>}
      <p className="note">Prices start as examples. Swap in your own quotes under Inputs.</p>
    </main>
  )
}
